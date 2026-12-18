from benchmarks.adaptive import (
    Features,
    Limits,
    Outcome,
    decide,
    eligible,
    fit,
    paired_interval,
    partition,
    score,
)


def cases():
    return [
        (
            Features(f"{i:04}", "sst2", 20),
            {
                "small": Outcome(True, True, True, 2, 35),
                "large": Outcome(False, True, True, 2, 40),
            },
        )
        for i in range(100)
    ]


def test_disjoint_and_order_independent():
    rows = cases()
    train, test = partition(rows)
    assert (train, test) == partition(rows[::-1])
    assert len(train) == 60 and len(test) == 40
    assert not {f.digest for f, _ in train} & {f.digest for f, _ in test}
    cutoff, routes = fit(train, Limits())
    assert cutoff == 20 and routes["sst2"] == "small" and routes["addition"] is None
    features = [f for f, _ in test]
    before = decide(features, cutoff, routes)
    for _, o in test:
        o["small"] = Outcome(False, False, False, 0, 100)
    assert before == decide(features, *fit(train, Limits()))
    assert paired_interval(test, before["constrained"]) == [-100, -100]


def test_rejected_when_evidence_or_budget_inadequate():
    train, test = partition(cases())
    assert not eligible([], Limits())
    for limits in (
        Limits(budget=0),
        Limits(min_samples=61),
        Limits(latency_ms=34),
        Limits(reliability=1),
        Limits(quality=1),
    ):
        cutoff, routes = fit(train, limits)
        plan = decide([f for f, _ in test], cutoff, routes)
        for key in ("matched", "constrained"):
            s = score(plan[key], [o for _, o in test])
            assert s["admitted"] == s["simulated_units"] == 0
            assert s["delta_pp"] == -100 and s["p95_ms"] is None


def test_matched_control_preserves_spend_and_coverage():
    features = [
        Features(str(i), t, 40)
        for i, t in enumerate(["sst2", "addition", "gsm8k"] * 10)
    ]
    plans = decide(features, 40, {"sst2": "small", "addition": "large"})
    assert plans["matched"] != plans["constrained"]
    for k in ("matched", "constrained"):
        assert plans[k].count("small") == plans[k].count("large") == 10
        assert plans[k][2::3] == [None] * 10
    assert plans["uniform"].count("small") == 15
