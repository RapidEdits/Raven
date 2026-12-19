-- 0003 checkpoints: write-ahead action records and resumable task state.
--   kind            start | before_action | after_action | paused | resumed | reconciled
--   before_action   written BEFORE a mutation (browser fill/click/select/navigate, document create/edit);
--                   a before_action with no matching after_action means the outcome is uncertain.
--   state_json      the resumable agent state (compacted conversation, owned tab, visited URLs, counters).
--                   Only the newest checkpoint keeps it; older rows keep the audit fields only.
-- Browser element ids and live handles are never treated as durable: resume re-observes.

CREATE TABLE task_checkpoints (
    task_id      TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    seq          INTEGER NOT NULL,
    kind         TEXT NOT NULL CHECK (kind IN ('start','before_action','after_action','paused','resumed','reconciled')),
    action_id    TEXT,
    tool         TEXT,
    args_json    TEXT,
    outcome_json TEXT,
    state_json   TEXT,
    created_at   TEXT NOT NULL,
    PRIMARY KEY (task_id, seq)
);

ALTER TABLE tasks ADD COLUMN mode TEXT;
ALTER TABLE tasks ADD COLUMN result_json TEXT;
