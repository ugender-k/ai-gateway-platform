"""Compare matched scheduler controls and screen observed load points offline."""

import argparse
import json
import math
import zipfile
from pathlib import Path

from benchmarks.capacity import SIZES, audit, check


def candidate(cells, target_ms):
    """Fastest tested point passing every trial's first-content constraint."""
    check(math.isfinite(target_ms) and target_ms > 0, "invalid latency target")
    passing = [c for c in cells if c["worst_trial_p95_ms"] <= target_ms]
    return max(passing, key=lambda c: (c["min_tps"], -c["workers"]), default=None)


def compare(paths, targets):
    models = {size: {} for size in SIZES}
    fingerprints = {}
    hashes = {}
    for slots, path in zip((16, 32), paths, strict=True):
        data = audit(path)
        check(data["protocol"] == f"queue{slots}-v1", "wrong archive order")
        hashes[str(slots)] = data["sha256"]
        with zipfile.ZipFile(path) as archive:
            for size in SIZES:
                run = json.loads(archive.read(size + ".json"))
                meta = run["meta"].copy()
                del meta["version"]
                meta["serving"] = meta["serving"].replace(f";seqs={slots};", ";seqs=*;")
                check(
                    meta == fingerprints.setdefault(size, meta),
                    "profile changed across slot settings",
                )
                cells = []
                for item in data["models"][size]["conditions"]:
                    workers = item["workers"]
                    trials = [w for w in run["windows"] if w["workers"] == workers]
                    # Nearest-rank P95 is observation 92 out of 96.
                    tails = [
                        sorted(row["ttft_ms"] for row in w["rows"])[91] for w in trials
                    ]
                    m = item["median"]
                    cells.append(
                        {
                            "workers": workers,
                            "median_tps": m["tokens_per_second"],
                            "min_tps": min(item["trial_rates"]),
                            "median_p95_ms": m["p95_ttft_ms"],
                            "worst_trial_p95_ms": max(tails),
                            "median_queue_ms": m["mean_queue_ms"],
                            "peak_running": m["peak_running"],
                            "peak_waiting": m["peak_waiting"],
                            "trial_rates": item["trial_rates"],
                            "trial_p95_ms": tails,
                        }
                    )
                models[size][str(slots)] = {
                    "observations": cells,
                    "screened_workers": {
                        str(t): selected["workers"]
                        if (selected := candidate(cells, t))
                        else None
                        for t in targets
                    },
                }
    return {"archives": hashes, "models": models}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs=2, type=Path)
    parser.add_argument("--targets-ms", nargs="+", type=float, default=[100, 150, 200])
    args = parser.parse_args()
    print(json.dumps(compare(args.paths, args.targets_ms), indent=2))
