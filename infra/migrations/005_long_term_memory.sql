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
