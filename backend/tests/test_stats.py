import random

from backend.app.measure.stats import effect


def _null_experiment(rng: random.Random, questions: int, runs: int, shift: float = 0.0):
    """Runs whose visibility share is 0 when uncited and a noisy positive value otherwise."""
    out = []
    for _ in range(questions):
        cite, level = rng.uniform(0.1, 0.9), rng.uniform(0.05, 0.5)

        def draw(extra: float) -> list[float]:
            return [
                min(1.0, 2 * level * rng.betavariate(2, 2)) if rng.random() < min(1.0, cite + extra) else 0.0
                for _ in range(runs)
            ]

        out.append((draw(0.0), draw(shift)))
    return out


def test_clear_effect_is_supported():
    questions = [([0.0, 0.1, 0.0, 0.05, 0.0], [0.5, 0.6, 0.4, 0.55, 0.5]) for _ in range(5)]
    result = effect(questions, runs_required=5)
    assert result.verdict == "supported"
    assert result.low > 0 and result.low < result.difference < result.high


def test_clear_negative_effect_is_not_supported():
    questions = [([0.5, 0.6, 0.4, 0.55, 0.5], [0.0, 0.1, 0.0, 0.05, 0.0]) for _ in range(5)]
    assert effect(questions, runs_required=5).verdict == "not_supported"


def test_fewer_than_five_questions_gives_an_interval_but_no_verdict():
    result = effect([([0.0] * 5, [0.5] * 5)] * 3, runs_required=5)
    assert result.verdict == "no_verdict" and result.reason == "too_few_questions"
    assert result.low is not None


def test_missing_runs_give_no_interval():
    questions = [([0.1] * 5, [0.2] * 4)] + [([0.1] * 5, [0.2] * 5)] * 4
    result = effect(questions, runs_required=5)
    assert result.verdict == "no_verdict" and result.reason == "missing_runs"
    assert result.low is None and result.difference > 0


def test_same_seed_gives_same_interval():
    rng = random.Random(1)
    questions = _null_experiment(rng, 5, 5)
    assert effect(questions, runs_required=5, seed=3) == effect(questions, runs_required=5, seed=3)


def test_same_world_comparisons_rarely_return_a_verdict():
    """The interval method's false-positive rate with no true effect stays under 8%."""
    rng = random.Random(11)
    trials = 200
    wrong = sum(
        effect(_null_experiment(rng, 5, 5), runs_required=5, seed=i).verdict != "inconclusive"
        for i in range(trials)
    )
    assert wrong / trials < 0.08


def test_a_real_shift_is_detected_more_often_than_chance():
    rng = random.Random(5)
    trials = 60
    found = sum(
        effect(_null_experiment(rng, 10, 5, shift=0.4), runs_required=5, seed=i).verdict == "supported"
        for i in range(trials)
    )
    assert found / trials > 0.5
