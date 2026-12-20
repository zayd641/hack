# Audace full-stack architecture

## Runtime

The application is split into a React/Vite client and a FastAPI service. The browser calls the API through `/api`; during local development Vite proxies those calls to `127.0.0.1:8766`. The FastAPI service persists projects, sources, jobs, checkpoints, findings, experiments, and Decision Brief data in a dedicated SQLite database selected by `FVR_API_DB`.

## Workflow

1. The founder creates a project and records the decision question.
2. Research sources are entered explicitly.
3. A Fixture or local Live job is created and persisted.
4. The backend validates workflow transitions and stores assumptions, evidence, Red Team findings, and provenance.
5. The founder reviews the output at the required human checkpoints.
6. The backend creates and restores the Decision Brief.

## Public-demo boundary

GitHub Pages serves the root static Fixture showcase. It contains synthetic browser-local data and does not connect to the FastAPI service. This is deliberate: GitHub Pages cannot run the backend, and the current backend identity mechanism is development-only.

A public full-stack deployment is a separate release. Before it is enabled, the backend needs server-issued authentication, CSRF/session protection, rate limiting, request-size limits, safe error redaction, controlled CORS, synthetic-only production data, backups, and monitoring. The `X-Dev-Identity` header must not be used as public authentication.

## Responsible AI boundary

Fixture output is deterministic demonstration content and must not be described as verified research or semantic validation. Live inference is local-only and must never silently fall back to Fixture output. Human approval remains mandatory before an experiment or final decision is treated as accepted.
