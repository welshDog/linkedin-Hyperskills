from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from src.gate import GateResult, redact, run_gate
from src.models import Idea
from src.platforms.common import PublishRequest
from src.publisher import PublishOrchestrator

# Nothing reaches "published" without passing through "approved" by a human.
TRANSITIONS = {
    "drafted": {"pending_approval", "rejected"},
    "pending_approval": {"approved", "rejected"},
    "approved": {"scheduled", "rejected"},
    "scheduled": {"published", "failed", "approved"},  # scheduled = in flight
    "failed": {"approved"},
    "rejected": set(),
    "published": set(),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idea_id TEXT NOT NULL,
    idea_text TEXT NOT NULL,
    platform TEXT NOT NULL,
    text TEXT NOT NULL,
    state TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    gate_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    draft_id INTEGER NOT NULL,
    ts TEXT NOT NULL,
    actor TEXT NOT NULL,
    from_state TEXT,
    to_state TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class OutboxError(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _key(idea_id: str, platform: str, text: str) -> str:
    return hashlib.sha256(f"{idea_id}|{platform}|{text}".encode()).hexdigest()


class Outbox:
    def __init__(self, path: str = "bot.db") -> None:
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    # -- state machine -------------------------------------------------
    def _move(self, draft_id: int, to_state: str, actor: str, note: str = "") -> None:
        row = self.get(draft_id)
        if row is None:
            raise OutboxError(f"draft {draft_id} not found")
        if to_state not in TRANSITIONS[row["state"]]:
            raise OutboxError(f"draft {draft_id}: cannot go {row['state']} -> {to_state}")
        ts = _now().isoformat()
        with self.conn:
            # Compare-and-set so two processes can never both claim a draft.
            cur = self.conn.execute(
                "UPDATE drafts SET state=?, updated_at=? WHERE id=? AND state=?",
                (to_state, ts, draft_id, row["state"]),
            )
            if cur.rowcount != 1:
                raise OutboxError(f"draft {draft_id}: state changed concurrently")
            self.conn.execute(
                "INSERT INTO audit (draft_id, ts, actor, from_state, to_state, note) VALUES (?,?,?,?,?,?)",
                (draft_id, ts, actor, row["state"], to_state, note),
            )

    # -- drafts --------------------------------------------------------
    def add_draft(self, idea: Idea, platform: str, text: str, profile=None) -> int:
        """Gate a draft and queue it. Duplicate (idea, platform, text) returns the existing id."""
        gate = run_gate(text, platform, idea_text=idea.text, profile=profile)
        # Never persist secrets: a blocked draft is stored in redacted form only.
        text, idea_text = redact(text), redact(idea.text)
        key = _key(idea.id, platform, text)
        existing = self.conn.execute("SELECT id FROM drafts WHERE idempotency_key=?", (key,)).fetchone()
        if existing:
            return existing["id"]

        ts = _now().isoformat()
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO drafts (idea_id, idea_text, platform, text, state, idempotency_key,"
                " gate_json, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (idea.id, idea_text, platform, text, "drafted", key, gate.to_json(), ts, ts),
            )
            draft_id = cur.lastrowid
            self.conn.execute(
                "INSERT INTO audit (draft_id, ts, actor, from_state, to_state, note) VALUES (?,?,?,?,?,?)",
                (draft_id, ts, "system", None, "drafted", ""),
            )
        if gate.passed:
            self._move(draft_id, "pending_approval", "gate")
        else:
            self._move(draft_id, "rejected", "gate", "; ".join(gate.blocks))
        return draft_id

    def get(self, draft_id: int) -> Optional[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()

    def list(self, state: Optional[str] = None) -> List[sqlite3.Row]:
        if state:
            return self.conn.execute("SELECT * FROM drafts WHERE state=? ORDER BY id", (state,)).fetchall()
        return self.conn.execute("SELECT * FROM drafts ORDER BY id").fetchall()

    def audit(self, draft_id: int) -> List[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM audit WHERE draft_id=? ORDER BY id", (draft_id,)).fetchall()

    def edit(self, draft_id: int, new_text: str, actor: str, profile=None) -> GateResult:
        """Replace the text of a pending draft and re-run the gate. A failing edit rejects it."""
        row = self.get(draft_id)
        if row is None or row["state"] != "pending_approval":
            raise OutboxError("only pending_approval drafts can be edited")
        gate = run_gate(new_text, row["platform"], idea_text=row["idea_text"], profile=profile)
        new_text = redact(new_text)
        key = _key(row["idea_id"], row["platform"], new_text)
        with self.conn:
            self.conn.execute(
                "UPDATE drafts SET text=?, gate_json=?, idempotency_key=?, updated_at=? WHERE id=?",
                (new_text, gate.to_json(), key, _now().isoformat(), draft_id),
            )
        if not gate.passed:
            self._move(draft_id, "rejected", "gate", "edit failed gate: " + "; ".join(gate.blocks))
        else:
            self.conn.execute(
                "INSERT INTO audit (draft_id, ts, actor, from_state, to_state, note) VALUES (?,?,?,?,?,?)",
                (draft_id, _now().isoformat(), actor, "pending_approval", "pending_approval", "edited"),
            )
            self.conn.commit()
        return gate

    def approve(self, draft_id: int, actor: str) -> None:
        row = self.get(draft_id)
        if row is None:
            raise OutboxError(f"draft {draft_id} not found")
        if not GateResult.from_json(row["gate_json"]).passed:
            raise OutboxError(f"draft {draft_id} failed the gate and cannot be approved")
        self._move(draft_id, "approved", actor)

    def reject(self, draft_id: int, actor: str, note: str = "") -> None:
        self._move(draft_id, "rejected", actor, note)

    def retry(self, draft_id: int, actor: str) -> None:
        self._move(draft_id, "approved", actor, "retry")

    # -- kill switch ---------------------------------------------------
    def set_kill_switch(self, on: bool) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO settings (key, value) VALUES ('kill_switch', ?)"
                " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                ("1" if on else "0",),
            )

    def kill_switch_on(self) -> bool:
        row = self.conn.execute("SELECT value FROM settings WHERE key='kill_switch'").fetchone()
        return bool(row and row["value"] == "1")

    # -- publishing ----------------------------------------------------
    def published_recently(self, platform: str, hours: int = 24, now: Optional[datetime] = None) -> int:
        cutoff = ((now or _now()) - timedelta(hours=hours)).isoformat()
        row = self.conn.execute(
            "SELECT COUNT(*) AS n FROM audit a JOIN drafts d ON d.id=a.draft_id"
            " WHERE a.to_state='published' AND d.platform=? AND a.ts>=?",
            (platform, cutoff),
        ).fetchone()
        return row["n"]

    def publish_approved(
        self,
        orchestrator: PublishOrchestrator,
        live: bool = False,
        daily_cap: int = 3,
        actor: str = "publisher",
    ) -> List[Dict[str, Any]]:
        """Publish approved drafts. Dry-run (default) calls no adapter and changes nothing."""
        report: List[Dict[str, Any]] = []
        if self.kill_switch_on():
            return [{"draft_id": None, "outcome": "kill_switch_on"}]

        for row in self.list("approved"):
            platform = row["platform"]
            used = self.published_recently(platform)
            if used >= daily_cap:
                report.append({"draft_id": row["id"], "platform": platform, "outcome": "rate_capped"})
                continue
            if not live:
                report.append({"draft_id": row["id"], "platform": platform, "outcome": "would_publish"})
                continue

            # Mark in flight BEFORE the network call: a crash can then never double-post.
            self._move(row["id"], "scheduled", actor)
            result = orchestrator.publish(PublishRequest(content=row["text"], platform_ids=[platform]))[0]
            if result.status == "published":
                self._move(row["id"], "published", actor)
            elif result.status == "failed":
                self._move(row["id"], "failed", actor, result.message[:200])
            else:  # draft_ready / unsupported: adapter not configured, nothing was sent
                self._move(row["id"], "approved", actor, f"not_sent:{result.status}")
            report.append({"draft_id": row["id"], "platform": platform, "outcome": result.status})
        return report


__all__ = ["Outbox", "OutboxError", "TRANSITIONS"]
