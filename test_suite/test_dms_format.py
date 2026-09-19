"""
The DMS label must carry: seconds never read 60.

Reported 2026-09-19 — cusps 1 and 7 of a real chart at 185.600 (5.6° into
Libra) were labelled 5° 35′ 60″. The seconds were rounded on their own and
the carry into minutes never happened. The stored longitude was right; the
label was arithmetically impossible.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vedicastro.VedicAstro import decdeg_to_dms, format_kp_degree  # noqa: E402


def test_reported_value_carries_into_minutes():
    assert decdeg_to_dms(185.600 - 180) == (5, 36, 0)
    assert decdeg_to_dms(5.599999999999994) == (5, 36, 0)


def test_seconds_and_minutes_stay_below_sixty_across_a_sweep():
    # Every hundredth of a degree through a sign: nothing may read 60.
    for i in range(0, 3000):
        d, m, s = decdeg_to_dms(i / 100)
        assert 0 <= s < 60, (i / 100, d, m, s)
        assert 0 <= m < 60, (i / 100, d, m, s)


def test_ordinary_values_unchanged():
    assert decdeg_to_dms(11.587) == (11, 35, 13)
    assert decdeg_to_dms(13.8175) == (13, 49, 3)
    assert format_kp_degree("Cancer", 11.587) == "Cancer 11° 35′ 13″"
