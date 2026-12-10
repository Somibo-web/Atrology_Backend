"""
Polar latitudes — Founder ruling of 10 Dec 2026 (Business KD-28 / Career CKD-11,
"BizPandit Polar Latitudes Ruling & Build Specification", §5).

Above the Arctic / below the Antarctic Circle (|lat| > 66.55°) Placidus has no
solution and Swiss Ephemeris raises. The engine falls back to Porphyry, which
keeps the exact Ascendant and Midheaven, and says so: house_system
"PORPHYRY_POLAR". At or below the circle nothing changes ("PLACIDUS").

What the ruling's §2.2 asks about sunrise, horas and the day lord has no
counterpart in this engine — it computes no sunrise, hora or daily chart — so
P1–P3 check the house half only. That gap is stated, not tested around.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flatlib import const  # noqa: E402
from flatlib.chart import Chart  # noqa: E402
from flatlib.datetime import Datetime  # noqa: E402
from flatlib.geopos import GeoPos  # noqa: E402

from vedicastro import VedicAstro  # noqa: E402
from vedicastro.horary_chart import find_exact_ascendant_time  # noqa: E402

TROMSO = (69.6492, 18.9553, "Europe/Oslo")
MCMURDO = (-77.8419, 166.6863, "Antarctica/McMurdo")
MUMBAI = (19.0760, 72.8777, "Asia/Kolkata")
OSLO = (59.9139, 10.7522, "Europe/Oslo")


def cast(place, y, m, d, h, mi=0, house_system="Placidus"):
    lat, lon, tz = place
    v = VedicAstro.VedicHoroscopeData(y, m, d, h, mi, 0, lat, lon, tz, house_system=house_system)
    chart = v.generate_chart()
    return v, chart, v.get_houses_data_from_chart(chart)


def assert_valid_cusps(houses):
    """Twelve cusps, each in [0, 360), going round the zodiac exactly once."""
    lons = [h.LonDecDeg for h in houses]
    assert len(lons) == 12
    assert all(0 <= x < 360 for x in lons)
    steps = [((lons[(i + 1) % 12] - lons[i]) % 360) for i in range(12)]
    assert all(s > 0 for s in steps), steps        # strictly ordered, no collapsed house
    assert abs(sum(steps) - 360) < 1e-6           # one full turn


@pytest.mark.parametrize("hour", range(0, 24, 2))
@pytest.mark.parametrize("label,place,date", [
    ("P1 midnight sun", TROMSO, (2026, 6, 21)),
    ("P2 polar night", TROMSO, (2026, 12, 21)),
    ("P3 southern circle", MCMURDO, (2026, 12, 21)),
])
def test_polar_births_get_porphyry_cusps_at_every_hour(label, place, date, hour):
    v, chart, houses = cast(place, *date, hour)
    assert v.chart_metadata()["house_system"] == "PORPHYRY_POLAR"
    assert_valid_cusps(houses)


def test_porphyry_keeps_the_exact_ascendant_and_midheaven():
    """Why Porphyry and not Equal: H1 and H10 are the true Asc and MC."""
    v, chart, houses = cast(TROMSO, 2026, 6, 21, 10)
    asc = chart.getAngle(const.ASC).lon
    mc = chart.getAngle(const.MC).lon
    # The houses table rounds longitudes to 3 decimals.
    assert abs(houses[0].LonDecDeg - asc) < 0.001
    assert abs(houses[9].LonDecDeg - mc) < 0.001
    # Equal house would put H10 exactly 270° from H1; Porphyry does not.
    assert abs(((houses[9].LonDecDeg - houses[0].LonDecDeg) % 360) - 270) > 0.01


def test_the_threshold_is_66_55_on_the_latitude_as_given():
    assert VedicAstro.is_polar_latitude(66.56) and VedicAstro.is_polar_latitude(-66.56)
    assert not VedicAstro.is_polar_latitude(66.55) and not VedicAstro.is_polar_latitude(-66.55)
    v, _, _ = cast((66.50, 25.73, "Europe/Helsinki"), 2026, 3, 21, 12)   # just south of the circle
    assert v.chart_metadata()["house_system"] == "PLACIDUS"
    v, _, _ = cast((66.60, 25.73, "Europe/Helsinki"), 2026, 3, 21, 12)   # just north of it
    assert v.chart_metadata()["house_system"] == "PORPHYRY_POLAR"


def test_boundary_review_flags_births_within_two_degrees_of_either_circle():
    flag = VedicAstro.polar_boundary_review
    assert flag(64.55) and flag(68.55) and flag(-66.0) and flag(67.9)
    assert not flag(64.5) and not flag(68.6) and not flag(19.07) and not flag(-77.84)
    v, _, _ = cast((65.0, 25.0, "Europe/Helsinki"), 2026, 3, 21, 12)
    meta = v.chart_metadata()
    assert (meta["house_system"], meta["polar_boundary_review"]) == ("PLACIDUS", True)
    v, _, _ = cast(MUMBAI, 2026, 3, 21, 12)
    assert v.chart_metadata()["polar_boundary_review"] is False


@pytest.mark.parametrize("place", [MUMBAI, OSLO])
@pytest.mark.parametrize("hour", range(0, 24, 3))
def test_p4_standard_latitudes_are_unchanged_placidus(place, hour):
    """No regression: the same cusps the plain Placidus path produced, to 0.0005°."""
    v, chart, houses = cast(place, 2026, 6, 21, hour)
    assert v.chart_metadata()["house_system"] == "PLACIDUS"
    # The pre-ruling path, built directly: Placidus at the engine's own latitude and offsets.
    date = Datetime([2026, 6, 21], ["+", hour, 0, 0], v.utc)
    direct = Chart(date, GeoPos(v.house_latitude(), v.longitude), IDs=const.LIST_OBJECTS,
                   hsys=const.HOUSES_PLACIDUS, mode=v.get_ayanamsa())
    if v.uses_kp_reference:
        direct.move(-VedicAstro.kp_reference_correction_arcsec(date.jd) / 3600.0)
    for i, h in enumerate(houses):
        expected = direct.getHouse(const.LIST_HOUSES[i]).lon
        assert abs(((h.LonDecDeg - expected + 180) % 360) - 180) < 0.0005, (i, h.LonDecDeg, expected)


def test_only_placidus_falls_back_and_never_to_equal():
    """An explicit Equal or Whole Sign request is honoured as asked, polar or not."""
    v, _, houses = cast(TROMSO, 2026, 6, 21, 10, house_system="Equal")
    assert v.chart_metadata()["house_system"] == "EQUAL"
    v, _, _ = cast(TROMSO, 2026, 6, 21, 10)
    assert v.chart_metadata()["house_system"] == "PORPHYRY_POLAR"


def test_horary_search_no_longer_crashes_above_the_circle():
    """The horary search reads only the Ascendant; it used Placidus and raised at Tromsø."""
    found = find_exact_ascendant_time(2026, 6, 21, "+02:00", TROMSO[0], TROMSO[1], 34, "krishnamurti")
    assert found is None or found.year == 2026
