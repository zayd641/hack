from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    idea: str = Field(min_length=1, max_length=2000)
    target_customer: str = Field(min_length=1, max_length=1000)
    decision_to_validate: str = Field(min_length=1, max_length=2000)
    market_context: str = Field(default="", max_length=4000)
    mode: Literal["fixture", "live"] = "fixture"


class ProjectPatch(BaseModel):
    idea: str | None = Field(default=None, min_length=1, max_length=2000)
    target_customer: str | None = Field(default=None, min_length=1, max_length=1000)
    decision_to_validate: str | None = Field(default=None, min_length=1, max_length=2000)
    market_context: str | None = Field(default=None, max_length=4000)


class PastedSourceCreate(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    text: str = Field(min_length=1, max_length=200_000)


class AnalysisStart(BaseModel):
    mode: Literal["fixture", "live"] = "fixture"


class AssumptionDecision(BaseModel):
    assumption_id: UUID
    action: Literal["accepted", "edited", "merged", "rejected"]
    founder_edit: str | None = None


class AssumptionDecisions(BaseModel):
    decisions: list[AssumptionDecision] = Field(min_length=1)


class ExperimentDecision(BaseModel):
    experiment_id: UUID
    action: Literal["approved", "rejected"]
    founder_edit: str | None = None


class ProjectResponse(BaseModel):
    project_id: UUID
    idea: str
    target_customer: str
    decision_to_validate: str
    market_context: str
    mode: str
    status: str
    updated_at: datetime


class SourceResponse(BaseModel):
    source_id: UUID
    title: str
    extraction_status: str
    limitations: str


class AssumptionResponse(BaseModel):
    assumption_id: UUID
    statement: str
    impact: int
    uncertainty: int
    risk_score: int | None
    evidence_status: str
    founder_decision: str


class EvidenceResponse(BaseModel):
    evidence_id: UUID
    source_id: UUID
    exact_excerpt: str
    related_business_claim: str
    relationship: str
    validation_status: str


class ExperimentResponse(BaseModel):
    experiment_id: UUID
    target_assumption_id: UUID
    proposed_activity: str
    success_signal: str
    failure_signal: str
    human_approval_status: str


class JobResponse(BaseModel):
    job_id: UUID
    project_id: UUID
    owner_id: str
    mode: str
    status: str
    progress: int
    stage: str = "queued"
    error_code: str | None = None
    result_reference: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)


class CheckpointResponse(BaseModel):
    project_id: UUID
    status: str
    audit_event_id: UUID


class DecisionBriefResponse(BaseModel):
    project_id: UUID
    content: str
    generated_at: datetime


class RedTeamEvidenceReference(BaseModel):
    evidence_id: UUID
    source_id: UUID
    exact_excerpt: str
    relationship: str
    validation_status: str
    source_title: str
    source_limitations: str


class RedTeamFindingResponse(BaseModel):
    finding_id: UUID
    assumption_id: UUID | None
    category: str
    statement: str
    reasoning_note: str
    severity: str
    status: str
    provenance: str
    semantic_support_label: str
    finding_origin: str
    evidence_basis: str
    assumption_relationship: str
    validation_status: str
    structural_validation_status: str
    evidence_ids: list[UUID]
    evidence_references: list[RedTeamEvidenceReference]
    limitations: list[str]


class AdversarialAnalysisResponse(BaseModel):
    analysis_id: UUID
    assumption_id: UUID
    strongest_counterargument: str
    alternative_explanation: str
    potential_biases: list[str]
    falsifying_evidence: str
    missing_information: str
    practical_experiment: str
    support_status: str
    provenance: str
    finding_origin: str
    evidence_basis: str
    assumption_relationship: str
    validation_status: str
    structural_validation_status: str
    evidence_ids: list[UUID]
    evidence_references: list[RedTeamEvidenceReference]
    limitations: list[str]


class ErrorResponse(BaseModel):
    code: str
    message: str
    request_id: str
    details: dict[str, Any] = Field(default_factory=dict)
