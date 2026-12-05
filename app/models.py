from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def _uuid() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- #
# Enums
# --------------------------------------------------------------------------- #
class CompanyRole(str, enum.Enum):
    baseline = "baseline"
    competitor = "competitor"


class RunStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"


class SpanType(str, enum.Enum):
    llm = "llm"
    tool = "tool"
    subagent = "subagent"
    hook = "hook"
    run = "run"


class FindingType(str, enum.Enum):
    overlap = "overlap"
    whitespace = "whitespace"
    position = "position"


class MemoryKind(str, enum.Enum):
    capability_profile = "capability_profile"
    competitor_dossier = "competitor_dossier"
    research_note = "research_note"
    fact = "fact"


# --------------------------------------------------------------------------- #
# Core domain
# --------------------------------------------------------------------------- #
class Company(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    name: str = Field(index=True)
    role: CompanyRole = Field(default=CompanyRole.competitor)
    domain: str | None = None
    created_at: datetime = Field(default_factory=_now)


class CapabilityProfile(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    company_id: str = Field(index=True, foreign_key="company.id")
    summary: str | None = None
    source_text_hash: str | None = None
    created_at: datetime = Field(default_factory=_now)


class Capability(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    profile_id: str = Field(index=True, foreign_key="capabilityprofile.id")
    category: str
    name: str
    description: str | None = None
    maturity: str | None = None  # e.g. "emerging" | "established" | "leading"


class Source(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    run_id: str | None = Field(default=None, index=True, foreign_key="run.id")
    url: str
    title: str | None = None
    content_hash: str | None = None
    fetched_at: datetime = Field(default_factory=_now)


class Run(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    baseline_company_id: str = Field(index=True, foreign_key="company.id")
    competitor_names: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    status: RunStatus = Field(default=RunStatus.pending, index=True)
    error: str | None = None
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    latency_ms: int | None = None
    created_at: datetime = Field(default_factory=_now)
    completed_at: datetime | None = None


class Span(SQLModel, table=True):
    """A node in the trace tree for a run (mirrors the Agent SDK message stream
    and guardrail hook events)."""

    id: str = Field(default_factory=_uuid, primary_key=True)
    run_id: str = Field(index=True, foreign_key="run.id")
    parent_id: str | None = Field(default=None, index=True)
    type: SpanType = Field(default=SpanType.tool)
    name: str
    status: str = "ok"  # ok | error | blocked
    input_summary: str | None = None
    output_summary: str | None = None
    tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int | None = None
    started_at: datetime = Field(default_factory=_now)
    ended_at: datetime | None = None


class Finding(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    run_id: str = Field(index=True, foreign_key="run.id")
    type: FindingType
    competitor: str | None = None
    statement: str
    evidence: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    confidence: float = 0.5


class NewsSignal(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    run_id: str = Field(index=True, foreign_key="run.id")
    competitor: str | None = None
    headline: str
    url: str | None = None
    published: str | None = None  # free-form date string as reported by the source
    roadmap_impact: str | None = None


class Report(SQLModel, table=True):
    """The final written comparison report for a run (markdown)."""

    id: str = Field(default_factory=_uuid, primary_key=True)
    run_id: str = Field(index=True, foreign_key="run.id")
    markdown: str = ""
    created_at: datetime = Field(default_factory=_now)


class MemoryItem(SQLModel, table=True):
    """Relational side of the vector store: one row per stored memory, keyed by
    the embedding id held in Chroma."""

    id: str = Field(default_factory=_uuid, primary_key=True)
    kind: MemoryKind = Field(default=MemoryKind.fact, index=True)
    key: str = Field(index=True)
    text: str
    meta: dict = Field(default_factory=dict, sa_column=Column(JSON))
    embedding_id: str | None = None
    created_at: datetime = Field(default_factory=_now)


class GuardrailEvent(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    run_id: str = Field(index=True, foreign_key="run.id")
    check: str
    stage: str  # input | tool | output
    passed: bool = True
    detail: str | None = None
    created_at: datetime = Field(default_factory=_now)


# --------------------------------------------------------------------------- #
# Evaluation
# --------------------------------------------------------------------------- #
class EvalRun(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    dataset: str = Field(index=True)
    label: str | None = None
    created_at: datetime = Field(default_factory=_now)


class EvalResult(SQLModel, table=True):
    id: str = Field(default_factory=_uuid, primary_key=True)
    eval_run_id: str = Field(index=True, foreign_key="evalrun.id")
    case_id: str
    metric: str
    score: float
    passed: bool = True
    detail: dict = Field(default_factory=dict, sa_column=Column(JSON))
