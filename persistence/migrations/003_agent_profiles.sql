ALTER TABLE sessions
    ADD COLUMN agent_type TEXT NOT NULL
        DEFAULT 'calculator',

    ADD COLUMN agent_version INTEGER NOT NULL
        DEFAULT 1,

    ADD CONSTRAINT sessions_agent_type_check
        CHECK (length(trim(agent_type)) > 0),

    ADD CONSTRAINT sessions_agent_version_check
        CHECK (agent_version >= 1);