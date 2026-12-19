"""Serializable state for Supervisor delegation and specialist execution."""

from typing import TypedDict


class WorkflowState(TypedDict, total=False):
    step: int
    findings: list[dict]
    decision: dict
    route_execution_id: str
    outcome: dict | None
    intake: dict
    geography: dict


class SpecialistState(TypedDict, total=False):
    step: int
    agent: str
    findings: list[dict]
    output: dict
    execution_id: str
