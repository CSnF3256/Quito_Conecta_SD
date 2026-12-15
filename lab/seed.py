"""Load clearly labeled synthetic reports through the running local API."""
import argparse
from getpass import getpass
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--port", type=int, default=8000)
args = parser.parse_args()
tokens = [getpass(f"JWT ficticio {index + 1}: ").strip() for index in range(3)]

fixtures = (
    ("arbol_caido", -.1873, -78.4872, "Amazonas", (0,1,2)),
    ("accidente", -.2223, -78.5101, "Centro Histórico", (0,1)),
    ("cierre_vial", -.2550, -78.5309, "Chimbacalle", (2,)),
)
with httpx.Client(base_url=f"http://127.0.0.1:{args.port}", timeout=5, trust_env=False) as client:
    for category, lat, lon, sector, reporters in fixtures:
        for index in reporters:
            stable_id = uuid5(NAMESPACE_URL,f"quitoconecta/demo/{sector}/{index}")
            response = client.post("/v1/reports",headers={"Authorization": f"Bearer {tokens[index]}"},json={
                "report_id":str(UUID(bytes=stable_id.bytes,version=4)),
                "category":category,"description":f"[DEMO] {sector} · reporte ficticio",
                "lat":lat,"lon":lon,
            })
            response.raise_for_status()
            print(sector, response.json()["report_id"])
