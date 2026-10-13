"""
Chart conventions: ayanamsa, node type, house latitude, ayanamsa offset.

The DEFAULTS are the KPStarOne reference chart (print-out ALAMJEET.pdf, born 7 Jul 1990 07:11 IST at
Ludhiana, 30 54 N 75 51 E, plus the transit positions it prints for 12 Oct 2026 17:42:50 IST). A plain
default call must reproduce it; each convention is a separate switch for anyone who wants the old one.
"""
import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flatlib.ephem import swe  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from vedicastro import VedicAstro  # noqa: E402

LAT, LON = 30 + 54 / 60, 75 + 51 / 60

REFERENCE_CUSP_LORDS = [
    ("Saturn", "Moon", "Mercury"), ("Ketu", "Mars", "Rahu"), ("Sun", "Jupiter", "Venus"),
    ("Mars", "Venus", "Saturn"), ("Saturn", "Venus", "Moon"), ("Ketu", "Mercury", "Mercury"),
    ("Moon", "Mars", "Venus"), ("Mars", "Sun", "Sun"), ("Jupiter", "Rahu", "Mercury"),
    ("Ketu", "Moon", "Saturn"), ("Sun", "Venus", "Rahu"), ("Rahu", "Saturn", "Moon"),
]


def cast(**options):
    h = VedicAstro.VedicHoroscopeData(1990, 7, 7, 7, 11, 0, LAT, LON, "Asia/Kolkata", **options)
    chart = h.generate_chart()
    planets = {p.Object: p for p in h.get_planets_data_from_chart(chart)}
    return planets, h.get_houses_data_from_chart(chart)


def lords(row):
    return (row.NakshatraLord, row.SubLord, row.SubSubLord)


def deg(dms):
    d, m, s = dms.lstrip("+").split(":")
    return int(d) + int(m) / 60 + int(s) / 3600


# ---- the defaults ARE the reference -------------------------------------------------------------

def test_defaults_are_the_reference_chart():
    assert (VedicAstro.DEFAULT_AYANAMSA, VedicAstro.DEFAULT_NODE_TYPE, VedicAstro.DEFAULT_LATITUDE_MODE) == (
        "krishnamurti", "true", "geocentric")
    planets, houses = cast()  # no options at all
    assert planets["Sun"].SignLonDMS == "+21:04:29"    # reference 21 04 28.93
    assert planets["Rahu"].SignLonDMS == "+13:42:32"   # reference 13 42 31.97
    assert houses[0].SignLonDMS == "+11:39:22"         # reference 11 39 21.98
    assert lords(planets["Rahu"]) == ("Moon", "Rahu", "Moon")
    assert lords(planets["Ketu"]) == ("Saturn", "Rahu", "Saturn")
    assert [lords(h) for h in houses] == REFERENCE_CUSP_LORDS


def test_default_ayanamsa_also_matches_the_reference_on_the_transit_date():
    """The second fit point (LonDecDeg is rounded to 3 decimals, ~1.8", hence the 2" tolerance): 12 Oct 2026 17:42:50 IST = 12:12:50 UTC (Sun, Saturn, Jupiter, true Rahu)."""
    h = VedicAstro.VedicHoroscopeData(2026, 10, 12, 12, 12, 50, 19.18, 72.85, "UTC")
    p = {x.Object: x for x in h.get_planets_data_from_chart(h.generate_chart())}
    assert p["Sun"].LonDecDeg == pytest.approx(150 + 25 + 2 / 60 + 56.51 / 3600, abs=2 / 3600)
    assert p["Saturn"].LonDecDeg == pytest.approx(330 + 16 + 32 / 60 + 9.92 / 3600, abs=2 / 3600)
    assert p["Jupiter"].LonDecDeg == pytest.approx(90 + 27 + 24 / 60 + 41.12 / 3600, abs=2 / 3600)
    assert p["Rahu"].LonDecDeg == pytest.approx(300 + 4 + 28 / 60 + 33.84 / 3600, abs=2 / 3600)


# ---- opting out gives the previous behaviour ----------------------------------------------------

LEGACY = dict(ayanamsa="krishnamurti_old", node_type="mean", latitude_mode="geodetic")


def test_legacy_conventions_are_still_available():
    planets, houses = cast(**LEGACY)
    assert planets["Rahu"].SignLonDMS.startswith("+14:55:2")
    assert planets["Sun"].SignLonDMS == "+21:04:39"
    assert houses[0].SignLonDMS == "+11:43:35"
    assert lords(planets["Rahu"]) == ("Moon", "Jupiter", "Venus")


def test_each_switch_moves_only_what_it_should():
    base_planets, base_houses = cast(**LEGACY)
    true_planets, _ = cast(**{**LEGACY, "node_type": "true"})
    assert true_planets["Rahu"].SignLonDMS != base_planets["Rahu"].SignLonDMS
    assert true_planets["Sun"].SignLonDMS == base_planets["Sun"].SignLonDMS

    geo_planets, geo_houses = cast(**{**LEGACY, "latitude_mode": "geocentric"})
    assert geo_houses[0].SignLonDMS == "+11:39:32"
    for name in ("Sun", "Moon", "Saturn", "Rahu"):
        assert geo_planets[name].SignLonDMS == base_planets[name].SignLonDMS


def test_ayanamsa_names_are_the_shared_set_and_case_insensitive():
    sun = {n: cast(**{**LEGACY, "ayanamsa": n})[0]["Sun"].LonDecDeg for n in
           ("krishnamurti_old", "krishnamurti", "Krishnamurti", "krishnamurti_vp291", "lahiri")}
    assert sun["krishnamurti"] == sun["Krishnamurti"]
    # The NEW KP ayanamsa (the default) sits above Swiss's original by 10.20" at the 1990 birth;
    # vp291 by ~72"; lahiri by ~6'. (LonDecDeg is rounded to 3 decimals, hence the tolerances.)
    assert (sun["krishnamurti_old"] - sun["krishnamurti"]) * 3600 == pytest.approx(10.20, abs=4)
    assert (sun["krishnamurti_old"] - sun["krishnamurti_vp291"]) * 3600 == pytest.approx(72.4, abs=4)
    assert sun["lahiri"] < sun["krishnamurti_vp291"] < sun["krishnamurti"] < sun["krishnamurti_old"]

def test_geocentric_latitude_formula():
    assert VedicAstro.geocentric_latitude(30.9) == pytest.approx(30.730681, abs=1e-5)
    assert VedicAstro.geocentric_latitude(0.0) == 0.0
    assert VedicAstro.geocentric_latitude(90.0) == pytest.approx(90.0)


def test_ayanamsa_offset_shifts_everything_by_exactly_the_offset():
    base_planets, base_houses = cast()
    planets, houses = cast(ayanamsa_offset_arcsec=10.2)
    for name in ("Sun", "Moon", "Saturn", "Rahu"):
        assert base_planets[name].LonDecDeg - planets[name].LonDecDeg == pytest.approx(10.2 / 3600, abs=1e-3)
    assert base_houses[0].LonDecDeg - houses[0].LonDecDeg == pytest.approx(10.2 / 3600, abs=1e-3)


# ---- plumbing -----------------------------------------------------------------------------------

def test_node_body_is_restored_after_a_chart_even_when_it_raises():
    cast(node_type="true")
    assert swe.SWE_OBJECTS["North Node"] == 10
    h = VedicAstro.VedicHoroscopeData(1990, 7, 7, 7, 11, 0, LAT, LON, "Asia/Kolkata", house_system="NoSuchSystem")
    with pytest.raises(Exception):
        h.generate_chart()
    assert swe.SWE_OBJECTS["North Node"] == 10


def test_bad_values_are_refused():
    with pytest.raises(ValueError):
        VedicAstro.VedicHoroscopeData(1990, 7, 7, 7, 11, 0, LAT, LON, "Asia/Kolkata", node_type="sideways")
    with pytest.raises(ValueError):
        VedicAstro.VedicHoroscopeData(1990, 7, 7, 7, 11, 0, LAT, LON, "Asia/Kolkata", latitude_mode="flat")


BODY = dict(year=1990, month=7, day=7, hour=7, minute=11, second=0, utc="Asia/Kolkata", latitude=LAT, longitude=LON)


def test_api_model_defaults_and_validation():
    import VedicAstroAPI

    ok = VedicAstroAPI.ChartInput(**BODY)
    assert (ok.ayanamsa, ok.node_type, ok.latitude_mode, ok.ayanamsa_offset_arcsec) == ("krishnamurti", "true", "geocentric", 0.0)
    with pytest.raises(ValidationError):
        VedicAstroAPI.ChartInput(**BODY, node_type="sideways")
    with pytest.raises(ValidationError):
        VedicAstroAPI.ChartInput(**BODY, ayanamsa_offset_arcsec=99999)


def test_transit_endpoint_now_uses_the_same_ayanamsa_as_the_natal_chart():
    """A transit request that names no ayanamsa used to come back in Lahiri (~5.8' off a KP natal chart)."""
    import VedicAstroAPI

    body = dict(year=2026, month=10, day=12, hour=12, minute=12, second=50, utc="UTC", latitude=19.18, longitude=72.85)

    def sun(**kw):
        r = asyncio.run(VedicAstroAPI.get_transit_data(VedicAstroAPI.ChartInput(**body, **kw)))
        return next(t["longitude"] for t in r["transits"] if t["object"] == "Sun")

    assert sun() == pytest.approx(sun(ayanamsa="krishnamurti"))
    assert sun() != pytest.approx(sun(ayanamsa="lahiri"), abs=0.01)


def test_horary_endpoint_stays_on_the_legacy_conventions():
    """The horary time search runs on the geodetic latitude, so its chart must too."""
    import inspect
    import VedicAstroAPI

    src = inspect.getsource(VedicAstroAPI.get_horary_data)
    assert 'node_type="mean"' in src and 'latitude_mode="geodetic"' in src


def test_horary_uses_the_plain_swiss_ayanamsa_for_both_search_and_chart():
    """`krishnamurti` means the NEW KP ayanamsa for natal charts, but horary's search runs on swisseph
    directly, so the chart cast at the moment it finds has to use the same plain ayanamsa."""
    import swisseph as swe
    from vedicastro import horary_chart

    for name in ("krishnamurti", "Krishnamurti", "krishnamurti_old"):
        assert horary_chart.horary_ayanamsa(name) == (swe.SIDM_KRISHNAMURTI, "krishnamurti_old")
    assert horary_chart.horary_ayanamsa("krishnamurti_vp291")[0] == swe.SIDM_KRISHNAMURTI_VP291
    with pytest.raises(ValueError):
        horary_chart.horary_ayanamsa("lahiri")