import pytest

from benchmarks.adaptive import Features, Outcome
from benchmarks.analyze import TASKS
from benchmarks.predictive import (
    MARGIN,
    VERSION,
    calibration,
    choose_floor,
    fit,
    frozen_replay,
    logistic,
    measure,
    predict,
    route,
    split,
    vector,
)


def fixture():
    records = []
    features = {}
    for task in TASKS:
        for i in range(60):
            f = Features(f"{task}-{i:02}", task, 10)
            features[f.digest] = vector("yes or no" if i % 2 else "100 + 1?")
            good = bool(i % 2)
            records.append(
                (f, {k: Outcome(good, good, True, 2, 30) for k in ("small", "large")})
            )
    return records, features


def test_heldout_labels_never_enter_fit():
    records, features = fixture()
    training, cal, dev, test = split(records)
    assert [len(group) for group in (training, cal, dev, test)] == [96, 24, 24, 96]
    assert (
        len({f.digest for group in (training, cal, dev, test) for f, _ in group}) == 240
    )
    models = fit(training, cal, features)
    floor = choose_floor(dev, models, features)
    before = measure(test, features, models, floor)
    for _, labels in test:
        labels["small"] = Outcome(False, False, True, 2, 30)
    assert fit(training, cal, features) == models
    assert choose_floor(dev, models, features) == floor
    after = measure(test, features, models, floor)
    assert (
        before["scores"]["predictive"]["small"]
        == after["scores"]["predictive"]["small"]
        > 0
    )
    assert (
        before["scores"]["predictive"]["normalized"]
        > after["scores"]["predictive"]["normalized"]
    )
    assert (
        after["scores"]["predictive"]["simulated_units"]
        == after["scores"]["matched"]["simulated_units"]
    )


def test_frozen_policy_rejects_reuse():
    records, features = fixture()
    training, cal, dev, test = split(records)
    policy = {
        "version": VERSION,
        "margin": MARGIN,
        "floor": 0.9,
        "models": fit(training, cal, features),
        "excluded": [f.digest for f, _ in training + cal + dev],
    }
    with pytest.raises(ValueError, match="reused"):
        frozen_replay(records, features, policy)
    assert frozen_replay(test, features, policy)["evaluation_n"] == 96


def test_uncertainty_and_permission_gate():
    high = {"small": 0.94, "large": 0.95}
    assert route(high, 0.9) == "small"
    assert route(high, None) == "large"
    assert route(high, 0.9, ("large",)) == "large"
    assert route({"small": 0.91, "large": 0.97}, 0.9) == "large"
    assert route(high, 0.95, ("small",)) is None
    assert route(high, 0.9, ()) is None


def test_metrics_and_coefficients():
    assert calibration([0, 1], [0, 1])["ece"] == 0
    assert calibration([0.5, 0.5], [0, 1])["brier"] == 0.25
    with pytest.raises(ValueError):
        calibration([float("nan")], [True])
    with pytest.raises(ValueError):
        logistic([], [])
    m = {"weights": [0, 1], "scaling": [0, 1]}
    assert predict(m, [1, 10000]) > predict(m, [1, -10000])
