CREATE EXTENSION IF NOT EXISTS postgis;
CREATE TABLE reports (
    user_id text NOT NULL,
    report_id uuid NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY (user_id, report_id)
);
CREATE TABLE outbox (
    id uuid PRIMARY KEY,
    producer text NOT NULL,
    routing_key text NOT NULL,
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX outbox_by_producer ON outbox (producer, created_at, id);
CREATE TABLE incidents (
    id uuid PRIMARY KEY,
    category text NOT NULL,
    location geography(Point,4326) NOT NULL,
    observed_at timestamptz NOT NULL,
    status text NOT NULL DEFAULT 'open',
    version integer NOT NULL DEFAULT 0
);
CREATE INDEX incidents_geography ON incidents USING gist (location);
CREATE TABLE incident_reports (
    user_id text NOT NULL,
    report_id uuid NOT NULL,
    incident_id uuid NOT NULL REFERENCES incidents(id),
    PRIMARY KEY (user_id, report_id)
);
CREATE INDEX incident_reports_incident ON incident_reports (incident_id);
CREATE TABLE processed_events (
    consumer text NOT NULL,
    event_id uuid NOT NULL,
    PRIMARY KEY (consumer, event_id)
);
