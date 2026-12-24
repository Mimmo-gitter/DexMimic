"""Durable SQLite offline spool (`offline_spool.db`) for zero-loss upload on reconnect."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol


class UploadBackendProtocol(Protocol):
    async def upload_session_bundle(self, bundle_dict: dict[str, Any]) -> str:
        """Upload session + telemetry batches + events; return remote session_id."""
        ...


class OfflineBuffer:
    """Thread-safe SQLite spool queueing completed sessions, telemetry batches, and events."""

    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "offline_spool.db"
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS pending_sessions (
                    local_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT
                );

                CREATE TABLE IF NOT EXISTS pending_telemetry_batches (
                    batch_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    local_session_id TEXT NOT NULL,
                    samples_json TEXT NOT NULL,
                    sample_count INTEGER NOT NULL,
                    FOREIGN KEY (local_session_id) REFERENCES pending_sessions(local_id)
                        ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS pending_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    local_session_id TEXT NOT NULL,
                    event_json TEXT NOT NULL,
                    FOREIGN KEY (local_session_id) REFERENCES pending_sessions(local_id)
                        ON DELETE CASCADE
                );
                """
            )

    def enqueue_session(
        self,
        bundle: dict[str, Any],
        *,
        batch_size: int = 1000,
    ) -> str:
        """Persist a full session bundle atomically into the SQLite spool."""
        local_id = str(uuid.uuid4())
        samples: list[dict[str, Any]] = list(bundle.get("samples", []))
        events: list[dict[str, Any]] = list(bundle.get("events", []))
        metadata = {k: v for k, v in bundle.items() if k not in ("samples", "events")}
        now_iso = datetime.now(UTC).isoformat()

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO pending_sessions (local_id, title, metadata_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    local_id,
                    str(metadata.get("title", "Offline Session")),
                    json.dumps(metadata),
                    now_iso,
                ),
            )
            for idx in range(0, len(samples), batch_size):
                chunk = samples[idx : idx + batch_size]
                conn.execute(
                    """
                    INSERT INTO pending_telemetry_batches
                        (local_session_id, samples_json, sample_count)
                    VALUES (?, ?, ?)
                    """,
                    (local_id, json.dumps(chunk), len(chunk)),
                )
            for ev in events:
                conn.execute(
                    """
                    INSERT INTO pending_events (local_session_id, event_json)
                    VALUES (?, ?)
                    """,
                    (local_id, json.dumps(ev)),
                )
        return local_id

    def get_queue_counts(self) -> dict[str, int]:
        with self._lock, self._connect() as conn:
            sessions = int(conn.execute("SELECT COUNT(*) FROM pending_sessions").fetchone()[0])
            batches = int(
                conn.execute("SELECT COUNT(*) FROM pending_telemetry_batches").fetchone()[0]
            )
            samples = int(
                conn.execute(
                    "SELECT COALESCE(SUM(sample_count), 0) FROM pending_telemetry_batches"
                ).fetchone()[0]
            )
            events = int(conn.execute("SELECT COUNT(*) FROM pending_events").fetchone()[0])
        return {
            "sessions": sessions,
            "telemetry_batches": batches,
            "samples": samples,
            "events": events,
        }

    def list_pending_sessions(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT local_id, title, metadata_json, created_at, attempts, last_error
                FROM pending_sessions
                ORDER BY created_at ASC
                """
            ).fetchall()
            out: list[dict[str, Any]] = []
            for row in rows:
                local_id = str(row["local_id"])
                batches = conn.execute(
                    """
                    SELECT samples_json FROM pending_telemetry_batches
                    WHERE local_session_id = ?
                    ORDER BY batch_id ASC
                    """,
                    (local_id,),
                ).fetchall()
                ev_rows = conn.execute(
                    """
                    SELECT event_json FROM pending_events
                    WHERE local_session_id = ?
                    ORDER BY event_id ASC
                    """,
                    (local_id,),
                ).fetchall()
                samples: list[dict[str, Any]] = []
                for b in batches:
                    samples.extend(json.loads(b["samples_json"]))
                events = [json.loads(e["event_json"]) for e in ev_rows]
                meta = json.loads(row["metadata_json"])
                out.append(
                    {
                        "local_id": local_id,
                        "attempts": int(row["attempts"]),
                        "last_error": row["last_error"],
                        "bundle": {**meta, "samples": samples, "events": events},
                    }
                )
            return out

    def mark_uploaded(self, local_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM pending_sessions WHERE local_id = ?", (local_id,))

    def record_failure(self, local_id: str, error_msg: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE pending_sessions
                SET attempts = attempts + 1, last_error = ?
                WHERE local_id = ?
                """,
                (error_msg[:500], local_id),
            )

    async def flush_all(self, sync_client: UploadBackendProtocol) -> dict[str, Any]:
        """Attempt to upload all queued sessions in FIFO order, keeping failures durable."""
        pending = self.list_pending_sessions()
        uploaded_ids: list[str] = []
        failed: list[dict[str, str]] = []

        for item in pending:
            local_id = item["local_id"]
            try:
                remote_id = await sync_client.upload_session_bundle(item["bundle"])
                self.mark_uploaded(local_id)
                uploaded_ids.append(remote_id)
            except Exception as exc:
                self.record_failure(local_id, str(exc))
                failed.append({"local_id": local_id, "error": str(exc)})

        return {
            "attempted": len(pending),
            "uploaded": len(uploaded_ids),
            "remote_session_ids": uploaded_ids,
            "failed": failed,
            "remaining": self.get_queue_counts(),
        }
