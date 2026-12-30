"""Persistence for chats, messages and task lifecycle. All linked writes happen in one transaction."""

from __future__ import annotations

import json
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from typing import Iterator

from .db import utcnow
from .steps import QUIET

TERMINAL = {"completed", "failed", "cancelled"}
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "queued": {"running", "cancelled"},
    "running": {"waiting_for_user", "paused", "completed", "failed", "cancelled", "recovering"},
    "waiting_for_user": {"running", "cancelled", "failed"},
    "paused": {"running", "cancelled", "recovering"},
    "recovering": {"running", "paused", "failed", "cancelled", "waiting_for_user"},
}


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


class NotFound(Exception):
    pass


class InvalidTransition(Exception):
    pass


class Store:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self._lock = threading.RLock()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            else:
                self.conn.execute("COMMIT")

    def preferences(self) -> dict:
        with self._lock:
            row = self.conn.execute("SELECT value_json FROM settings WHERE key='agent'").fetchone()
        return json.loads(row[0]) if row else {}

    def save_preferences(self, preferences: dict) -> None:
        with self.tx() as c:
            c.execute("INSERT OR REPLACE INTO settings VALUES ('agent', ?, ?)", (json.dumps(preferences), utcnow()))

    def model_choice(self) -> str | None:
        """The provider the user picked in Settings (D102); None: the configured one."""
        with self._lock:
            row = self.conn.execute("SELECT value_json FROM settings WHERE key='model'").fetchone()
        return json.loads(row[0]) if row else None

    def save_model_choice(self, choice: str) -> None:
        with self.tx() as c:
            c.execute("INSERT OR REPLACE INTO settings VALUES ('model', ?, ?)", (json.dumps(choice), utcnow()))

    # ---- agents ---------------------------------------------------------------

    @staticmethod
    def _agent(row: sqlite3.Row) -> dict:
        agent = dict(row)
        agent["apps"] = json.loads(agent.pop("apps_json"))
        for key in ("use_pc", "use_chrome", "read_files", "background"):
            agent[key] = bool(agent[key])
        return agent

    def agents(self) -> list[dict]:
        with self._lock:
            rows = self.conn.execute("SELECT * FROM agents WHERE deleted_at IS NULL ORDER BY created_at, rowid").fetchall()
        return [self._agent(r) for r in rows]

    def chat_agent(self, chat_id: str) -> dict | None:
        """The agent a chat belongs to, also after the agent was deleted: its limits must outlive it."""
        with self._lock:
            row = self.conn.execute("SELECT a.* FROM agents a JOIN chats c ON c.agent_id = a.id WHERE c.id = ?",
                                    (chat_id,)).fetchone()
        return self._agent(row) if row else None

    def save_agent(self, agent_id: str | None, values: dict) -> dict:
        now = utcnow()
        row = {**values, "apps_json": json.dumps(values["apps"]), "id": agent_id or new_id("agent"), "now": now}
        fields = ("name", "instructions", "apps_json", "speed", "use_pc", "use_chrome", "read_files", "background")
        with self.tx() as c:
            if agent_id is None:
                c.execute(f"INSERT INTO agents (id, {', '.join(fields)}, created_at, updated_at) "
                          f"VALUES (:id, {', '.join(':' + f for f in fields)}, :now, :now)", row)
            elif not c.execute(f"UPDATE agents SET {', '.join(f'{f} = :{f}' for f in fields)}, updated_at = :now "
                               "WHERE id = :id AND deleted_at IS NULL", row).rowcount:
                raise NotFound(agent_id)
            return self._agent(c.execute("SELECT * FROM agents WHERE id = ?", (row["id"],)).fetchone())

    def delete_agent(self, agent_id: str) -> None:
        with self.tx() as c:
            if not c.execute("UPDATE agents SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL",
                             (utcnow(), agent_id)).rowcount:
                raise NotFound(agent_id)

    # ---- attached files ---------------------------------------------------------

    def add_attachment(self, chat_id: str, item: dict) -> dict:
        row = {**item, "id": new_id("file"), "chat_id": chat_id, "created_at": utcnow(), "truncated": int(item["truncated"])}
        with self.tx() as c:
            if c.execute("SELECT 1 FROM chats WHERE id = ? AND deleted_at IS NULL", (chat_id,)).fetchone() is None:
                raise NotFound(chat_id)
            # The same file again replaces the earlier reading of it.
            c.execute("UPDATE attachments SET removed_at = :created_at WHERE chat_id = :chat_id AND path = :path "
                      "AND removed_at IS NULL", row)
            c.execute("INSERT INTO attachments (id, chat_id, name, path, kind, sha256, text, truncated, created_at) VALUES "
                      "(:id, :chat_id, :name, :path, :kind, :sha256, :text, :truncated, :created_at)", row)
        return {key: row[key] for key in ("id", "name", "kind")}

    def attachments(self, chat_id: str) -> list[dict]:
        with self._lock:
            rows = self.conn.execute("SELECT * FROM attachments WHERE chat_id = ? AND removed_at IS NULL "
                                     "ORDER BY created_at DESC, rowid DESC", (chat_id,)).fetchall()
        return [dict(r) for r in rows]

    def remove_attachment(self, file_id: str) -> None:
        with self.tx() as c:
            if not c.execute("UPDATE attachments SET removed_at = ? WHERE id = ? AND removed_at IS NULL",
                             (utcnow(), file_id)).rowcount:
                raise NotFound(file_id)

    # ---- chats --------------------------------------------------------------

    def create_chat(self, title: str | None, agent_id: str | None = None) -> dict:
        now = utcnow()
        chat = {"id": new_id("c"), "title": (title or "New chat").strip() or "New chat",
                "created_at": now, "updated_at": now, "agent_id": agent_id}
        with self.tx() as c:
            if agent_id and c.execute("SELECT 1 FROM agents WHERE id = ? AND deleted_at IS NULL", (agent_id,)).fetchone() is None:
                raise NotFound(agent_id)
            c.execute("INSERT INTO chats (id, title, agent_id, created_at, updated_at) "
                      "VALUES (:id, :title, :agent_id, :created_at, :updated_at)", chat)
        return chat

    def list_chats(self) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT c.id, c.title, c.created_at, c.updated_at, c.agent_id, a.name AS agent_name, "
                "(SELECT t.status FROM tasks t WHERE t.chat_id = c.id ORDER BY t.rowid DESC LIMIT 1) AS status, "
                "(SELECT t.status_reason FROM tasks t WHERE t.chat_id = c.id ORDER BY t.rowid DESC LIMIT 1) AS status_reason "
                "FROM chats c LEFT JOIN agents a ON a.id = c.agent_id WHERE c.deleted_at IS NULL ORDER BY c.updated_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def get_chat(self, chat_id: str) -> dict:
        with self._lock:
            row = self.conn.execute(
                "SELECT id, title, created_at, updated_at, agent_id FROM chats WHERE id = ? AND deleted_at IS NULL", (chat_id,)
            ).fetchone()
            if row is None:
                raise NotFound(chat_id)
            msgs = self.conn.execute(
                "SELECT id, role, text, provider, model, simulated, created_at FROM messages "
                "WHERE chat_id = ? ORDER BY created_at, rowid", (chat_id,)
            ).fetchall()
        chat = dict(row)
        chat["messages"] = [{**dict(m), "simulated": bool(m["simulated"])} for m in msgs]
        return chat

    def desktop_context(self, chat_id: str, limit: int) -> list[dict]:
        """Only completed PC turns from this chat."""
        with self._lock:
            rows = self.conn.execute(
                "SELECT m.role, m.text FROM messages m JOIN tasks t ON t.id=m.task_id "
                "WHERE m.chat_id=? AND t.mode='desktop' AND t.status='completed' ORDER BY m.rowid DESC LIMIT ?",
                (chat_id, limit)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def update_request(self, task_id: str, text: str) -> None:
        with self.tx() as c:
            c.execute("UPDATE messages SET text=? WHERE task_id=? AND role='user'", (text, task_id))
            c.execute("UPDATE tasks SET goal=? WHERE id=?", (text[:500], task_id))

    def recent_messages(self, chat_id: str, limit: int) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT role, text FROM (SELECT role, text, created_at, rowid AS r FROM messages WHERE chat_id = ? "
                "ORDER BY created_at DESC, rowid DESC LIMIT ?) ORDER BY created_at, r", (chat_id, limit)
            ).fetchall()
        return [dict(r) for r in rows]

    # ---- request lifecycle --------------------------------------------------

    def begin_request(self, chat_id: str, text: str, mode: str) -> tuple[str, str]:
        """Store the user message and create a running task atomically. Returns (task_id, message_id)."""
        now = utcnow()
        task_id, msg_id = new_id("task"), new_id("m")
        with self.tx() as c:
            if c.execute("SELECT 1 FROM chats WHERE id = ? AND deleted_at IS NULL", (chat_id,)).fetchone() is None:
                raise NotFound(chat_id)
            c.execute(
                "INSERT INTO tasks (id, chat_id, goal, status, status_reason, mode, created_at, updated_at) "
                "VALUES (?, ?, ?, 'queued', 'accepted user request', ?, ?, ?)", (task_id, chat_id, text[:500], mode, now, now))
            self._event(c, task_id, "created", None, "queued", "accepted user request")
            c.execute(
                "INSERT INTO messages (id, chat_id, task_id, role, text, mode, created_at) VALUES (?, ?, ?, 'user', ?, ?, ?)",
                (msg_id, chat_id, task_id, text, "act" if mode == "desktop" else mode, now))
            self._transition(c, task_id, "running", "dispatching to model provider")
            c.execute("UPDATE chats SET updated_at=?, title=CASE WHEN title='New chat' AND "
                      "(SELECT COUNT(*) FROM messages WHERE chat_id=?)=1 THEN ? ELSE title END WHERE id=?",
                      (now, chat_id, text.splitlines()[0][:70], chat_id))
        return task_id, msg_id

    def complete_request(self, chat_id: str, task_id: str, *, text: str, provider: str, model: str,
                         simulated: bool, input_tokens: int | None, output_tokens: int | None,
                         result: dict | None = None) -> str:
        now = utcnow()
        msg_id = new_id("m")
        with self.tx() as c:
            c.execute(
                "INSERT INTO messages (id, chat_id, task_id, role, text, provider, model, simulated, input_tokens, "
                "output_tokens, created_at) VALUES (?, ?, ?, 'assistant', ?, ?, ?, ?, ?, ?, ?)",
                (msg_id, chat_id, task_id, text, provider, model, int(simulated), input_tokens, output_tokens, now))
            self._transition(c, task_id, "completed", "model reply stored")
            c.execute("UPDATE tasks SET result_json = ? WHERE id = ?", (json.dumps({**(result or {}), "message_id": msg_id}), task_id))
            c.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))
        return msg_id

    def log_step(self, task_id: str, text: str) -> None:
        """Append a non-status event (one browser tool step) to the task's audit trail."""
        with self.tx() as c:
            self._event(c, task_id, "step", None, None, text[:500])

    def fail_request(self, task_id: str, reason: str) -> None:
        with self.tx() as c:
            self._transition(c, task_id, "failed", reason)

    # ---- lifecycle, checkpoints, events (milestone 4) ------------------------

    def transition(self, task_id: str, to: str, reason: str, *, result: dict | None = None) -> None:
        with self.tx() as c:
            self._transition(c, task_id, to, reason)
            if result is not None:
                c.execute("UPDATE tasks SET result_json = ? WHERE id = ?", (json.dumps(result), task_id))

    def get_message(self, message_id: str) -> dict:
        with self._lock:
            row = self.conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
        if row is None:
            raise NotFound(message_id)
        return dict(row)

    def task_status(self, task_id: str) -> str:
        with self._lock:
            row = self.conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise NotFound(task_id)
        return row["status"]

    def user_goal(self, task_id: str) -> tuple[str, str, str]:
        """(chat_id, full user text, mode) for a task, from its user message."""
        with self._lock:
            row = self.conn.execute(
                "SELECT t.chat_id, m.text, COALESCE(t.mode, m.mode, 'act') AS mode FROM tasks t "
                "JOIN messages m ON m.task_id = t.id AND m.role = 'user' WHERE t.id = ?", (task_id,)).fetchone()
        if row is None:
            raise NotFound(task_id)
        return row["chat_id"], row["text"], row["mode"]

    def history_before(self, chat_id: str, task_id: str, limit: int) -> list[dict]:
        """Messages of the chat before this task's user message (context for a resumed run)."""
        with self._lock:
            rows = self.conn.execute(
                "SELECT role, text FROM (SELECT role, text, created_at, rowid AS r FROM messages WHERE chat_id = ? AND "
                "rowid < (SELECT rowid FROM messages WHERE task_id = ? AND role = 'user') "
                "ORDER BY created_at DESC, rowid DESC LIMIT ?) ORDER BY created_at, r", (chat_id, task_id, limit)).fetchall()
        return [dict(r) for r in rows]

    def add_checkpoint(self, task_id: str, kind: str, *, action_id: str | None = None, tool: str | None = None,
                       args: dict | None = None, outcome: dict | None = None, state: dict | None = None) -> int:
        """Append a checkpoint. Only the newest checkpoint with state keeps it (older state is cleared)."""
        with self.tx() as c:
            seq = c.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM task_checkpoints WHERE task_id = ?", (task_id,)).fetchone()[0]
            if state is not None:
                c.execute("UPDATE task_checkpoints SET state_json = NULL WHERE task_id = ? AND state_json IS NOT NULL", (task_id,))
            c.execute(
                "INSERT INTO task_checkpoints (task_id, seq, kind, action_id, tool, args_json, outcome_json, state_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (task_id, seq, kind, action_id, tool, json.dumps(args) if args is not None else None,
                 json.dumps(outcome) if outcome is not None else None, json.dumps(state) if state is not None else None, utcnow()))
            if kind in ("before_action", "after_action", "reconciled"):
                label = f"{kind.replace('_', ' ')} {action_id or ''} {tool or ''}".strip()
                self._event(c, task_id, "checkpoint", None, None, label[:500])
        return seq

    def checkpoints(self, task_id: str) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT seq, kind, action_id, tool, args_json, outcome_json, state_json IS NOT NULL AS has_state, created_at "
                "FROM task_checkpoints WHERE task_id = ? ORDER BY seq", (task_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            args, outcome = d.pop("args_json"), d.pop("outcome_json")
            d["args"] = json.loads(args) if args else None
            d["outcome"] = json.loads(outcome) if outcome else None
            d["has_state"] = bool(d["has_state"])
            out.append(d)
        return out

    def latest_state(self, task_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT state_json FROM task_checkpoints WHERE task_id = ? AND state_json IS NOT NULL ORDER BY seq DESC LIMIT 1",
                (task_id,)).fetchone()
        return json.loads(row["state_json"]) if row else None

    def open_actions(self, task_id: str) -> list[dict]:
        """before_action checkpoints with no after_action or reconciliation: their outcome is uncertain."""
        cps = self.checkpoints(task_id)
        closed = {c["action_id"] for c in cps if c["kind"] in ("after_action", "reconciled")}
        return [c for c in cps if c["kind"] == "before_action" and c["action_id"] not in closed]

    def tasks_with_status(self, statuses: tuple[str, ...], chat_id: str | None = None) -> list[dict]:
        q = ("SELECT id, chat_id, goal, status, status_reason, updated_at FROM tasks "
             f"WHERE status IN ({','.join('?' * len(statuses))})")
        params: list = list(statuses)
        if chat_id:
            q += " AND chat_id = ?"
            params.append(chat_id)
        with self._lock:
            return [dict(r) for r in self.conn.execute(q + " ORDER BY status='running' DESC, updated_at DESC", params).fetchall()]

    def work(self, active: bool, limit: int = 40) -> list[dict]:
        """Unfinished tasks (newest change first), or the last finished ones, with the agent each belongs to."""
        ended = "('completed','failed')"
        quiet = ",".join(f"'{name}'" for name in QUIET)
        done = f"task_checkpoints k WHERE k.task_id = t.id AND k.kind = 'after_action' AND k.tool NOT IN ({quiet})"
        where = "t.status IN ('running','paused','waiting_for_user','recovering')" if active else f"t.status IN {ended}"
        with self._lock:
            rows = self.conn.execute(
                "SELECT t.id, t.chat_id, t.goal, t.status, t.status_reason, t.mode, t.created_at, t.updated_at, t.result_json, "
                "c.agent_id, a.name AS agent_name, (SELECT m.text FROM messages m WHERE m.task_id = t.id AND m.role = 'assistant' "
                "ORDER BY m.rowid DESC LIMIT 1) AS reply, "
                f"(SELECT COUNT(*) FROM {done}) AS steps, "
                f"(SELECT COUNT(*) FROM {done} AND json_extract(k.outcome_json, '$.status') NOT IN ('succeeded','waiting')) AS missed "
                "FROM tasks t JOIN chats c ON c.id = t.chat_id "
                f"LEFT JOIN agents a ON a.id = c.agent_id WHERE {where} AND c.deleted_at IS NULL "
                "ORDER BY t.updated_at DESC LIMIT ?", (limit,)).fetchall()
        return [{**{k: v for k, v in dict(r).items() if k != "result_json"},
                 "result": json.loads(r["result_json"]) if r["result_json"] else {}} for r in rows]

    def events_after(self, after: int, *, task_id: str | None = None, chat_id: str | None = None, limit: int = 200) -> list[dict]:
        q = ("SELECT e.seq, e.task_id, t.chat_id, e.kind, e.from_status, e.to_status, e.reason, e.created_at "
             "FROM task_events e JOIN tasks t ON t.id = e.task_id WHERE e.seq > ?")
        params: list = [after]
        if task_id:
            q += " AND e.task_id = ?"
            params.append(task_id)
        if chat_id:
            q += " AND t.chat_id = ?"
            params.append(chat_id)
        with self._lock:
            return [dict(r) for r in self.conn.execute(q + " ORDER BY e.seq LIMIT ?", [*params, limit]).fetchall()]

    def get_task(self, task_id: str) -> dict:
        with self._lock:
            row = self.conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise NotFound(task_id)
            events = self.conn.execute(
                "SELECT seq, kind, from_status, to_status, reason, created_at FROM task_events WHERE task_id = ? ORDER BY seq",
                (task_id,)).fetchall()
        task = dict(row)
        raw = task.pop("result_json", None)
        task["result"] = json.loads(raw) if raw else None
        return {**task, "events": [dict(e) for e in events]}

    # ---- internals ----------------------------------------------------------

    def _transition(self, c: sqlite3.Connection, task_id: str, to: str, reason: str) -> None:
        row = c.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise NotFound(task_id)
        frm = row["status"]
        if to not in ALLOWED_TRANSITIONS.get(frm, set()):
            raise InvalidTransition(f"{frm} -> {to}")
        now = utcnow()
        c.execute("UPDATE tasks SET status = ?, status_reason = ?, updated_at = ? WHERE id = ?", (to, reason, now, task_id))
        self._event(c, task_id, "status", frm, to, reason)

    @staticmethod
    def _event(c: sqlite3.Connection, task_id: str, kind: str, frm: str | None, to: str | None, reason: str) -> None:
        c.execute(
            "INSERT INTO task_events (task_id, kind, from_status, to_status, reason, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (task_id, kind, frm, to, reason, utcnow()))
