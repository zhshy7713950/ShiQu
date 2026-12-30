"""Isolated upgrade and rollback rehearsals against actual historical server trees."""

import io
import os
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from server.app import create_app


def inspect(client):
    saved = sorted(p["id"] for p in client.get("/v1/saves").json()["items"])
    state = dict(
        saved=saved,
        history=[p["id"] for p in client.get("/v1/history").json()],
        ledger=len(client.get("/v1/ai/ledger").json()["items"]),
    )
    if client.get("/v1/watches").status_code == 200:
        state.update(
            watches=[w["name"] for w in client.get("/v1/watches").json()],
            style=client.get("/v1/recommendations").json()["style"],
            minute=client.get("/v1/briefs/today").json()["settings"]["minute"],
        )
    return state


def historical():
    from server.auth import initialize
    from server.test_api import PASSWORD, login

    root = Path(sys.argv[1])
    seed = not root.exists()
    with TestClient(create_app(root, demo=seed)) as client:
        if seed:
            initialize(root, "tester", PASSWORD)
            login(client)
            if client.get("/v1/watches").status_code == 200:
                client.post(
                    "/v1/watches",
                    json=dict(kind="公司", name="Apple", aliases=["苹果"]),
                ).raise_for_status()
                client.put(
                    "/v1/recommendations", json={"style": "focused"}
                ).raise_for_status()
                settings = client.get("/v1/briefs/today").json()["settings"]
                client.put(
                    "/v1/briefs/settings", json=dict(settings, minute=17)
                ).raise_for_status()
            (root.parent / "session").write_text(client.headers["Authorization"])
            client.put(
                "/v1/posts/25/state", json=dict(saved=True, read=True)
            ).raise_for_status()
        else:
            login(client)
        print(json.dumps(inspect(client)))


def upgrade(ref):
    from server.vault import backup, restore

    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        archive = subprocess.check_output(["git", "archive", ref, "server"])
        with tarfile.open(fileobj=io.BytesIO(archive)) as files:
            files.extractall(folder, filter="data")

        def old(path):
            return json.loads(
                subprocess.check_output(
                    [
                        sys.executable,
                        "-c",
                        "from drill import historical; historical()",
                        str(path),
                    ],
                    cwd=folder,
                    stderr=subprocess.PIPE,
                )
            )

        shutil.copy(__file__, folder / "drill.py")
        data = folder / "current"
        before = old(data)
        seeded = dict(saved=[25], history=[25], ledger=0)
        if ref == "9c03cbe":
            seeded.update(watches=["Apple"], style="focused", minute=17)
        if before != seeded:
            raise ValueError(before)
        auth = {"Authorization": (folder / "session").read_text()}
        app = create_app(data)
        with TestClient(app, headers=auth) as client:
            upgraded = inspect(client)
            if any(upgraded[k] != v for k, v in before.items()):
                raise ValueError("Upgrade lost state")
            client.put("/v1/posts/24/state", json={"saved": True}).raise_for_status()
        expected = dict(upgraded, saved=[24, 25])
        points = folder / "points"
        point = backup(data, points)
        for name in ("restored", "rollback"):
            restore(
                points / (point["id"] + ".json"),
                folder / name,
                app.state.scheduler.catalog,
            )
        try:
            rollback = old(folder / "rollback")
        except subprocess.CalledProcessError as exc:
            if (
                ref != "9c03cbe"
                or b"attachments" not in exc.stderr
                or b"extra_forbidden" not in exc.stderr
            ):
                raise
            rollback = "blocked: attachments; forward fix only"
        for path in (data, folder / "restored", folder / "rollback"):
            with TestClient(create_app(path), headers=auth) as client:
                if path != data:
                    from server.test_api import login

                    if client.get("/v1/stats").status_code != 401:
                        raise ValueError("Restored session still active")
                    login(client)
                if inspect(client) != expected or (
                    isinstance(rollback, dict)
                    and rollback != dict(before, saved=[24, 25])
                ):
                    raise ValueError("Restart, restore or rollback mismatch")
        return dict(
            candidate=os.getenv("M20_CANDIDATE", "local"),
            ref=ref,
            before=before,
            rollback=rollback,
            restored=expected["saved"],
        )


def fault(scenario):
    from server.test_m6 import _create_phase1_db, _login

    calls = []

    def timeout(url, payload, headers):
        calls.append(payload["model"])
        if "private-marker-body" in str(payload):
            raise ValueError("Body leaked")
        raise TimeoutError()

    with TemporaryDirectory() as root:
        _create_phase1_db(root)
        app = create_app(
            root, ai_transport=timeout, secret_key_path=Path(root) / "master.key"
        )
        with TestClient(app) as c:
            _login(c)
            if "private-marker-body" not in c.get("/v1/posts/15").json()["body"]:
                raise ValueError("Missing privacy marker")

            def post(path, **body):
                return (
                    c.post("/v1/ai/" + path, json=body).raise_for_status().json()["id"]
                )

            provider = post(
                "providers",
                name="Test",
                kind="openai_compat",
                base_url="https://paid.example/v1",
            )
            key = post(f"providers/{provider}/keys", name="K", api_key="SYNTH-M20-TEST")
            model = post(
                f"providers/{provider}/models",
                model_id="paid",
                pricing_tier="paid",
                input_price_micro_per_1k=1000,
                output_price_micro_per_1k=2000,
            )
            post("bindings", key_id=key, model_row_id=model, priority=1)
            if scenario != "off":
                c.put(
                    "/v1/ai/settings",
                    json=dict(
                        enabled=True,
                        paid_enabled=True,
                        monthly_budget_micro_yuan=0 if scenario == "quota" else 1000000,
                    ),
                ).raise_for_status()
            status = c.post("/v1/posts/15/ai/title-translate").status_code
            if status != {"off": 409, "timeout": 504, "quota": 402}[scenario]:
                raise ValueError(status)
            c.put("/v1/posts/14/state", json={"saved": True}).raise_for_status()
            if (
                14 not in inspect(c)["saved"]
                or not c.get("/v1/posts?mode=recommend").json()["items"]
                or c.get("/v1/search?q=SQLite").json()["items"][0]["id"] != 15
                or "Original body" not in c.get("/v1/posts/15").json()["body"]
            ):
                raise ValueError("Core reading failed")
            ledger = c.get("/v1/ai/ledger").json()["items"]
            states = [r["status"] for r in ledger]
            if states != (["pending_reconcile"] if scenario == "timeout" else []):
                raise ValueError(states)
            return dict(
                candidate=os.getenv("M20_CANDIDATE", "local"),
                scenario=scenario,
                status=status,
                calls=len(calls),
                ledger=states,
            )


if __name__ == "__main__":
    if sys.argv[1:] == ["faults"]:
        for scenario in ("off", "quota", "timeout"):
            print(json.dumps(fault(scenario)))
    else:
        for ref in ("44de6dc", "9c03cbe"):
            print(json.dumps(upgrade(ref)))
