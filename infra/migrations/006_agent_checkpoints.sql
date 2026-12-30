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
