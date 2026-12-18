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
