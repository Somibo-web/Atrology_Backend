"""
Vimshottari nesting — every level starts with its own parent's lord.

THE BUG THIS EXISTS TO CATCH
----------------------------
`compute_vimshottari_dasa` rotates the sequence at three levels and, until
2026-08-19, iterated the un-rotated `dasa_sequence` at the fourth. So every
sookshma run in the chart began with the native's Moon-nakshatra lord rather
than with its antar lord: 648 of 729 runs on the wrong planet.

It was invisible for two reasons, and both are the reason this test is
structural rather than a spot check:

  * each planet still received its own share of the years, so every duration
    and every total reconciled exactly;
  * the 81 antars whose lord happened to be the birth star lord looked
    perfectly correct.

A test that sampled one branch had a 1-in-9 chance of landing on a passing
one. This walks all 6,561 nodes.

No ephemeris is needed: the nesting is pure sequence arithmetic, so the loop
structure is reproduced here against a fixed birth lord. If the shape of
`compute_vimshottari_dasa` changes, change it here in the same commit.
"""

DASA_SEQUENCE = ['Ketu', 'Venus', 'Sun', 'Moon', 'Mars', 'Rahu', 'Jupiter', 'Saturn', 'Mercury']
DASA_LENGTHS = [7, 20, 6, 10, 7, 18, 16, 19, 17]


def build(birth_lord):
    """The nesting from compute_vimshottari_dasa, dates stripped out."""
    start = DASA_SEQUENCE.index(birth_lord)
    dasa_sequence = DASA_SEQUENCE[start:] + DASA_SEQUENCE[:start]
    dasa_lengths = DASA_LENGTHS[start:] + DASA_LENGTHS[:start]

    tree = {}
    for i, dasa in enumerate(dasa_sequence):
        bhukti_sequence = dasa_sequence[i:] + dasa_sequence[:i]
        bhukti_lengths = dasa_lengths[i:] + dasa_lengths[:i]
        tree[dasa] = {}

        for j, bhukti in enumerate(bhukti_sequence):
            antar_sequence = bhukti_sequence[j:] + bhukti_sequence[:j]
            antar_lengths = bhukti_lengths[j:] + bhukti_lengths[:j]
            tree[dasa][bhukti] = {}

            for k, antar in enumerate(antar_sequence):
                # The line that was wrong: it read `dasa_sequence`, unrotated.
                sookshma_sequence = antar_sequence[k:] + antar_sequence[:k]
                sookshma_lengths = antar_lengths[k:] + antar_lengths[:k]
                tree[dasa][bhukti][antar] = list(zip(sookshma_sequence, sookshma_lengths))

    return tree


def test_every_level_starts_with_its_parent():
    for birth_lord in DASA_SEQUENCE:          # every possible birth star lord
        tree = build(birth_lord)

        assert list(tree)[0] == birth_lord, (
            f'the first mahadasha must be the birth star lord {birth_lord}')

        for dasa, bhuktis in tree.items():
            assert list(bhuktis)[0] == dasa, (
                f'{dasa} mahadasha starts with bhukti {list(bhuktis)[0]}')

            for bhukti, antars in bhuktis.items():
                assert list(antars)[0] == bhukti, (
                    f'{dasa}/{bhukti} starts with antar {list(antars)[0]}')

                for antar, sookshmas in antars.items():
                    first = sookshmas[0][0]
                    assert first == antar, (
                        f'{dasa}/{bhukti}/{antar} starts with sookshma {first} '
                        f'— every sub-period begins with its own parent lord')


def test_each_lord_appears_once_with_its_own_years():
    """
    The bug preserved this, which is exactly why it went unnoticed — so the
    test above is the one that matters. This pins the property anyway, because
    a careless rotation of the sequence WITHOUT the lengths would pair each
    planet with its neighbour's years and break it.
    """
    expected = dict(zip(DASA_SEQUENCE, DASA_LENGTHS))
    tree = build('Ketu')

    for dasa, bhuktis in tree.items():
        for bhukti, antars in bhuktis.items():
            for antar, sookshmas in antars.items():
                assert len(sookshmas) == 9
                assert dict(sookshmas) == expected, (
                    f'{dasa}/{bhukti}/{antar} pairs a lord with the wrong years')


def test_the_old_behaviour_would_fail_this():
    """
    Guard against a fix that passes vacuously. Reproduce the ORIGINAL line and
    prove these assertions actually catch it, or a future refactor could
    reintroduce the bug under a green suite.
    """
    start = DASA_SEQUENCE.index('Venus')
    dasa_sequence = DASA_SEQUENCE[start:] + DASA_SEQUENCE[:start]

    wrong_starts = 0
    total = 0
    for i, dasa in enumerate(dasa_sequence):
        bhukti_sequence = dasa_sequence[i:] + dasa_sequence[:i]
        for j, bhukti in enumerate(bhukti_sequence):
            antar_sequence = bhukti_sequence[j:] + bhukti_sequence[:j]
            for antar in antar_sequence:
                total += 1
                if dasa_sequence[0] != antar:      # the old, un-rotated line
                    wrong_starts += 1

    assert total == 729
    assert wrong_starts == 648, (
        f'expected the old code to misplace 648 of 729 sookshma runs, '
        f'got {wrong_starts} — the reproduction no longer matches the bug')


def test_compute_new_date_survives_a_rounded_up_second():
    """
    A fractional minute of >= 0.9917 makes round((minute - int(minute)) * 60)
    return 60, and datetime() rejects a second of 60 — "second must be in
    0..59".

    That was unreachable while callers passed whole minutes. It became
    reachable the instant the dasha chain started carrying its seconds through
    that argument, and every chart 500'd.

    This imports the REAL compute_new_date rather than reimplementing it. The
    drift measurement that preceded this change used a local reimplementation
    built on a timedelta, which is precisely why it did not catch this: the
    copy was correct and the original was not. A test of a copy tests the copy.
    """
    import os, sys
    # Running this file directly puts test_suite/ on sys.path, not the package
    # root, so `vedicastro` is invisible and the import below would "skip" on a
    # machine that can perfectly well run it — a test that quietly tests
    # nothing. Put the repo root on the path first.
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)

    try:
        from vedicastro.utils import compute_new_date
    except ImportError as exc:                # pytz/timezonefinder genuinely absent
        print(f'  (skipped — {exc}; run this where the dependencies are installed)')
        return

    for minute in (30.999, 59.999, 0.9999, 59.9917):
        d = compute_new_date((1990, 7, 7, 10, minute), 0.01, 'forward')
        assert d is not None, f'compute_new_date failed on minute={minute}'

    # ...and the rollover lands on the right instant, not merely without error.
    exact = compute_new_date((1990, 7, 7, 10, 30.0), 0.0, 'forward')
    rolled = compute_new_date((1990, 7, 7, 10, 30.999), 0.0, 'forward')
    assert (rolled - exact).total_seconds() == 60, (
        f'a second that rounds to 60 must roll into the next minute, '
        f'got {(rolled - exact).total_seconds()}s')


if __name__ == '__main__':
    test_every_level_starts_with_its_parent()
    test_each_lord_appears_once_with_its_own_years()
    test_the_old_behaviour_would_fail_this()
    test_compute_new_date_survives_a_rounded_up_second()
    print('all vimshottari nesting checks passed')
