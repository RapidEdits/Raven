-- 0007 agents and attached files (D084).
--   agents       saved ways of working: instructions, the apps and tools allowed, and speed. A deleted agent keeps its
--                row, so a chat that used it keeps its limits.
--   chats        a chat belongs to one agent (NULL is the built-in "Any agent").
--   attachments  a file the user gave Raven: where it came from, its hash, and the text read from it on this PC.

CREATE TABLE agents (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    instructions TEXT NOT NULL DEFAULT '',
    apps_json    TEXT NOT NULL DEFAULT '[]',
    speed        TEXT NOT NULL DEFAULT 'balanced' CHECK (speed IN ('deliberate','balanced','fast')),
    use_pc       INTEGER NOT NULL DEFAULT 1,
    use_chrome   INTEGER NOT NULL DEFAULT 0,
    read_files   INTEGER NOT NULL DEFAULT 1,
    background   INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    deleted_at   TEXT
);

INSERT INTO agents (id, name, use_pc, use_chrome, read_files, background, created_at, updated_at)
VALUES ('agent_browser_files', 'Browser and files', 0, 1, 1, 1,
        strftime('%Y-%m-%dT%H:%M:%fZ','now'), strftime('%Y-%m-%dT%H:%M:%fZ','now'));

ALTER TABLE chats ADD COLUMN agent_id TEXT REFERENCES agents(id);

CREATE TABLE attachments (
    id         TEXT PRIMARY KEY,
    chat_id    TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    path       TEXT NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('docx','pdf','xlsx')),
    sha256     TEXT NOT NULL,
    text       TEXT NOT NULL,
    truncated  INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    removed_at TEXT
);
CREATE INDEX idx_attachments_chat ON attachments(chat_id, created_at);
