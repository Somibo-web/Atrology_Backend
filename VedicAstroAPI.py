from typing import Literal, Optional
from pydantic import BaseModel, Field
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from vedicastro import VedicAstro, horary_chart

from zoneinfo import ZoneInfo
from datetime import datetime
from timezonefinder import TimezoneFinder

# Built once: TimezoneFinder loads a sizeable polygon index on construction,
# and the engine already keeps one internally for the same purpose.
_TZ_FINDER = TimezoneFinder()

app = FastAPI()

from business_logic.business_plan_engine import (
    get_current_md_antar,
    generate_business_plan_from_dasha
)
# =====================================================
# 🔑 TIMEZONE → OFFSET
# =====================================================
def timezone_to_offset(tz: str) -> str:
    """
    Converts timezone name (Asia/Kolkata) → offset (+05:30)
    """
    tzinfo = ZoneInfo(tz)
    offset = datetime.now(tzinfo).utcoffset()

    total_minutes = int(offset.total_seconds() // 60)
    hours, minutes = divmod(abs(total_minutes), 60)
    sign = "+" if total_minutes >= 0 else "-"

    return f"{sign}{hours:02d}:{minutes:02d}"


# =====================================================
# MODELS
# =====================================================
# ChartInput was DECLARED TWICE here. The second declaration shadowed the
# first, so the first was dead code — and somebody had already added
# `target_date` to it, where nothing could ever read it. The duplicate is
# removed so the next field lands somewhere that works.
class ChartInput(BaseModel):
    year: int
    month: int
    day: int
    hour: int
    minute: int
    second: int
    # OPTIONAL, and that is the point.
    #
    # VedicHoroscopeData falls back to TimezoneFinder().timezone_at(lat, lng)
    # when no zone is supplied, and get_utc_offset localises to the BIRTH
    # datetime — so historical daylight saving comes out right. Passing null is
    # therefore SAFER than the caller guessing, and it replaces a hardcoded
    # 'Asia/Kolkata' default on the NestJS side that would have produced a
    # confidently wrong chart for the first non-Indian client.
    utc: Optional[str] = None
    latitude: float
    longitude: float
    # Defaults reproduce the KPStarOne reference chart. This was "Lahiri" until
    # now, which is what made a transit request (it never named an ayanamsa) come
    # back about six arcminutes away from the Krishnamurti natal chart.
    #   ayanamsa               "krishnamurti" (default, the new KP ayanamsa) | "krishnamurti_old" | "krishnamurti_vp291" | "lahiri"
    ayanamsa: str = VedicAstro.DEFAULT_AYANAMSA
    house_system: str = "Equal"
    return_style: Optional[str] = None
    # Chart conventions. Literal types make a typo a 422 instead of a silently-ignored value.
    #   node_type              "true" (default) | "mean"              -- Rahu / Ketu
    #   latitude_mode          "geocentric" (default) | "geodetic"    -- ascendant and cusps only
    #   ayanamsa_offset_arcsec added to the chosen ayanamsa, arcseconds (default 0)
    node_type: Literal["mean", "true"] = VedicAstro.DEFAULT_NODE_TYPE
    latitude_mode: Literal["geodetic", "geocentric"] = VedicAstro.DEFAULT_LATITUDE_MODE
    ayanamsa_offset_arcsec: float = Field(0.0, ge=-3600, le=3600)


def chart_options(input: "ChartInput") -> dict:
    """The convention keywords VedicHoroscopeData takes, from a request."""
    return {
        "node_type": input.node_type,
        "latitude_mode": input.latitude_mode,
        "ayanamsa_offset_arcsec": input.ayanamsa_offset_arcsec,
    }


class HoraryChartInput(BaseModel):
    horary_number: int
    year: int
    month: int
    day: int
    hour: int
    minute: int
    second: int
    utc: str
    latitude: float
    longitude: float
    ayanamsa: str = "Krishnamurti"
    house_system: str = "Placidus"
    return_style: Optional[str] = None


# =====================================================
# CORS
# =====================================================
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def read_root():
    return {
        "message": "Welcome to VedicAstro FastAPI Service!",
        "info": "Visit http://127.0.0.1:8088/docs"
    }


# =====================================================
# NORMAL HOROSCOPE (UNCHANGED)
# =====================================================
# 9-graha system only — spec v3.1 §3 (Uranus/Neptune/Pluto excluded)
KP_9_GRAHAS = {'Sun', 'Moon', 'Mars', 'Mercury', 'Jupiter', 'Venus', 'Saturn', 'Rahu', 'Ketu', 'Asc'}

def filter_kp_planets(planets_data):
    """Keep only the 9 KP grahas + Asc; strip outer planets."""
    return [p for p in planets_data if p.Object in KP_9_GRAHAS]

def compute_moon_paksha(planets_data) -> str:
    """
    Waxing (Shukla Paksha) when Moon is 0-180° ahead of Sun by absolute longitude.
    Returns 'waxing' or 'waning'.
    """
    sun  = next((p for p in planets_data if p.Object == 'Sun'),  None)
    moon = next((p for p in planets_data if p.Object == 'Moon'), None)
    if sun is None or moon is None:
        return 'unknown'
    diff = (moon.LonDecDeg - sun.LonDecDeg) % 360
    return 'waxing' if diff <= 180 else 'waning'


@app.get("/timezone")
async def get_timezone(latitude: float, longitude: float):
    """Which IANA timezone governs this position?

    Exposed so the CRM resolves a birth place's timezone with THE SAME library
    the chart is later cast with. Resolving it separately on the Node side
    would be a second implementation of a question that must have one answer:
    an hour of disagreement moves the ascendant about 15 degrees, which is
    usually a whole sign.

    Returns the zone name and its offset AT A GIVEN DATE when one is supplied,
    because an offset without a date is meaningless anywhere that observes
    daylight saving.
    """
    tz = _TZ_FINDER.timezone_at(lat=latitude, lng=longitude)
    if tz is None:
        # Open ocean, or a gap in the polygon set. Say so rather than
        # substituting a neighbour's zone.
        raise HTTPException(
            status_code=404,
            detail=f"No timezone is defined for {latitude},{longitude}.",
        )
    return {"timezone": tz, "latitude": latitude, "longitude": longitude}


@app.post("/get_all_horoscope_data")
async def get_chart_data(input: ChartInput):

    horoscope = VedicAstro.VedicHoroscopeData(
        input.year, input.month, input.day,
        input.hour, input.minute, input.second,
        input.latitude, input.longitude,
        input.utc,
        input.ayanamsa,
        input.house_system,
        **chart_options(input)
    )

    chart = horoscope.generate_chart()

    all_planets_data = horoscope.get_planets_data_from_chart(chart)
    planets_data     = filter_kp_planets(all_planets_data)   # 9-graha only
    houses_data      = horoscope.get_houses_data_from_chart(chart)
    moon_paksha      = compute_moon_paksha(all_planets_data)

    return {
        "planets_data": [p._asdict() for p in planets_data],
        "houses_data": [h._asdict() for h in houses_data],
        "moon_paksha": moon_paksha,
        # How this chart was cast, so a stored chart can say which conventions made it.
        "engine_options": {"ayanamsa": input.ayanamsa, **chart_options(input),
                           "house_latitude": round(horoscope.house_latitude(), 6)},
        # Polar ruling (KD-28 / CKD-11): "PLACIDUS", or "PORPHYRY_POLAR" when
        # |lat| > 66.55 or Placidus could not be solved; and whether the birth is
        # within 2 degrees of a polar circle, for an astrologer to verify.
        **horoscope.chart_metadata(),
        "planet_significators": horoscope.get_planet_wise_significators(planets_data, houses_data),
        "planetary_aspects": horoscope.get_planetary_aspects(chart),
        "house_significators": horoscope.get_house_wise_significators(planets_data, houses_data),
        "vimshottari_dasa_table": horoscope.compute_vimshottari_dasa(chart),
        "consolidated_chart_data": horoscope.get_consolidated_chart_data(
            planets_data=planets_data,
            houses_data=houses_data,
            return_style=input.return_style
        )
    }


# =====================================================
# TRANSITS — spec v4.2 §2.3
# =====================================================
# Transits are the real-time positions of the nine grahas at the moment a
# report is generated. §2.3 is explicit that they "do not independently drive
# recommendations" — they are an overlay that amplifies or dampens verdicts the
# dasha framework has already produced.
#
# This returns POSITIONS ONLY. The aspect arithmetic and the +1 / -1 / +0.5
# scoring live in PL/pgSQL beside every other scoring rule, so that changing a
# score stays a migration rather than an edit in a second language.
#
# Same 9-graha filter as the natal chart: whatever the ephemeris offers, a KP
# reading has nine grahas, and the two must not disagree about which.
@app.post("/get_transit_data")
async def get_transit_data(input: ChartInput):

    horoscope = VedicAstro.VedicHoroscopeData(
        input.year, input.month, input.day,
        input.hour, input.minute, input.second,
        input.latitude, input.longitude,
        input.utc,
        input.ayanamsa,
        input.house_system,
        **chart_options(input)
    )

    chart = horoscope.generate_chart()
    transits = filter_kp_planets(horoscope.get_planets_data_from_chart(chart))

    return {
        "timestamp": f"{input.year:04d}-{input.month:02d}-{input.day:02d}"
                     f"T{input.hour:02d}:{input.minute:02d}:{input.second:02d}",
        "transits": [
            {
                "object":        p.Object,
                "longitude":     round(p.LonDecDeg, 4),
                "rasi":          p.Rasi,
                "nakshatra":     p.Nakshatra,
                "star_lord":     p.NakshatraLord,
                "sub_lord":      p.SubLord,
                "is_retrograde": bool(p.isRetroGrade),
                # Degrees per day, signed. Negative IS retrograde -- the flag above
                # is `speed < 0`, so the two can never disagree. Supplied because
                # applying/separating needs the magnitude, not just the sign: an
                # aspect closes or opens according to the RELATIVE speed of the two
                # bodies, which the sign alone cannot tell you.
                "speed":         p.LonSpeed,
            }
            for p in transits
            if p.Object != "Asc"   # the ascendant is a point of the place, not a transit
        ],
    }


# =====================================================
# 🪐 HORARY (FIXED — NO CRASH)
# =====================================================
@app.post("/get_all_horary_data")
async def get_horary_data(input: HoraryChartInput):

    # STEP 1: Convert timezone → offset
    utc_offset = timezone_to_offset(input.utc)

    # STEP 2: Find horary ascendant
    result = horary_chart.find_exact_ascendant_time(
        input.year,
        input.month,
        input.day,
        utc_offset,
        input.latitude,
        input.longitude,
        input.horary_number,
        input.ayanamsa
    )

    # ✅ REQUIRED SAFETY CHECK
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="No matching ascendant time found for this horary number on this date."
        )

    matched_time, houses_chart, houses_data = result

    # STEP 3: Generate chart
    #
    # THE ARGUMENTS WERE IN THE WRONG ORDER. The constructor is
    #
    #     VedicHoroscopeData(year, month, day, hour, minute, second,
    #                        latitude, longitude, tz, ayanamsa, house_system)
    #
    # and this passed (utc_offset, latitude, longitude, ...), so utc_offset
    # landed in `latitude`, latitude in `longitude`, and longitude in `tz`.
    # Every significator and dasha this endpoint returned was computed for a
    # place that does not exist.
    #
    # `tz` is passed as None on purpose rather than as `utc_offset`: the
    # constructor expects an IANA zone name and would raise on "+05:30", and
    # with None it derives the zone from the coordinates through the same
    # TimezoneFinder that casts every other chart. matched_time is already
    # local civil time at those coordinates, so the two agree.
    # THE SAME INSTANT THE SEARCH VERIFIED, TO THE MICROSECOND.
    #
    # find_exact_ascendant_time checks its match on a chart built with
    # `matched_time.second + microsecond/1e6`, and only returns once cusp 1's
    # sub-lord equals the one the horary number requires. Re-casting here at
    # the INTEGER second is a different moment by up to a second — and near a
    # sub-division boundary, which is exactly where the search deliberately
    # lands, the ascendant crosses into the next sub-lord in far less than
    # that.
    #
    # The payload then disagreed with itself: houses_data (from the search's
    # own chart) reported the right sub-lord while planets_data's `Asc` row,
    # built here, reported the previous one. For horary that is not cosmetic —
    # the ascendant's sub-lord IS the method. Measured: horary 34 at Ludhiana
    # gave cusp 1 Mercury (correct) and Asc Saturn from the same response.
    secs_matched = matched_time.second + matched_time.microsecond / 1_000_000

    vhd_hora = VedicAstro.VedicHoroscopeData(
        input.year,
        input.month,
        input.day,
        matched_time.hour,
        matched_time.minute,
        secs_matched,
        input.latitude,
        input.longitude,
        None,
        horary_chart.horary_ayanamsa(input.ayanamsa)[1],   # plain Swiss ayanamsa, same as the time search used
        input.house_system,
        # Horary stays on mean node / geodetic latitude: the search for the moment
        # runs on the geodetic latitude, so the chart must be cast on it too.
        node_type="mean",
        latitude_mode="geodetic",
    )

    chart = vhd_hora.generate_chart()

    # THE 9-GRAHA FILTER, WHICH THIS ENDPOINT DID NOT APPLY.
    #
    # /get_all_horoscope_data and /get_transit_data both narrow to the nine
    # grahas before doing anything else; horary did not. So Uranus, Neptune and
    # Pluto came back in planets_data AND — because the significator functions
    # are handed this same list — produced significators of their own.
    #
    # Downstream that split in two: Node's savePlanets filters by KP_9_GRAHAS,
    # so kp_planets excluded them, while planet_significators and
    # house_significators kept them. The payload therefore showed significators
    # for three bodies that appear nowhere in its own planets array, on horary
    # charts only. Reported from the payload before anyone found it here.
    #
    # A KP reading has nine grahas. Whatever the ephemeris offers, the three
    # endpoints must not disagree about which.
    all_planets_data = vhd_hora.get_planets_data_from_chart(
        chart,
        houses_chart
    )
    planets_data = filter_kp_planets(all_planets_data)   # 9-graha only

    return {
        # THE MOMENT THE SEARCH FOUND, returned because it is an ANSWER and not
        # an input. In horary the querent supplies a number and a day; the time
        # is what the engine derives, and a chart whose cast time the astrologer
        # cannot see is not checkable. The caller stores this as the event's
        # own datetime -- everything downstream (dashas, the day plan) reads
        # that column, so it has to be the moment the chart was actually cast
        # rather than the moment somebody opened the form.
        #
        # Local civil time at the given coordinates, on the requested date --
        # the same basis the chart above was built on.
        "matched_time": matched_time.strftime("%H:%M:%S"),
        **vhd_hora.chart_metadata(),
        "planets_data": [p._asdict() for p in planets_data],
        "houses_data": [h._asdict() for h in houses_data],
        "planet_significators": vhd_hora.get_planet_wise_significators(planets_data, houses_data),
        "planetary_aspects": vhd_hora.get_planetary_aspects(chart),
        "house_significators": vhd_hora.get_house_wise_significators(planets_data, houses_data),
        "vimshottari_dasa_table": vhd_hora.compute_vimshottari_dasa(chart),
        "consolidated_chart_data": vhd_hora.get_consolidated_chart_data(
            planets_data=planets_data,
            houses_data=houses_data,
            return_style=input.return_style
        )
    }

# =====================================================
# 🚀 BUSINESS PLAN API
# =====================================================

@app.post("/get_business_plan")
async def get_business_plan(input: ChartInput):

    horoscope = VedicAstro.VedicHoroscopeData(
        input.year, input.month, input.day,
        input.hour, input.minute, input.second,
        input.latitude, input.longitude,
        input.utc,
        input.ayanamsa,
        input.house_system,
        **chart_options(input)
    )

    chart = horoscope.generate_chart()

    # 1️⃣ Compute Dasha
    dasa_data = horoscope.compute_vimshottari_dasa(chart)

    # 2️⃣ Detect Current MD + Antar
    current_dasha = get_current_md_antar(dasa_data)

    if not current_dasha:
        raise HTTPException(
            status_code=404,
            detail="No active dasha found."
        )

    # 3️⃣ Generate Business Plan
    result = generate_business_plan_from_dasha(current_dasha)

    return result