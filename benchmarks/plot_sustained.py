"""Render aggregate trial percentiles from private paired observations."""

import json
import sys
from pathlib import Path

from benchmarks.sustained import percentile, summarize


def render(path):
    summarize(path)
    with path.open() as source:
        meta = json.loads(next(source))
        pairs = {
            (t, i, arm): elapsed
            for row in map(json.loads, source)
            if isinstance(row, list)
            for t, i, arm, status, _, elapsed in [row]
            if status == "200" and i >= 0
        }
    if (meta["trials"], meta["rate"], meta["seconds"]) != (5, 40, 300) or len(
        pairs
    ) != 120000:
        raise ValueError("Expected five complete 40/s paired trials")
    svg = [
        """<svg xmlns="http://www.w3.org/2000/svg" width="840" height="318" viewBox="0 0 840 318" role="img" aria-labelledby="title desc">
<title id="title">P95 of paired latency differences by trial</title>
<desc id="desc">Gateway minus direct mock elapsed time in milliseconds. 12,000 pairs per trial.</desc>
<rect width="840" height="318" rx="14" fill="#102737"/>
<g font-family="system-ui,sans-serif" fill="#e2eef4" font-size="16">
<text x="32" y="40" font-size="22" font-weight="bold">Gateway minus direct mock · paired P95</text>
<text x="32" y="69" fill="#a9c2cf">40 requests/s per path · 12,000 pairs per trial · milliseconds</text>"""
    ]
    for i in range(5):
        x = 130 + 145 * i
        svg.append(
            f'<path d="M{x} 90v177" stroke="#385062"/><text x="{x}" y="294" text-anchor="middle">{i}</text>'
        )
    for t in range(5):
        v = percentile(
            [pairs[t, i, "gateway"] - pairs[t, i, "direct"] for i in range(12000)]
        )
        if not 0 <= v <= 4:
            raise ValueError("Trial falls outside the figure scale")
        y = 100 + t * 35
        svg.append(
            f'<text x="32" y="{y + 15}">Trial {t + 1}</text><rect x="130" y="{y}" width="{145 * v:.2f}" height="19" rx="4" fill="#71d9b5"/><text x="{142 + 145 * v:.2f}" y="{y + 15}">{v:.3f}</text>'
        )
    return "\n".join(svg + ["</g></svg>"])


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(render(Path(sys.argv[1])))
