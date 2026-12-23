BEGIN;
CREATE SCHEMA IF NOT EXISTS mobility;
CREATE TABLE IF NOT EXISTS mobility.places (
 id uuid PRIMARY KEY, owner_id uuid NOT NULL REFERENCES accounts.users ON DELETE CASCADE,
 name text NOT NULL, lat double precision NOT NULL, lon double precision NOT NULL,
 UNIQUE(owner_id,id)
);
CREATE TABLE IF NOT EXISTS mobility.trips (
 id uuid PRIMARY KEY, owner_id uuid NOT NULL REFERENCES accounts.users ON DELETE CASCADE,
 name text NOT NULL, origin uuid NOT NULL, destination uuid NOT NULL,
 via jsonb NOT NULL, weekdays int[] NOT NULL, departure time NOT NULL,
 lead_minutes int NOT NULL, radius_m int NOT NULL, minimum_users int NOT NULL,
 categories text[] NOT NULL, active boolean NOT NULL, push boolean NOT NULL,
 FOREIGN KEY(owner_id,origin) REFERENCES mobility.places(owner_id,id),
 FOREIGN KEY(owner_id,destination) REFERENCES mobility.places(owner_id,id)
);
CREATE INDEX IF NOT EXISTS trips_owner ON mobility.trips(owner_id);
CREATE OR REPLACE VIEW mobility.routes AS
 SELECT t.*, ST_MakeLine(ARRAY[ST_SetSRID(ST_MakePoint(a.lon,a.lat),4326)] ||
 ARRAY(SELECT ST_SetSRID(ST_MakePoint((p->>'lon')::float8,(p->>'lat')::float8),4326)
 FROM jsonb_array_elements(t.via) WITH ORDINALITY v(p,n) ORDER BY n) ||
 ARRAY[ST_SetSRID(ST_MakePoint(b.lon,b.lat),4326)])::geography AS route
 FROM mobility.trips t JOIN mobility.places a ON a.id=t.origin
 JOIN mobility.places b ON b.id=t.destination;
CREATE TABLE IF NOT EXISTS mobility.keys (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton), pem bytea NOT NULL, public_key text NOT NULL
);
CREATE TABLE IF NOT EXISTS mobility.devices (
 id uuid PRIMARY KEY, owner_id uuid NOT NULL REFERENCES accounts.users ON DELETE CASCADE,
 endpoint text NOT NULL UNIQUE, keys jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS mobility.matches (
 trip uuid REFERENCES mobility.trips ON DELETE CASCADE, incident uuid REFERENCES incidents,
 departure timestamptz NOT NULL, event_id uuid NOT NULL UNIQUE,
 PRIMARY KEY(trip,incident,departure)
);
CREATE TABLE IF NOT EXISTS mobility.delivery (
 event_id uuid REFERENCES mobility.matches(event_id) ON DELETE CASCADE,
 device uuid REFERENCES mobility.devices ON DELETE CASCADE,
 attempts int DEFAULT 0, retry_at timestamptz DEFAULT now(), PRIMARY KEY(event_id,device)
);
CREATE OR REPLACE VIEW mobility.affected AS
 SELECT t.id AS trip,t.owner_id,i.id AS incident,i.category,c.users,
 ST_Y(i.location::geometry) AS lat,ST_X(i.location::geometry) AS lon
 FROM mobility.routes t JOIN incidents i ON ST_DWithin(i.location,t.route,t.radius_m)
 CROSS JOIN LATERAL (SELECT count(DISTINCT user_id) AS users FROM incident_reports
                      WHERE incident_id=i.id) c
 WHERE i.status NOT IN ('resolved','dismissed')
 AND i.observed_at >= now()-interval '24 hours'
 AND (cardinality(t.categories)=0 OR i.category=ANY(t.categories))
 AND (i.status='confirmed' OR c.users>=t.minimum_users);
COMMIT;
