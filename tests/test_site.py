from report.site import median_ci


def test_median_ci_matches_the_standard_order_statistics():
    # Classic 95% intervals for the median: n=10 -> [x(2), x(9)], n=20 -> [x(6), x(15)], n=30 -> [x(10), x(21)]
    assert median_ci(list(range(1, 11))) == (2, 9, True)
    assert median_ci(list(range(1, 21))) == (6, 15, True)
    assert median_ci(list(range(1, 31))) == (10, 21, True)


def test_median_ci_needs_six_runs():
    assert median_ci([1, 2, 3, 4, 5]) == (1, 5, False)   # [x(1), x(5)] covers only 93.75%
    assert median_ci([1, 2, 3, 4, 5, 6]) == (1, 6, True)  # 96.9%


def test_median_ci_unsorted_input():
    assert median_ci([9, 1, 5, 3, 7, 2, 8, 4, 10, 6]) == (2, 9, True)
