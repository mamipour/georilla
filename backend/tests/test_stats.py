import random

from backend.app.measure.stats import change, effect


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


# ── Change between two windows of live answers ────────────────────────────────

def _live(rng: random.Random, questions: int, k: int, before: int, after: int, *, day_sd: float, shift: float = 0.0):
    """Answers per Question and day. Every Question shares the day's luck: a day the engine's index
    favours the project lifts all of them, which is what makes single answers a poor unit to resample."""
    import math

    luck = {"before": [rng.gauss(0, day_sd) for _ in range(before)], "after": [rng.gauss(0, day_sd) for _ in range(after)]}
    out = []
    for _ in range(questions):
        base, level = rng.uniform(-2, 2), rng.uniform(0.05, 0.5)
        windows = []
        for window, extra in (("before", 0.0), ("after", shift)):
            days = {}
            for index, effect_ in enumerate(luck[window]):
                p = 1 / (1 + math.exp(-(base + effect_ + extra)))
                days[f"{window}-{index:02d}"] = [
                    min(1.0, 2 * level * rng.betavariate(2, 2)) if rng.random() < p else 0.0 for _ in range(k)
                ]
            windows.append(days)
        out.append(tuple(windows))
    return out


def test_days_that_rise_and_fall_together_rarely_read_as_a_change():
    """With no true change and a strong day effect the verdict stays inconclusive in well over 92% of cases.
    Resampling single answers, as an Experiment does, returned a verdict in about one case in six here."""
    rng = random.Random(7)
    trials = 150
    wrong = sum(
        change(_live(rng, 5, 5, 14, 7, day_sd=1.0), min_runs=3, min_days=3, seed=i).verdict != "inconclusive"
        for i in range(trials)
    )
    assert wrong / trials < 0.08


def test_a_real_rise_in_live_answers_is_found():
    rng = random.Random(3)
    trials = 40
    found = sum(
        change(_live(rng, 8, 5, 14, 7, day_sd=0.5, shift=3.0), min_runs=3, min_days=3, seed=i).verdict == "supported"
        for i in range(trials)
    )
    assert found / trials > 0.8


def test_thin_windows_give_rates_and_no_verdict():
    def days(count: int, per_day: int, value: float) -> dict:
        return {f"d{index}": [value] * per_day for index in range(count)}

    full = [(days(14, 3, 0.0), days(7, 3, 0.5))] * 5
    assert change(full, min_runs=3, min_days=3).verdict == "supported"
    assert change([({}, {})] * 5, min_runs=3, min_days=3).reason == "no_answers"
    # One Question was never asked afterwards.
    missing = change([*full[:4], (days(14, 3, 0.0), {})], min_runs=3, min_days=3)
    assert (missing.verdict, missing.reason, missing.low) == ("no_verdict", "too_few_answers", None)
    assert missing.difference == 0.5                      # what could be read is still reported
    # Enough answers, but all of them made on two days.
    two_days = change([(days(2, 9, 0.0), days(7, 3, 0.5))] * 5, min_runs=3, min_days=3)
    assert (two_days.verdict, two_days.reason) == ("no_verdict", "too_few_days")
    few = change(full[:3], min_runs=3, min_days=3)
    assert (few.verdict, few.reason) == ("no_verdict", "too_few_questions") and few.low is not None
    # A fall is told apart from no change.
    assert change([(days(14, 3, 0.5), days(7, 3, 0.0))] * 5, min_runs=3, min_days=3).verdict == "not_supported"
    assert change([(days(14, 3, 0.2), days(7, 3, 0.2))] * 5, min_runs=3, min_days=3).verdict == "inconclusive"
