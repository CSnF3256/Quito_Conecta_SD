"""Run against an isolated Compose project with synthetic data."""
import argparse
import asyncio
import csv
import json
import math
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
from websockets.asyncio.client import connect


def utc():
    return datetime.now(timezone.utc).isoformat()


def percentile(values, fraction):
    return round(sorted(values)[math.ceil(len(values) * fraction) - 1], 3) if values else None


async def main(args):
    started = utc()
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    cases, samples = [], []
    prefix = ["docker", "compose", "-f", "compose.distributed.yaml", "-p", args.project]
    base = f"http://127.0.0.1:{args.port}"
    run_id = str(uuid4())
    payload_base = {"category": "arbol_caido", "lat": -0.1873, "lon": -78.4872, "description": run_id}

    def shell(*command):
        return subprocess.run(command, check=True, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=120).stdout.strip()

    def compose(*command):
        return shell(*prefix, *command)

    def query(sql):
        return compose("exec", "-T", "db", "psql", "-U", "qc", "-d", "qc", "-At", "-c", sql)

    def report(**values):
        return dict(payload_base, report_id=str(uuid4())) | values

    def mark(case, **details):
        record = dict(at=utc(), case=case, **details)
        cases.append(record)
        print(json.dumps(record), flush=True)

    def auth(token):
        return {"Authorization": f"Bearer {token}"}

    async with httpx.AsyncClient(base_url=base, timeout=5, trust_env=False) as client:
        async def call(stage, method, path, token=None, **kwargs):
            start = time.perf_counter()
            at = utc()
            try:
                result = await client.request(method, path, headers=auth(token) if token else {}, **kwargs)
                status = result.status_code
            except httpx.RequestError:
                result, status = None, 0
            samples.append(dict(at=at, phase=stage, method=method, path=path, status=status,
                                duration_ms=round(1000 * (time.perf_counter() - start), 3)))
            return result

        async def submit(stage, token, body, expected=202):
            result = await call(stage, "POST", "/v1/reports", token, json=body)
            assert result is not None and result.status_code == expected, (stage, result, result.text if result is not None else "")
            return result

        async def merged(ids, timeout=55):
            values = ",".join(f"'{item}'::uuid" for item in ids)
            limit = time.monotonic() + timeout
            while time.monotonic() < limit:
                value = query(f"SELECT count(*) FROM incident_reports WHERE report_id IN ({values})")
                if int(value) == len(ids):
                    return
                await asyncio.sleep(0.25)
            raise AssertionError("Timeout esperando los reportes " + str(ids))

        def publish(key, event):
            script = ("import json,sys; from quitoconecta.runtime import channel,connect_broker,publish,EXCHANGE; "
                      "connection=connect_broker(); publish(channel(connection),EXCHANGE,sys.argv[1],json.loads(sys.argv[2])); connection.close()")
            compose("exec", "-T", "incidents", "python", "-c", script, key, json.dumps(event))

        try:
            tokens = [compose("exec", "-T", "gateway", "python", "-m", "quitoconecta.token", f"{run_id}-{i}") for i in range(3)]
            admin = compose("exec", "-T", "gateway", "python", "-m", "quitoconecta.token", run_id, "--role", "admin")
            ws = base.replace("http:", "ws:") + "/v1/stream"
            async with connect(ws, proxy=None) as near, connect(ws, proxy=None) as far:
                for peer, lat in ((near,-0.1873), (far,-0.3)):
                    await peer.send(json.dumps(dict(token=tokens[0], lat=lat, lon=-78.4872)))
                    assert json.loads(await asyncio.wait_for(peer.recv(), 5))["type"] == "subscribed"
                initial = [report() for _ in range(3)]
                await submit("P1", tokens[0], initial[0])
                await merged([initial[0]["report_id"]])
                alert_times = {}
                for index in (1, 2):
                    start = time.monotonic()
                    await submit("P1", tokens[index], initial[index])
                    event = json.loads(await asyncio.wait_for(near.recv(), 5))
                    alert_times[index + 1] = round((time.monotonic() - start) * 1000, 3)
                    assert event["users"] == index + 1
                outside = report(lat=-0.195)
                await submit("P1", tokens[0], outside)
                await merged([outside["report_id"]])
                rows = (await call("P1", "GET", "/v1/incidents", tokens[0])).json()
                item = next(row for row in rows if row["id"] == event["incident_id"])
                assert item["users"] == 3
                assert query(f"SELECT incident_id FROM incident_reports WHERE report_id='{outside['report_id']}'") != item["id"]
                try:
                    await asyncio.wait_for(far.recv(), 1)
                except TimeoutError:
                    pass
                else:
                    raise AssertionError("Cliente lejano recibió alerta")
                mark("P1", users=item["users"], grouped_id=item["id"], alert_ms=alert_times, far_alerts=0)

            patch = {"status": "resolved", "expected_version": item["version"]}
            path = f"/v1/incidents/{item['id']}"
            changed = await asyncio.gather(*(call("P6", "PATCH", path, admin, json=patch) for _ in range(2)))
            assert sorted(result.status_code for result in changed) == [200, 409]
            updated = next(result.json() for result in changed if result.status_code == 200)
            assert updated["version"] == item["version"] + 1
            mark("P6", statuses=[result.status_code for result in changed], version=updated["version"])

            original = (await submit("P3", tokens[0], initial[0])).json()
            copies = await asyncio.gather(*(submit("P3", tokens[0], initial[0]) for _ in range(4)))
            assert all(copy.json() == original for copy in copies)
            await submit("P3", tokens[0], initial[0] | {"description": "contenido distinto"}, 409)
            count = int(query(f"SELECT count(*) FROM reports WHERE report_id='{initial[0]['report_id']}'"))
            assert count == 1
            mark("P3", stored_rows=count, replays=len(copies), modified_status=409)

            await submit("P7", "invalid", report(), 401)
            assert (await call("P7", "PATCH", path, tokens[0], json=patch)).status_code == 403
            mark("P7-parcial", invalid_token=401, citizen_admin_route=403)

            backlog = [report(lat=-0.215) for _ in range(5)]
            ids = [row["report_id"] for row in backlog]
            compose("stop", "-t", "2", "incidents")
            fault_start = time.monotonic()
            mark("P2-fallo", service="incidents", stage="detenido")
            try:
                for row in backlog:
                    await submit("P2-durante", tokens[0], row)
                assert (await call("P2-durante", "GET", "/v1/incidents", tokens[0])).status_code == 503
            finally:
                compose("start", "incidents")
            await merged(ids)
            rto = round(time.monotonic() - fault_start, 3)
            assert rto <= 60
            mark("P2", accepted=5, recovered=5, lost=0, rto_s=rto)

            container = compose("ps", "-q", "reports")
            network = f"{args.project}_messages"
            blocked = report(lat=-0.225)
            rid = blocked["report_id"]
            shell("docker", "network", "disconnect", network, container)
            fault_start = time.monotonic()
            mark("NET-fallo", service="reports", network=network, stage="aislado")
            try:
                await submit("NET-durante", tokens[0], blocked)
                pending = query(f"SELECT payload FROM outbox WHERE payload->>'report_id'='{rid}'")
                assert pending and query(f"SELECT count(*) FROM incident_reports WHERE report_id='{rid}'") == "0"
                event = json.loads(pending)
            finally:
                shell("docker", "network", "connect", "--alias", "reports", network, container)
            await merged([rid])
            mark("NET", accepted=1, outbox_during=1, recovered=1, lost=0,
                 recovery_s=round(time.monotonic() - fault_start, 3), correlation_id=event["correlation_id"])

            area = query(f"SELECT incident_id FROM incident_reports WHERE report_id='{rid}'")
            previous = query(f"SELECT version FROM incidents WHERE id='{area}'")
            replay = "qc.incident.reported.v1"
            publish(replay, event)
            older = event | {"event_id": str(uuid4()), "observed_at": "2025-01-01T00:00:00Z"}
            publish(replay, older)
            expires = time.monotonic() + 10
            while query(f"SELECT count(*) FROM processed_events WHERE event_id='{older['event_id']}'") != "1":
                assert time.monotonic() < expires, "Evento antiguo no procesado"
                await asyncio.sleep(0.25)
            assert query(f"SELECT version FROM incidents WHERE id='{area}'") == previous
            mark("P4", replay_id=event["event_id"], version_before=int(previous), version_after=int(previous))
            invalid_id = str(uuid4())
            publish(replay, {"event_id": invalid_id})
            expires = time.monotonic() + 10
            dlq = compose("exec", "-T", "broker", "rabbitmqctl", "-q", "list_queues", "name", "messages_ready")
            while not any(row.split()[0] == "qc.invalid" and int(row.split()[1]) > 0 for row in dlq.splitlines() if row.startswith("qc.invalid")):
                assert time.monotonic() < expires, "DLQ sin mensaje"
                dlq = compose("exec", "-T", "broker", "rabbitmqctl", "-q", "list_queues", "name", "messages_ready")
            mark("P5", invalid_event_id=invalid_id, queue="qc.invalid")

            unavailable = report()
            compose("stop", "-t", "2", "db")
            mark("DB-fallo", service="db", stage="detenido")
            try:
                await submit("DB-durante", tokens[0], unavailable, 503)
            finally:
                compose("start", "db")
            for attempt in range(30):
                try:
                    assert query(f"SELECT count(*) FROM reports WHERE report_id='{unavailable['report_id']}'") == "0"
                    break
                except subprocess.CalledProcessError:
                    if attempt == 29:
                        raise
                    await asyncio.sleep(0.3)
            await submit("DB-después", tokens[0], unavailable)
            await merged([unavailable["report_id"]])
            mark("DB", unavailable_status=503, stored_during=0, retry_status=202)

            if args.seconds:
                load_tokens = [compose("exec", "-T", "gateway", "python", "-m", "quitoconecta.token",
                                       f"{run_id}-load-{i}", "--minutes", "90") for i in range(20)]
                async def load(identity, offset):
                    start = asyncio.get_running_loop().time() + offset / 10
                    for i in range(args.seconds // 2):
                        await asyncio.sleep(max(0, start + 2 * i - asyncio.get_running_loop().time()))
                        await call("P10", "GET", "/v1/incidents", identity)

                mark("P10-inicio", planned_seconds=args.seconds, planned_rps=10, clients=20)
                await asyncio.gather(*(load(token, i) for i, token in enumerate(load_tokens)))
                data = [row for row in samples if row["phase"] == "P10"]
                good = [row["duration_ms"] for row in data if row["status"] == 200]
                mark("P10" if args.seconds >= 1800 else "P10-piloto", planned_seconds=args.seconds,
                     requests=len(data), success=len(good), availability_pct=round(100*len(good)/len(data), 3),
                     p95_ms=percentile(good,.95), p99_ms=percentile(good,.99))
        finally:
            with (out / "http.csv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=("at","phase","method","path","status","duration_ms"))
                writer.writeheader()
                writer.writerows(samples)
            (out / "cases.json").write_text(json.dumps(cases, indent=2), encoding="utf-8")
            (out / "compose.log").write_text(compose("logs", "--no-color", "--timestamps", "--since", started) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.seconds < 0 or args.seconds % 2:
        parser.error("--seconds requiere un número par no negativo")
    asyncio.run(main(args))
