"""Recheck current incident state on each tick, including after downtime."""
import json
import logging
import os
import time
from pathlib import Path

from py_vapid import Vapid
from pywebpush import webpush, WebPushException

from .runtime import database

# Consider tomorrow too, for trips whose lead time crosses midnight.
SCAN = """
WITH departures AS (
 SELECT t.*, (d.day+t.departure) AT TIME ZONE 'America/Guayaquil' AS leaves
 FROM mobility.trips t CROSS JOIN (
   SELECT (now() AT TIME ZONE 'America/Guayaquil')::date + delta AS day
   FROM generate_series(0,1) AS days(delta)
 ) d WHERE t.active AND extract(isodow FROM d.day)::int=ANY(t.weekdays)
), due AS MATERIALIZED (
 SELECT * FROM departures WHERE leaves>now() AND leaves<=now()+lead_minutes*interval '1 minute'
), fresh AS (
 INSERT INTO mobility.matches(trip,incident,departure,event_id)
 SELECT d.id,a.incident,d.leaves,gen_random_uuid() FROM due d
 JOIN mobility.affected a ON a.trip=d.id
 ON CONFLICT DO NOTHING RETURNING *
), saved AS (
 INSERT INTO notifications.inbox(subject,event_id,payload)
 SELECT d.owner_id::text,f.event_id,jsonb_build_object(
  'trip',d.id,'trip_name',d.name,'departure',d.departure,'incident_id',a.incident,
  'category',a.category,'users',a.users,'lat',a.lat,'lon',a.lon)
 FROM fresh f JOIN due d ON d.id=f.trip
 JOIN mobility.affected a ON a.trip=f.trip AND a.incident=f.incident
 RETURNING event_id
)
INSERT INTO mobility.delivery(event_id,device)
SELECT s.event_id,v.id FROM saved s JOIN fresh f USING(event_id)
JOIN due d ON d.id=f.trip JOIN mobility.devices v ON v.owner_id=d.owner_id WHERE d.push
"""


def scan():
    with database() as db:
        db.execute(SCAN)
        db.execute("DELETE FROM mobility.matches WHERE departure < now()-interval '2 days'")


def send_one():
    with database() as db:
        row = db.execute("""
            SELECT q.event_id,q.device,v.endpoint,v.keys,k.pem,
                   least(300,ceil(extract(epoch FROM m.departure-now()))::int)
            FROM mobility.delivery q JOIN mobility.devices v ON q.device=v.id
            JOIN mobility.matches m ON m.event_id=q.event_id
            JOIN mobility.trips t ON t.id=m.trip AND t.owner_id=v.owner_id
            JOIN mobility.affected a ON a.trip=t.id AND a.incident=m.incident
            CROSS JOIN mobility.keys k
            WHERE q.retry_at<=now() AND q.attempts<5 AND t.active AND t.push
              AND m.departure>now() AND (m.departure AT TIME ZONE 'America/Guayaquil')::time=t.departure
              AND extract(isodow FROM m.departure AT TIME ZONE 'America/Guayaquil')::int=ANY(t.weekdays)
              AND m.departure<=now()+t.lead_minutes*interval '1 minute'
            ORDER BY q.retry_at LIMIT 1 FOR UPDATE OF q SKIP LOCKED
        """).fetchone()
        if not row:
            return False
        event, device, endpoint, keys, pem, ttl = row
        try:
            webpush(subscription_info={"endpoint": endpoint, "keys": keys},
                    data=json.dumps({"event": str(event)}),
                    vapid_private_key=Vapid.from_pem(bytes(pem)),
                    vapid_claims={"sub": os.environ["QC_PUSH_CONTACT"]}, timeout=5, ttl=ttl)
        except Exception as error:
            if isinstance(error, WebPushException) and getattr(error.response, "status_code", 0) in (404, 410):
                db.execute("DELETE FROM mobility.devices WHERE id=%s", (device,))
            else:
                logging.warning("Push retry %s: %s", event, type(error).__name__)
                db.execute("""UPDATE mobility.delivery SET attempts=attempts+1,
                           retry_at=now()+interval '15 seconds' * power(2,attempts)
                           WHERE event_id=%s AND device=%s""", (event, device))
        else:
            db.execute("DELETE FROM mobility.delivery WHERE event_id=%s AND device=%s", (event, device))
    return True


def run():
    while True:
        try:
            scan()
            Path("/tmp/heartbeat").touch()
            until = time.monotonic() + 10
            while time.monotonic() < until and send_one():
                pass
        except Exception as error:
            logging.error("Trip worker: %s", type(error).__name__)
        time.sleep(10)


if __name__ == "__main__":
    run()
