from __future__ import annotations

import os
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from api_models import (
    AnalysisStart, AssumptionDecisions, AssumptionResponse, CheckpointResponse,
    AdversarialAnalysisResponse, DecisionBriefResponse, ErrorResponse,
    EvidenceResponse, ExperimentDecision, ExperimentResponse, JobResponse,
    PastedSourceCreate, ProjectCreate, ProjectPatch, ProjectResponse,
    RedTeamEvidenceReference, RedTeamFindingResponse, SourceResponse,
)
from api_services import ApiServiceError, ProjectService

DB_PATH = os.getenv("FVR_API_DB", "fvr_api.sqlite3")


def service() -> ProjectService:
    return ProjectService(DB_PATH)


def enum_value(value):
    return getattr(value, "value", value)


def dev_identity(x_dev_identity: str | None = Header(default=None, alias="X-Dev-Identity")) -> str:
    if not x_dev_identity or len(x_dev_identity) > 100 or any(ord(c) < 33 for c in x_dev_identity):
        raise HTTPException(status_code=401, detail="X-Dev-Identity is required for local development; this is not production authentication")
    return x_dev_identity


def project_response(s) -> ProjectResponse:
    return ProjectResponse(project_id=s.session_id, idea=s.idea, target_customer=s.target_customer, decision_to_validate=s.decision_to_validate, market_context=s.market_context, mode=enum_value(s.mode), status=enum_value(s.status), updated_at=s.updated_at)


def job_response(row) -> JobResponse:
    return JobResponse(job_id=UUID(row['job_id']), project_id=UUID(row['project_id']), owner_id=row['owner_id'], mode=row['mode'], status=row['status'], progress=row['progress'], stage=row.get('stage', 'queued'), error_code=row.get('error_code'), result_reference=row.get('result_reference'), created_at=row['created_at'], started_at=row.get('started_at'), completed_at=row.get('completed_at'), metrics=row.get('metrics', {}))


@asynccontextmanager
async def lifespan(app: FastAPI):
    ProjectService(DB_PATH).recover_jobs()
    yield


app = FastAPI(title="Founder Validation Red Team API", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request.state.request_id = request.headers.get("X-Request-ID", str(uuid4()))
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    return response


def error_payload(request: Request, code: str, message: str, details: dict | None = None):
    return JSONResponse(status_code=400, content=ErrorResponse(code=code, message=message, request_id=request.state.request_id, details=details or {}).model_dump(mode="json"))


@app.exception_handler(ApiServiceError)
async def service_error_handler(request: Request, exc: ApiServiceError):
    payload=ErrorResponse(code=exc.code,message=str(exc),request_id=request.state.request_id,details=exc.details).model_dump(mode="json")
    return JSONResponse(status_code=exc.status_code,content=payload)


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, str) else "HTTP request failed"
    payload=ErrorResponse(code="http_error",message=detail,request_id=request.state.request_id,details={}).model_dump(mode="json")
    return JSONResponse(status_code=exc.status_code,content=payload,headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    payload=ErrorResponse(code="validation_error",message="Request validation failed",request_id=request.state.request_id,details={"errors":exc.errors()}).model_dump(mode="json")
    return JSONResponse(status_code=422,content=payload)


@app.get("/healthz")
def healthz(): return {"status":"ok","mode":"fixture-first","authentication":"development-identity-only"}


@app.post("/v1/projects", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(data: ProjectCreate, owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)):
    return project_response(svc.create(owner,data))


@app.get("/v1/projects", response_model=list[ProjectResponse])
def list_projects(owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)):
    return [project_response(s) for s in svc.list(owner)]


@app.get("/v1/projects/{project_id}")
def get_project(project_id: UUID, owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)):
    s=svc.get(owner,project_id)
    return {"project":project_response(s),"sources":svc_source_list(svc,owner,project_id),"assumptions":svc_assumptions(svc,owner,project_id),"evidence":svc_evidence(svc,owner,project_id),"experiments":svc_experiments(svc,owner,project_id)}


@app.patch("/v1/projects/{project_id}", response_model=ProjectResponse)
def patch_project(project_id: UUID, data: ProjectPatch, owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)):
    return project_response(svc.patch(owner,project_id,data))


@app.post("/v1/projects/{project_id}/sources", response_model=SourceResponse, status_code=status.HTTP_201_CREATED)
def add_source(project_id: UUID, data: PastedSourceCreate, owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)):
    s=svc.add_source(owner,project_id,data.title,data.text)
    return SourceResponse(source_id=s.source_id,title=s.page_title or s.url,extraction_status=enum_value(s.extraction_status),limitations=s.known_limitations)


@app.post("/v1/projects/{project_id}/analysis-jobs", response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
def start_job(project_id: UUID, data: AnalysisStart, request: Request, owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)):
    key=request.headers.get("Idempotency-Key")
    if not key or len(key)<16: raise ApiServiceError('idempotency_key_required','Idempotency-Key must be at least 16 characters',400)
    return job_response(svc.start_job(owner,project_id,data.mode,key))


@app.get("/v1/jobs/{job_id}", response_model=JobResponse)
def get_job(job_id: UUID, owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)):
    return job_response(svc.job(owner,job_id))


@app.delete("/v1/jobs/{job_id}", response_model=JobResponse)
def cancel_job(job_id: UUID, owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)):
    return job_response(svc.cancel_job(owner, job_id))


def svc_source_list(svc,owner,pid):
    repo=svc.repo(); svc._owned(pid,owner,repo); rows=repo.list_domain('sources',pid); repo.close(); return [SourceResponse(source_id=s.source_id,title=s.page_title or s.url,extraction_status=enum_value(s.extraction_status),limitations=s.known_limitations) for s in rows]

def svc_assumptions(svc,owner,pid):
    return [AssumptionResponse(assumption_id=a.assumption_id,statement=a.statement,impact=a.impact,uncertainty=a.uncertainty,risk_score=a.risk_score,evidence_status=enum_value(a.evidence_status),founder_decision=enum_value(a.founder_decision)) for a in svc.assumptions(owner,pid)]

def svc_evidence(svc,owner,pid):
    return [EvidenceResponse(evidence_id=e.evidence_id,source_id=e.source_id,exact_excerpt=e.exact_excerpt,related_business_claim=e.related_business_claim,relationship=enum_value(e.relationship),validation_status=e.validation_status) for e in svc.evidence(owner,pid)]

def svc_experiments(svc,owner,pid):
    return [ExperimentResponse(experiment_id=e.experiment_id,target_assumption_id=e.target_assumption_id,proposed_activity=e.proposed_activity,success_signal=e.success_signal,failure_signal=e.failure_signal,human_approval_status=e.human_approval_status) for e in svc.experiments(owner,pid)]

def red_team_provenance(label: str) -> str:
    if label == "source_supported": return "source-supported"
    if label == "live_schema_validated": return "model-generated"
    if label == "fixture_supported": return "fixture-deterministic"
    if label == "hypothetical": return "hypothetical"
    return "unknown"

def red_team_origin(label: str) -> str:
    if label == "live_schema_validated": return "model-generated"
    if label == "fixture_supported": return "fixture-generated"
    return "unknown"

def red_team_evidence_basis(evidence_ids, evidence_by_id) -> str:
    if not evidence_ids:
        return "hypothesis"
    kinds = {getattr(evidence_by_id[evidence_id], "observation_or_inference", "unknown") for evidence_id in evidence_ids}
    if kinds == {"observation"}:
        return "direct evidence"
    if kinds == {"inference"}:
        return "inference"
    return "unknown"

def red_team_assumption_relationship(evidence_ids, evidence_by_id) -> str:
    if not evidence_ids:
        return "insufficient"
    relationships = {enum_value(evidence_by_id[evidence_id].relationship) for evidence_id in evidence_ids}
    mapped = {"supporting": "supporting", "contradicting": "contradicting", "contextual": "neutral"}
    values = {mapped.get(value, "ambiguous") for value in relationships}
    if len(values) == 1:
        return values.pop()
    return "ambiguous"

def red_team_validation_status() -> str:
    return "not independently validated"

def red_team_structural_validation_status() -> str:
    return "structurally validated"

def red_team_refs(evidence_ids, evidence_by_id, sources_by_id):
    refs = []
    limitations = []
    for evidence_id in evidence_ids:
        evidence = evidence_by_id[evidence_id]
        source = sources_by_id[evidence.source_id]
        refs.append(RedTeamEvidenceReference(evidence_id=evidence.evidence_id, source_id=evidence.source_id, exact_excerpt=evidence.exact_excerpt, relationship=enum_value(evidence.relationship), validation_status=evidence.validation_status, source_title=source.page_title or source.url, source_limitations=source.known_limitations))
        for limitation in (source.known_limitations, evidence.limitations):
            if limitation and limitation not in limitations: limitations.append(limitation)
    return refs, limitations

def svc_red_team_findings(svc, owner, pid):
    findings, _, evidence, sources = svc.red_team_records(owner, pid)
    result = []
    for finding in findings:
        refs, limitations = red_team_refs(finding.evidence_ids, evidence, sources)
        result.append(RedTeamFindingResponse(finding_id=finding.finding_id, assumption_id=finding.assumption_id, category=finding.finding_type, statement=finding.statement, reasoning_note=finding.reasoning_note, severity=finding.severity, status=finding.status, provenance=red_team_provenance(finding.semantic_support_label), semantic_support_label=finding.semantic_support_label, finding_origin=red_team_origin(finding.semantic_support_label), evidence_basis=red_team_evidence_basis(finding.evidence_ids, evidence), assumption_relationship=red_team_assumption_relationship(finding.evidence_ids, evidence), validation_status=red_team_validation_status(), structural_validation_status=red_team_structural_validation_status(), evidence_ids=finding.evidence_ids, evidence_references=refs, limitations=limitations))
    return result

def svc_adversarial_analysis(svc, owner, pid):
    _, analyses, evidence, sources = svc.red_team_records(owner, pid)
    result = []
    for analysis in analyses:
        refs, limitations = red_team_refs(analysis.evidence_ids, evidence, sources)
        result.append(AdversarialAnalysisResponse(analysis_id=analysis.analysis_id, assumption_id=analysis.assumption_id, strongest_counterargument=analysis.strongest_counterargument, alternative_explanation=analysis.alternative_explanation, potential_biases=analysis.potential_biases, falsifying_evidence=analysis.falsifying_evidence, missing_information=analysis.missing_information, practical_experiment=analysis.practical_experiment, support_status=analysis.support_status, provenance=red_team_provenance(analysis.support_status), finding_origin=red_team_origin(analysis.support_status), evidence_basis=red_team_evidence_basis(analysis.evidence_ids, evidence), assumption_relationship=red_team_assumption_relationship(analysis.evidence_ids, evidence), validation_status=red_team_validation_status(), structural_validation_status=red_team_structural_validation_status(), evidence_ids=analysis.evidence_ids, evidence_references=refs, limitations=limitations))
    return result


@app.get("/v1/projects/{project_id}/assumptions", response_model=list[AssumptionResponse])
def get_assumptions(project_id: UUID, owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)): return svc_assumptions(svc,owner,project_id)


@app.post("/v1/projects/{project_id}/checkpoints/assumptions", response_model=CheckpointResponse)
def decide_assumptions(project_id: UUID, data: AssumptionDecisions, owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)):
    s,event=svc.decide_assumptions(owner,project_id,data); return CheckpointResponse(project_id=project_id,status=enum_value(s.status),audit_event_id=event)


@app.get("/v1/projects/{project_id}/evidence", response_model=list[EvidenceResponse])
def get_evidence(project_id: UUID, owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)): return svc_evidence(svc,owner,project_id)


@app.get("/v1/projects/{project_id}/experiments", response_model=list[ExperimentResponse])
def get_experiments(project_id: UUID, owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)): return svc_experiments(svc,owner,project_id)


@app.get("/v1/projects/{project_id}/red-team-findings", response_model=list[RedTeamFindingResponse])
def get_red_team_findings(project_id: UUID, owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)): return svc_red_team_findings(svc,owner,project_id)


@app.get("/v1/projects/{project_id}/adversarial-analysis", response_model=list[AdversarialAnalysisResponse])
def get_adversarial_analysis(project_id: UUID, owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)): return svc_adversarial_analysis(svc,owner,project_id)


@app.post("/v1/projects/{project_id}/checkpoints/experiment", response_model=CheckpointResponse)
def approve_experiment(project_id: UUID, data: ExperimentDecision, owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)):
    s,event=svc.approve_experiment(owner,project_id,data); return CheckpointResponse(project_id=project_id,status=enum_value(s.status),audit_event_id=event)


@app.get("/v1/projects/{project_id}/decision-brief", response_model=DecisionBriefResponse)
def get_brief(project_id: UUID, owner: str = Depends(dev_identity), svc: ProjectService = Depends(service)):
    s,content=svc.brief(owner,project_id); return DecisionBriefResponse(project_id=project_id,content=content,generated_at=s.updated_at)
