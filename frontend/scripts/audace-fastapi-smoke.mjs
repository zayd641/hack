#!/usr/bin/env node

const origin = process.env.AUDACE_API_ORIGIN || 'http://127.0.0.1:8766'
const identity = `audace-sprint2-smoke-${Date.now()}`

async function request(path, options = {}) {
  const headers = { Accept: 'application/json', 'X-Dev-Identity': identity, ...(options.headers || {}) }
  if (options.body) headers['Content-Type'] = 'application/json'
  const response = await fetch(`${origin}${path}`, { ...options, headers })
  const body = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(`${options.method || 'GET'} ${path} -> ${response.status}: ${body.message || body.detail || 'request failed'}`)
  return body
}

const assert = (condition, message) => { if (!condition) throw new Error(message) }

const project = await request('/v1/projects', {
  method: 'POST',
  body: JSON.stringify({
    idea: 'Audace Sprint 2 smoke project',
    target_customer: 'Student founders',
    decision_to_validate: 'Will founders use an evidence-first decision workflow?',
    market_context: 'Controlled local integration test',
    mode: 'fixture',
  }),
})
const id = project.project_id
await request(`/v1/projects/${id}/sources`, {
  method: 'POST',
  body: JSON.stringify({
    title: 'Controlled founder interview',
    text: 'Three founders said that reviewing assumptions before building would be useful, but none had yet paid for a dedicated workflow.',
  }),
})
const job = await request(`/v1/projects/${id}/analysis-jobs`, { method: 'POST', headers: { 'Idempotency-Key': `audace-smoke-${id}` }, body: JSON.stringify({ mode: 'fixture' }) })
let current = job
for (let attempt = 0; attempt < 40 && (current.status === 'queued' || current.status === 'running'); attempt += 1) {
  await new Promise((resolve) => setTimeout(resolve, 250))
  current = await request(`/v1/jobs/${job.job_id}`)
}
assert(current.status === 'succeeded', `fixture job did not succeed: ${current.status}`)
const bundle = await request(`/v1/projects/${id}`)
assert(bundle.sources.length === 1, 'expected one source')
assert(bundle.assumptions.length > 0, 'expected assumptions')
assert(bundle.evidence.length > 0, 'expected evidence')
assert(bundle.experiments.length === 1, 'expected exactly one experiment')
await request(`/v1/projects/${id}/checkpoints/assumptions`, { method: 'POST', body: JSON.stringify({ decisions: bundle.assumptions.map((a) => ({ assumption_id: a.assumption_id, action: 'accepted' })) }) })
const checkpoint2Bundle = await request(`/v1/projects/${id}`)
const checkpoint = await request(`/v1/projects/${id}/checkpoints/experiment`, { method: 'POST', body: JSON.stringify({ experiment_id: checkpoint2Bundle.experiments[0].experiment_id, action: 'approved' }) })
assert(checkpoint.status === 'completed', `expected completed checkpoint: ${checkpoint.status}`)
const brief = await request(`/v1/projects/${id}/decision-brief`)
assert(typeof brief.content === 'string' && brief.content.length > 100, 'expected persisted decision brief')
const restored = await request(`/v1/projects/${id}`)
assert(restored.project.status === 'completed', 'expected completed project after restoration')
console.log(JSON.stringify({ ok: true, project_id: id, job_status: current.status, source_count: restored.sources.length, evidence_count: restored.evidence.length, assumption_count: restored.assumptions.length, experiment_count: restored.experiments.length, final_status: restored.project.status, brief_chars: brief.content.length }))
