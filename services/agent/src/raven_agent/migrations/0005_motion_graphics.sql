-- Rebuild the format constraint and keep all existing artifact history.
ALTER TABLE artifact_versions RENAME TO artifact_versions_before_motion;
ALTER TABLE artifacts RENAME TO artifacts_before_motion;

CREATE TABLE artifacts (
    id              TEXT PRIMARY KEY,
    chat_id         TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    kind            TEXT NOT NULL CHECK (kind IN ('document', 'motion_graphic')),
    title           TEXT NOT NULL,
    current_version INTEGER NOT NULL CHECK (current_version >= 1),
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    deleted_at      TEXT,
    format          TEXT NOT NULL DEFAULT 'docx' CHECK (format IN ('docx', 'xlsx', 'aep'))
);

CREATE TABLE artifact_versions (
    artifact_id    TEXT NOT NULL REFERENCES artifacts(id) ON DELETE CASCADE,
    version        INTEGER NOT NULL CHECK (version >= 1),
    model_json     TEXT NOT NULL,
    file_path      TEXT NOT NULL,
    sha256         TEXT NOT NULL,
    task_id        TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    change_summary TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    render_path    TEXT,
    render_sha256  TEXT,
    PRIMARY KEY (artifact_id, version)
);

INSERT INTO artifacts SELECT * FROM artifacts_before_motion;
INSERT INTO artifact_versions (artifact_id, version, model_json, file_path, sha256, task_id, change_summary, created_at)
    SELECT artifact_id, version, model_json, file_path, sha256, task_id, change_summary, created_at
    FROM artifact_versions_before_motion;

DROP TABLE artifact_versions_before_motion;
DROP TABLE artifacts_before_motion;
CREATE INDEX idx_artifacts_chat ON artifacts(chat_id, updated_at);
