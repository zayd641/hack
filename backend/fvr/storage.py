from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from .models import AdversarialAnalysis, Assumption, CheckpointEvent, Evidence, Experiment, Finding, Session, Source

TABLES = {
    "sessions": Session,
    "sources": Source,
    "evidence": Evidence,
    "assumptions": Assumption,
    "findings": Finding,
    "adversarial_analyses": AdversarialAnalysis,
    "experiments": Experiment,
    "checkpoint_events": CheckpointEvent,
}

ID_FIELDS = {
    "sessions": "session_id",
    "sources": "source_id",
    "evidence": "evidence_id",
    "assumptions": "assumption_id",
    "findings": "finding_id",
    "adversarial_analyses": "analysis_id",
    "experiments": "experiment_id",
    "checkpoint_events": "event_id",
}


class Repository:
    def __init__(self, path: str | Path = "fvr.sqlite3"):
        self.path = str(path)
        self.conn = sqlite3.connect(self.path)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._init()

    def _init(self) -> None:
        for table in TABLES:
            self.conn.execute(f"CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY, session_id TEXT NOT NULL, payload TEXT NOT NULL)")
        self.conn.commit()

    def put(self, table: str, item: BaseModel) -> None:
        if table not in TABLES:
            raise ValueError(f"Unknown table: {table}")
        data = item.model_dump(mode="json")
        session_id = str(data.get("session_id", data.get("session_id")))
        item_id = str(data[ID_FIELDS[table]])
        if table == "evidence":
            source_id = str(data["source_id"])
            row = self.conn.execute("SELECT payload FROM sources WHERE id=?", (source_id,)).fetchone()
            if not row:
                raise ValueError("Evidence references a nonexistent source")
            source = Source.model_validate(json.loads(row[0]))
            if source.extraction_status not in {"success", "partial"}:
                raise ValueError("Evidence references a source that was not successfully retrieved")
            if not source.extracted_content or data["exact_excerpt"] not in source.extracted_content:
                raise ValueError("Evidence excerpt does not match stored source content")
        self.conn.execute(f"INSERT OR REPLACE INTO {table}(id, session_id, payload) VALUES (?, ?, ?)", (item_id, session_id, json.dumps(data)))
        self.conn.commit()

    def list(self, table: str, session_id: UUID) -> list[BaseModel]:
        model = TABLES[table]
        rows = self.conn.execute(f"SELECT payload FROM {table} WHERE session_id=? ORDER BY rowid", (str(session_id),)).fetchall()
        return [model.model_validate(json.loads(row[0])) for row in rows]

    def get_session(self, session_id: UUID) -> Session | None:
        row = self.conn.execute("SELECT payload FROM sessions WHERE id=?", (str(session_id),)).fetchone()
        return Session.model_validate(json.loads(row[0])) if row else None

    def export_session(self, session_id: UUID) -> dict[str, Any]:
        return {table: [item.model_dump(mode="json") for item in self.list(table, session_id)] for table in TABLES if table != "sessions"} | {"session": self.get_session(session_id).model_dump(mode="json") if self.get_session(session_id) else None}

    def delete_session(self, session_id: UUID) -> None:
        for table in TABLES:
            self.conn.execute(f"DELETE FROM {table} WHERE session_id=?", (str(session_id),))
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
