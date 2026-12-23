-- psql writes one password per isolated volume. Never echo secret values.
\set QUIET on
\pset tuples_only on
\pset format unaligned
BEGIN;
SELECT 'CREATE ROLE qc_gateway LOGIN' WHERE NOT EXISTS
 (SELECT FROM pg_roles WHERE rolname='qc_gateway') \gexec
SELECT replace(gen_random_uuid()::text,'-','') AS secret \gset
ALTER ROLE qc_gateway PASSWORD :'secret';
SELECT :'secret' \g /secrets/gateway/password
SELECT 'CREATE ROLE qc_reports LOGIN' WHERE NOT EXISTS
 (SELECT FROM pg_roles WHERE rolname='qc_reports') \gexec
SELECT replace(gen_random_uuid()::text,'-','') AS secret \gset
ALTER ROLE qc_reports PASSWORD :'secret';
SELECT :'secret' \g /secrets/reports/password
SELECT 'CREATE ROLE qc_incidents LOGIN' WHERE NOT EXISTS
 (SELECT FROM pg_roles WHERE rolname='qc_incidents') \gexec
SELECT replace(gen_random_uuid()::text,'-','') AS secret \gset
ALTER ROLE qc_incidents PASSWORD :'secret';
SELECT :'secret' \g /secrets/incidents/password
SELECT 'CREATE ROLE qc_alerts LOGIN' WHERE NOT EXISTS
 (SELECT FROM pg_roles WHERE rolname='qc_alerts') \gexec
SELECT replace(gen_random_uuid()::text,'-','') AS secret \gset
ALTER ROLE qc_alerts PASSWORD :'secret';
SELECT :'secret' \g /secrets/alerts/password
SELECT 'CREATE ROLE qc_trips LOGIN' WHERE NOT EXISTS
 (SELECT FROM pg_roles WHERE rolname='qc_trips') \gexec
SELECT replace(gen_random_uuid()::text,'-','') AS secret \gset
ALTER ROLE qc_trips PASSWORD :'secret';
SELECT :'secret' \g /secrets/trips/password

GRANT USAGE ON SCHEMA accounts TO qc_gateway;
GRANT SELECT, INSERT, UPDATE ON accounts.users TO qc_gateway;
GRANT SELECT, INSERT, DELETE ON accounts.sessions TO qc_gateway;
GRANT USAGE ON SCHEMA mobility TO qc_gateway,qc_trips;
GRANT SELECT, INSERT, UPDATE, DELETE ON mobility.places,mobility.trips,mobility.devices TO qc_gateway;
GRANT INSERT, SELECT(public_key) ON mobility.keys TO qc_gateway;
GRANT SELECT ON mobility.affected TO qc_gateway,qc_trips;
GRANT SELECT ON mobility.keys,mobility.trips TO qc_trips;
GRANT SELECT, DELETE ON mobility.devices TO qc_trips;
GRANT SELECT, INSERT, DELETE ON mobility.matches TO qc_trips;
GRANT SELECT, INSERT, UPDATE, DELETE ON mobility.delivery TO qc_trips;
GRANT USAGE ON SCHEMA notifications TO qc_trips,qc_alerts;
GRANT INSERT, SELECT(event_id) ON notifications.inbox TO qc_trips;
GRANT SELECT, INSERT, UPDATE, DELETE ON notifications.preferences TO qc_alerts;
GRANT SELECT, INSERT, UPDATE ON notifications.inbox TO qc_alerts;
GRANT SELECT, INSERT ON reports TO qc_reports;
GRANT SELECT, INSERT, UPDATE, DELETE ON outbox TO qc_reports,qc_incidents;
ALTER TABLE outbox ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS reports_events ON outbox;
DROP POLICY IF EXISTS incidents_events ON outbox;
CREATE POLICY reports_events ON outbox TO qc_reports USING (producer='reports') WITH CHECK (producer='reports');
CREATE POLICY incidents_events ON outbox TO qc_incidents USING (producer='incidents') WITH CHECK (producer='incidents');
GRANT SELECT, INSERT ON processed_events,incident_reports,incident_audit TO qc_incidents;
GRANT SELECT, INSERT, UPDATE ON incidents TO qc_incidents;
COMMIT;
