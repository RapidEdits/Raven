ALTER TABLE artifacts ADD COLUMN format TEXT NOT NULL DEFAULT 'docx' CHECK (format IN ('docx', 'xlsx'));
