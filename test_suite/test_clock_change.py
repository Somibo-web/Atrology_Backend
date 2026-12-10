"""A birth time inside a clock change is cast (as standard time, unchanged) and
REPORTED, so a person can confirm which clock it was read on."""
from datetime import datetime

import pytest

from vedicastro.VedicAstro import VedicHoroscopeData
from vedicastro.utils import clock_change_check


@pytest.mark.parametrize("tz, when, state, used, alt", [
    ("America/New_York", datetime(2026, 3, 8, 2, 30), "NONEXISTENT", "-05:00", "-04:00"),   # spring forward
    ("America/New_York", datetime(2026, 11, 1, 1, 30), "AMBIGUOUS", "-05:00", "-04:00"),    # fall back
    ("Europe/London", datetime(2026, 3, 29, 1, 30), "NONEXISTENT", "+00:00", "+01:00"),
    ("Pacific/Apia", datetime(2011, 12, 30, 12, 0), "NONEXISTENT", "-10:00", "+14:00"),    # Samoa's skipped day
    ("Asia/Kolkata", datetime(1990, 5, 5, 10, 0), "OK", "+05:30", None),                   # no daylight saving
    ("Asia/Kolkata", datetime(1943, 6, 1, 6, 0), "OK", "+06:30", None),                    # war time, unambiguous
    ("America/New_York", datetime(2026, 3, 8, 3, 30), "OK", "-04:00", None),               # just after the jump
])
def test_clock_change_check(tz, when, state, used, alt):
    assert clock_change_check(tz, when) == {
        "birth_time_check": state, "utc_offset_used": used, "utc_offset_alternative": alt}


def test_offset_used_matches_the_chart_offset():
    # The reported offset must be the one the chart was actually cast with.
    v = VedicHoroscopeData(2026, 11, 1, 1, 30, 0, 40.71, -74.0, "America/New_York")
    v.generate_chart()
    meta = v.chart_metadata()
    assert meta["birth_time_check"] == "AMBIGUOUS"
    assert meta["utc_offset_used"] == v.utc


def test_chart_still_casts_in_a_skipped_hour():
    v = VedicHoroscopeData(2026, 3, 8, 2, 30, 0, 40.71, -74.0, "America/New_York")
    chart = v.generate_chart()
    assert len(v.get_houses_data_from_chart(chart)) == 12
