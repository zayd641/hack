from __future__ import annotations

from datetime import date, datetime, timezone
from enum import Enum
from typing import Any, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class SessionStatus(str, Enum):
    DRAFT = "draft"
    EXTRACTING = "extracting"
    CHECKPOINT_1 = "checkpoint_1"
    ANALYSING = "analysing"
    CHECKPOINT_2 = "checkpoint_2"
    COMPLETED = "completed"
    FAILED = "failed"
    DELETED = "deleted"


class ExtractionStatus(str, Enum):
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    DUPLICATE = "duplicate"
    BLOCKED = "blocked"
    OVERSIZED = "oversized"


class EvidenceRelationship(str, Enum):
    SUPPORTING = "supporting"
    CONTRADICTING = "contradicting"
    CONTEXTUAL = "contextual"


class EvidenceStatus(str, Enum):
    SUPPORTING_ONLY = "supporting_only"
    CONTRADICTING_ONLY = "contradicting_only"
    CONFLICTING = "conflicting"
    INSUFFICIENT = "insufficient"
    MISSING = "missing"


class AssumptionCategory(str, Enum):
    CUSTOMER = "customer"
    PROBLEM = "problem"
    BEHAVIOUR = "behaviour"
    ALTERNATIVE = "alternative"
    CHANNEL = "channel"
    BUYER = "buyer"
    WILLINGNESS_TO_PAY = "willingness_to_pay"
    FEASIBILITY = "feasibility"
    OTHER = "other"


class FounderDecision(str, Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    EDITED = "edited"
    MERGED = "merged"
    REJECTED = "rejected"


class Source(BaseModel):
    model_config = ConfigDict(use_enum_values=True)
    source_id: UUID = Field(default_factory=uuid4)
    session_id: UUID
    url: str
    canonical_url: str
    source_type: str = "other"
    publisher: Optional[str] = None
    primary_or_secondary: str = "unknown"
    potential_commercial_interest: str = "unknown"
    geographic_relevance: str = "unknown"
    publication_date: Optional[date] = None
    retrieval_date: datetime = Field(default_factory=now_utc)
    population_or_sample: Optional[str] = None
    promotional_or_empirical: str = "unknown"
    known_limitations: str = ""
    page_title: Optional[str] = None
    extraction_status: ExtractionStatus = ExtractionStatus.FAILED
    http_status: Optional[int] = None
    content_hash: Optional[str] = None
    extracted_content: Optional[str] = None
    content_length: Optional[int] = None
    failure_code: Optional[str] = None
    failure_message: Optional[str] = None
    user_relevance_flag: str = "unreviewed"


class Evidence(BaseModel):
    model_config = ConfigDict(use_enum_values=True)
    evidence_id: UUID = Field(default_factory=uuid4)
    session_id: UUID
    source_id: UUID
    exact_excerpt: str
    related_business_claim: str
    relationship: EvidenceRelationship
    relevance_explanation: str
    limitations: str = ""
    observation_or_inference: str = "observation"
    extraction_method: str = "fixture"
    validation_status: str = "pending"


class Assumption(BaseModel):
    model_config = ConfigDict(use_enum_values=True)
    assumption_id: UUID = Field(default_factory=uuid4)
    session_id: UUID
    category: AssumptionCategory
    statement: str
    why_it_matters: str
    supporting_evidence_ids: list[UUID] = Field(default_factory=list)
    contradicting_evidence_ids: list[UUID] = Field(default_factory=list)
    missing_evidence: str = ""
    uncertainty: int = Field(default=3, ge=1, le=3)
    impact: int = Field(default=3, ge=1, le=3)
    evidence_status: EvidenceStatus = EvidenceStatus.MISSING
    risk_score: Optional[int] = None
    founder_decision: FounderDecision = FounderDecision.PENDING
    founder_edit: Optional[str] = None
    version: int = 1


class Finding(BaseModel):
    model_config = ConfigDict(use_enum_values=True)
    finding_id: UUID = Field(default_factory=uuid4)
    session_id: UUID
    assumption_id: Optional[UUID] = None
    finding_type: str
    statement: str
    evidence_ids: list[UUID] = Field(default_factory=list)
    reasoning_note: str = ""
    severity: str = "medium"
    status: str = "proposed"
    semantic_support_label: str = "unreviewed"


class AdversarialAnalysis(BaseModel):
    model_config = ConfigDict(use_enum_values=True)
    analysis_id: UUID = Field(default_factory=uuid4)
    session_id: UUID
    assumption_id: UUID
    strongest_counterargument: str
    alternative_explanation: str
    potential_biases: list[str] = Field(default_factory=list)
    falsifying_evidence: str
    missing_information: str
    practical_experiment: str
    evidence_ids: list[UUID] = Field(default_factory=list)
    support_status: str = "hypothetical"
    founder_annotation: str = ""
    founder_assessment: str = "pending"


class Experiment(BaseModel):
    model_config = ConfigDict(use_enum_values=True)
    experiment_id: UUID = Field(default_factory=uuid4)
    session_id: UUID
    target_assumption_id: UUID
    proposed_activity: str
    objective: str = ""
    target_participant: str
    recruitment_approach: str = ""
    execution_steps: list[str] = Field(default_factory=list)
    validation_question: str
    success_signal: str
    failure_signal: str
    estimated_effort_minutes: int = Field(ge=1)
    potential_biases: list[str] = Field(default_factory=list)
    result_implication: str = ""
    ethical_or_privacy_notes: str = "Use synthetic or consented participants."
    human_approval_status: str = "proposed"
    founder_edit: Optional[str] = None


class Session(BaseModel):
    model_config = ConfigDict(use_enum_values=True)
    session_id: UUID = Field(default_factory=uuid4)
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)
    status: SessionStatus = SessionStatus.DRAFT
    idea: str
    target_customer: str
    decision_to_validate: str
    market_context: str = ""
    source_limit: int = Field(default=6, ge=1, le=6)
    mode: str = "fixture"
    model_provider: str = "fixture"
    model_name: str = "fixture-provider"
    model_plan: str = "no-live-inference"
    schema_version: str = "1.1"


class CheckpointEvent(BaseModel):
    event_id: UUID = Field(default_factory=uuid4)
    session_id: UUID
    checkpoint: str
    item_id: UUID
    action: str
    before_value: dict[str, Any] = Field(default_factory=dict)
    after_value: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=now_utc)
