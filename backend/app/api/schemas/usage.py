from datetime import date

from pydantic import BaseModel, Field

from app.api.schemas.auth import AuditEvent


class Durations(BaseModel):
    """Answer times, by nearest rank."""

    count: int
    median_ms: float
    p90_ms: float
    slowest_ms: float


class UsageDay(BaseModel):
    """One local day with at least one chat turn."""

    day: date
    turns: int
    answered: int
    # Failed with an error, or refused because every agent asked for
    # was outside the user's role.
    problems: int
    agent_runs: dict[str, int] = Field(
        description="Turns that asked each agent that day, alone or with others."
    )


class AgentUsage(BaseModel):
    agent: str
    runs: int
    failed_runs: int
    time: Durations | None = Field(description="Times of the turns this agent answered alone.")


class MultiAgentUsage(BaseModel):
    turns: int
    time: Durations | None


class RoleUsage(BaseModel):
    role: str | None
    turns: int


class UsageSummary(BaseModel):
    """Every figure on the Usage screen, counted over the whole range."""

    start_date: date
    end_date: date
    time_zone: str
    turns: int
    answered: int
    failed: int
    refused: int
    no_agent: int = Field(description="Turns that ran no agent: clarifying questions, refusals.")
    time: Durations | None
    slowest: AuditEvent | None = Field(description="The slowest turn's chat event.")
    days: list[UsageDay]
    agents: list[AgentUsage]
    multi_agent: MultiAgentUsage
    roles: list[RoleUsage]
    helpful: int
    not_helpful: int
    denials: int
    injections: int
