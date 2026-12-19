-- 0001 initial schema: chats (project books), messages, tasks, task events, settings.
-- Later migrations add task_steps, tool_calls, artifacts, attachments, memory_items, agent_profiles, approvals.

CREATE TABLE chats (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    deleted_at  TEXT
);

CREATE TABLE tasks (
    id            TEXT PRIMARY KEY,
    chat_id       TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    goal          TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN
                    ('queued','running','waiting_for_user','paused','recovering','completed','failed','cancelled')),
    status_reason TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE INDEX idx_tasks_chat ON tasks(chat_id, created_at);

CREATE TABLE messages (
    id          TEXT PRIMARY KEY,
    chat_id     TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    task_id     TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    role        TEXT NOT NULL CHECK (role IN ('user','assistant')),
    text        TEXT NOT NULL,
    mode        TEXT CHECK (mode IN ('act','dictate','rewrite')),
    provider    TEXT,
    model       TEXT,
    simulated   INTEGER NOT NULL DEFAULT 0 CHECK (simulated IN (0,1)),
    input_tokens  INTEGER,
    output_tokens INTEGER,
    created_at  TEXT NOT NULL
);
CREATE INDEX idx_messages_chat ON messages(chat_id, created_at);

-- Append-only task lifecycle log. seq gives clients a resumable cursor for the future event stream.
CREATE TABLE task_events (
    seq         INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id     TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,
    from_status TEXT,
    to_status   TEXT,
    reason      TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX idx_task_events_task ON task_events(task_id, seq);

CREATE TABLE settings (
    key         TEXT PRIMARY KEY,
    value_json  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
