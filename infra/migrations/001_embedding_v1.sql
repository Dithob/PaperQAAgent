ALTER TABLE papers
  ADD COLUMN IF NOT EXISTS embedding_provider TEXT,
  ADD COLUMN IF NOT EXISTS embedding_model TEXT,
  ADD COLUMN IF NOT EXISTS embedding_dimensions INTEGER,
  ADD COLUMN IF NOT EXISTS embedding_version TEXT;

ALTER TABLE text_chunks
  ALTER COLUMN embedding TYPE vector(1536)
  USING NULL::vector(1536);

UPDATE papers
SET parse_status = 'queued',
    embedding_provider = NULL,
    embedding_model = NULL,
    embedding_dimensions = NULL,
    embedding_version = NULL
WHERE parse_status = 'ready';
