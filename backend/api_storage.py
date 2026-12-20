from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4

from fvr.models import Session
from fvr.storage import Repository


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class RepositoryProtocol(Protocol):
    def put(self, table: str, item): ...
    def list(self, table: str, session_id: UUID): ...


class ApiRepository:
    """API persistence facade; domain records still use the existing Repository."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        self.domain = Repository(self.path)
        self.conn = self.domain.conn
        self.conn.execute("PRAGMA busy_timeout=5000")
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS api_project_owners (
                project_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS api_jobs (
                job_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, owner_id TEXT NOT NULL,
                mode TEXT NOT NULL, status TEXT NOT NULL, progress INTEGER NOT NULL, stage TEXT NOT NULL DEFAULT 'queued',
                error_code TEXT, result_reference TEXT, idempotency_key TEXT NOT NULL,
                created_at TEXT NOT NULL, started_at TEXT, completed_at TEXT,
                metrics_json TEXT NOT NULL DEFAULT '{}',
                UNIQUE(owner_id, project_id, idempotency_key)
            );
            """
        )
        columns = {row[1] for row in self.conn.execute("PRAGMA table_info(api_jobs)").fetchall()}
        if "metrics_json" not in columns:
            self.conn.execute("ALTER TABLE api_jobs ADD COLUMN metrics_json TEXT NOT NULL DEFAULT '{}'")
        if "stage" not in columns:
            self.conn.execute("ALTER TABLE api_jobs ADD COLUMN stage TEXT NOT NULL DEFAULT 'queued'")
        self.conn.commit()

    def close(self) -> None:
        self.domain.close()

    def put_domain(self, table: str, item) -> None:
        self.domain.put(table, item)

    def list_domain(self, table: str, session_id: UUID):
        return self.domain.list(table, session_id)

    def get_session(self, project_id: UUID):
        return self.domain.get_session(project_id)

    def claim_project(self, project_id: UUID, owner_id: str) -> None:
        row = self.conn.execute("SELECT owner_id FROM api_project_owners WHERE project_id=?", (str(project_id),)).fetchone()
        if row and row[0] != owner_id:
            raise PermissionError("project is not owned by this development identity")
        if not row:
            self.conn.execute("INSERT INTO api_project_owners(project_id, owner_id) VALUES (?, ?)", (str(project_id), owner_id))
            self.conn.commit()

    def owner_of(self, project_id: UUID) -> str | None:
        row = self.conn.execute("SELECT owner_id FROM api_project_owners WHERE project_id=?", (str(project_id),)).fetchone()
        return row[0] if row else None

    def create_job(self, project_id: UUID, owner_id: str, mode: str, idempotency_key: str) -> dict:
        job_id = str(uuid4()); created = utcnow()
        try:
            self.conn.execute(
                "INSERT INTO api_jobs(job_id, project_id, owner_id, mode, status, progress, idempotency_key, created_at) VALUES (?, ?, ?, ?, 'queued', 0, ?, ?)",
                (job_id, str(project_id), owner_id, mode, idempotency_key, created),
            )
            self.conn.commit()
        except sqlite3.IntegrityError:
            row = self.conn.execute("SELECT * FROM api_jobs WHERE owner_id=? AND project_id=? AND idempotency_key=?", (owner_id, str(project_id), idempotency_key)).fetchone()
            if not row:
                raise
            return self._job_row(row)
        row = self.conn.execute("SELECT * FROM api_jobs WHERE job_id=?", (job_id,)).fetchone()
        return self._job_row(row)

    def get_job_by_idempotency(self, project_id: UUID, owner_id: str, idempotency_key: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM api_jobs WHERE owner_id=? AND project_id=? AND idempotency_key=?",
            (owner_id, str(project_id), idempotency_key),
        ).fetchone()
        return self._job_row(row) if row else None

    def get_job(self, job_id: UUID, owner_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM api_jobs WHERE job_id=? AND owner_id=?", (str(job_id), owner_id)).fetchone()
        return self._job_row(row) if row else None

    def active_job_for_project(self, project_id: UUID) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM api_jobs WHERE project_id=? AND status IN ('queued','running') ORDER BY created_at DESC LIMIT 1",
            (str(project_id),),
        ).fetchone()
        return self._job_row(row) if row else None

    def recoverable_jobs(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM api_jobs WHERE status IN ('queued','running') ORDER BY created_at").fetchall()
        return [self._job_row(row) for row in rows]

    def requeue_job(self, job_id: UUID) -> None:
        self.conn.execute("UPDATE api_jobs SET status='queued', progress=0, stage='recovered', started_at=NULL WHERE job_id=? AND status='running'", (str(job_id),))
        self.conn.commit()

    def cancel_queued_job(self, job_id: UUID, owner_id: str) -> bool:
        cur = self.conn.execute(
            "UPDATE api_jobs SET status='cancelled', progress=0, stage='cancelled', error_code='job_cancelled', completed_at=? WHERE job_id=? AND owner_id=? AND status='queued'",
            (utcnow(), str(job_id), owner_id),
        )
        self.conn.commit()
        return cur.rowcount == 1

    def claim_queued_job(self, job_id: UUID) -> bool:
        cur = self.conn.execute("UPDATE api_jobs SET status='running', progress=5, stage='starting', started_at=? WHERE job_id=? AND status='queued'", (utcnow(), str(job_id)))
        self.conn.commit(); return cur.rowcount == 1

    def update_stage(self, job_id: UUID, stage: str, progress: int) -> None:
        self.conn.execute("UPDATE api_jobs SET stage=?, progress=? WHERE job_id=? AND status='running'", (stage, progress, str(job_id)))
        self.conn.commit()

    def finish_job(self, job_id: UUID, status: str, progress: int, error_code: str | None = None, result_reference: str | None = None, metrics: dict | None = None, stage: str | None = None) -> None:
        final_stage = stage or ("completed" if status == "succeeded" else status)
        self.conn.execute("UPDATE api_jobs SET status=?, progress=?, stage=?, error_code=?, result_reference=?, metrics_json=?, completed_at=? WHERE job_id=?", (status, progress, final_stage, error_code, result_reference, json.dumps(metrics or {}), utcnow(), str(job_id)))
        self.conn.commit()

    @staticmethod
    def _job_row(row) -> dict:
        if row is None: return {}
        stage_values = {"queued", "starting", "recovered", "cancelled", "fixture_workflow", "evidence_mapping", "assumption_extraction", "contradiction_identification", "adversarial_analysis", "alternative_explanation", "experiment_generation", "workflow_complete", "failed_safely", "succeeded", "failed", "running"}
        if len(row) == 14 and row[6] in stage_values:
            keys=['job_id','project_id','owner_id','mode','status','progress','stage','error_code','result_reference','idempotency_key','created_at','started_at','completed_at','metrics_json']
        else:
            keys=['job_id','project_id','owner_id','mode','status','progress','error_code','result_reference','idempotency_key','created_at','started_at','completed_at','metrics_json','stage']
        result = dict(zip(keys,row))
        result.setdefault('stage', 'queued')
        result['metrics'] = json.loads(result.pop('metrics_json') or '{}')
        return result
