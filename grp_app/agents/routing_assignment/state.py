"""Checkpointable Routing assignment investigation progress."""

from typing import TypedDict


class State(TypedDict, total=False):
    binding: str
    messages: list[dict]
    calls: int
    tool_calls_used: int
    corrections: int
    force_final: bool
    pending: list[dict]
    output: dict | None
    observed: dict[str, list[int]]
    usage: list[dict]
    finding: dict
    metadata: dict
