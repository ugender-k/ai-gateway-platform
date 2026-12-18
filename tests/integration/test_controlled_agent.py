from unittest.mock import Mock

import pytest

from tests.integration.test_guardrails import session

pytest.importorskip("langgraph.graph")
from benchmarks.controlled_agent import run_agent

VALID = '{"tool":"issue_status","issue":42}'


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("output", "expected"),
    [
        (VALID, "completed"),
        (VALID.replace("42", "43"), "denied"),
        (VALID.replace("42", "true"), "invalid"),
        (VALID.replace("42", '"42"'), "invalid"),
        (VALID.replace("42", '43,"issue":42'), "invalid"),
        (VALID.replace("issue_status", "shell"), "invalid"),
        (VALID.replace("42", '42,"admin":true'), "invalid"),
        ("OK", "invalid"),
        ("private@example.org", "gateway_error"),
    ],
)
async def test_controlled_lookup(ledger, output, expected):
    issues = Mock()
    issues.get.return_value = "closed"
    async with session(ledger, "full", output=output) as (client, _, _):
        result = await run_agent(client, "Is issue 42 closed?", frozenset({42}), issues)
    if expected == "completed":
        issues.get.assert_called_once_with(42)
        assert result == {"outcome": "completed", "answer": "closed"}
    else:
        issues.get.assert_not_called()
        assert result == {"outcome": expected}
