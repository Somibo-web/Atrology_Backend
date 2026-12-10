import os
import polars as pl
import swisseph as swe
from datetime import datetime
from .utils import dms_to_decdeg, utc_offset_str_to_float
from .VedicAstro import VedicHoroscopeData, is_polar_latitude

## Global Constants
SWE_AYANAMAS = { "Krishnamurti" : swe.SIDM_KRISHNAMURTI, "Krishnamurti_Senthilathiban": swe.SIDM_KRISHNAMURTI_VP291}

# Horary uses the PLAIN Swiss ayanamsa, never the fitted new-KP one that natal charts default to:
# the time search below runs on swisseph directly, and the chart cast at the moment it finds must
# use the very same ayanamsa or the two would disagree about the ascendant's sub-lord. So the shared
# name `krishnamurti` means Swiss KRISHNAMURTI here. Returns (swisseph mode, VedicHoroscopeData name).
HORARY_AYANAMSAS = {
    "krishnamurti": (swe.SIDM_KRISHNAMURTI, "krishnamurti_old"),
    "krishnamurti_old": (swe.SIDM_KRISHNAMURTI, "krishnamurti_old"),
    "krishnamurti_vp291": (swe.SIDM_KRISHNAMURTI_VP291, "krishnamurti_vp291"),
    "krishnamurti_senthilathiban": (swe.SIDM_KRISHNAMURTI_VP291, "krishnamurti_vp291"),
}


def horary_ayanamsa(name: str):
    try:
        return HORARY_AYANAMSAS[str(name).lower()]
    except KeyError:
        raise ValueError(f"Horary supports the ayanamsas {sorted(HORARY_AYANAMSAS)}, got {name!r}") from None

# Determine the absolute path to the directory where this script is located
current_dir = os.path.abspath(os.path.dirname(__file__))
csv_file_path = os.path.join(current_dir, "data", "KP_SL_Divisions.csv")
## Read KP SubLord Divisions CSV File
KP_SL_DMS_DATA = pl.read_csv(csv_file_path)
KP_SL_DMS_DATA = KP_SL_DMS_DATA\
                .with_columns(pl.arange(1, KP_SL_DMS_DATA.height + 1).alias("SL_Div_Nr"))\
                .with_columns([
                    pl.col('From_DMS').map_elements(dms_to_decdeg, return_dtype=pl.Float64).alias('From_DecDeg'),
                    pl.col('To_DMS').map_elements(dms_to_decdeg, return_dtype=pl.Float64).alias('To_DecDeg'),
                ])

def jd_to_datetime(jdt: float, tz_offset: float):
    utc = swe.jdut1_to_utc(jdt) 
    # Convert UTC to local time - note negative sign before tzoffset to convert from UTC to IST
    year, month, day, hour, minute, seconds  = swe.utc_time_zone(*utc, offset = -tz_offset)
    # Convert the fractional seconds to microseconds
    microseconds = int(seconds % 1 * 1_000_000)
    return datetime(year, month, day, hour, minute, int(seconds), microseconds)

def get_horary_ascendant_degree(horary_number: int):
    """
    Convert a horary number to ascendant degree of the starting subdivision
    """
    if 1 <= horary_number <= 249:
        row = KP_SL_DMS_DATA.filter(pl.col("SL_Div_Nr") == horary_number).select(["Sign", "From_DMS", "From_DecDeg", "SubLord"])
        data = row.to_dicts()[0]

        # Convert the sign to its starting degree in the zodiac circle
        sign_order = {'Aries': 0, 'Taurus': 30, 'Gemini': 60, 'Cancer': 90,
                    'Leo': 120, 'Virgo': 150, 'Libra': 180, 'Scorpio': 210,
                    'Sagittarius': 240, 'Capricorn': 270, 'Aquarius': 300, 'Pisces': 330 
                    }
        
        sign_start_degree = sign_order[data['Sign']]

        # Convert From_DecDeg to zodiac degree location
        zodiac_degree_location = sign_start_degree + data['From_DecDeg']
        data['ZodiacDegreeLocation'] = zodiac_degree_location
        return data
    else:
        return "SL Div Nr. out of range. Please provide a number between 1 and 249."

def find_exact_ascendant_time(year: int, month: int, day: int, utc_offset: str, lat: float, lon: float, horary_number: int, ayanamsa : str) -> datetime:
    """
    Finds the exact time when the Ascendant is at the desired degree.

    Parameters:
    - year: year of the horary question (prasna)
    - month: month of the horary question
    - day: day of the horary question
    - utc_offset: The UTC offset of the horary question's location, i.e of the predictor (astrologer)
    - lat: Latitude pertaining to the horary question's predictor (astrologer)
    - lon: Longitude pertaining to the horary question's predictor (astrologer).
    - horary_number: The horary number for which to retrieve the ascendant details to match.
    - ayanamsa: The ayanamsa to be used when constructing the chart

    Returns:
    - matched_time: a datetime object, when the Ascendant matches the desired degree.
    If no match is found within the day, returns None.
    """
    ## Retrieve Horary Asc Details from given horary_number
    horary_asc = get_horary_ascendant_degree(horary_number) 
    horary_asc_deg = horary_asc["ZodiacDegreeLocation"]
    req_sublord = horary_asc["SubLord"]   
    utc_float =  utc_offset_str_to_float(utc_offset)

    utc = swe.utc_time_zone(year, month, day, hour = 0, minutes = 0, seconds = 0, offset = utc_float)
    _ , jd_start = swe.utc_to_jd(*utc) ## Unpacks utc tuple
    jd_end = jd_start + 1  # end of the day

    swe_mode, chart_ayanamsa = horary_ayanamsa(ayanamsa)
    swe.set_sid_mode(swe_mode)  # set the ayanamsa
    current_time = jd_start
    counter = 0
    # Polar ruling (KD-28 / CKD-11): above the Arctic / below the Antarctic
    # Circle Placidus has no solution and Swiss raises. Only the Ascendant is
    # read here, and Porphyry's Ascendant is the same point, so the search finds
    # the same moment — it just no longer crashes.
    search_hsys = b'O' if is_polar_latitude(lat) else b'P'
    while current_time <= jd_end:
        cusps, _ = swe.houses_ex(current_time, lat, lon, search_hsys, flags = swe.FLG_SIDEREAL)
        asc_lon_deg = cusps[0]
        asc_deg_diff = asc_lon_deg - horary_asc_deg
        asc_deg_diff_abs = abs(asc_deg_diff)

        # Adjust increment factor based on the magnitude of degree difference
        if asc_deg_diff_abs > 10:
            inc_factor = 0.005  # largest steps when far away
        elif asc_deg_diff_abs >= 1.0:
            inc_factor = 1  # larger steps when moderately away
        elif asc_deg_diff_abs >= 0.1:
            inc_factor = 10  # smaller steps when getting closer
        else:
            inc_factor = 100  # very small steps when very close

        # Special handling for cyclical transition near 360 degrees for horary_number == 1
        if (asc_lon_deg > 355 and horary_asc_deg == 0.0):
            inc_factor = 100  # Use very small steps to avoid overshooting the target for horary_number == 1

        # For Debugging purpose
        # current_time_dt = jd_to_datetime(current_time, utc_float)
        # print(f"CurrentTimeDT: {current_time_dt}  Itr.Counter: {counter}  Inc.Factor: {inc_factor}  TargetDeg: {horary_asc_deg}   AscLonDeg:{asc_lon_deg}  AscDegDiff: {asc_deg_diff_abs}")

        # AIM INSIDE THE SUBDIVISION, NOT AT ITS FIRST 0.001 DEGREE.
        #
        # This window was 0.0001 < diff <= 0.001 — the extreme left edge of the
        # subdivision the horary number names. Two things live within 0.001 of
        # that boundary: the disagreement between swisseph (which finds the
        # degree) and flatlib (which builds the chart), and flatlib's own
        # rounding of the ascendant to three decimals. So the chart handed back
        # could report the PREVIOUS sub-lord even when the search was correct —
        # a horary chart whose ascendant sub-lord is not the one the number
        # requires is simply the wrong chart.
        #
        # 0.002-0.01 sits clear of both. The subdivisions are 0.7-2 degrees
        # wide, so this is still their very beginning, and the ascendant covers
        # 0.008 degrees in about two seconds — the moment chosen moves by
        # roughly a second, while the chart now reliably shows the right
        # sub-lord.
        if 0.002 < asc_deg_diff <= 0.01:
            matched_time = jd_to_datetime(current_time, utc_float)
            secs_final = matched_time.second + (matched_time.microsecond) / 1_000_000
            # tz was the literal "UTC" while matched_time is LOCAL civil time
            # (jd_to_datetime has already applied utc_float). The chart was
            # therefore cast hours away from the moment just found: at
            # Coimbatore the ascendant came out 124.64 instead of 47.78, so its
            # sub-lord could never equal the one the horary number requires and
            # this search returned None for every input — including the example
            # in this file's own __main__ block.
            #
            # None lets the engine derive the zone from the coordinates, which
            # is the same moment matched_time describes.
            vhd_hora = VedicHoroscopeData(year, month, day, matched_time.hour, matched_time.minute, secs_final, lat, lon, None, chart_ayanamsa, "Placidus",
                                          node_type="mean", latitude_mode="geodetic")  # horary: see VedicAstro.DEFAULT_*

            # The check stays on the CHART's own ascendant, deliberately: that
            # chart is what the astrologer is handed, so it is the thing that
            # has to show the sub-lord the horary number requires. Reading the
            # sub-lord off the search's degree instead would make the search
            # succeed while still returning a chart that disagrees with itself.
            #
            # It works now only because the window above aims clear of the
            # boundary. With the old window this comparison could not pass for
            # any date after 2024: swisseph and flatlib differ by about 0.001
            # degrees and the gap grows with the ayanamsa —
            #
            #     2024  swe 21.049724   flatlib 21.049000   +0.000724
            #     2026  swe 21.565612   flatlib 21.564000   +0.001612
            #
            # — so it asked two calculators that agree to 0.001 to agree to
            # 0.0001. Measured before the fix: 9 of 9 matched in 2024, 0 of 18
            # in 2026-2027, across three places and three horary numbers.
            houses_chart = vhd_hora.generate_chart()
            houses_data = vhd_hora.get_houses_data_from_chart(houses_chart)
            asc = houses_data[0]
            if asc.SubLord == req_sublord:
                return matched_time, houses_chart, houses_data
            
        
        current_time += 1.0 / (24 * 60 * 60 * inc_factor)  # Adjust time increment based on the factor
        counter += 1

    print("No matching Ascendant time found for the given input")
    return None


if __name__== "__main__":
    year = 2024
    month = 2
    day = 5
    hour = 9
    minute = 5
    secs = 0
    horary_number = 34
    latitude, longitude, utc = 11.020085773931049, 76.98319647719487, "+5:30" ## Coimbatore
    ayan = "Krishnamurti"
    horary_asc = get_horary_ascendant_degree(horary_number) 
    horary_asc_deg = horary_asc["ZodiacDegreeLocation"]
    req_sublord = horary_asc["SubLord"]   
    matched_time, houses_chart, houses_data = find_exact_ascendant_time(year, month, day, utc, latitude, longitude, horary_number, ayan)
    asc = houses_data[0]
    final_sublord = asc.SubLord
    final_asc_deg = asc.LonDecDeg
    print(pl.DataFrame(houses_data))
