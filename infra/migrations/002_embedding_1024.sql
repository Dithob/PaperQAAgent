-- Align the pgvector schema with the native dimension of qwen3.7-text-embedding
-- (verified live: the DashScope API returns 1024 dimensions, not 1536).
--
-- Existing 1536-dim rows cannot be cast in place; NULL the old vectors and
-- queue every ready paper for a full reindex with the new model.

DROP INDEX IF EXISTS text_chunks_embedding_idx;

ALTER TABLE text_chunks
  ALTER COLUMN embedding TYPE vector(1024)
  USING NULL::vector(1024);

CREATE INDEX text_chunks_embedding_idx
  ON text_chunks USING ivfflat (embedding vector_cosine_ops)
  WITH (lists = 64);

UPDATE papers
SET parse_status = 'queued',
    embedding_provider = NULL,
    embedding_model = NULL,
    embedding_dimensions = NULL,
    embedding_version = NULL
WHERE parse_status = 'ready';
