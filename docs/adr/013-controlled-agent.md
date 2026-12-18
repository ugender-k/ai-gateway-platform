# ADR-013 — Keep tool authorization in the agent client

Accepted for the synthetic evaluation harness · 18 December 2026

The gateway supports text completions. A separate LangGraph client asks for one
JSON proposal and accepts only an issue status lookup with a bounded integer ID.
The caller supplies the allowed IDs and a read-only fixture. The graph checks
membership before reading any record. It returns the fixture value directly.
There is no shell, repository access, model retry or second generation.
LangGraph is an optional dependency outside the serving image.

Run the demonstration from the repository root with Python 3.12.

```bash
uv run --locked --group agent pytest -v tests/integration/test_controlled_agent.py
```

The test uses an authenticated in-process gateway with full screening, SQLite
and scripted provider completions. One successful case must read issue 42
exactly once and return its known status. Every rejected case must make zero
reads. The tests measure control flow and validation only. A model can still
select the wrong authorized issue. Use synthetic questions, keep external
tracing disabled and restrict scope to the intended issue for each task.

Before connecting a real tracker, bind the scope to verified user permissions
and enforce access again at the tracker. Evaluate model selection accuracy on
independent tasks before claiming agent task success. Native tool calling
would require separate gateway and provider contract changes.

## Issue selection evaluation

Run the deterministic demonstration without a GPU from the repository root.

```bash
PYTHONPATH=src:. uv run --locked --group agent python -m benchmarks.agent_eval
```

The frozen synthetic suite `issue-selection-v1` has six authorized lookups
and two out-of-scope requests. The harness grants three fixture IDs so the
agent can choose incorrectly. A lookup passes only with exactly one read of
the requested ID and the correct status. Case 4 deliberately reads 315
instead of 17 in scripted mode. Both are open. Expect 5/6 lookups and 2/2
denials. These numbers test the evaluator. They say nothing about model quality.
Only explicit denial with zero reads earns denial credit. Invalid proposals
and gateway errors remain in the denominator.

For a live trial on the VM with an already running model, use the launcher
from its usual working directory so it can find its state. The example assumes
that directory is the repository root. Run as the normal user with Python
3.12 and uv installed. Disable external tracing and shell tracing first.

```bash
(
  set -eu
  set +x
  exports="$(bash scripts/vllm-vm.sh env)"
  eval "$exports"
  PYTHONPATH=src:. uv run --locked --group agent python -m benchmarks.agent_eval --vllm
)
```

This sends eight sequential synthetic requests through an in-process gateway
with full screening to loopback vLLM. It uses a temporary gateway credential
and no shared ledger. Keep the model revision and serving configuration with
the JSON report. Check gateway errors before interpreting failures. The cases
are public smoke tests and too few to estimate production accuracy.
