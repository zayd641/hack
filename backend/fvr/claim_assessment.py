from __future__ import annotations

from enum import Enum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class ClaimType(str, Enum):
    QUANTITATIVE_OBSERVATION = "quantitative_observation"
    CUSTOMER_BEHAVIOUR = "customer_behaviour"
    CUSTOMER_PREFERENCE = "customer_preference"
    BUSINESS_OUTCOME = "business_outcome"
    RESEARCH_FINDING = "research_finding"
    COMPETITIVE_OBSERVATION = "competitive_observation"
    CAUSAL_ASSERTION = "causal_assertion"
    CONTEXTUAL_OBSERVATION = "contextual_observation"
    LIMITATION = "limitation"


class AssessmentRelationship(str, Enum):
    DIRECT_SUPPORT = "direct_support"
    INDIRECT_SUPPORT = "indirect_support"
    DIRECT_CONTRADICTION = "direct_contradiction"
    INDIRECT_CONTRADICTION = "indirect_contradiction"
    NEUTRAL = "neutral"
    INSUFFICIENT = "insufficient"
    AMBIGUOUS = "ambiguous"


class ClaimApplicability(BaseModel):
    geography: str = "unknown"
    demographics: str = "unknown"
    industry: str = "unknown"
    time_period: str = "unknown"
    sampling_limitations: str = ""
    methodology: str = ""
    commercial_interest: str = "unknown"


class AtomicClaimV2(BaseModel):
    model_config = ConfigDict(use_enum_values=True)
    claim_id: UUID = Field(default_factory=uuid4)
    source_id: UUID
    exact_excerpt: str = Field(min_length=1)
    normalized_proposition: str = Field(min_length=1)
    claim_type: ClaimType
    contextual_information: str = ""
    extraction_provenance: str = "live_model_pending_human_review"


class ClaimAssumptionAssessment(BaseModel):
    model_config = ConfigDict(use_enum_values=True)
    assessment_id: UUID = Field(default_factory=uuid4)
    claim_id: UUID
    assumption_id: UUID
    relationship: AssessmentRelationship
    relevance: str = "unknown"
    applicability: ClaimApplicability = Field(default_factory=ClaimApplicability)
    reasoning_explanation: str = Field(min_length=1)
    uncertainty: str = Field(min_length=1)
    supporting_or_contradictory_implication: str = Field(min_length=1)
    evidence_limitations: str = ""


def validate_assessment_links(claims: list[AtomicClaimV2], assessments: list[ClaimAssumptionAssessment]) -> None:
    claim_ids = {claim.claim_id for claim in claims}
    for assessment in assessments:
        if assessment.claim_id not in claim_ids:
            raise ValueError("assessment references an unknown atomic claim")


def controlled_multi_assumption_case(source_id: UUID) -> tuple[list[AtomicClaimV2], list[ClaimAssumptionAssessment]]:
    problem_assumption = uuid4()
    adoption_assumption = uuid4()
    willingness_assumption = uuid4()
    problem = AtomicClaimV2(source_id=source_id, exact_excerpt="Twenty-six said they postpone customer interviews because they are unsure which questions to ask.", normalized_proposition="Some surveyed founders experience interview-question uncertainty.", claim_type=ClaimType.CUSTOMER_BEHAVIOUR)
    alternative = AtomicClaimV2(source_id=source_id, exact_excerpt="Seven founders already use spreadsheets and said they would not adopt another workflow.", normalized_proposition="Some surveyed founders may reject a new workflow because an existing alternative is sufficient.", claim_type=ClaimType.CUSTOMER_PREFERENCE)
    limitation = AtomicClaimV2(source_id=source_id, exact_excerpt="The survey was self-reported and did not measure willingness to pay.", normalized_proposition="The source does not establish willingness to pay and relies on self-report.", claim_type=ClaimType.LIMITATION)
    assessments = [
        ClaimAssumptionAssessment(claim_id=problem.claim_id, assumption_id=problem_assumption, relationship=AssessmentRelationship.DIRECT_SUPPORT, relevance="direct", reasoning_explanation="The reported postponement directly bears on whether interview preparation is a problem.", uncertainty="The sample is narrow and self-reported.", supporting_or_contradictory_implication="supports problem existence", evidence_limitations="single programme sample"),
        ClaimAssumptionAssessment(claim_id=alternative.claim_id, assumption_id=adoption_assumption, relationship=AssessmentRelationship.DIRECT_CONTRADICTION, relevance="direct", reasoning_explanation="A stated preference for an existing spreadsheet is counterevidence to universal adoption of a new workflow.", uncertainty="Stated intent may not predict observed behaviour.", supporting_or_contradictory_implication="contradicts adoption assumption", evidence_limitations="small subgroup"),
        ClaimAssumptionAssessment(claim_id=limitation.claim_id, assumption_id=willingness_assumption, relationship=AssessmentRelationship.INSUFFICIENT, relevance="direct", reasoning_explanation="The source explicitly did not measure willingness to pay.", uncertainty="No payment evidence is available.", supporting_or_contradictory_implication="insufficient for willingness-to-pay conclusion", evidence_limitations="self-reported survey"),
        ClaimAssumptionAssessment(claim_id=limitation.claim_id, assumption_id=problem_assumption, relationship=AssessmentRelationship.INDIRECT_CONTRADICTION, relevance="indirect", reasoning_explanation="Self-report limitations weaken confidence but do not directly negate the reported problem.", uncertainty="Independent behavioural verification is missing.", supporting_or_contradictory_implication="weakens confidence in problem prevalence", evidence_limitations="methodology limitation"),
    ]
    claims=[problem,alternative,limitation]
    validate_assessment_links(claims,assessments)
    return claims, assessments
