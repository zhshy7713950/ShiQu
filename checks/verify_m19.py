"""Isolated large-file and calendar drill. No production paths or network."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from server import vault
from server.storage import database
from server.test_m19 import Portable


def drill():
    case = Portable()
    try:
        case.setUp()
        f = case.f
        service = f.app.state.backups
        service.external = None
        service.root = f.data / "calendar"
        dates = [
            "2026-01-01",
            "2026-02-01",
            "2026-03-01",
            "2026-04-01",
            "2026-05-01",
            "2026-06-01",
            "2026-07-01",
            "2026-07-08",
            "2026-07-15",
        ]
        for day in dates + [f"2026-07-{d}" for d in range(21, 32)]:
            f.now = int(
                datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()
            )
            service.execute("daily")
        points = service.status()["points"]
        oldest = points[-1]
        days = [
            datetime.fromtimestamp(p["created"], timezone.utc).date().isoformat()
            for p in points
        ]
        assert days[-1] == "2026-02-01" and days[:7] == [
            f"2026-07-{d}" for d in range(31, 24, -1)
        ]
        dest = service.execute("restore", oldest["id"])["directory"]
        assert (
            next((f.data / dest / "archives/assets").iterdir()).read_bytes() == f.image
        )
        root = f.data / "large"
        f.permit(2)
        with database(f.root) as db:
            db.execute("CREATE TABLE drill(payload BLOB)")
            db.execute("INSERT INTO drill VALUES(zeroblob(536870913))")
        with ThreadPoolExecutor(1) as pool:
            job = pool.submit(vault.backup, f.data, root)
            while not job.done() and not list(f.data.glob("tmp*/reader.sqlite")):
                time.sleep(0.005)
            f.state(f.a, 2, saved=True).raise_for_status()
            assert not job.done()
            m = job.result()
        assert m["files"]["reader.sqlite"]["size"] > 512 * 1024**2
        for i in range(2):
            if i:
                f.state(f.a, 1, note="increment").raise_for_status()
                m = vault.backup(f.data, root)
            out = f.data / f"restored{i}"
            result = vault.restore(
                root / (m["id"] + ".json"), out, f.app.state.scheduler.catalog
            )
            with database(out) as db:
                versions = db.execute("SELECT id FROM snapshots").fetchall()
                assert {p.stem for p in (out / "archives/articles").iterdir()} == {
                    str(v[0]) for v in versions
                }
                assert next((out / "archives/assets").iterdir()).read_bytes() == f.image
            print(
                json.dumps(
                    dict(
                        point=i,
                        db_bytes=m["files"]["reader.sqlite"]["size"],
                        total=m["total"],
                        added=m["new_bytes"],
                        snapshots=len(versions),
                        saves=result["counts"]["saves"],
                    )
                )
            )
        assert len(versions) == 2
        print(json.dumps(dict(retained=days, oldest_image=True)))
    finally:
        case.doCleanups()


if __name__ == "__main__":
    drill()
