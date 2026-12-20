# Audace

Audace is an AI-powered business validation and critical decision-making platform for founders.

**Challenge your assumptions. Validate what matters.**

Audace helps a founder move from business context to evidence, assumptions, Red Team challenges, human checkpoints, and a decision brief. The backend remains responsible for persistence and workflow rules. The founder remains responsible for judgment.

## Repository structure

- `frontend/` — React, TypeScript, and Vite application connected to the FastAPI API.
- `backend/` — FastAPI, Pydantic, SQLite, Fixture workflow, structured Red Team routes, checkpoints, and Decision Brief service.
- `demo/` — zero-cost browser-only public Fixture showcase used by GitHub Pages.
- `docs/` — architecture and release notes.

The root `index.html` remains the GitHub Pages entrypoint. It is intentionally a static synthetic demonstration. It is not the full hosted application.

## Run the full application locally

The full application is the recommended product path. It uses a fresh SQLite database and the real HTTP workflow.

### Backend

```bash
cd backend
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
mkdir -p "$HOME/audace-data"
export FVR_API_DB="$HOME/audace-data/audace.sqlite3"
uvicorn api:app --host 127.0.0.1 --port 8766
```

### Frontend

In a second terminal:

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

Open `http://localhost:3000`. The Vite proxy sends `/api` to the backend at `127.0.0.1:8766`.

The normal Fixture journey is:

1. Create a project.
2. Paste a source.
3. Run analysis.
4. Review assumptions and evidence.
5. Inspect structured Red Team findings.
6. Complete the assumption checkpoint.
7. Approve one experiment.
8. Read the backend-generated Decision Brief.
9. Refresh and verify restoration.

## Product boundaries

Fixture mode is deterministic demonstration data. It is not verified market research or independent semantic validation. Live mode is local-only and requires a configured Ollama model; it is not part of the public GitHub Pages deployment.

Public URL ingestion remains disabled. The current API uses `X-Dev-Identity` for controlled localhost development only. The backend must not be deployed publicly until that mechanism is replaced with server-issued sessions or signed tokens, CSRF protection, rate limits, request-size limits, redacted errors, and a synthetic-only production database.

No founder-study database, historical artifact, model file, credential, or local project database belongs in this repository.
