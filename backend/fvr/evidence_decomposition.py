from __future__ import annotations

from enum import Enum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AtomicRelationship(str, Enum):
    SUPPORTING = "supporting"
    CONTRADICTING = "contradicting"
    NEUTRAL = "neutral"
    INSUFFICIENT = "insufficient"
    AMBIGUOUS = "ambiguous"


class AtomicEvidenceClaim(BaseModel):
    """Additive Phase 3.2 representation; one source may yield many claims.

    Existing persistence can remain compatible by projecting each claim to an
    existing Evidence row while retaining this richer object in a versioned
    session artifact. No production migration is performed in Phase 3.2 design
    evaluation until the semantic benchmark justifies it.
    """

    model_config = ConfigDict(use_enum_values=True)
    evidence_id: UUID = Field(default_factory=uuid4)
    source_id: UUID
    exact_excerpt: str = Field(min_length=1)
    central_claim: str = Field(min_length=1)
    assumption_ids: list[UUID] = Field(default_factory=list)
    relationship: AtomicRelationship
    geographic_applicability: str = "unknown"
    demographic_applicability: str = "unknown"
    industry_applicability: str = "unknown"
    temporal_applicability: str = "unknown"
    source_limitations: str = ""
    uncertainty_explanation: str = Field(min_length=1)
    contextual_information: str = ""

    @model_validator(mode="after")
    def reject_blank_lineage(self):
        if not self.exact_excerpt.strip() or not self.central_claim.strip():
            raise ValueError("atomic evidence requires an exact excerpt and central claim")
        return self


def validate_source_lineage(claim: AtomicEvidenceClaim, source_id: UUID, source_text: str) -> None:
    """Deterministically enforce source identity and exact excerpt lineage."""
    if claim.source_id != source_id:
        raise ValueError("atomic evidence references a different source")
    if claim.exact_excerpt not in source_text:
        raise ValueError("atomic evidence excerpt is not present verbatim in the source")


def controlled_phase31_decomposition(session_id: UUID, source_id: UUID) -> list[AtomicEvidenceClaim]:
    """Three manually separated claims from the Phase 3.1 controlled source.

    This is an assessment fixture, not a model-generated answer and not a
    replacement for human annotation.
    """
    assumptions = [uuid4()]
    return [
        AtomicEvidenceClaim(source_id=source_id, exact_excerpt="Twenty-six said they postpone customer interviews because they are unsure which questions to ask.", central_claim="Some student founders experience uncertainty about interview questions.", assumption_ids=assumptions, relationship=AtomicRelationship.SUPPORTING, demographic_applicability="partial", industry_applicability="partial", uncertainty_explanation="Self-reported single-programme survey; recurrence and broader prevalence are unknown.", source_limitations="Self-reported; one programme; no willingness-to-pay measure."),
        AtomicEvidenceClaim(source_id=source_id, exact_excerpt="Seven founders already use spreadsheets and said they would not adopt another workflow.", central_claim="Some surveyed founders may reject a new interview workflow because an existing alternative is sufficient.", assumption_ids=assumptions, relationship=AtomicRelationship.CONTRADICTING, demographic_applicability="partial", industry_applicability="partial", uncertainty_explanation="Small subgroup and stated intention may not predict observed adoption.", source_limitations="Self-reported; one programme; no behavioural adoption measure."),
        AtomicEvidenceClaim(source_id=source_id, exact_excerpt="The sample came from one programme and may overrepresent digitally active students.", central_claim="The survey may not generalise to the broader student-founder population.", assumption_ids=assumptions, relationship=AtomicRelationship.INSUFFICIENT, demographic_applicability="unknown", industry_applicability="unknown", uncertainty_explanation="The limitation is a warning about transferability, not a prevalence estimate.", source_limitations="Single programme; selection bias is plausible."),
    ]
