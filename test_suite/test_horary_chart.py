"""
Horary — the ascendant search must actually find its moment.

THE BUGS THIS EXISTS TO CATCH
-----------------------------
Two of them, stacked, and the second hid behind the first.

1. `find_exact_ascendant_time` built its verification chart with the literal
   timezone `"UTC"` while `matched_time` is LOCAL civil time — `jd_to_datetime`
   has already applied the offset. So the chart was cast hours away from the
   moment just found. At Coimbatore the ascendant came out 124.64 instead of
   47.78, and its sub-lord therefore could never equal the one the horary
   number requires. The function returned None for EVERY input, including the
   example in its own `__main__` block.

2. `/get_all_horary_data` then passed `(utc_offset, latitude, longitude)` to a
   constructor whose signature is `(latitude, longitude, tz)` — so the offset
   landed in `latitude`, latitude in `longitude`, and longitude in `tz`. Every
   significator and dasha that endpoint returned was computed for a place that
   does not exist.

Nobody noticed because the endpoint 404s at step 2 before reaching step 3:
bug 1 guaranteed no match, so bug 2 was unreachable. Fixing either alone
leaves the feature broken.

WHY THIS TEST IS SHAPED THIS WAY
--------------------------------
The assertion is not "it returns something" — a search that matched the wrong
moment would pass that. It asserts the two things the algorithm exists to
guarantee: the ascendant is at the degree the horary number names, and the
sub-lord there is the one that number requires. Those are the definition of a
horary chart, so a regression in either is a wrong chart rather than a slow one.
"""
import pytest

from vedicastro.horary_chart import (
    find_exact_ascendant_time,
    get_horary_ascendant_degree,
)

# The example from horary_chart.py's own __main__ block, which did not work.
COIMBATORE = (11.020085773931049, 76.98319647719487, "+5:30")


def test_known_horary_case_resolves():
    lat, lon, off = COIMBATORE
    meta = get_horary_ascendant_degree(34)

    result = find_exact_ascendant_time(2024, 2, 5, off, lat, lon, 34, "Krishnamurti")

    assert result is not None, (
        "the search found no moment for the library's own documented example — "
        "this is the tz='UTC' regression"
    )
    matched_time, _houses_chart, houses_data = result
    asc = houses_data[0]

    # The ascendant must be at the degree the horary number names, within the
    # window the search itself uses.
    assert abs(asc.LonDecDeg - meta["ZodiacDegreeLocation"]) < 0.01, (
        f"matched at ascendant {asc.LonDecDeg}, but horary 34 is "
        f"{meta['ZodiacDegreeLocation']}"
    )
    # And the sub-lord there must be the one the number requires. This is the
    # assertion the "UTC" bug broke: the degree could be right while the chart
    # used to verify it was cast at the wrong moment entirely.
    assert asc.SubLord == meta["SubLord"], (
        f"ascendant sub-lord is {asc.SubLord}, horary 34 requires {meta['SubLord']}"
    )
    assert matched_time.year == 2024 and matched_time.month == 2 and matched_time.day == 5


@pytest.mark.parametrize("year", [2024, 2025, 2026, 2027])
def test_search_does_not_expire_with_the_ayanamsa(year):
    """The search must work for a date the astrologer picks, not just 2024.

    It used to locate the degree with swisseph and then read the sub-lord off
    a flatlib chart. Those two disagree by about 0.001 degrees and the gap
    grows with the ayanamsa:

        2024  swe 21.049724  flatlib 21.049000  +0.000724
        2026  swe 21.565612  flatlib 21.564000  +0.001612

    The match window is 0.0001-0.001, so the check asked two calculators that
    agree to 0.001 to agree to 0.0001. It passed in 2024 by coincidence and
    failed for every date from 2025 on — 9 of 9 matched in 2024, 0 of 18 in
    2026-2027, across three places and three horary numbers.

    A test fixed to one date would never have caught this, and would have gone
    on passing while the feature was dead.
    """
    lat, lon, off = COIMBATORE
    meta = get_horary_ascendant_degree(34)
    result = find_exact_ascendant_time(year, 2, 5, off, lat, lon, 34, "Krishnamurti")
    assert result is not None, f"no match for {year} — the search has drifted out of range again"
    asc = result[2][0]
    assert asc.SubLord == meta["SubLord"]


def test_sublord_boundaries_agree_with_the_horary_table():
    """The degree->sub-lord map the chart uses must match the one a horary
    number is read from, or the search can never converge."""
    from vedicastro.VedicAstro import VedicHoroscopeData

    v = VedicHoroscopeData(2024, 2, 5, 12, 0, 0, 11.02, 76.98,
                           "Asia/Kolkata", "Krishnamurti", "Placidus")
    for number in (1, 34, 108, 249):
        meta = get_horary_ascendant_degree(number)
        # A hair inside the subdivision, not on its boundary.
        deg = meta["ZodiacDegreeLocation"] + 0.0005
        got = v.get_rl_nl_sl_data(deg=deg % 360).get("SubLord")
        assert got == meta["SubLord"], (
            f"horary {number}: table says {meta['SubLord']} at "
            f"{meta['ZodiacDegreeLocation']}, chart says {got}"
        )


@pytest.mark.parametrize("bad", [0, 250, -1])
def test_horary_number_out_of_range_is_rejected(bad):
    out = get_horary_ascendant_degree(bad)
    assert isinstance(out, str) and "out of range" in out
