
CREATE TABLE sessions (

    session_id UUID PRIMARY KEY,

    task TEXT NOT NULL,

    instructions TEXT NOT NULL,

    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (
            status IN (
                'queued',
                'running',
                'completed',
                'failed',
                'cancelled'
            )
        ),

    messages JSONB NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(messages) = 'array'),

    completed_steps INTEGER NOT NULL DEFAULT 0
        CHECK (completed_steps >= 0),

    max_steps INTEGER NOT NULL DEFAULT 10
        CHECK (max_steps > 0),

    provider_name TEXT,

    version INTEGER NOT NULL DEFAULT 0
        CHECK (version >= 0),

    result JSONB,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CHECK (completed_steps <= max_steps)
);

CREATE INDEX idx_sessions_status_created_at
ON sessions (status, created_at);
