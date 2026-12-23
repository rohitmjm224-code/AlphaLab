"""Tests for the imbalance study, using planted relationships."""

from research import imbalance_study as study


def make_bars(count, start=0, effect=1.0):
    """Each bar's return follows the previous bar's imbalance."""
    bars = []
    previous = 0.0
    for index in range(count):
        imbalance = 0.5 if (index * 7) % 3 else -0.5
        move = effect * (0.001 if previous > 0 else -0.001 if previous < 0 else 0)
        bars.append({
            "time": start + index * 60,
            "open": 100.0,
            "close": 100.0 * (1 + move),
            "imbalance": imbalance,
        })
        previous = imbalance
    return bars


def test_planted_effect_is_found_with_the_right_direction():
    for effect, expected in ((1.0, 1), (-1.0, -1)):
        bars = make_bars(300, effect=effect)
        threshold, direction = study.choose(bars)
        assert direction == expected
        assert study.evaluate(bars, threshold, direction)["hit_rate"] == 1.0


def test_signal_uses_only_the_following_bar():
    bars = make_bars(3)
    assert study.pairs(bars)[0][0] == bars[0]["imbalance"]
    assert bars[0]["imbalance"] < 0
    assert round(study.pairs(bars)[0][1], 6) == -10.0


def test_non_adjacent_minutes_are_not_paired():
    bars = make_bars(3)
    bars[2]["time"] += 60
    assert len(study.pairs(bars)) == 1


def test_split_keeps_test_data_out_of_development():
    bars = make_bars(4, start=study.TEST_START - 120)
    development, test = study.split(bars)
    assert (len(development), len(test)) == (2, 2)


def test_costs_are_subtracted():
    result = study.evaluate(make_bars(300), 0.0, 1)
    assert result["net_bps"] == result["gross_bps"] - study.ROUND_TRIP_COST_BPS
