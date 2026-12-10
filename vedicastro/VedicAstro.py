from flatlib import const, aspects
from flatlib.chart import Chart
from flatlib.geopos import GeoPos
from flatlib.datetime import Datetime, Date
from flatlib.object import GenericObject
from flatlib.ephem import swe as flatlib_swe

import collections
import math
import polars as pl
from .utils import *

def decdeg_to_dms(dec_deg):
    # Round ONCE, at the seconds level, then split — rounding the seconds on
    # their own never carried, so 185.600 (5.6° into Libra, i.e. 5°36′00″)
    # rendered as 5° 35′ 60″ whenever the float sat a hair under. Reported
    # 2026-09-19 against cusps 1 and 7 of a real chart; the stored longitude
    # was right, only the label was wrong.
    total_seconds = int(round(dec_deg * 3600))
    deg, rem = divmod(total_seconds, 3600)
    minute, second = divmod(rem, 60)
    return deg, minute, second


def format_kp_degree(sign, signlon_dec):
    d, m, s = decdeg_to_dms(signlon_dec)
    return f"{sign} {d}° {m}′ {s}″"

## GLOBAL VARS
RASHIS = ['Aries', 'Taurus', 'Gemini', 'Cancer', 'Leo', 'Virgo', 'Libra', 
          'Scorpio', 'Sagittarius', 'Capricorn', 'Aquarius', 'Pisces']

ROMAN_HOUSE_NUMBERS = {'House1': 'I', 'House2': 'II', 'House3': 'III', 'House4': 'IV', 'House5': 'V', 'House6': 'VI',
                    'House7': 'VII', 'House8': 'VIII', 'House9': 'IX', 'House10': 'X', 'House11': 'XI', 'House12': 'XII'
                    }

## Lords of the 12 Zodiac Signs
SIGN_LORDS = ["Mars", "Venus", "Mercury", "Moon", "Sun", "Mercury", "Venus", "Mars", "Jupiter", "Saturn", "Saturn", "Jupiter"]          

NAKSHATRAS = ['Ashwini','Bharani','Krittika','Rohini','Mrigashīrsha', 'Ardra', 'Punarvasu', 'Pushya', 'Āshleshā', 
'Maghā', 'PūrvaPhalgunī', 'UttaraPhalgunī', 'Hasta', 'Chitra', 'Svati', 'Vishakha', 'Anuradha', 'Jyeshtha', 'Mula', 
'PurvaAshadha','UttaraAshadha', 'Shravana', 'Dhanishta','Shatabhisha', 'PurvaBhādrapadā', 'UttaraBhādrapadā', 'Revati']

# Chart conventions that differ between KP software. The DEFAULTS reproduce the
# KPStarOne reference chart (ALAMJEET.pdf): true node, geocentric latitude for the
# cusps, and the `krishnamurti` (new KP) ayanamsa. A caller opts out per request.
# (Horary is the exception and stays on mean / geodetic / krishnamurti_old: its time
# search runs on the geodetic latitude, so casting the chart on another would
# make the search and the chart disagree.)
DEFAULT_NODE_TYPE = "true"
DEFAULT_LATITUDE_MODE = "geocentric"
DEFAULT_AYANAMSA = "krishnamurti"
NODE_TYPES = {"mean", "true"}
# Swiss Ephemeris body ids: SE_MEAN_NODE = 10, SE_TRUE_NODE = 11.
NODE_BODY_IDS = {"mean": 10, "true": 11}
LATITUDE_MODES = {"geodetic", "geocentric"}

# WGS84 first eccentricity squared.
_WGS84_E2 = 0.00669437999014


def geocentric_latitude(geodetic_deg: float) -> float:
    """Geodetic (map) latitude -> geocentric latitude on the WGS84 ellipsoid, degrees."""
    return math.degrees(math.atan((1.0 - _WGS84_E2) * math.tan(math.radians(geodetic_deg))))


AYANAMSA_MAPPING = { "Lahiri": const.AY_LAHIRI, "Lahiri_1940" : const.AY_LAHIRI_1940, 
                    "Lahiri_VP285": const.AY_LAHIRI_VP285, "Lahiri_ICRC" : const.AY_LAHIRI_ICRC, "Raman": const.AY_RAMAN,
                    "Krishnamurti": const.AY_KRISHNAMURTI, "Krishnamurti_Senthilathiban": const.AY_KRISHNAMURTI_SENTHILATHIBAN,
                    }


# The ayanamsa names shared with Devyakt (same four values in both apps). Matching is
# case-insensitive; the older flatlib names above still work.
AYANAMSA_ALIASES = {
    "krishnamurti": "Krishnamurti",              # the NEW KP ayanamsa (default): Swiss KRISHNAMURTI + the fitted correction below
    "krishnamurti_old": "Krishnamurti",          # Swiss SE_SIDM_KRISHNAMURTI, uncorrected
    "krishnamurti_vp291": "Krishnamurti_Senthilathiban",
    "krishnamurti_senthilathiban": "Krishnamurti_Senthilathiban",
    "lahiri": "Lahiri",
}

# `krishnamurti` (the new KP ayanamsa — the reference print-out labels it "Krishnamurti New Ayanamsa"):
# it is not any Swiss Ephemeris mode. Read off the print-out
# (ALAMJEET.pdf) at two dates, it sits above SE_SIDM_KRISHNAMURTI by 10.20" at the 1990-07-07 birth and
# by 15.17" on 2026-10-12 17:42:50 IST, and every body gave the same figure at each date to 0.01".
# This is the straight line through those two points. IT IS A FIT, NOT THE FORMULA: it is exact at the
# two dates, an interpolation between them, and an extrapolation outside — replace it when the real
# definition (or a third reference date) is available.
KP_REFERENCE_JD0 = 2448079.570139      # 1990-07-07 01:41:00 UTC
KP_REFERENCE_ARCSEC0 = 10.20
KP_REFERENCE_ARCSEC_PER_YEAR = 0.13703


def kp_reference_correction_arcsec(julian_day_ut: float) -> float:
    """Arcseconds to ADD to Swiss KRISHNAMURTI to obtain the `krishnamurti` (new KP) ayanamsa."""
    return KP_REFERENCE_ARCSEC0 + KP_REFERENCE_ARCSEC_PER_YEAR * (julian_day_ut - KP_REFERENCE_JD0) / 365.25


HOUSE_SYSTEM_MAPPING = { "Placidus": const.HOUSES_PLACIDUS, "Equal": const.HOUSES_EQUAL,
                        "Equal 2": const.HOUSES_EQUAL_2, "Whole Sign": const.HOUSES_WHOLE_SIGN,
                        "Porphyry": const.HOUSES_PORPHYRIUS,
                    }

# ---------------------------------------------------------------------------
# Polar latitudes — Founder ruling, 10 Dec 2026 (Business KD-28 / Career CKD-11,
# "BizPandit Polar Latitudes Ruling & Build Specification").
#
# Placidus divides the time a degree takes from rising to culminating, and above
# the Arctic / below the Antarctic Circle some ecliptic degrees never rise:
# Swiss Ephemeris then refuses outright ("swisseph.houses: error"). The ruling:
#
#   |lat| <= 66.55  -> Placidus, unchanged                  house_system "PLACIDUS"
#   |lat| >  66.55  -> Porphyry ('O'), or whenever Placidus  house_system "PORPHYRY_POLAR"
#                      itself fails
#
# Porphyry keeps the exact Ascendant (H1) and Midheaven (H10) and trisects each
# quadrant — the continuation of Placidus. NEVER fall back to Equal House: it
# discards the true MC, which KP reads for career and authority.
#
# The test is on the latitude AS GIVEN (geodetic), the figure the ruling names;
# the geocentric conversion below is only what the cusp calculation receives.
# A birth within 2° of either circle (64.55–68.55) is flagged for an astrologer
# to verify, whichever system was used.
# ---------------------------------------------------------------------------
POLAR_LATITUDE_LIMIT = 66.55
POLAR_REVIEW_BAND = 2.0
HOUSE_SYSTEM_PLACIDUS = "PLACIDUS"
HOUSE_SYSTEM_PORPHYRY_POLAR = "PORPHYRY_POLAR"


def is_polar_latitude(latitude: float) -> bool:
    """True above the Arctic / below the Antarctic Circle (|lat| > 66.55°)."""
    return abs(float(latitude)) > POLAR_LATITUDE_LIMIT


def polar_boundary_review(latitude: float) -> bool:
    """True within ±2° of either polar circle (64.55° ≤ |lat| ≤ 68.55°)."""
    return abs(abs(float(latitude)) - POLAR_LATITUDE_LIMIT) <= POLAR_REVIEW_BAND

ASPECT_MAPPING = {  const.NO_ASPECT: "No Aspect", const.CONJUNCTION: "Conjunction", const.SEXTILE: "Sextile",
                    const.SQUARE: "Square", const.TRINE: "Trine", const.OPPOSITION: "Opposition", 
                    const.SEMISEXTILE: "Semi Sextile", const.SEMIQUINTILE: "Semi Quintile",
                    const.SEMISQUARE: "Semi Square", const.QUINTILE: "Quintile", 
                    const.SESQUIQUINTILE: "Sesqui Quintile", const.SESQUISQUARE: "Sesqui Square",
                    const.BIQUINTILE: "Bi Quintile", const.QUINCUNX: "Quincunx",
                    }

# Columns names for NamedTuple Collections / Final Output DataFrames
HOUSES_TABLE_COLS = ["Object", "HouseNr","Rasi", "LonDecDeg", "SignLonDMS", "SignLonDecDeg","Degree","DegSize",
                     "Nakshatra", "RasiLord", "NakshatraLord", "SubLord", "SubSubLord"]

PLANETS_TABLE_COLS = ["Object", "Rasi", "isRetroGrade", "LonDecDeg", "SignLonDMS", "SignLonDecDeg","Degree" ,"LatDMS",
                        "Nakshatra", "RasiLord", "NakshatraLord", "SubLord", "SubSubLord" ,"HouseNr",
                        # Daily motion in longitude, degrees/day. Signed: negative is
                        # retrograde. flatlib computes it for every body and
                        # `isRetrograde()` is literally `lonspeed < 0` -- so the sign was
                        # already reaching us while the MAGNITUDE was thrown away.
                        #
                        # The magnitude is what applying/separating needs. An aspect is
                        # APPLYING when the separation is closing, which depends on the
                        # RELATIVE speed of the two bodies, not on which side of exact
                        # they sit. Without this, "applying" can only be guessed from the
                        # sign of the orb, which is a different question.
                        #
                        # APPENDED, never inserted: PlanetsData is built positionally, so
                        # a column added anywhere but the end silently shifts every field
                        # after it.
                        "LonSpeed"]


class VedicHoroscopeData:
    def __init__(self, year:int, month:int, day:int, hour:int, minute:int, second : int,
                 latitude:float, longitude:float, tz : str = None, ayanamsa: str = DEFAULT_AYANAMSA, house_system : str = "Placidus",
                 node_type: str = DEFAULT_NODE_TYPE, latitude_mode: str = DEFAULT_LATITUDE_MODE, ayanamsa_offset_arcsec: float = 0.0):
        """
        Generates Planetary and House Positions Data for a time and place input.

        Parameters
        ==========
        year: Year input to generate chart, int (Eg: 2024) 
        month: Month input to generate chart, int (1 - 12) 
        day:  Day of the month input to generate chart, int  (Eg: 1 - 30,31) 
        hour: Hour input to generate chart, int  (Eg: 0 - 23)
        minute: Minute input to generate chart, int  (Eg: 0 - 59)
        second: Second input to generate chart, int  (Eg: 0 - 59)
        latitude: latitude, float
        longitude: longitude, float
        time_zone: timezone input to generate chart, str  (Eg: America/New_York)        
        ayanamsa: ayanamsa input to generate chart, str
        house: House System to generate chart,
        ayanamsa: "krishnamurti" (default, the new KP ayanamsa), "krishnamurti_old" (Swiss's original),
                       "krishnamurti_vp291" or "lahiri"
        node_type: "true" (default, Swiss TRUE_NODE) or "mean" (Swiss MEAN_NODE) for Rahu/Ketu
        latitude_mode: "geocentric" (default: the latitude is converted to geocentric before the
                       houses/ascendant are computed; planets are geocentric either way, so only
                       the cusps move) or "geodetic" (the latitude as given)
        ayanamsa_offset_arcsec: added to the chosen ayanamsa, in arcseconds (default 0). Positive
                       means a larger ayanamsa, i.e. every sidereal longitude is smaller.
        """
        node_type = (node_type or DEFAULT_NODE_TYPE).lower()
        latitude_mode = (latitude_mode or DEFAULT_LATITUDE_MODE).lower()
        if node_type not in NODE_TYPES:
            raise ValueError(f"node_type must be one of {sorted(NODE_TYPES)}, got {node_type!r}")
        if latitude_mode not in LATITUDE_MODES:
            raise ValueError(f"latitude_mode must be one of {sorted(LATITUDE_MODES)}, got {latitude_mode!r}")
        self.node_type  = node_type
        self.latitude_mode = latitude_mode
        self.ayanamsa_offset_arcsec = float(ayanamsa_offset_arcsec or 0.0)
        self.year       = year
        self.month      = month
        self.day        = day
        self.hour       = hour
        self.minute     = minute
        self.second     = second
        self.latitude   = latitude
        self.longitude  = longitude
        # `ayanamsa_choice` is what the caller asked for; `ayanamsa` is the flatlib name it resolves to.
        self.ayanamsa_choice = ayanamsa or DEFAULT_AYANAMSA
        key = str(self.ayanamsa_choice).lower()
        self.uses_kp_reference = key == "krishnamurti"   # new KP = Swiss KRISHNAMURTI + fitted correction
        self.ayanamsa   = AYANAMSA_ALIASES.get(key, self.ayanamsa_choice)
        self.house_system = house_system
        self.time_zone = tz if tz else TimezoneFinder().timezone_at(lat=self.latitude, lng=self.longitude)
        self.chart_time = datetime(self.year, self.month, self.day, self.hour, self.minute)
        self.utc,_ = get_utc_offset(self.time_zone, self.chart_time)

    def get_ayanamsa(self):
        """Returns an Ayanamsa System from flatlib.sidereal library, based on user input"""
        return AYANAMSA_MAPPING.get(self.ayanamsa, None)
    
    def get_house_system(self):
        """Returns an House System from flatlib.sidereal library, based on user input"""
        return HOUSE_SYSTEM_MAPPING.get(self.house_system, None)

    def generate_chart(self):
        """Generates a `flatlib.Chart` object for the given time and location data"""
        date = Datetime([self.year, self.month, self.day], ["+",self.hour, self.minute, self.second], self.utc)
        # The timezone above was resolved from the latitude as GIVEN; only the
        # position handed to the house calculation is converted.
        geopos = GeoPos(self.house_latitude(), self.longitude)

        # flatlib maps NORTH_NODE to a module-level Swiss body id (10 = mean node).
        # Swap it for the duration of this chart only. The endpoints are plain
        # synchronous bodies on one event loop, so nothing interleaves; the
        # finally restores it even if the chart raises.
        previous_node_body = flatlib_swe.SWE_OBJECTS[const.NORTH_NODE]
        flatlib_swe.SWE_OBJECTS[const.NORTH_NODE] = NODE_BODY_IDS[self.node_type]
        try:
            chart = self._chart_with_polar_rule(date, geopos)
        finally:
            flatlib_swe.SWE_OBJECTS[const.NORTH_NODE] = previous_node_body

        offset_arcsec = self.ayanamsa_offset_arcsec
        if self.uses_kp_reference:
            offset_arcsec += kp_reference_correction_arcsec(date.jd)
        if offset_arcsec:
            # A larger ayanamsa moves every sidereal longitude back by the same
            # amount: planets, nodes, cusps and angles alike.
            chart.move(-offset_arcsec / 3600.0)
        return chart

    def _chart_with_polar_rule(self, date, geopos):
        """
        Builds the flatlib chart under the polar ruling (KD-28 / CKD-11) and
        records what was used on `self.house_system_used`:

        * Placidus requested and |lat| > 66.55  -> Porphyry, PORPHYRY_POLAR
        * Placidus requested and Swiss refuses  -> Porphyry, PORPHYRY_POLAR
        * Placidus otherwise                    -> PLACIDUS
        * any other system asked for explicitly -> used as asked (its own name)

        Only Placidus falls back. Equal / Whole Sign are a caller's explicit
        choice and are never substituted, and nothing ever falls back TO Equal.
        """
        requested = self.house_system
        if requested == "Placidus" and is_polar_latitude(self.latitude):
            self.house_system_used = HOUSE_SYSTEM_PORPHYRY_POLAR
            return self._porphyry_chart(date, geopos)
        # An explicitly requested system above the circle (Equal, Whole Sign)
        # solves fine, but flatlib's Part of Fortune still cannot: see
        # `_porphyry_chart`. Omit it there too.
        ids = self._polar_safe_ids() if is_polar_latitude(self.latitude) else const.LIST_OBJECTS
        try:
            chart = Chart(date, geopos, IDs=ids, hsys=self.get_house_system(), mode=self.get_ayanamsa())
        except Exception:
            # "…or if the Placidus semi-arc fails" — a near-circle birth whose
            # Placidus calculation Swiss refuses still gets a chart, never a crash.
            if requested != "Placidus":
                raise
            self.house_system_used = HOUSE_SYSTEM_PORPHYRY_POLAR
            return self._porphyry_chart(date, geopos)
        self.house_system_used = HOUSE_SYSTEM_PLACIDUS if requested == "Placidus" else str(requested).upper().replace(" ", "_")
        return chart

    def _porphyry_chart(self, date, geopos):
        """
        A Porphyry chart, WITHOUT the Part of Fortune.

        flatlib computes Fortuna by asking Swiss for houses under its hard-coded
        default (Placidus) and then testing whether the Sun is above the horizon
        by semi-arcs — and both have no answer above the polar circle (the second
        is exactly the midnight-sun / polar-night case). Left in, the chart still
        raised even with Porphyry cusps. KP does not use Fortuna: every reader in
        this engine and in the backend filters it out ("Asc", "Chiron", "Syzygy",
        "Fortuna"), so omitting it changes nothing anything reads.
        """
        return Chart(date, geopos, IDs=self._polar_safe_ids(), hsys=const.HOUSES_PORPHYRIUS, mode=self.get_ayanamsa())

    @staticmethod
    def _polar_safe_ids():
        """Every chart object except the Part of Fortune (see `_porphyry_chart`)."""
        return [obj for obj in const.LIST_OBJECTS if obj != const.PARS_FORTUNA]

    def chart_metadata(self) -> dict:
        """The house system actually used and the boundary-review flag (ruling O-1).
        Call after `generate_chart()`."""
        return {
            "house_system": getattr(self, "house_system_used", None),
            "polar_boundary_review": polar_boundary_review(self.latitude),
            **clock_change_check(self.time_zone, self.chart_time),
        }

    def house_latitude(self) -> float:
        """Latitude used for the ascendant and house cusps, per `latitude_mode`."""
        if self.latitude_mode == "geocentric":
            return geocentric_latitude(self.latitude)
        return self.latitude

    def get_planetary_aspects(self, chart: Chart):
        """Computes planetary aspects using flatlib modules getAspect"""
        planets = [const.SUN, const.MOON, const.MARS, const.MERCURY, const.JUPITER, const.VENUS, const.SATURN,
                    const.URANUS, const.NEPTUNE, const.PLUTO, const.NORTH_NODE, const.SOUTH_NODE]
        # aspects_output = []
        aspects_dict = []

        for p1 in planets:
            for p2 in planets:
                if p1 != p2:
                    obj1 = chart.get(p1)
                    obj2 = chart.get(p2)
                    aspect = aspects.getAspect(obj1, obj2, const.ALL_ASPECTS)
                    ## Replace North and South nodes with conventional names
                    p1_new = p1.replace("North Node", "Rahu").replace("South Node", "Ketu")
                    p2_new = p2.replace("North Node", "Rahu").replace("South Node", "Ketu")
                    if aspect.exists():
                        aspect_type = ASPECT_MAPPING[int(aspect.type)]  # Use global variable here
                        aspect_orb = round(aspect.orb, 3)  # get the orb value
                        # Calculate longitude difference
                        p1_lon = round(obj1.lon, 3)
                        p2_lon = round(obj2.lon, 3)
                        lon_diff = round(abs(p1_lon - p2_lon), 3)
                        if lon_diff > 180:
                            lon_diff = 360 - lon_diff

                        aspects_dict.append({"P1":p1_new, "P2": p2_new, "AspectType" : aspect_type, 
                                            "AspectDeg" : aspect.type, "AspectOrb" : aspect_orb,
                                            "P1_Lon": p1_lon,"P2_Lon": p2_lon,"LonDiff": lon_diff})                        
                        

        return aspects_dict

    def get_planetary_aspects_15(self, chart: Chart):
        """
        Computes exact planetary aspects based on multiples of 15 degrees without using flatlib's aspect functions.
        """
        planets = [const.SUN, const.MOON, const.MARS, const.MERCURY, const.JUPITER, const.VENUS, const.SATURN,
                const.URANUS, const.NEPTUNE, const.PLUTO, const.NORTH_NODE, const.SOUTH_NODE]
        aspects_dict = []

        for p1 in planets:
            for p2 in planets:
                if p1 != p2:
                    # Skip Rahu-Ketu pair as they're always 180 degrees apart
                    if {p1, p2} == {const.NORTH_NODE, const.SOUTH_NODE}:
                        continue

                    obj1 = chart.get(p1)
                    obj2 = chart.get(p2)
                    
                    # Replace North and South nodes with conventional names
                    p1_name = p1.replace("North Node", "Rahu").replace("South Node", "Ketu")
                    p2_name = p2.replace("North Node", "Rahu").replace("South Node", "Ketu")
                    
                    p1_lon = round(obj1.lon, 3)
                    p2_lon = round(obj2.lon, 3)
                    lon_diff = abs(p1_lon - p2_lon)
                    if lon_diff > 180:
                        lon_diff = 360 - lon_diff
                    lon_diff = round(lon_diff, 3)

                    # Check if lon_diff is a multiple of 15 degrees with a small tolerance
                    if abs(lon_diff % 15) == 0.0 :
                        
                        aspects_dict.append({
                            "P1": p1_name,
                            "P2": p2_name,
                            "P1_Lon": p1_lon,
                            "P2_Lon": p2_lon,                            
                            "AspectType": f"{int(lon_diff)}° Aspect",
                            "AspectDeg": lon_diff
                        })

        # Remove duplicate entries using tuple sort
        unique_aspects = {}
        for aspect in aspects_dict:
            planet_pair = tuple(sorted([aspect['P1'], aspect['P2']]))
            if planet_pair not in unique_aspects:
                unique_aspects[planet_pair] = aspect

        return list(unique_aspects.values())
  
    def get_planetary_aspects_vedic(self, planets_data: collections.namedtuple):
        """
        Computes the major planetary aspects according to Vedic astrology, focusing on the positions of planets in houses and signs.
        """

        # Get the planets data and Filter planets_data to remove objects like "Asc", "Chiron", "Syzygy", "Fortuna"
        planets_data = [planet for planet in planets_data if planet.Object not in ["Asc", "Chiron", "Syzygy", "Fortuna"]]

        # Define Vedic aspect rules based on sign and house positions
        vedic_aspects_rules = {
            'Conjunction': lambda p1, p2: p1.Rasi == p2.Rasi or p1.HouseNr == p2.HouseNr,
            'Opposition': lambda p1, p2: ((RASHIS.index(p1.Rasi) - RASHIS.index(p2.Rasi)) % 12 == 6 or abs(p1.HouseNr - p2.HouseNr) == 6),
            'Trine': lambda p1, p2: ((RASHIS.index(p1.Rasi) - RASHIS.index(p2.Rasi)) % 12 in [4, 8] or abs(p1.HouseNr - p2.HouseNr) in [4, 8]),
            'Square': lambda p1, p2: ((RASHIS.index(p1.Rasi) - RASHIS.index(p2.Rasi)) % 12 in [3, 9] or abs(p1.HouseNr - p2.HouseNr) in [3, 9]),
            'Sextile': lambda p1, p2: ((RASHIS.index(p1.Rasi) - RASHIS.index(p2.Rasi)) % 12 in [2, 10] or abs(p1.HouseNr - p2.HouseNr) in [2, 10])
        }

        aspects_vedic_output = []
        vedic_aspects_dict = []

        # Check each pair of planets for aspects
        for i in range(len(planets_data)):
            for j in range(i + 1, len(planets_data)):             
                for aspect_name, check_func in vedic_aspects_rules.items():
                    if check_func(planets_data[i], planets_data[j]):
                        aspects_vedic_output.append(f"{planets_data[i].Object} and {planets_data[j].Object} are in {aspect_name}")
                        vedic_aspects_dict.append({"P1":planets_data[i].Object, "P2": planets_data[j].Object, "Aspect" : aspect_name, 
                                                   "P1_HouseNr": planets_data[i].HouseNr, "P2_HouseNr": planets_data[j].HouseNr,
                                                   "P1_Rasi": planets_data[i].Rasi, "P2_Rasi": planets_data[j].Rasi}
                                                   )
        return vedic_aspects_dict, aspects_vedic_output
      
    def get_ascendant_data(self, asc_data: GenericObject, PlanetsDataCollection : collections.namedtuple):
        """Generates Ascendant Data and returns the data in the format of the PlanetsDataCollection Named Tuple"""
        asc_chart_data = clean_select_objects_split_str(str(asc_data))
        asc_rl_nl_sl_data = self.get_rl_nl_sl_data(deg = asc_data.lon)
        # Create a dictionary with None values for all fields
        data_dict = {field: None for field in PlanetsDataCollection._fields}
        # Update the specific fields with the ascendant data
        data_dict["Object"] = asc_chart_data[0]
        data_dict["Rasi"] = asc_chart_data[1]
        data_dict["SignLonDMS"] = asc_chart_data[2]
        data_dict["Nakshatra"] = asc_rl_nl_sl_data.get("Nakshatra", None)
        data_dict["RasiLord"]  = asc_rl_nl_sl_data.get("RasiLord", None)
        data_dict["SubLord"] = asc_rl_nl_sl_data.get("SubLord", None)
        data_dict["SubSubLord"] = asc_rl_nl_sl_data.get("SubSubLord", None)
        data_dict["NakshatraLord"] = asc_rl_nl_sl_data.get("NakshatraLord", None)
        data_dict["isRetroGrade"] = None
        data_dict["LonDecDeg"] = round(asc_data.lon, 3)
        data_dict["SignLonDecDeg"] = dms_to_decdeg(asc_chart_data[2])
        data_dict["LatDMS"] = None
        data_dict["HouseNr"] = 1

        # Return a new PlanetsDataCollection instance with the data
        return PlanetsDataCollection(**data_dict)

    def get_rl_nl_sl_data(self, deg : float):
        """
        Returns the  Rashi (Sign) Lord, Nakshatra, Nakshatra Pada, Nakshatra Lord, Sub Lord and Sub Sub Lord 
        corresponding to the given degree.
        """
        duration = [7, 20, 6, 10, 7, 18, 16, 19, 17]

        lords = ["Ketu", "Venus", "Sun", "Moon", "Mars", "Rahu", "Jupiter", "Saturn", "Mercury"]

        star_lords = lords * 3 ## lords for the 27 Nakshatras

        ## Compute Sign lords
        sign_deg = deg % 360  # Normalize degree to [0, 360)
        sign_index = int(sign_deg // 30)  # Each zodiac sign is 30 degrees
        
        # Compute Nakshatra details
        nakshatra_deg = sign_deg % 13.332  # Each nakshatra is 13.332 degrees
        nakshatra_index = int(sign_deg // 13.332)  # Find the nakshatra index
        pada = int((nakshatra_deg % 13.332) // 3.325) + 1  # Each pada is 3.325 degrees

        # Ensure nakshatra_index is within bounds
        nakshatra_index = nakshatra_index % len(NAKSHATRAS)        

        # Compute SubLords
        deg = deg - 120 * int(deg / 120)
        degcum = 0
        i = 0

        while i < 9:
            deg_nl = 360 / 27
            j = i
            while True:
                deg_sl = deg_nl * duration[j] / 120
                k = j
                while True:
                    deg_ss = deg_sl * duration[k] / 120
                    degcum += deg_ss
                    if degcum >= deg:
                        return {"Nakshatra": NAKSHATRAS[nakshatra_index], "Pada": pada, 
                                "NakshatraLord": star_lords[nakshatra_index], "RasiLord": SIGN_LORDS[sign_index], 
                                "SubLord": lords[j], "SubSubLord": lords[k] }
                    k = (k + 1) % 9
                    if k == j:
                        break
                j = (j + 1) % 9
                if j == i:
                    break
            i += 1  


    def get_transit_details(self):
        """
        Captures the rl_nl_sl transit data for all planets at the current chart time.
        
        Returns
        =======
        A named tuple collection containing the transit details for all planets.
        """
        # Define the named tuple for transit details
        TransitDetails = collections.namedtuple('TransitDetails', [
            'timestamp', 'PlanetName', 'PlanetLon', 'PlanetSign', 'Nakshatra',
            'NakshatraLord', 'SubLord', 'SubLordSign', 'isRetrograde'
        ])
        chart = self.generate_chart()
        transit_data = []
        timestamp = f"{self.year}-{self.month:02d}-{self.day:02d} {self.hour:02d}:{self.minute:02d}:00"
        for planet in chart.objects:  
            if planet.id not in ["Chiron", "Syzygy", "Pars Fortuna"]:
                planet_name = clean_select_objects_split_str(str(planet))[0]
                ## Get additional details like Nakshatra, RL, NL, SL details          
                rl_nl_sl_data = self.get_rl_nl_sl_data(deg = planet.lon)
                planet_star = rl_nl_sl_data.get("Nakshatra", None)
                planet_star_lord = rl_nl_sl_data.get("NakshatraLord", None)
                planet_sub_lord = rl_nl_sl_data.get("SubLord", None)
                sub_lord_sign = chart.get(planet_sub_lord.replace("Rahu","North Node").replace("Ketu", "South Node")).sign             

                ## Append data to NamedTuple Collection
                transit_data.append(TransitDetails(timestamp, planet_name, round(planet.lon,3), planet.sign, planet_star, 
                                                planet_star_lord, planet_sub_lord, sub_lord_sign, planet.isRetrograde()))
        return transit_data
        
    def get_planets_data_from_chart(self, chart: Chart, new_houses_chart: Chart = None):
        """
        Generate the planets data table given a `flatlib.Chart` object.
        Parameters
        ==========
        chart: flatlib Chart object using which planetary positions have to be generated
        new_houses_chart: flatlib Chart Object using which new house numbers have to be
                        computed, typically used along with KP Horary Method
        """
        PlanetsData = collections.namedtuple("PlanetsData",PLANETS_TABLE_COLS)

        # Get the house each planet is in
        planet_in_house = self.get_planet_in_house(planets_chart = chart, houses_chart = new_houses_chart) if new_houses_chart \
                        else self.get_planet_in_house(planets_chart = chart, houses_chart = chart)

        ### Get Ascendant Data
        ascendant_data = self.get_ascendant_data(asc_data = chart.get(const.ASC), PlanetsDataCollection = PlanetsData)

        planets_data = []
        planets_data.append(ascendant_data)
        for planet in chart.objects:
            planet_obj = clean_select_objects_split_str(str(planet))
            planet_name, planet_lon_deg, planet_lat_deg = planet_obj[0], planet_obj[2], planet_obj[3]

            ## Get additional details like Nakshatra, RL, NL, SL details
            rl_nl_sl_data = self.get_rl_nl_sl_data(deg = planet.lon)
            planet_star = rl_nl_sl_data.get("Nakshatra", None)
            planet_rasi_lord = rl_nl_sl_data.get("RasiLord", None)
            planet_star_lord = rl_nl_sl_data.get("NakshatraLord", None)
            planet_sub_lord = rl_nl_sl_data.get("SubLord", None)
            planet_ss_lord = rl_nl_sl_data.get("SubSubLord", None)

            # Get the house the planet is in
            planet_house = planet_in_house.get(planet_name, None)

            ## Append data to NamedTuple Collection
            # getattr rather than planet.lonspeed: flatlib's GenericObject has no
            # lonspeed, only Object does. Anything that is not a moving body comes
            # through as None rather than raising, which is the honest value for it.
            planet_speed = getattr(planet, "lonspeed", None)

            planets_data.append(PlanetsData(planet_name, planet.sign, planet.isRetrograde(), round(planet.lon,3),
                                            planet_lon_deg, round(planet.signlon, 3),format_kp_degree(planet.sign, planet.signlon), planet_lat_deg, planet_star,
                                            planet_rasi_lord, planet_star_lord, planet_sub_lord, planet_ss_lord, planet_house,
                                            round(planet_speed, 6) if planet_speed is not None else None))
        return planets_data

    def get_houses_data_from_chart(self, chart: Chart):
        """Generate the houses data table given a `flatlib.Chart` object"""
        HousesData = collections.namedtuple("HousesData", HOUSES_TABLE_COLS) # Create NamedTuple Collection to store data
        houses_data = []
        for house in chart.houses:    
            house_obj = str(house).strip('<').strip('>').split()
            house_name, house_lon_deg, house_size = house_obj[0], house_obj[2], round(float(house_obj[3]), 3)
            house_nr = int(house_name.strip("House"))
            house_roman_nr = ROMAN_HOUSE_NUMBERS.get(house_name)

            ## Get additional details like Nakshatra, RL, NL, SL details
            rl_nl_sl_data = self.get_rl_nl_sl_data(deg = house.lon)
            house_star = rl_nl_sl_data.get("Nakshatra", None)
            house_star_lord = rl_nl_sl_data.get("NakshatraLord", None)
            house_rasi_lord = rl_nl_sl_data.get("RasiLord", None)
            house_sub_lord = rl_nl_sl_data.get("SubLord", None)
            house_ss_lord = rl_nl_sl_data.get("SubSubLord", None)


            ## Append data to NamedTuple Collection
            houses_data.append(HousesData(house_roman_nr, house_nr, house.sign, round(house.lon,3), house_lon_deg, round(house.signlon, 3),format_kp_degree(house.sign, house.signlon),
                            house_size, house_star, house_rasi_lord, house_star_lord, house_sub_lord, house_ss_lord)) 
        return houses_data

    def get_consolidated_chart_data(self, planets_data: collections.namedtuple, houses_data: collections.namedtuple, 
                                    return_style : str = None):
        """
        Create consolidated dict data where all objects (both planets and houses) are listed by rasi (sign).
        If `return_style == "dataframe_records"`, returns the consolidated data in the form of a list of dictionaries
        If `return_style == None`, returns the consolidated data in the form of a dictionary grouped by rasi
        """
        # Construct polars DataFrame of planets and houses data from the flatlib_sidereal Chart object
        req_cols = ["Rasi","Object","isRetroGrade", "LonDecDeg" ,"SignLonDMS", "SignLonDecDeg"]
        planets_df = pl.DataFrame(planets_data).select(req_cols)
        houses_df = pl.DataFrame(houses_data).with_columns(pl.lit(False).alias("isRetroGrade")).select(req_cols)
        
        ## Create joined dataframe of planets and houses data
        df_concat = pl.concat([houses_df, planets_df])

        # Group by 'Rasi' and aggregate all columns into a list or first non-null value
        result_df = df_concat.group_by('Rasi').agg([
            pl.col('Object').alias('Object'),
            pl.col('isRetroGrade').alias('isRetroGrade'),
            pl.col('LonDecDeg').alias('LonDecDeg'),
            pl.col('SignLonDMS').alias('SignLonDMS'),
            pl.col('SignLonDecDeg').alias('SignLonDecDeg'),
            # pl.col('LatDMS').alias('LatDMS')
        ])

        ## Sort by Rashis Order from `Aries` to `Pisces` in Clockwise Order
        result_df = result_df.with_columns(pl.col('Rasi').map_elements(lambda rasi: RASHIS.index(rasi), return_dtype=pl.Int32).alias('RashiOrder'))
        result_df = result_df.sort('RashiOrder').drop('RashiOrder') ## Sort by RashiOrder and Drop the column


        if return_style == "dataframe_records":
            return result_df.to_dicts()
        else:
            return self.get_consolidated_chart_data_rasi_wise(df = result_df)

    def get_consolidated_chart_data_rasi_wise(self, df: pl.DataFrame):
        """Returns in dict format, the consolidated chart data stored in a polars DataFrame grouped by Rasi"""  
        final_dict = {}
        columns = df.columns

        for row in df.iter_rows():
            rasi = row[columns.index('Rasi')]
            final_dict[rasi] = {}           
            for obj, is_retrograde, lon_dd, lon_dms, sign_lon_dd in zip(row[columns.index('Object')], 
                                                                        row[columns.index('isRetroGrade')] , 
                                                                        row[columns.index('LonDecDeg')] , 
                                                                        row[columns.index('SignLonDMS')] , 
                                                                        row[columns.index('SignLonDecDeg')] ):

                final_dict[rasi][obj] = {"is_Retrograde": is_retrograde, "LonDecDeg": lon_dd, 
                                        "SignLonDMS" : lon_dms, "SignLonDecDeg": sign_lon_dd}
        return final_dict


    def get_planet_in_house(self, houses_chart: Chart, planets_chart: Chart):
        """Determine which house each planet is in given a `flatlib.Chart` object"""
        planet_in_house = {}

        # Get the list of cusps (the boundary between two houses) along with their house numbers
        cusps = sorted([(house.lon, int(house.id.replace('House', ''))) for house in houses_chart.houses])
        # Add the first cusp (plus 360 degrees) as the end of the last house
        cusps.append((cusps[0][0] + 360, cusps[0][1])) 
        # print("Cusps ADJ:",cusps)

        for planet in planets_chart.objects:
            planet_name = clean_select_objects_split_str(str(planet))[0]
            planet_lon = planet.lon
            for i in range(12):
                if cusps[i][0] <= planet_lon < cusps[i+1][0]:
                    planet_in_house[planet_name] = cusps[i][1]
                    break
                    ## Check if planet is overlapping into the last cusp
                elif cusps[i][0] <= planet_lon + 360 < cusps[i+1][0]:
                    planet_in_house[planet_name] = cusps[i][1]
                    break

        return planet_in_house
    
    def get_unique_house_nrs_for_rasi_lord(self, planets_df : pl.DataFrame, planet_name: str):
        """Returns the unique set of house numbers where the given planet is the rasi lord"""
        # Group by RasiLord and aggregate HouseNr into a list
        grouped_df = planets_df.group_by("RasiLord").agg([pl.col('HouseNr')\
                                .map_elements(list, return_dtype=pl.Object).alias('HouseNr')])

        # Filter the DataFrame for the given planet
        filtered_df = grouped_df.filter(pl.col('RasiLord') == planet_name)

        # If there are no matching rows, return an empty list
        if filtered_df.shape[0] == 0:
            return []

        # Get the list of house numbers for the given planet
        house_nrs = filtered_df['HouseNr'].to_list()[0]

        # Remove duplicates by converting the list to a set and then back to a list
        unique_house_nrs = list(set(house_nrs))

        return unique_house_nrs

    def get_planet_wise_significators(self, planets_data: collections.namedtuple, houses_data: collections.namedtuple):
        """Generate the ABCD significators table for each planet"""
        significators_table_cols = ["Planet", "A", "B", "C", "D"]
        SignificatorsData = collections.namedtuple("PlanetSignificators", significators_table_cols)

        # Get the planets data and Filter planets_data to remove objects like "Asc", "Chiron", "Syzygy", "Fortuna"
        planets_data = [planet for planet in planets_data if planet.Object not in ["Asc", "Chiron", "Syzygy", "Fortuna"]]

        # Get the house each planet is in
        planets_house_deposition = {data.Object: data.HouseNr for data in planets_data}


        significators_data = []
        for planet in planets_data:
            # A. House occupied by the star lord (Nakshatra Lord) of the planet
            A = planets_house_deposition.get(planet.NakshatraLord, None)

            # B. House occupied by the planet itself
            B = planet.HouseNr

            # C. House nrs where the star lord planet is also the rashi lord
            C = [data.HouseNr for data in houses_data if data.RasiLord == planet.NakshatraLord]

            # D. House nrs where the planet itself is also the rashi lord
            D = [data.HouseNr for data in houses_data if data.RasiLord == planet.Object]

            # Append data to NamedTuple Collection
            significators_data.append(SignificatorsData(planet.Object, A, B, C, D))

        return significators_data

    def get_house_wise_significators(self, planets_data : collections.namedtuple, houses_data: collections.namedtuple):
        """Generate the ABCD significators table for each house"""
        significators_table_cols = ["House", "A", "B", "C", "D"]
        SignificatorsData = collections.namedtuple("HouseSignificators", significators_table_cols)

        # Get the planets data and Filter planets_data to remove objects like "Asc", "Chiron", "Syzygy", "Fortuna"
        planets_data = [planet for planet in planets_data if planet.Object not in ["Asc", "Chiron", "Syzygy", "Fortuna"]]

        # Create a mapping of planets to their star lords (Nakshatra Lords)
        planet_to_star_lord = {data.Object: data.NakshatraLord for data in planets_data}

        significators_data = []
        for house in houses_data:
            # A. Planets in the star of occupants of that house
            # A1.1) Get all the rows which match with the house.HouseNr
            occupant_house_planets = [planet.Object for planet in planets_data if planet.HouseNr == house.HouseNr]
            # A1.2.) For each planet in occupant_house_planets find out if that planet is the Nakshatra Lord for any row in the planets_data
            A = [planet.Object for planet in planets_data if planet.NakshatraLord in occupant_house_planets]

            # B. Planets in that house
            B = [planet.Object for planet in planets_data if planet.HouseNr == house.HouseNr]

            # C. Planets in the star of owners of that house
            C = [planet for planet, star_lord in planet_to_star_lord.items() if star_lord == house.RasiLord]

            # D. Owner of that house
            D = house.RasiLord

            # Append data to NamedTuple Collection
            significators_data.append(SignificatorsData(house.Object, A, B, C, D))

        return significators_data
    

    def compute_vimshottari_dasa(self, chart: Chart):
        """Computes the Vimshottari Dasa for the chart"""
        
        moon = chart.get(const.MOON)
        moon_rl_nl_sl = self.get_rl_nl_sl_data(deg=moon.lon)
        moon_nakshatra_lord = moon_rl_nl_sl["NakshatraLord"]
        # Emit the TIME as well as the date.
        #
        # compute_new_date has always returned a full datetime — a dasha
        # boundary falls at an hour and a minute, not at midnight — and this
        # formatter was throwing that away. Sookshma periods are days long and
        # prana periods are minutes, so a boundary rounded to the day makes
        # "which lord is running now" a guess for any period that turns over
        # mid-afternoon, and that lord drives the daily verdict.
        #
        # The date part keeps its DD-MM-YYYY shape, so a consumer reading only
        # the first ten characters is unaffected.
        dt_tuple_str = lambda d: d.strftime("%d-%m-%Y %H:%M:%S")

        # Carry the SECONDS when chaining one period into the next.
        #
        # The loops below fed each start date onward as `timetuple()[:5]` —
        # (year, month, day, hour, minute) — which silently truncated the
        # seconds at every step. Over nine sub-periods that accumulated to
        # ~200s, so the last child ended more than three minutes before its own
        # parent did. Day-rounding hid it completely; publishing the time would
        # have exposed it as sub-periods that do not tile their parent.
        #
        # compute_new_date already derives seconds from a FRACTIONAL minute
        # (`second_int = round((minute - minute_int) * 60)`), so the seconds
        # ride through its existing signature with no change to it. Measured on
        # a 50-day antar: 200.5s of drift becomes 1.5s, the remainder being
        # float rounding.
        as_start = lambda d: (d.year, d.month, d.day, d.hour,
                              d.minute + d.second / 60 + d.microsecond / 60_000_000)
        dasa_sequence = ['Ketu', 'Venus', 'Sun', 'Moon', 'Mars', 'Rahu', 'Jupiter', 'Saturn', 'Mercury']
        dasa_lengths  = [7, 20, 6, 10, 7, 18, 16, 19, 17]
        start_index = dasa_sequence.index(moon_nakshatra_lord)


        dasa_sequence = dasa_sequence[start_index:] + dasa_sequence[:start_index]
        dasa_lengths  = dasa_lengths[start_index:] + dasa_lengths[:start_index]
        typical_nakshatra_arc = 800
        NAKSHATRA_DEG = 13.3333333333
        elapsed_deg  = moon.lon % NAKSHATRA_DEG
        elapsed_mins = elapsed_deg * 60
        
        start_dasa_years = dasa_lengths[0]
        elapsed_years = start_dasa_years * (elapsed_mins / typical_nakshatra_arc)
        chart_date = (self.year, self.month, self.day, self.hour, self.minute)
        dasa_start_date = compute_new_date(chart_date, elapsed_years, "backward")
        vimshottari_dasa = {}
        for i, dasa in enumerate(dasa_sequence):
            dasa_length = dasa_lengths[i]
            dasa_end_date = compute_new_date(
                as_start(dasa_start_date),
                dasa_length,
                "forward"
                )
            vimshottari_dasa[dasa] = {
                "start": dt_tuple_str(dasa_start_date),
                "end": dt_tuple_str(dasa_end_date),
                "bhuktis": {}
                }
            bhukti_start_date = dasa_start_date
            bhukti_sequence = dasa_sequence[i:] + dasa_sequence[:i]
            bhukti_lengths  = dasa_lengths[i:]  + dasa_lengths[:i]
            
            for j, bhukti in enumerate(bhukti_sequence):
                bhukti_length = dasa_length * bhukti_lengths[j] / 120
                vimshottari_dasa[dasa]["bhuktis"][bhukti] = {
                    "start": dt_tuple_str(bhukti_start_date),
                    "end": None,
                    "antars": {}
                    }
                
                antar_start_date = bhukti_start_date
                antar_sequence = bhukti_sequence[j:] + bhukti_sequence[:j]
                antar_lengths  = bhukti_lengths[j:]  + bhukti_lengths[:j]
                
                for k, antar in enumerate(antar_sequence):
                    antar_length = bhukti_length * antar_lengths[k] / 120
                    antar_end_date = compute_new_date(
                        as_start(antar_start_date),
                        antar_length,
                        "forward"
                        )
                    vimshottari_dasa[dasa]["bhuktis"][bhukti]["antars"][antar] = {
                        "start": dt_tuple_str(antar_start_date),
                        "end": dt_tuple_str(antar_end_date),
                        "sookshmas": {}
                        }
                    
                    sookshma_start_date = antar_start_date

                    # Rotate to start at the ANTAR's own lord, exactly as the
                    # three levels above rotate to their own parent.
                    #
                    # This loop iterated `dasa_sequence` — the birth-rotated
                    # order, fixed for the whole chart — so every sookshma run
                    # in every antar began with the native's Moon-nakshatra
                    # lord instead of the antar lord. 648 of 729 runs in a
                    # chart started on the wrong planet; the 81 that looked
                    # right were the antars whose lord happened to BE the birth
                    # star lord.
                    #
                    # Each planet still received its own share of the years, so
                    # the durations were right and only the order was wrong —
                    # which is why the totals always reconciled and nothing
                    # downstream complained.
                    sookshma_sequence = antar_sequence[k:] + antar_sequence[:k]
                    sookshma_lengths  = antar_lengths[k:]  + antar_lengths[:k]

                    for m, sookshma in enumerate(sookshma_sequence):
                        sookshma_length = antar_length * sookshma_lengths[m] / 120
                        
                        sookshma_end_date = compute_new_date(
                            as_start(sookshma_start_date),
                            sookshma_length,
                            "forward"
                            )
                        vimshottari_dasa[dasa]["bhuktis"][bhukti]["antars"][antar]["sookshmas"][sookshma] = {
                            "start": dt_tuple_str(sookshma_start_date),
                            "end": dt_tuple_str(sookshma_end_date)
                            }
                        sookshma_start_date = sookshma_end_date
                    antar_start_date = antar_end_date
                        
                vimshottari_dasa[dasa]["bhuktis"][bhukti]["end"] = dt_tuple_str(antar_start_date)
                bhukti_start_date = antar_start_date
            dasa_start_date = dasa_end_date
        return vimshottari_dasa
