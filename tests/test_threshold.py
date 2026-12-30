import numpy as np

from apmatch.threshold import choose, starting_point, upper_bound


def test_bound_matches_the_rule_of_three():
    assert upper_bound(0, 149) <= 0.02 < upper_bound(0, 148)
    assert upper_bound(0, 0) == 1.0


def test_stops_before_the_wrong_ones():
    conf = [0.99] * 200 + [0.80] * 50 + [0.60] * 50
    wrong = [False] * 200 + [False] * 50 + [True] * 25 + [False] * 25
    c = choose(conf, wrong, start=0.99)
    assert 0.60 < c.threshold <= 0.80 and c.paid == 250 and c.wrong == 0


def test_pays_nothing_when_nothing_can_be_proven():
    assert choose([0.99] * 50, [False] * 50).threshold > 1


def test_starting_point_uses_only_tuning_scores():
    assert starting_point([0.999] * 100 + [0.9] * 100, 300) == 0.9


def test_the_promise_holds_in_simulation():
    """Draw many calibration sets from a known world and count how often the true risk ends up above the limit."""
    rng, broken, rounds = np.random.default_rng(1), 0, 400
    for _ in range(rounds):
        conf = rng.uniform(0.5, 1, 600)
        wrong = rng.random(600) < 0.25 * (1 - conf) ** 1.5
        t = choose(conf, wrong, start=0.75).threshold
        if t <= 1:
            grid = np.linspace(t, 1, 2000)
            broken += (0.25 * (1 - grid) ** 1.5).mean() > 0.02
    assert broken / rounds <= 0.07
