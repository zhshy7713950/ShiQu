"""Run one isolated batch. Never opens a live database or submits model requests."""
import argparse
import json
import platform
import resource
import secrets
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server.app import create_app
from server.auth import initialize
from server.storage import database


def run(batch):
    with TemporaryDirectory() as tmp:
        app = create_app(tmp)
        password = secrets.token_urlsafe(18)
        initialize(tmp, "pilot", password)
        with TestClient(app) as client:
            login = client.post("/v1/login", json=dict(name="pilot", password=password, device="pilot"))
            client.headers["Authorization"] = "Bearer " + login.json()["token"]
            rows = client.get("/v1/square").json()
            urls = [r["url"] for r in rows if r["batch"] == batch and r["admitted"]]
            result = client.post("/v1/square/subscribe", json={"urls": urls})
            result.raise_for_status()
            assert not any(r["status"] == "failed" for r in result.json())
            sources = [s for s in client.get("/v1/sources").json() if s["url"] in urls]

            def collect(source):
                start = time.monotonic()
                stamp = int(time.time())
                response = client.post(f"/v1/sources/{source['id']}/refresh")
                data = response.json()
                return dict(name=source["name"], ts=stamp, ms=round(1000*(time.monotonic()-start)),
                            status=response.status_code, received=data.get("received"),
                            added=data.get("added"), error=data.get("detail"))

            path = Path(tmp, "reader.sqlite")
            before = path.stat().st_size
            start = time.monotonic()
            cpu = time.process_time()
            with ThreadPoolExecutor(2) as pool:
                records = list(pool.map(collect, sources))
            catalogue = client.get("/v1/square").json()
            rounds = {row["name"]: row["rounds"] for row in catalogue}
            for record in records:
                if rounds[record["name"]]:
                    record["upstream"] = rounds[record["name"]][-1]
            with database(tmp) as db:
                calls, spend = db.execute("SELECT count(*),sum(actual_micro_yuan) FROM ai_ledger").fetchone()
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            return dict(host=platform.system(), batch=batch, seconds=round(time.monotonic()-start, 2),
                        cpu_seconds=round(time.process_time()-cpu, 2), workers=2,
                        peak_kib=peak//1024 if sys.platform == "darwin" else peak,
                        db_growth=path.stat().st_size-before, calls=calls, micro_yuan=spend if calls else 0,
                        records=records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("batch", choices=["M5", "74", "75"])
    print(json.dumps(run(parser.parse_args().batch), indent=2, ensure_ascii=False))
