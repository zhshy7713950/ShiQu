"""V54: bootstrap a disposable backup with the verified M11 deployment package."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server.app import create_app
from server.maintenance import backup_library, restore_library
from server.storage import database
from server.test_m6 import _login
from server.test_m12 import NOW, PROFILE, library_ids, make_sample

PACKAGES = {
    "m11": "943ed58eaa61ddda4237e7503150ae2cf41a656fbc466dd6eafe3efb3d81db62",
    "rec": "b2fbb6e2ca0922d86ba63c05d0d367497dca326ca9ed9e4d58197df255cf9f09",
}
EXPECTED_IDS = {"history": [3, 1, 2, 15], "saved": [15, 14], "liked": [15]}


def seed():
    with TemporaryDirectory() as root:
        make_sample(root)
        with TestClient(create_app(root, now=lambda: NOW)) as c:
            token = _login(c)
            cursor = c.get("/v1/posts").json()["next"]
            assert library_ids(c) == EXPECTED_IDS
            stats = c.get("/v1/stats").json()
            assert stats == {"read": 4, "saved": 2, "liked": 1}
        backup_library(root, "sample.tar.gz", now=lambda: NOW)
        print(json.dumps([token, cursor, stats]))


def verify(root, name):
    package = Path(".build") / name / "shiqu-src.tar.gz"
    if hashlib.sha256(package.read_bytes()).hexdigest() != PACKAGES[name]:
        raise ValueError("Expected the archived M11 deployment package")
    with tarfile.open(package) as archive:
        archive.extractall(root, filter="data")
    shutil.copy(__file__, root / "checks")
    shutil.copy("server/test_m12.py", root / "server")
    result = subprocess.check_output(
        [sys.executable, "-c", "from checks.verify_m12 import seed; seed()"], cwd=root
    )
    token, cursor, stats = json.loads(result)
    print(name, PACKAGES[name], "synthetic before", stats)
    for choice in ("fresh", "import"):
        target = root / choice
        restore_library(root / "sample.tar.gz", target)

        def start():
            return TestClient(create_app(target, now=lambda: NOW),
                              headers={"Authorization": f"Bearer {token}"},
                              raise_server_exceptions=False)

        empty = {"read": 0, "saved": 0, "liked": 0}
        for _ in range(2):
            with start() as c:
                assert c.get(PROFILE).json() == {"choice": None, "imported": empty}
                assert c.get("/v1/stats").json() == stats
                assert library_ids(c) == EXPECTED_IDS
        if choice == "import":
            # Inject a write failure only in this disposable restored copy.
            with database(target) as db:
                db.execute("""CREATE TRIGGER abort_import BEFORE INSERT ON imported_signals
                    WHEN NEW.kind='read' BEGIN SELECT RAISE(ABORT, 'interrupted'); END""")
            with start() as c:
                assert c.put(PROFILE, json={"choice": choice}).status_code == 500
            with database(target) as db:
                db.execute("DROP TRIGGER abort_import")
            with start() as c:
                assert c.get(PROFILE).json() == {"choice": None, "imported": empty}
            print("interrupted import: rolled back, restarted unselected")
        counts = empty if choice == "fresh" else {"read": 2, "saved": 2, "liked": 1}
        for _ in range(2):
            with start() as c:
                response = c.put(PROFILE, json={"choice": choice})
                assert response.json() == {"choice": choice, "imported": counts}
                assert c.get("/v1/stats").json() == stats
                assert library_ids(c) == EXPECTED_IDS
                page = c.get("/v1/posts", params={"cursor": cursor}).json()
                assert [p["id"] for p in page["items"]] == [5, 4, 3, 2, 1]
        print(choice, "after", stats, "imported", counts, "retry, session, library IDs, page 2 OK")


if __name__ == "__main__":
    for name in PACKAGES:
        with TemporaryDirectory() as temp:
            verify(Path(temp), name)
