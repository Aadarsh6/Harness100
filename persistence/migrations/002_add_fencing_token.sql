ALTER TABLE sessions

ADD COLUMN fencing_token BIGINT NOT NULL DEFAULT 0

CHECK (fencing_token >= 0);