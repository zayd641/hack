from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel

from .fixture import build_fixture
from .intelligence import (
    AdversarialOutput,
    AlternativeExplanationOutput,
    AssumptionExtractionOutput,
    ContradictionOutput,
    EvidenceMappingOutput,
    ExperimentGenerationOutput,
)
from .live_adapter import OllamaProvider, ProviderResult
from .models import (
    AdversarialAnalysis,
    Assumption,
    AssumptionCategory,
    Evidence,
    EvidenceRelationship,
    EvidenceStatus,
    Experiment,
    Finding,
    Session,
    SessionStatus,
)
from .storage import Repository
from .workflow import evidence_status, risk_score, transition


class LiveModeUnavailable(RuntimeError):
    pass


class LiveWorkflowError(RuntimeError):
    pass


def _persist_sources(session: Session, repo: Repository, supplied_sources: list | None) -> list:
    sources = list(supplied_sources or [])
    if not sources:
        raise LiveWorkflowError("Live mode requires at least one successfully retrieved or pasted source")
    for source in sources:
        if str(source.session_id) != str(session.session_id):
            raise LiveWorkflowError("Source belongs to a different session")
        repo.put("sources", source)
    valid = [s for s in sources if s.extraction_status in {"success", "partial"} and s.extracted_content]
    if not valid:
        raise LiveWorkflowError("Live mode has no successfully extracted source content")
    return valid


def _candidate_evidence(session: Session, sources: list, repo: Repository) -> list[Evidence]:
    evidence: list[Evidence] = []
    for source in sources:
        content = (source.extracted_content or "").strip()
        item = Evidence(
            session_id=session.session_id,
            source_id=source.source_id,
            exact_excerpt=content,
            related_business_claim=session.decision_to_validate,
            relationship=EvidenceRelationship.CONTEXTUAL,
            relevance_explanation="Candidate evidence created from the founder-provided source; live model classification follows.",
            limitations=source.known_limitations,
            extraction_method="live_source_record",
            validation_status="pending",
        )
        repo.put("evidence", item)
        evidence.append(item)
    return evidence


def _payload(session: Session, sources: list, evidence: list[Evidence], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    data = {
        "business_idea": session.idea,
        "target_customer": session.target_customer,
        "decision_to_validate": session.decision_to_validate,
        "market_context": session.market_context,
        "sources": [
            {
                "source_id": str(source.source_id),
                "title": source.page_title or source.url,
                "url": source.url,
                "content": source.extracted_content or "",
                "limitations": source.known_limitations,
            }
            for source in sources
        ],
        "evidence": [
            {
                "evidence_id": str(item.evidence_id),
                "source_id": str(item.source_id),
                "excerpt": item.exact_excerpt,
                "claim": item.related_business_claim,
            }
            for item in evidence
        ],
    }
    if extra:
        data.update(extra)
    return data


def _call(provider: OllamaProvider, task: str, payload: dict[str, Any], progress_callback=None) -> Any:
    if progress_callback:
        progress_callback(task)
    result = provider.generate_structured(
        task,
        "Produce grounded output only. Use the supplied UUIDs exactly. Do not invent identifiers, sources, excerpts, or facts. Return only the task schema.",
        payload,
    )
    if result.error or result.parsed is None:
        detail = result.error or "missing parsed output"
        if result.json_error:
            detail += f"; json_error={result.json_error}"
        if result.validation_error:
            detail += f"; validation_error={result.validation_error}"
        if result.incomplete:
            detail += "; generation_incomplete=true"
        raise LiveWorkflowError(f"Live task {task} failed safely: {detail}")
    return result.parsed


def _uuid(value: Any, label: str) -> UUID:
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise LiveWorkflowError(f"Live output contained an invalid {label} identifier") from exc


def _ids(values: Any, allowed: set[UUID], label: str) -> list[UUID]:
    if values is None:
        return []
    if not isinstance(values, list):
        raise LiveWorkflowError(f"Live output field {label} must be a list")
    result = []
    for value in values:
        item = _uuid(value, label)
        if item not in allowed:
            raise LiveWorkflowError(f"Live output referenced unsupported {label} identifier {item}")
        result.append(item)
    return result


def _dicts(value: Any, label: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise LiveWorkflowError(f"Live output field {label} must be a list of objects")
    normalised = []
    for item in value:
        if isinstance(item, BaseModel):
            normalised.append(item.model_dump(mode="json"))
        elif isinstance(item, dict):
            normalised.append(item)
        else:
            raise LiveWorkflowError(f"Live output field {label} must be a list of objects")
    return normalised


def _category(value: Any) -> AssumptionCategory:
    raw = str(value or "other").lower().replace(" ", "_")
    return AssumptionCategory(raw) if raw in {item.value for item in AssumptionCategory} else AssumptionCategory.OTHER


def _build_live_evidence(session: Session, candidate: list[Evidence], mapped: EvidenceMappingOutput, repo: Repository) -> list[Evidence]:
    by_id = {item.evidence_id: item for item in candidate}
    for mapping in _dicts(mapped.mappings, "mappings"):
        evidence_id = _uuid(mapping.get("evidence_id") or mapping.get("id"), "evidence")
        if evidence_id not in by_id:
            raise LiveWorkflowError(f"Live evidence mapping referenced unsupported evidence identifier {evidence_id}")
        relationship = str(mapping.get("relationship", "contextual")).lower()
        relationship = {"supporting": EvidenceRelationship.SUPPORTING, "supports": EvidenceRelationship.SUPPORTING, "contradicting": EvidenceRelationship.CONTRADICTING, "contradicts": EvidenceRelationship.CONTRADICTING}.get(relationship, EvidenceRelationship.CONTEXTUAL)
        item = by_id[evidence_id]
        item.relationship = relationship
        item.relevance_explanation = str(mapping.get("rationale") or mapping.get("relevance_explanation") or item.relevance_explanation)
        item.validation_status = "live_schema_validated"
        repo.put("evidence", item)
    return candidate


def run_fixture(session: Session, repo: Repository | None = None, supplied_sources=None):
    if session.mode != "fixture":
        raise ValueError("Fixture runner requires fixture mode")
    repository = repo or Repository(":memory:")
    repository.put("sessions", session)
    transition(session, SessionStatus.EXTRACTING)
    repository.put("sessions", session)
    sources, evidence, assumptions, findings, experiments, adversarial = build_fixture(session, supplied_sources=supplied_sources)
    for source in sources:
        repository.put("sources", source)
    for item in evidence:
        repository.put("evidence", item)
    for item in assumptions:
        repository.put("assumptions", item)
    for item in findings:
        repository.put("findings", item)
    for item in adversarial:
        repository.put("adversarial_analyses", item)
    for item in experiments:
        repository.put("experiments", item)
    transition(session, SessionStatus.CHECKPOINT_1)
    repository.put("sessions", session)
    return repository, sources, evidence, assumptions, findings, experiments, adversarial


def run_live(session: Session, repo: Repository | None = None, supplied_sources=None, provider: OllamaProvider | None = None, progress_callback=None):
    if session.mode != "live":
        raise ValueError("Live runner requires live mode")
    repository = repo or Repository(":memory:")
    provider = provider or OllamaProvider()
    if not provider.model:
        raise LiveModeUnavailable("Live mode requires FVR_OLLAMA_MODEL to select a verified local model")
    session.model_provider = provider.provider
    session.model_name = provider.model
    session.model_plan = "local-live-inference-with-fixture-fallback-only"
    repository.put("sessions", session)
    transition(session, SessionStatus.EXTRACTING)
    repository.put("sessions", session)
    sources = _persist_sources(session, repository, supplied_sources)
    candidate = _candidate_evidence(session, sources, repository)

    mapped = _call(provider, "evidence_mapping", _payload(session, sources, candidate), progress_callback)
    evidence = _build_live_evidence(session, candidate, mapped, repository)
    evidence_ids = {item.evidence_id for item in evidence}
    support = [item.evidence_id for item in evidence if item.relationship == EvidenceRelationship.SUPPORTING]
    contra = [item.evidence_id for item in evidence if item.relationship == EvidenceRelationship.CONTRADICTING]

    extracted = _call(provider, "assumption_extraction", _payload(session, sources, evidence), progress_callback)
    assumption_objects: list[Assumption] = []
    for item in _dicts(extracted.assumptions, "assumptions"):
        statement = str(item.get("statement") or item.get("assumption") or "").strip()
        if not statement:
            raise LiveWorkflowError("Live assumption extraction returned an empty statement")
        supporting = _ids(item.get("supporting_evidence_ids", support), evidence_ids, "evidence")
        contradicting = _ids(item.get("contradicting_evidence_ids", contra), evidence_ids, "evidence")
        assumption = Assumption(
            session_id=session.session_id,
            category=_category(item.get("category")),
            statement=statement,
            why_it_matters=str(item.get("why_it_matters") or "This assumption affects whether the founder should continue testing the idea."),
            supporting_evidence_ids=supporting,
            contradicting_evidence_ids=contradicting,
            missing_evidence=str(item.get("missing_evidence") or "Direct customer evidence and behavioural evidence remain to be collected."),
            uncertainty=max(1, min(3, int(item.get("uncertainty", 3)))),
            impact=max(1, min(3, int(item.get("impact", 3)))),
            evidence_status=EvidenceStatus(evidence_status(len(supporting), len(contradicting), len(evidence))),
        )
        assumption.risk_score = risk_score(assumption)
        repository.put("assumptions", assumption)
        assumption_objects.append(assumption)
    if not assumption_objects:
        raise LiveWorkflowError("Live assumption extraction returned no assumptions")

    findings: list[Finding] = []
    contradictions = _call(provider, "contradiction_identification", _payload(session, sources, evidence, {"assumptions": [a.model_dump(mode="json") for a in assumption_objects]}), progress_callback)
    for item in _dicts(contradictions.contradictions, "contradictions"):
        refs = _ids(item.get("evidence_ids", contra), evidence_ids, "evidence")
        finding = Finding(session_id=session.session_id, assumption_id=assumption_objects[0].assumption_id, finding_type="contradiction", statement=str(item.get("statement") or item.get("explanation") or item.get("claim") or "The live model identified a contradiction."), evidence_ids=refs, reasoning_note="Generated by the live model and reference-validated by the application.", severity=str(item.get("severity") or "medium"), semantic_support_label="live_schema_validated")
        repository.put("findings", finding)
        findings.append(finding)
    if not findings:
        finding = Finding(session_id=session.session_id, assumption_id=assumption_objects[0].assumption_id, finding_type="gap", statement="The live analysis did not identify a supported contradiction; this is not proof of demand.", evidence_ids=support[:1], reasoning_note="No contradiction was returned by the live task.", severity="medium", semantic_support_label="live_schema_validated")
        repository.put("findings", finding)
        findings.append(finding)

    adversarial = _call(provider, "adversarial_assumption_analysis", _payload(session, sources, evidence, {"assumptions": [a.model_dump(mode="json") for a in assumption_objects]}), progress_callback)
    alternatives = _call(provider, "alternative_explanation", _payload(session, sources, evidence, {"assumptions": [a.model_dump(mode="json") for a in assumption_objects]}), progress_callback)
    alternative_items = _dicts(alternatives.alternatives, "alternatives")
    alternative_text = str((alternative_items[0] if alternative_items else {}).get("explanation") or "The evidence may reflect a narrower context than the target market.")
    adversarial_objects = []
    for assumption in assumption_objects:
        adversarial_item = AdversarialAnalysis(session_id=session.session_id, assumption_id=assumption.assumption_id, strongest_counterargument=adversarial.counterargument, alternative_explanation=alternative_text, potential_biases=adversarial.potential_biases, falsifying_evidence=adversarial.falsifying_evidence, missing_information=adversarial.missing_information, practical_experiment=adversarial.experiment, evidence_ids=contra[:1], support_status="live_schema_validated")
        repository.put("adversarial_analyses", adversarial_item)
        adversarial_objects.append(adversarial_item)

    generated = _call(provider, "experiment_generation", _payload(session, sources, evidence, {"assumptions": [a.model_dump(mode="json") for a in assumption_objects], "adversarial_analysis": adversarial.model_dump(mode="json")}), progress_callback)
    experiments: list[Experiment] = []
    for item in _dicts(generated.experiments, "experiments"):
        experiment = Experiment(session_id=session.session_id, target_assumption_id=assumption_objects[0].assumption_id, proposed_activity=str(item.get("proposed_activity") or item.get("activity") or item.get("objective") or "Run a customer discovery experiment."), objective=str(item.get("objective") or "Test the highest-risk assumption with target customers."), target_participant=str(item.get("target_participant") or session.target_customer), recruitment_approach=str(item.get("recruitment_approach") or "Recruit consented target customers without pressure."), execution_steps=[str(step) for step in item.get("execution_steps", item.get("steps", ["Ask for the most recent concrete problem instance.", "Record the current workaround and cost.", "Compare the result with the predefined success signal."]))], validation_question=str(item.get("validation_question") or "When did this problem last occur and what did you do instead?"), success_signal=str(item.get("success_signal") or "At least three target customers describe a recent recurring problem."), failure_signal=str(item.get("failure_signal") or "Target customers report no meaningful recurring problem."), estimated_effort_minutes=max(1, int(item.get("estimated_effort_minutes", 60))), potential_biases=[str(value) for value in item.get("potential_biases", ["Recall bias", "Recruitment bias"])], result_implication=str(item.get("result_implication") or "Use the result to continue, revise, or stop the next test."))
        repository.put("experiments", experiment)
        experiments.append(experiment)
    if not experiments:
        raise LiveWorkflowError("Live experiment generation returned no experiments")

    transition(session, SessionStatus.CHECKPOINT_1)
    repository.put("sessions", session)
    return repository, sources, evidence, assumption_objects, findings, experiments, adversarial_objects


def continue_after_assumption_checkpoint(session: Session, assumptions, repo: Repository):
    transition(session, SessionStatus.ANALYSING, assumptions=assumptions)
    session.status = SessionStatus.CHECKPOINT_2
    repo.put("sessions", session)
    return session


def complete_after_experiment_checkpoint(session: Session, experiments, repo: Repository):
    result = transition(session, SessionStatus.COMPLETED, experiments=experiments)
    repo.put("sessions", result)
    for experiment in experiments:
        repo.put("experiments", experiment)
    return result
