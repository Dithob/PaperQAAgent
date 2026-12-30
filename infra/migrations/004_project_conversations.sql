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
