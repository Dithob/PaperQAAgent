BEGIN;
-- Only a fresh installation has already incorporated the historical vector changes.
CREATE TEMP TABLE init_state ON COMMIT DROP AS
SELECT to_regclass('papers') IS NULL AND to_regclass('text_chunks') IS NULL AS fresh;

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS papers (
  id UUID PRIMARY KEY,
  title TEXT NOT NULL,
  authors JSONB NOT NULL DEFAULT '[]'::jsonb,
  abstract TEXT,
  year INTEGER,
  venue TEXT,
  doi TEXT,
  pdf_url TEXT,
  pdf_path TEXT,
  doc_format TEXT NOT NULL DEFAULT 'pdf',
  parse_status TEXT NOT NULL DEFAULT 'metadata_only',
  source_ids JSONB NOT NULL DEFAULT '{}'::jsonb,
  embedding_provider TEXT,
  embedding_model TEXT,
  embedding_dimensions INTEGER,
  embedding_version TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS papers_doi_unique_idx
  ON papers (lower(doi))
  WHERE doi IS NOT NULL AND doi <> '';

CREATE INDEX IF NOT EXISTS papers_title_trgm_idx ON papers USING gin (title gin_trgm_ops);

CREATE TABLE IF NOT EXISTS paper_sources (
  id UUID PRIMARY KEY,
  paper_id UUID NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
  source TEXT NOT NULL,
  external_id TEXT NOT NULL,
  raw_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (source, external_id)
);

CREATE TABLE IF NOT EXISTS pdf_assets (
  id UUID PRIMARY KEY,
  paper_id UUID NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
  original_filename TEXT,
  mime_type TEXT,
  storage_path TEXT NOT NULL,
  sha256 TEXT,
  byte_size BIGINT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS pdf_pages (
  id UUID PRIMARY KEY,
  paper_id UUID NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
  page_number INTEGER NOT NULL,
  width DOUBLE PRECISION NOT NULL,
  height DOUBLE PRECISION NOT NULL,
  text TEXT NOT NULL DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (paper_id, page_number)
);

CREATE TABLE IF NOT EXISTS text_chunks (
  id UUID PRIMARY KEY,
  paper_id UUID NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
  page_number INTEGER NOT NULL,
  section TEXT,
  bbox JSONB,
  locator JSONB,
  text TEXT NOT NULL,
  token_count INTEGER NOT NULL DEFAULT 0,
  embedding vector(1024),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS text_chunks_paper_idx ON text_chunks (paper_id);
CREATE INDEX IF NOT EXISTS text_chunks_text_trgm_idx ON text_chunks USING gin (text gin_trgm_ops);
CREATE INDEX IF NOT EXISTS text_chunks_embedding_idx
  ON text_chunks USING ivfflat (embedding vector_cosine_ops)
  WITH (lists = 64);

CREATE TABLE IF NOT EXISTS qa_sessions (
  id UUID PRIMARY KEY,
  paper_id UUID NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
  title TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS qa_messages (
  id UUID PRIMARY KEY,
  session_id UUID REFERENCES qa_sessions(id) ON DELETE CASCADE,
  paper_id UUID NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
  role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
  content TEXT NOT NULL,
  citations JSONB NOT NULL DEFAULT '[]'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS agent_runs (
  id UUID PRIMARY KEY,
  session_id UUID NOT NULL REFERENCES qa_sessions(id) ON DELETE CASCADE,
  paper_id UUID NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
  status TEXT NOT NULL DEFAULT 'running',
  reasoning_level TEXT NOT NULL DEFAULT 'balanced',
  strict_citations BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at TIMESTAMPTZ,
  error TEXT
);

CREATE INDEX IF NOT EXISTS agent_runs_session_idx ON agent_runs (session_id, created_at DESC);

CREATE TABLE IF NOT EXISTS agent_run_steps (
  id UUID PRIMARY KEY,
  run_id UUID NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'running',
  detail TEXT,
  elapsed_ms INTEGER,
  payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS agent_run_steps_run_idx ON agent_run_steps (run_id, created_at);

CREATE TABLE IF NOT EXISTS projects (
  id UUID PRIMARY KEY,
  name TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS project_documents (
  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  paper_id UUID NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
  position BIGSERIAL NOT NULL,
  PRIMARY KEY (project_id, paper_id)
);
-- Ordered snapshots intentionally retain IDs after deletion of a source.
ALTER TABLE qa_sessions ADD COLUMN IF NOT EXISTS project_id UUID REFERENCES projects(id) ON DELETE CASCADE;
ALTER TABLE qa_sessions ADD COLUMN IF NOT EXISTS document_ids UUID[] NOT NULL DEFAULT '{}';
ALTER TABLE qa_sessions ALTER COLUMN paper_id DROP NOT NULL;
CREATE INDEX IF NOT EXISTS qa_sessions_project_idx ON qa_sessions(project_id, created_at DESC);
ALTER TABLE qa_messages ALTER COLUMN paper_id DROP NOT NULL;
ALTER TABLE qa_messages ADD COLUMN IF NOT EXISTS document_ids UUID[] NOT NULL DEFAULT '{}';
ALTER TABLE qa_messages ADD COLUMN IF NOT EXISTS target_ids UUID[] NOT NULL DEFAULT '{}';
ALTER TABLE agent_runs ALTER COLUMN paper_id DROP NOT NULL;
ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS document_ids UUID[] NOT NULL DEFAULT '{}';
ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS target_ids UUID[] NOT NULL DEFAULT '{}';

CREATE TABLE IF NOT EXISTS memories (
  id UUID PRIMARY KEY,
  project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
  paper_id UUID REFERENCES papers(id) ON DELETE CASCADE,
  category TEXT NOT NULL CHECK (category IN ('research_direction','technical_preference','research_history')),
  content TEXT NOT NULL CHECK (char_length(content) BETWEEN 1 AND 800),
  status TEXT NOT NULL CHECK (status IN ('candidate','active','superseded')),
  source_session_id UUID REFERENCES qa_sessions(id) ON DELETE SET NULL,
  source_message_id UUID REFERENCES qa_messages(id) ON DELETE SET NULL,
  source_document_ids UUID[] NOT NULL DEFAULT '{}',
  evidence_ids UUID[] NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (project_id IS NULL OR paper_id IS NULL)
);
CREATE INDEX IF NOT EXISTS memories_scope_idx ON memories(project_id, paper_id, status, updated_at DESC);

CREATE TABLE IF NOT EXISTS agent_checkpoints (
    run_id UUID PRIMARY KEY REFERENCES agent_runs(id) ON DELETE CASCADE,
    session_id UUID NOT NULL REFERENCES qa_sessions(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('running','paused','succeeded','cancelled','failed')),
    revision BIGINT NOT NULL,
    data JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS agent_active_session
    ON agent_checkpoints(session_id) WHERE status IN ('running','paused');
CREATE INDEX IF NOT EXISTS agent_checkpoint_session_time
    ON agent_checkpoints(session_id,updated_at DESC);

CREATE TABLE IF NOT EXISTS schema_migrations (
  version TEXT PRIMARY KEY,
  applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO schema_migrations (version)
SELECT version FROM (VALUES ('001_embedding_v1.sql'), ('002_embedding_1024.sql'), ('003_purper_multiformat.sql'), ('004_project_conversations.sql'), ('005_long_term_memory.sql'), ('006_agent_checkpoints.sql')) AS files(version)
WHERE (SELECT fresh FROM init_state)
ON CONFLICT DO NOTHING;
COMMIT;
