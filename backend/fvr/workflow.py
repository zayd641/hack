from __future__ import annotations

from uuid import UUID

from .models import Assumption, Evidence, Experiment, Finding, FounderDecision, Session, SessionStatus


class WorkflowError(RuntimeError):
    pass


def transition(session: Session, target: SessionStatus, assumptions: list[Assumption] | None = None, experiments: list[Experiment] | None = None) -> Session:
    current = SessionStatus(session.status)
    allowed = {
        SessionStatus.DRAFT: {SessionStatus.EXTRACTING, SessionStatus.FAILED},
        SessionStatus.EXTRACTING: {SessionStatus.CHECKPOINT_1, SessionStatus.FAILED},
        SessionStatus.CHECKPOINT_1: {SessionStatus.ANALYSING, SessionStatus.FAILED},
        SessionStatus.ANALYSING: {SessionStatus.CHECKPOINT_2, SessionStatus.FAILED},
        SessionStatus.CHECKPOINT_2: {SessionStatus.COMPLETED, SessionStatus.FAILED},
        SessionStatus.COMPLETED: set(),
        SessionStatus.FAILED: {SessionStatus.DRAFT},
        SessionStatus.DELETED: set(),
    }
    if target not in allowed[current]:
        raise WorkflowError(f"Illegal transition: {current.value} -> {target.value}")
    if current == SessionStatus.CHECKPOINT_1 and target == SessionStatus.ANALYSING:
        if not assumptions or any(Assumption.model_validate(a).founder_decision == FounderDecision.PENDING for a in assumptions):
            raise WorkflowError("Checkpoint 1 requires a decision on every assumption")
    if current == SessionStatus.CHECKPOINT_2 and target == SessionStatus.COMPLETED:
        if not experiments or sum(1 for e in experiments if e.human_approval_status == "approved") != 1:
            raise WorkflowError("Checkpoint 2 requires exactly one approved experiment")
    session.status = target
    return session


def risk_score(assumption: Assumption) -> int:
    return assumption.impact * assumption.uncertainty


def evidence_status(supporting: int, contradicting: int, total: int) -> str:
    if supporting and contradicting:
        return "conflicting"
    if supporting:
        return "supporting_only"
    if contradicting:
        return "contradicting_only"
    if total:
        return "insufficient"
    return "missing"


def validate_citation_integrity(evidence: Evidence, source_content: str, source_ok: bool) -> tuple[bool, str]:
    if not evidence.source_id or not evidence.evidence_id:
        return False, "missing identifier"
    if not source_ok:
        return False, "source was not successfully retrieved"
    if evidence.exact_excerpt not in source_content:
        return False, "excerpt does not match stored source"
    return True, "valid"


def validate_finding(finding: Finding, evidence_by_id: dict[UUID, Evidence], source_content_by_id: dict[UUID, str], source_ok_by_id: dict[UUID, bool]) -> list[str]:
    errors: list[str] = []
    if finding.statement and not finding.evidence_ids:
        errors.append("displayed finding has no evidence IDs")
    for evidence_id in finding.evidence_ids:
        ev = evidence_by_id.get(evidence_id)
        if not ev:
            errors.append(f"unknown evidence ID: {evidence_id}")
            continue
        ok, reason = validate_citation_integrity(ev, source_content_by_id.get(ev.source_id, ""), source_ok_by_id.get(ev.source_id, False))
        if not ok:
            errors.append(reason)
    return errors
