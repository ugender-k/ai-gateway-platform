"""One gateway proposal and at most one authorized fixture lookup."""

import json
from typing import Literal, Protocol, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field


class IssueReader(Protocol):
    def get(self, key: int, /) -> str | None: ...


class Lookup(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    tool: Literal["issue_status"]
    issue: int = Field(gt=0, le=999999)


class State(TypedDict, total=False):
    question: str
    outcome: Literal["invalid", "denied", "completed", "gateway_error"]
    proposal: Lookup
    answer: str


def unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate field")
    return fields


async def run_agent(
    client: httpx.AsyncClient,
    question: str,
    allowed: frozenset[int],
    issues: IssueReader,
) -> State:
    """Caller supplies an authenticated gateway client and trusted access scope."""

    async def propose(state: State) -> State:
        try:
            response = await client.post(
                "/v1/chat/completions",
                json={
                    "model": "gateway-default",
                    "messages": [
                        {
                            "role": "system",
                            "content": 'Return only JSON like {"tool":"issue_status","issue":42} for the requested issue.',
                        },
                        {"role": "user", "content": state["question"]},
                    ],
                    "temperature": 0,
                    "max_tokens": 64,
                },
                timeout=10,
            )
            response.raise_for_status()
            choice = response.json()["choices"][0]
            content = choice["message"]["content"]
            if (
                choice["finish_reason"] != "stop"
                or not isinstance(content, str)
                or len(content) > 512
            ):
                return {"outcome": "invalid"}
            proposal = Lookup.model_validate(
                json.loads(content, object_pairs_hook=unique_fields)
            )
        except httpx.HTTPError:
            return {"outcome": "gateway_error"}
        except (ValueError, KeyError, IndexError, TypeError, RecursionError):
            return {"outcome": "invalid"}
        if proposal.issue not in allowed:
            return {"outcome": "denied"}
        return {"proposal": proposal}

    def lookup(state: State) -> State:
        answer = issues.get(state["proposal"].issue)
        if answer is None:
            return {"outcome": "denied"}
        return {"outcome": "completed", "answer": answer}

    graph = StateGraph(State)
    graph.add_node("propose", propose)
    graph.add_node("lookup", lookup)
    graph.add_edge(START, "propose")
    graph.add_conditional_edges(
        "propose",
        lambda state: "lookup" if "proposal" in state else END,
        ["lookup", END],
    )
    graph.add_edge("lookup", END)
    result = await graph.compile().ainvoke({"question": question})
    public: State = {"outcome": result["outcome"]}
    if "answer" in result:
        public["answer"] = result["answer"]
    return public
