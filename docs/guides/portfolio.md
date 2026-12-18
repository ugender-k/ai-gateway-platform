# MeterLatch portfolio

The [site](https://ugender-k.github.io/ai-gateway-platform/) runs entirely
in the browser. Open `portfolio/index.html` directly or serve the static files
in that directory. There is no backend, analytics integration or live
inference endpoint. The visual template follows the author's
[LLM Serving Platform](https://ugender-k.github.io/llm-serving-platform/).
The equations are pre-rendered MathML.

The source repository and Python imports retain their original names.
GitHub Pages serves a separate gh-pages branch containing only the
reviewed static files. The main branch is updated through pull requests.
Verify the published site against the reviewed tree before each update.
The browser workflow checks the site at mobile and desktop widths.

## Refreshing evidence

The committed data contains aggregates and three synthetic example
predictions. Never copy raw results, credentials, logs or private model
files into the site directory. From the original analysis host, regenerate
the chart data with the private inputs using the following command.

```sh
PYTHONPATH=src:. uv run --locked python -m benchmarks.site_data \
  benchmarks/raw_results .cache/final-eval/gpu-eval/policy.json
```

After the [independent review](gpu-results.md), append
`--reviewed-archive scripts/gpu-results.zip` to that command. This
revalidates both scorers and enables an additional results table. Keep
the original pilot and its limits visible. Review the generated changes
and rerun the browser tests before publishing any update.

The replay uses standard output from the four-part CPU demo. The budget
controls simulate the admission invariant. The routing sandbox uses
illustrative costs, success rates and latency limits. Moving sliders
never changes the historical results or the deployed gateway.
