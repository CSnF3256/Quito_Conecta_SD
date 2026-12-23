BEGIN;
CREATE SCHEMA IF NOT EXISTS accounts;
CREATE TABLE IF NOT EXISTS accounts.users (
    id uuid PRIMARY KEY,
    username text NOT NULL UNIQUE,
    display_name text NOT NULL,
    password_hash text NOT NULL,
    role text NOT NULL DEFAULT 'citizen' CHECK (role IN ('citizen','moderator','admin'))
);
CREATE TABLE IF NOT EXISTS accounts.sessions (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES accounts.users(id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_expiration ON accounts.sessions (expires_at);
ALTER TABLE reports ADD COLUMN IF NOT EXISTS accepted_at timestamptz;
CREATE INDEX IF NOT EXISTS outbox_report_lookup
ON outbox ((payload->>'user_id'), (payload->>'report_id')) WHERE producer='reports';
CREATE TABLE IF NOT EXISTS incident_audit (
    incident_id uuid NOT NULL REFERENCES incidents(id),
    version integer NOT NULL,
    actor text NOT NULL,
    previous_status text NOT NULL,
    status text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (incident_id, version)
);
CREATE SCHEMA IF NOT EXISTS notifications;
CREATE TABLE IF NOT EXISTS notifications.preferences (
    subject text PRIMARY KEY,
    location geography(Point,4326) NOT NULL,
    radius_m integer NOT NULL CHECK (radius_m BETWEEN 100 AND 5000),
    categories text[] NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications.inbox (
    subject text NOT NULL,
    event_id uuid NOT NULL,
    payload jsonb NOT NULL,
    received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    read_at timestamptz,
    PRIMARY KEY (subject,event_id)
);
CREATE INDEX IF NOT EXISTS inbox_recent ON notifications.inbox (subject,received_at DESC);
COMMIT;
