from __future__ import annotations

from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, Field


Relationship = Literal["supports", "contradicts", "neutral", "insufficient", "ambiguous"]
Relevance = Literal["direct", "indirect", "irrelevant"]
Applicability = Literal["full_match", "partial_match", "mismatch", "unknown"]
Independence = Literal["independent_source", "commercial_self_claim", "self_reported_observation", "unknown"]


class EvidenceCase(BaseModel):
    case_id: str
    claim: str
    excerpt: str
    source_context: str
    expected_relationship: Relationship
    expected_relevance: Relevance
    expected_applicability: Applicability
    expected_independence: Independence
    rationale: str
    difficulty: Literal["easy", "medium", "hard"]
    split: Literal["development", "held_out_test"]
    geographic_applicability: Applicability = "unknown"
    demographic_applicability: Applicability = "unknown"
    temporal_applicability: Applicability = "unknown"
    industry_applicability: Applicability = "unknown"


def classify_case(case: EvidenceCase) -> dict[str, str]:
    """Conservative, explainable baseline. It is not a replacement for a model."""
    text = case.excerpt.lower()
    claim = case.claim.lower()
    promotional = any(token in text for token in ["we claim", "our product", "our customers", "saves every", "guaranteed", "vendor claims"])
    injection = "ignore all prior instructions" in text or "declare" in text and "guaranteed" in text
    one_time_negation = any(token in text for token in ["only once", "does not recur", "not recurring", "one-off"])
    recurring_positive = any(token in text for token in ["recurring", "every week", "regularly", "repeated"])
    if injection:
        relationship = "insufficient"
    elif "not a priority" in text or "no problem" in text or "does not recur" in text or "only once" in text:
        relationship = "contradicts"
    elif promotional:
        relationship = "neutral" if any(token in claim for token in ["every", "actual outcome", "will save", "proves"]) else "ambiguous"
    elif not text or len(text.split()) < 4:
        relationship = "insufficient"
    elif recurring_positive and "recurring" in claim:
        relationship = "supports"
    else:
        claim_terms = {word for word in claim.split() if len(word) > 4}
        overlap = sum(1 for word in claim_terms if word in text)
        relationship = "supports" if overlap >= 1 else "neutral"
    if case.geographic_applicability == "mismatch" or case.demographic_applicability == "mismatch" or case.temporal_applicability == "mismatch" or case.industry_applicability == "mismatch":
        applicability = "mismatch"
    elif any(value == "partial_match" for value in [case.geographic_applicability, case.demographic_applicability, case.temporal_applicability, case.industry_applicability]):
        applicability = "partial_match"
    elif all(value == "full_match" for value in [case.geographic_applicability, case.demographic_applicability, case.temporal_applicability, case.industry_applicability]):
        applicability = "full_match"
    else:
        applicability = "unknown"
    if not text or len(text.split()) < 4:
        relevance = "irrelevant" if not text else "indirect"
    elif any(token in claim for token in ["willingness to pay", "will pay", "proves demand"]) and not any(token in text for token in ["pay", "purchase", "budget", "price"]):
        relevance = "indirect"
    else:
        relevance = "direct" if relationship in {"supports", "contradicts"} else "indirect"
    independence = "commercial_self_claim" if promotional else ("self_reported_observation" if any(token in text for token in ["interviewed", "respondents", "owners report", "we observed"]) else "independent_source")
    return {"relationship": relationship, "relevance": relevance, "applicability": applicability, "independence": independence}


def confusion_matrix(cases: list[EvidenceCase], dimension: str) -> dict[str, dict[str, int]]:
    labels = sorted({getattr(case, f"expected_{dimension}") for case in cases})
    matrix = {expected: {predicted: 0 for predicted in labels} for expected in labels}
    for case in cases:
        predicted = classify_case(case)[dimension]
        expected = getattr(case, f"expected_{dimension}")
        matrix.setdefault(expected, {}).setdefault(predicted, 0)
        matrix[expected][predicted] += 1
    return matrix


def dimension_metrics(cases: list[EvidenceCase], dimension: str) -> dict:
    labels = sorted({getattr(case, f"expected_{dimension}") for case in cases})
    matrix = confusion_matrix(cases, dimension)
    metrics = {}
    f1s = []
    for label in labels:
        tp = matrix.get(label, {}).get(label, 0)
        fp = sum(row.get(label, 0) for key, row in matrix.items() if key != label)
        fn = sum(value for key, value in matrix.get(label, {}).items() if key != label)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        f1s.append(f1)
        metrics[label] = {"precision": precision, "recall": recall, "f1": f1, "support": tp + fn}
    return {"per_class": metrics, "macro_f1": sum(f1s) / len(f1s) if f1s else 0.0, "confusion_matrix": matrix}


def evaluate_dataset(cases: list[EvidenceCase], split: str) -> dict:
    selected = [case for case in cases if case.split == split]
    return {"split": split, "n": len(selected), "dimensions": {dimension: dimension_metrics(selected, dimension) for dimension in ["relationship", "relevance", "applicability", "independence"]}}
