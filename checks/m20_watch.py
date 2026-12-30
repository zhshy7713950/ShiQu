"""Read-only cgroup v2 and foreground probes inside the isolated Z2S container."""

import getpass
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sqlite3
import time
from urllib.request import Request, urlopen

ROOT = Path(os.getenv("SHIQU_DATA_DIR", "/data"))
CG = Path("/sys/fs/cgroup")


def counter(name, key):
    return int(dict(line.split() for line in (CG / name).read_text().splitlines())[key])


def metrics():
    history = ROOT / "backup-history.json"
    records = json.loads(history.read_bytes()) if history.exists() else []
    with sqlite3.connect(
        (ROOT / "reader.sqlite").as_uri() + "?mode=ro", uri=True
    ) as db:
        queue, brief, fetch = db.execute("""SELECT
            (SELECT count(*) FROM ai_jobs WHERE status IN ('queued','running')),
            (SELECT max(created) FROM briefs),
            (SELECT max(last_success) FROM sources)""").fetchone()
    return dict(
        queue=queue,
        brief=brief,
        fetch=fetch,
        backup=max(
            (r["created"] for r in records if r["action"] == "daily" and r["ok"]),
            default=None,
        ),
        memory=int((CG / "memory.current").read_text()),
        limit=int((CG / "memory.max").read_text()),
        oom=counter("memory.events", "oom"),
        disk=shutil.disk_usage(ROOT).used,
    )


def observe(token, release):
    boot = hashlib.sha256(
        (
            Path("/proc/sys/kernel/random/boot_id").read_text()
            + Path("/proc/1/stat").read_text().split()[21]
        ).encode()
    ).hexdigest()
    requests = errors = 0
    start = previous = time.monotonic()
    usage = counter("cpu.stat", "usage_usec")
    while True:
        tick = time.monotonic()
        probe = Request(
            "http://127.0.0.1:8765/v1/posts?mode=recommend",
            headers={"Authorization": "Bearer " + token},
        )
        requests += 1
        try:
            with urlopen(probe, timeout=10) as response:
                if not json.load(response)["items"]:
                    errors += 1
        except (OSError, ValueError, KeyError):
            errors += 1
        end = time.monotonic()
        current = counter("cpu.stat", "usage_usec")
        print(
            json.dumps(
                dict(
                    ts=int(time.time()),
                    arch=platform.machine(),
                    boot=boot,
                    release=release,
                    requests=requests,
                    errors=errors,
                    cpu=(current - usage) / 10000 / (end - previous),
                    probe_ms=round((end - tick) * 1000, 2),
                    **metrics(),
                )
            ),
            flush=True,
        )
        previous, usage = end, current
        if tick - start >= 72 * 3600 + 60:
            break
        time.sleep(max(0, 840 - (time.monotonic() - tick)))


if __name__ == "__main__":
    import sys

    observe(getpass.getpass("Isolated session token: "), sys.argv[1])
