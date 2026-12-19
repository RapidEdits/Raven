-- 0002 documents: generated artifacts and their immutable versions.
-- The canonical document model is stored as JSON per version; the rendered DOCX lives under the data dir
-- (path relative to it) with its SHA-256. Older versions are never modified, so originals are preserved.

CREATE TABLE artifacts (
    id               TEXT PRIMARY KEY,
    chat_id          TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    kind             TEXT NOT NULL CHECK (kind IN ('document')),
    title            TEXT NOT NULL,
    current_version  INTEGER NOT NULL CHECK (current_version >= 1),
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    deleted_at       TEXT
);
CREATE INDEX idx_artifacts_chat ON artifacts(chat_id, updated_at);

CREATE TABLE artifact_versions (
    artifact_id     TEXT NOT NULL REFERENCES artifacts(id) ON DELETE CASCADE,
    version         INTEGER NOT NULL CHECK (version >= 1),
    model_json      TEXT NOT NULL,
    file_path       TEXT NOT NULL,
    sha256          TEXT NOT NULL,
    task_id         TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    change_summary  TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    PRIMARY KEY (artifact_id, version)
);
