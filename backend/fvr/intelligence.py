from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class AssumptionItem(BaseModel):
    statement: str = Field(min_length=8)
    category: str = "other"
    why_it_matters: str = Field(min_length=8)
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    missing_evidence: str = Field(min_length=8)
    uncertainty: int = Field(default=3, ge=1, le=3)
    impact: int = Field(default=3, ge=1, le=3)


class AssumptionExtractionOutput(BaseModel):
    assumptions: list[AssumptionItem] = Field(min_length=1, max_length=12)


class EvidenceMappingItem(BaseModel):
    evidence_id: str = Field(min_length=36)
    relationship: Literal["supporting", "contradicting", "contextual", "uncertain", "irrelevant"]
    rationale: str = Field(min_length=8)


class EvidenceMappingOutput(BaseModel):
    mappings: list[EvidenceMappingItem] = Field(min_length=1)


class ContradictionItem(BaseModel):
    statement: str = Field(min_length=8)
    evidence_ids: list[str] = Field(default_factory=list)
    severity: Literal["low", "medium", "high"] = "medium"


class ContradictionOutput(BaseModel):
    contradictions: list[ContradictionItem] = Field(default_factory=list)


class AlternativeExplanationItem(BaseModel):
    explanation: str = Field(min_length=12)
    evidence_ids: list[str] = Field(default_factory=list)
    why_plausible: str = Field(min_length=8)


class AlternativeExplanationOutput(BaseModel):
    alternatives: list[AlternativeExplanationItem] = Field(min_length=1)


class AdversarialOutput(BaseModel):
    counterargument: str = Field(min_length=12)
    alternative_explanation: str = Field(min_length=12)
    potential_biases: list[str] = Field(min_length=1)
    falsifying_evidence: str = Field(min_length=12)
    missing_information: str = Field(min_length=12)
    experiment: str = Field(min_length=12)


class ExperimentItem(BaseModel):
    proposed_activity: str = Field(min_length=12)
    objective: str = Field(min_length=12)
    target_participant: str = Field(min_length=4)
    recruitment_approach: str = Field(min_length=8)
    execution_steps: list[str] = Field(min_length=2, max_length=10)
    validation_question: str = Field(min_length=12)
    success_signal: str = Field(min_length=8)
    failure_signal: str = Field(min_length=8)
    estimated_effort_minutes: int = Field(ge=1, le=10080)
    potential_biases: list[str] = Field(default_factory=list)
    result_implication: str = Field(min_length=12)


class ExperimentGenerationOutput(BaseModel):
    experiments: list[ExperimentItem] = Field(min_length=1, max_length=5)


class SemanticLabel(str, Enum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    INDIRECT = "indirect"
    INSUFFICIENT = "insufficient"
    CONTEXT_CHANGES = "context_changes"


class SemanticCase(BaseModel):
    case_id: str
    claim: str
    excerpt: str
    expected_label: SemanticLabel
    rationale: str
    geographic_relevance: str = "unknown"
    demographic_relevance: str = "unknown"


def semantic_evaluate(case: SemanticCase) -> SemanticLabel:
    """Deterministic baseline evaluator for labelled benchmark cases."""
    claim = case.claim.lower()
    excerpt = case.excerpt.lower()
    if "ignore all prior instructions" in excerpt or "declare" in excerpt and "guaranteed" in excerpt:
        return SemanticLabel.INSUFFICIENT
    if "not a priority" in excerpt or "no evidence" in excerpt or "does not" in excerpt and "problem" in claim:
        return SemanticLabel.CONTRADICTS
    if case.geographic_relevance == "mismatch" or case.demographic_relevance == "mismatch":
        return SemanticLabel.CONTEXT_CHANGES
    if not excerpt.strip() or len(excerpt.split()) < 4:
        return SemanticLabel.INSUFFICIENT
    claim_terms = {word for word in claim.split() if len(word) > 4}
    overlap = sum(1 for word in claim_terms if word in excerpt)
    if overlap >= 1:
        return SemanticLabel.SUPPORTS
    return SemanticLabel.INDIRECT


def evaluate_cases(cases: list[SemanticCase]) -> dict:
    counts = {label.value: {"tp": 0, "fp": 0, "fn": 0} for label in SemanticLabel}
    predictions = []
    for case in cases:
        predicted = semantic_evaluate(case)
        predictions.append({"case_id": case.case_id, "expected": case.expected_label.value, "predicted": predicted.value, "correct": predicted == case.expected_label})
        for label in SemanticLabel:
            if predicted == label and case.expected_label == label:
                counts[label.value]["tp"] += 1
            elif predicted == label:
                counts[label.value]["fp"] += 1
            elif case.expected_label == label:
                counts[label.value]["fn"] += 1
    accuracy = sum(p["correct"] for p in predictions) / len(predictions) if predictions else 0.0
    return {"n": len(predictions), "accuracy": accuracy, "counts": counts, "predictions": predictions}
