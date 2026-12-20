export type Mode = 'fixture' | 'live'
export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'

export interface Project { project_id: string; idea: string; target_customer: string; decision_to_validate: string; market_context: string; mode: Mode; status: string; updated_at: string }
export interface Source { source_id: string; title: string; extraction_status: string; limitations: string }
export interface Assumption { assumption_id: string; statement: string; impact: number; uncertainty: number; risk_score: number | null; evidence_status: string; founder_decision: string }
export interface Evidence { evidence_id: string; source_id: string; exact_excerpt: string; related_business_claim: string; relationship: string; validation_status: string }
export interface Experiment { experiment_id: string; target_assumption_id: string; proposed_activity: string; success_signal: string; failure_signal: string; human_approval_status: string }
export interface RedTeamEvidenceReference { evidence_id: string; source_id: string; exact_excerpt: string; relationship: string; validation_status: string; source_title: string; source_limitations: string }
export interface RedTeamFinding { finding_id: string; assumption_id: string | null; category: string; statement: string; reasoning_note: string; severity: string; status: string; provenance: string; semantic_support_label: string; finding_origin: string; evidence_basis: string; assumption_relationship: string; validation_status: string; structural_validation_status: string; evidence_ids: string[]; evidence_references: RedTeamEvidenceReference[]; limitations: string[] }
export interface AdversarialAnalysis { analysis_id: string; assumption_id: string; strongest_counterargument: string; alternative_explanation: string; potential_biases: string[]; falsifying_evidence: string; missing_information: string; practical_experiment: string; support_status: string; provenance: string; finding_origin: string; evidence_basis: string; assumption_relationship: string; validation_status: string; structural_validation_status: string; evidence_ids: string[]; evidence_references: RedTeamEvidenceReference[]; limitations: string[] }
export interface Job { job_id: string; project_id: string; owner_id: string; mode: Mode; status: JobStatus; progress: number; stage: string; error_code: string | null; result_reference: string | null; created_at: string; started_at: string | null; completed_at: string | null; metrics: Record<string, unknown> }
export interface ProjectBundle { project: Project; sources: Source[]; assumptions: Assumption[]; evidence: Evidence[]; experiments: Experiment[] }
export interface Checkpoint { project_id: string; status: string; audit_event_id: string }
export interface DecisionBrief { project_id: string; content: string; generated_at: string }

const base = (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/api'
const identity = () => localStorage.getItem('fvr_identity') || 'founder-alpha'

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set('X-Dev-Identity', identity())
  headers.set('Accept', 'application/json')
  if (init.body) headers.set('Content-Type', 'application/json')
  const response = await fetch(`${base}${path}`, { ...init, headers })
  const body = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(body.message || body.detail || `Request failed (${response.status})`)
  return body as T
}

export const api = {
  health: () => request<{ status: string }>('/healthz'),
  listProjects: () => request<Project[]>('/v1/projects'),
  createProject: (data: Pick<Project, 'idea' | 'target_customer' | 'decision_to_validate' | 'market_context' | 'mode'>) => request<Project>('/v1/projects', { method: 'POST', body: JSON.stringify(data) }),
  getProject: (id: string) => request<ProjectBundle>(`/v1/projects/${id}`),
  patchProject: (id: string, data: Partial<Pick<Project, 'idea' | 'target_customer' | 'decision_to_validate' | 'market_context'>>) => request<Project>(`/v1/projects/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  addSource: (id: string, title: string, text: string) => request<Source>(`/v1/projects/${id}/sources`, { method: 'POST', body: JSON.stringify({ title, text }) }),
  startJob: (id: string, mode: Mode) => request<Job>(`/v1/projects/${id}/analysis-jobs`, { method: 'POST', headers: { 'Idempotency-Key': `frontend-${id}-${Date.now()}-${Math.random().toString(16).slice(2)}` }, body: JSON.stringify({ mode }) }),
  getJob: (id: string) => request<Job>(`/v1/jobs/${id}`),
  decideAssumptions: (id: string, decisions: { assumption_id: string; action: 'accepted' | 'edited' | 'merged' | 'rejected'; founder_edit?: string }[]) => request<Checkpoint>(`/v1/projects/${id}/checkpoints/assumptions`, { method: 'POST', body: JSON.stringify({ decisions }) }),
  approveExperiment: (id: string, experiment_id: string, founder_edit?: string) => request<Checkpoint>(`/v1/projects/${id}/checkpoints/experiment`, { method: 'POST', body: JSON.stringify({ experiment_id, action: 'approved', founder_edit }) }),
  getRedTeamFindings: (id: string) => request<RedTeamFinding[]>(`/v1/projects/${id}/red-team-findings`),
  getAdversarialAnalysis: (id: string) => request<AdversarialAnalysis[]>(`/v1/projects/${id}/adversarial-analysis`),
  getBrief: (id: string) => request<DecisionBrief>(`/v1/projects/${id}/decision-brief`),
}
