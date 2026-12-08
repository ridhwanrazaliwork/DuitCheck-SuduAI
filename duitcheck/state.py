"""Graph state and the planner's structured-output schema."""

from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field

Intent = Literal[
    "rate_lookup",
    "cost_projection",
    "trend",
    "comparison",
    "affordability",
    "composition",
    "unknown",
]


class DuitState(TypedDict, total=False):
    # conversation (append-only, so the graph keeps history across turns)
    messages: Annotated[list, add_messages]

    # planner output
    question: str
    intent: str
    understanding: str
    plan: list[str]
    tool_calls: list[dict[str, Any]]
    needs_calc: bool
    params: dict[str, Any]

    # execution
    tool_results: list[dict[str, Any]]
    computation: dict[str, Any] | None
    errors: list[str]
    last_errors: list[str]
    retry_count: int

    # reply
    answer: str
    sources: list[dict[str, Any]]
    turn: int


class ToolCall(BaseModel):
    """A data tool the planner wants to run."""

    name: Literal["get_bnm_dataset", "get_prices", "explain_concept", "read_source"]
    args: dict[str, Any] = Field(default_factory=dict)


class PlannerOutput(BaseModel):
    """What the planner must return (structured output, not free text)."""

    intent: Intent = Field(description="the kind of finance question")
    understanding: str = Field(description="one sentence restating the question")
    tool_calls: list[ToolCall] = Field(default_factory=list, description="data tools to run")
    needs_calc: bool = Field(default=False, description="true if a deterministic calculation is needed")
    params: dict[str, Any] = Field(
        default_factory=dict,
        description="numbers extracted from the question, e.g. principal, years, window_years, spread_pct",
    )
    steps: list[str] = Field(default_factory=list, description="3-5 short plan steps shown to the user")
