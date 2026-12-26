"""Opt-in Z2S release observation. Never log addresses, credentials or titles."""
from collections import deque
from threading import Lock
import hashlib
import json
import os
import resource
import sqlite3
import time
from pathlib import Path

from .source import import_catalog
from .storage import database


def snapshot(directory):
    root = Path(directory)
    backup = root / "before-m5.sqlite"
    if not (root / "reader.sqlite").is_file() or backup.exists():
        return
    with sqlite3.connect(root / "reader.sqlite") as src, sqlite3.connect(root / "before-m5.tmp") as dst:
        src.backup(dst)
        if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("M5 snapshot failed")
    os.replace(root / "before-m5.tmp", backup)


class Observation:
    def __init__(self, directory, catalog):
        code = sorted(Path(__file__).parent.glob("*.py"))
        self.release = hashlib.sha256(b"".join(p.read_bytes() for p in code)).hexdigest()[:12]
        self.root = Path(directory)
        self.log = self.root / "m5.jsonl"
        marker = self.root / "m5-imported"
        if not marker.exists():
            result = import_catalog(directory, json.loads(catalog.read_text())["sources"])
            marker.write_text(json.dumps(result))
            print("M5 import", result, flush=True)
        drill = self.root / f"m5-restore-ok-{self.release}"
        if not drill.exists() and Path("/app/checks/verify_restore.py").exists():
            try:
                from checks.verify_restore import run_drill
                if run_drill() == 0:
                    drill.touch()
                    print("M5 isolated restore passed", flush=True)
            except Exception as error:
                print("M5 isolated restore failed", type(error).__name__, flush=True)
        window = self.root / f"m5-start-{self.release}"
        if not window.exists():
            window.touch()
        self.end = window.stat().st_mtime + 8 * 86400
        self.previous = time.monotonic(), time.process_time()
        self.next_log = 0
        self.boot = int(time.time())
        self.read_lock = Lock()
        self.read_ms = {k: deque(maxlen=512) for k in ("on", "off")}
        self.attempts = self.errors = self.added = 0

    def record_read(self, enabled, ms):
        with self.read_lock:
            self.read_ms["on" if enabled else "off"].append(round(ms, 2))

    def record(self, results):
        self.attempts += sum(not r.get("skipped") for r in results)
        self.errors += sum("error" in r for r in results)
        self.added += sum(r["added"] for r in results)
        now = int(time.time())
        if now > self.end or (now < self.next_log and not results):
            return
        with database(self.root) as db:
            rows = db.execute("""SELECT id, failures, last_success, next_due,
                (SELECT count(*) FROM entries WHERE source_id=sources.id AND post IS NOT NULL) AS articles
                FROM sources WHERE enabled=1""").fetchall()
            queue = db.execute("SELECT count(*) FROM ai_jobs WHERE status IN ('queued','running')").fetchone()[0]
            enabled = bool(db.execute("SELECT enabled FROM ai_settings WHERE id=1").fetchone()[0])
            media = db.execute("SELECT coalesce(sum(size_bytes),0) FROM media_cache").fetchone()[0]
        disk = media
        for path in self.root.glob("reader.sqlite*"):
            try:
                disk += path.stat().st_size
            except FileNotFoundError:
                pass  # WAL may have been checkpointed.
        with self.read_lock:
            reads = {k: list(v) for k, v in self.read_ms.items()}
            for v in self.read_ms.values():
                v.clear()
        wall, cpu = time.monotonic(), time.process_time()
        data = dict(queue=queue, ai_enabled=enabled, disk_bytes=disk, read_ms=reads,
                    release=self.release, ts=now, boot=self.boot, attempts=self.attempts, errors=self.errors,
                    added=self.added, cpu_pct=round(100*(cpu-self.previous[1])/max(.01, wall-self.previous[0]), 2),
                    peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    overdue=sum(r["next_due"] < now-60 for r in rows),
                    usable=[r["id"] for r in rows if r["last_success"] and not r["failures"] and r["articles"]],
                    success={r["id"]: r["last_success"] for r in rows},
                    failing=[r["id"] for r in rows if r["failures"]],
                    updated=max((r["last_success"] or 0 for r in rows), default=0))
        print("M5", json.dumps(data), flush=True)
        with self.log.open("a") as f:
            print(json.dumps(data), file=f)
        self.previous = wall, cpu
        self.next_log = now + 900
