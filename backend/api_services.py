from __future__ import annotations

import os
import threading
from pathlib import Path
from uuid import UUID

from fvr.engine import (
    LiveModeUnavailable,
    LiveWorkflowError,
    complete_after_experiment_checkpoint,
    continue_after_assumption_checkpoint,
    run_fixture,
    run_live,
)
from fvr.live_adapter import OllamaProvider
from fvr.models import CheckpointEvent, FounderDecision, Session, SessionStatus
from fvr.report import build_decision_brief
from fvr.source_input import pasted_source
from fvr.workflow import WorkflowError

from api_models import AssumptionDecisions, ExperimentDecision, ProjectCreate, ProjectPatch
from api_storage import ApiRepository


class ApiServiceError(RuntimeError):
    def __init__(self, code: str, message: str, status_code: int = 400, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.details = details or {}


class ProjectService:
    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self.live_model = os.getenv("FVR_OLLAMA_MODEL", "phi4-mini:3.8b")
        self.live_timeout = float(os.getenv("FVR_OLLAMA_TIMEOUT_SECONDS", "180"))

    def repo(self) -> ApiRepository:
        return ApiRepository(self.db_path)

    def _owned(self, project_id: UUID, owner_id: str, repo: ApiRepository) -> Session:
        session = repo.get_session(project_id)
        if not session or repo.owner_of(project_id) != owner_id:
            raise ApiServiceError("not_found", "Project not found", 404)
        return session

    def create(self, owner_id: str, data: ProjectCreate) -> Session:
        repo = self.repo()
        session = Session(
            idea=data.idea,
            target_customer=data.target_customer,
            decision_to_validate=data.decision_to_validate,
            market_context=data.market_context,
            mode=data.mode,
            model_provider="ollama-local" if data.mode == "live" else "fixture",
            model_name=self.live_model if data.mode == "live" else "fixture-provider",
            model_plan="local-live-inference" if data.mode == "live" else "no-live-inference",
        )
        repo.put_domain("sessions", session)
        repo.claim_project(session.session_id, owner_id)
        repo.close()
        return session

    def get(self, owner_id: str, project_id: UUID) -> Session:
        repo = self.repo()
        session = self._owned(project_id, owner_id, repo)
        repo.close()
        return session

    def list(self, owner_id: str) -> list[Session]:
        repo = self.repo()
        rows = repo.conn.execute("SELECT project_id FROM api_project_owners WHERE owner_id=?", (owner_id,)).fetchall()
        result = [session for (pid,) in rows if (session := repo.get_session(UUID(pid)))]
        repo.close()
        return result

    def patch(self, owner_id: str, project_id: UUID, data: ProjectPatch) -> Session:
        repo = self.repo()
        session = self._owned(project_id, owner_id, repo)
        if str(getattr(session.status, "value", session.status)) != "draft":
            repo.close()
            raise ApiServiceError("invalid_state", "Business context can only change in draft", 409)
        changes = data.model_dump(exclude_none=True)
        updated = session.model_copy(update=changes)
        repo.put_domain("sessions", updated)
        repo.close()
        return updated

    def add_source(self, owner_id: str, project_id: UUID, title: str, text: str):
        repo = self.repo()
        session = self._owned(project_id, owner_id, repo)
        source = pasted_source(session.session_id, text, title=title)
        repo.put_domain("sources", source)
        repo.close()
        return source

    def start_job(self, owner_id: str, project_id: UUID, mode: str, idempotency_key: str):
        if mode not in {"fixture", "live"}:
            raise ApiServiceError("invalid_mode", "Analysis mode must be fixture or live", 400)
        repo = self.repo()
        session = self._owned(project_id, owner_id, repo)
        if str(session.mode) != mode:
            repo.close()
            raise ApiServiceError("mode_mismatch", "Analysis mode must match the project mode", 409)
        sources = repo.list_domain("sources", project_id)
        if not sources:
            repo.close()
            raise ApiServiceError("source_required", "Add a pasted source before analysis", 409)
        existing = repo.get_job_by_idempotency(project_id, owner_id, idempotency_key)
        if existing:
            repo.close()
            return existing
        if str(getattr(session.status, "value", session.status)) != "draft":
            repo.close()
            raise ApiServiceError("invalid_state", "Analysis requires a draft project", 409)
        active = repo.active_job_for_project(project_id)
        if active:
            repo.close()
            raise ApiServiceError("analysis_in_progress", "This project already has an active analysis job", 409)
        job = repo.create_job(project_id, owner_id, mode, idempotency_key)
        repo.close()
        threading.Thread(target=self._run_job, args=(UUID(job["job_id"]),), daemon=True).start()
        return job

    def recover_jobs(self) -> None:
        repo = self.repo()
        jobs = repo.recoverable_jobs()
        for job in jobs:
            job_id = UUID(job["job_id"])
            if job["status"] == "running":
                repo.requeue_job(job_id)
            threading.Thread(target=self._run_job, args=(job_id,), daemon=True).start()
        repo.close()

    def _run_job(self, job_id: UUID):
        repo = ApiRepository(self.db_path)
        row = repo.conn.execute("SELECT project_id, mode FROM api_jobs WHERE job_id=?", (str(job_id),)).fetchone()
        if not row:
            repo.close()
            return
        project_id, mode = UUID(row[0]), row[1]
        if not repo.claim_queued_job(job_id):
            repo.close()
            return
        provider = None
        try:
            session = repo.get_session(project_id)
            sources = repo.list_domain("sources", project_id)
            if mode == "fixture":
                repo.update_stage(job_id, "fixture_workflow", 50)
                run_fixture(session, repo=repo.domain, supplied_sources=sources)
                metrics = {"mode": "fixture", "workflow_tasks": 0}
            else:
                provider = OllamaProvider(model=self.live_model, timeout_seconds=self.live_timeout)
                stages = {
                    "evidence_mapping": ("evidence_mapping", 15),
                    "assumption_extraction": ("assumption_extraction", 30),
                    "contradiction_identification": ("contradiction_identification", 45),
                    "adversarial_assumption_analysis": ("adversarial_analysis", 60),
                    "alternative_explanation": ("alternative_explanation", 72),
                    "experiment_generation": ("experiment_generation", 85),
                }
                def progress_callback(task: str) -> None:
                    stage, progress = stages.get(task, (task, 10))
                    repo.update_stage(job_id, stage, progress)
                run_live(session, repo=repo.domain, supplied_sources=sources, provider=provider, progress_callback=progress_callback)
                metrics = self._provider_metrics(provider)
                metrics.update({"mode": "live", "workflow_tasks": 6, "model": self.live_model})
            repo.finish_job(job_id, "succeeded", 100, result_reference=str(project_id), metrics=metrics, stage="workflow_complete")
        except (LiveModeUnavailable, LiveWorkflowError) as exc:
            self._mark_failed(repo, project_id, job_id, "live_analysis_failed" if mode == "live" else "fixture_analysis_failed", provider, str(exc))
        except Exception:
            self._mark_failed(repo, project_id, job_id, "live_analysis_failed" if mode == "live" else "fixture_analysis_failed", provider, None)
        finally:
            repo.close()

    def _mark_failed(self, repo: ApiRepository, project_id: UUID, job_id: UUID, code: str, provider: OllamaProvider | None, safe_detail: str | None):
        session = repo.get_session(project_id)
        if session:
            session.status = SessionStatus.FAILED
            repo.put_domain("sessions", session)
        metrics = self._provider_metrics(provider) if provider else {}
        if safe_detail and safe_detail.startswith("Ollama"):
            metrics["failure_class"] = "ollama_unavailable_or_invalid_response"
        repo.finish_job(job_id, "failed", 100, error_code=code, metrics=metrics, stage="failed_safely")

    @staticmethod
    def _provider_metrics(provider: OllamaProvider | None) -> dict:
        if not provider:
            return {}
        tasks = []
        for result in provider.history:
            if result.parsed is not None:
                error_class = None
            elif result.validation_error:
                error_class = "schema_validation_failed"
            elif result.json_error:
                error_class = "invalid_json"
            elif result.incomplete:
                error_class = "incomplete_generation"
            elif result.error and "timed out" in result.error.lower():
                error_class = "request_timeout"
            else:
                error_class = "provider_request_failed" if result.error else "task_failed"
            tasks.append({
                "task": result.task_name,
                "elapsed_seconds": round(result.elapsed_seconds, 3),
                "input_tokens": result.actual_input_tokens if result.actual_input_tokens is not None else result.input_tokens_estimate,
                "output_tokens": result.actual_output_tokens if result.actual_output_tokens is not None else result.output_tokens_estimate,
                "validation": "valid" if result.parsed is not None else "failed",
                "error_class": error_class,
            })
        return {"provider": provider.provider, "model": provider.model, "timeout_seconds": provider.timeout_seconds, "tasks": tasks, "total_elapsed_seconds": round(sum(item["elapsed_seconds"] for item in tasks), 3)}

    def job(self, owner_id: str, job_id: UUID):
        repo = self.repo()
        row = repo.get_job(job_id, owner_id)
        repo.close()
        if not row:
            raise ApiServiceError("not_found", "Job not found", 404)
        return row

    def cancel_job(self, owner_id: str, job_id: UUID):
        repo = self.repo()
        row = repo.get_job(job_id, owner_id)
        if not row:
            repo.close()
            raise ApiServiceError("not_found", "Job not found", 404)
        if row["status"] == "running":
            repo.close()
            raise ApiServiceError("job_not_cancellable", "Running model inference cannot be safely cancelled", 409)
        if row["status"] in {"succeeded", "failed", "cancelled"}:
            repo.close()
            return row
        repo.cancel_queued_job(job_id, owner_id)
        cancelled = repo.get_job(job_id, owner_id)
        repo.close()
        return cancelled

    def assumptions(self, owner_id: str, project_id: UUID):
        repo = self.repo()
        self._owned(project_id, owner_id, repo)
        rows = repo.list_domain("assumptions", project_id)
        repo.close()
        return rows

    def decide_assumptions(self, owner_id: str, project_id: UUID, data: AssumptionDecisions):
        repo = self.repo()
        session = self._owned(project_id, owner_id, repo)
        rows = repo.list_domain("assumptions", project_id)
        by_id = {a.assumption_id: a for a in rows}
        if len(data.decisions) != len(rows) or set(by_id) != {d.assumption_id for d in data.decisions}:
            repo.close()
            raise ApiServiceError("checkpoint_incomplete", "Every assumption requires exactly one founder decision", 409)
        event_ids = []
        for decision in data.decisions:
            assumption = by_id[decision.assumption_id]
            before = {"founder_decision": str(assumption.founder_decision), "founder_edit": assumption.founder_edit}
            assumption.founder_decision = FounderDecision(decision.action)
            assumption.founder_edit = decision.founder_edit
            repo.put_domain("assumptions", assumption)
            event = CheckpointEvent(session_id=project_id, checkpoint="assumptions", item_id=assumption.assumption_id, action=decision.action, before_value=before, after_value={"founder_decision": decision.action, "founder_edit": decision.founder_edit})
            repo.put_domain("checkpoint_events", event)
            event_ids.append(event.event_id)
        try:
            continue_after_assumption_checkpoint(session, rows, repo.domain)
        except WorkflowError as exc:
            repo.close()
            raise ApiServiceError("checkpoint_invalid", str(exc), 409)
        repo.put_domain("sessions", session)
        repo.close()
        return session, event_ids[0]

    def evidence(self, owner_id: str, project_id: UUID):
        repo = self.repo(); self._owned(project_id, owner_id, repo); rows = repo.list_domain("evidence", project_id); repo.close(); return rows

    def experiments(self, owner_id: str, project_id: UUID):
        repo = self.repo(); self._owned(project_id, owner_id, repo); rows = repo.list_domain("experiments", project_id); repo.close(); return rows

    def red_team_records(self, owner_id: str, project_id: UUID):
        repo = self.repo()
        self._owned(project_id, owner_id, repo)
        findings = repo.list_domain("findings", project_id)
        adversarial = repo.list_domain("adversarial_analyses", project_id)
        evidence = {item.evidence_id: item for item in repo.list_domain("evidence", project_id)}
        sources = {item.source_id: item for item in repo.list_domain("sources", project_id)}
        for record in [*findings, *adversarial]:
            for evidence_id in record.evidence_ids:
                item = evidence.get(evidence_id)
                if item is None or item.source_id not in sources:
                    repo.close()
                    record_id = getattr(record, "finding_id", getattr(record, "analysis_id", "unknown"))
                    raise ApiServiceError("data_integrity_error", "A persisted Red Team record references evidence outside this project", 500, {"record_id": str(record_id), "evidence_id": str(evidence_id)})
        repo.close()
        return findings, adversarial, evidence, sources

    def approve_experiment(self, owner_id: str, project_id: UUID, data: ExperimentDecision):
        repo = self.repo(); session = self._owned(project_id, owner_id, repo); rows = repo.list_domain("experiments", project_id)
        if len(rows) != 1 or rows[0].experiment_id != data.experiment_id:
            repo.close(); raise ApiServiceError("experiment_invalid", "Exactly one existing experiment must be selected", 409)
        if data.action != "approved":
            repo.close(); raise ApiServiceError("experiment_required", "The vertical slice requires one approved experiment", 409)
        experiment = rows[0]
        before = {"human_approval_status": experiment.human_approval_status, "founder_edit": experiment.founder_edit}
        experiment.human_approval_status = "approved"
        experiment.founder_edit = data.founder_edit
        repo.put_domain("experiments", experiment)
        event = CheckpointEvent(session_id=project_id, checkpoint="experiment", item_id=experiment.experiment_id, action=data.action, before_value=before, after_value={"human_approval_status": "approved", "founder_edit": data.founder_edit})
        repo.put_domain("checkpoint_events", event)
        try:
            complete_after_experiment_checkpoint(session, rows, repo.domain)
        except WorkflowError as exc:
            repo.close(); raise ApiServiceError("checkpoint_invalid", str(exc), 409)
        repo.put_domain("sessions", session)
        repo.close()
        return session, event.event_id

    def brief(self, owner_id: str, project_id: UUID):
        repo = self.repo()
        session = self._owned(project_id, owner_id, repo)
        sources = repo.list_domain("sources", project_id)
        evidence = repo.list_domain("evidence", project_id)
        assumptions = repo.list_domain("assumptions", project_id)
        findings = repo.list_domain("findings", project_id)
        experiments = repo.list_domain("experiments", project_id)
        adversarial = repo.list_domain("adversarial_analyses", project_id)
        content = build_decision_brief(session, sources, evidence, assumptions, findings, experiments, adversarial)
        repo.close()
        return session, content
