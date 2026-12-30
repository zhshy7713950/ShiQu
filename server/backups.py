"""Authenticated backup controls, daily checks and calendar retention."""

import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi import HTTPException

from . import vault
from .archives import publish, encode


def points(root):
    rows = []
    for path in root.glob("*.json"):
        if re.fullmatch(vault.HASH, path.stem):
            m = vault.index(path)
            rows.append(
                dict(
                    id=path.stem,
                    created=m["created"],
                    total=m["total"],
                    added=m["new_bytes"],
                )
            )
    return sorted(rows, key=lambda r: r["created"], reverse=True)


def retained(rows):
    keep = set()
    for count, pattern in ((7, "%Y-%m-%d"), (4, "%G-%V"), (6, "%Y-%m")):
        periods = set()
        for row in rows:
            period = datetime.fromtimestamp(row["created"], timezone.utc).strftime(
                pattern
            )
            if period not in periods:
                keep.add(row["id"])
                periods.add(period)
            if len(periods) == count:
                break
    return keep


def rotate(root, fd):
    rows = points(root)
    keep = retained(rows)
    used = set()
    for key in keep:
        for entry in vault.index(root / (key + ".json"))["files"].values():
            used.update(entry["blocks"])
    vault.require(os.path.samestat(os.fstat(fd), root.stat()), "挂载发生变化")
    for row in rows:
        if row["id"] not in keep:
            os.unlink(row["id"] + ".json", dir_fd=fd)
    for path in (root / "blocks").iterdir():
        if re.fullmatch(vault.HASH, path.name) and path.name not in used:
            os.unlink("blocks/" + path.name, dir_fd=fd)


class Backups:
    def __init__(self, archive, directory, volume):
        self.archive = archive
        self.source = Path(archive.directory)
        self.external = directory
        self.volume = volume
        self.root = Path(self.external) if self.external else self.source / "backups"
        self.history = self.source / "backup-history.json"
        self.lock = threading.Lock()

    def records(self):
        return json.loads(self.history.read_bytes()) if self.history.exists() else []

    def check(self):
        if self.external:
            marker = self.root / ".shiqu-volume"
            vault.require(
                self.root.is_absolute()
                and not self.root.is_symlink()
                and marker.is_file()
                and not marker.is_symlink()
                and marker.read_text().strip() == self.volume
                and bool(self.volume),
                "备份挂载失效",
            )
        else:
            self.root.mkdir(mode=0o700, exist_ok=True)

    def status(self):
        result = dict(
            records=self.records(), points=[], same_disk=True, available=False
        )
        try:
            self.check()
            result.update(
                points=points(self.root),
                same_disk=self.root.stat().st_dev == self.source.stat().st_dev,
                available=True,
            )
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return result

    def execute(self, action, key=""):
        if not self.lock.acquire(blocking=False):
            raise HTTPException(409, "备份任务执行中")
        try:
            ts = int(self.archive.now())
            records = self.records()
            if action == "daily" and any(
                r["action"] == "daily"
                and r["ok"]
                and r["created"] // 86400 == ts // 86400
                for r in records
            ):
                return
            record = dict(created=ts, action=action, ok=False, id=key)
            try:
                self.check()
                with vault.locked(
                    self.root, self.volume if self.external else None
                ) as fd:
                    self.check()
                    result = self.run(action, key, record, fd)
                record["ok"] = True
                return result
            except Exception as exc:
                raise HTTPException(
                    409, "任务失败，请检查挂载、剩余空间与备份完整性后重试"
                ) from exc
            finally:
                publish(self.history, encode([record] + records[:89]))
        finally:
            self.lock.release()

    def run(self, action, key, record, fd):
        if action in ("backup", "daily"):
            key = vault.snapshot(self.source, fd, self.archive.now)["id"]
            record["id"] = key
        vault.require(re.fullmatch(vault.HASH, key))
        path = self.root / (key + ".json")
        catalog = self.archive.scheduler.catalog
        if action == "restore":
            name = "restores/" + uuid4().hex
            vault.restore(path, self.source / name, catalog)
            record["directory"] = name
            return dict(directory=name)
        if action in ("verify", "daily"):
            with TemporaryDirectory(dir=self.source) as tmp:
                vault.restore(path, Path(tmp) / "test", catalog)
        if action == "daily":
            self.check()
            rotate(self.root, fd)
        return dict(id=key)

    def register(self, routes):
        routes.get("/v1/backups")(self.status)

        @routes.post("/v1/backups")
        def backup():
            return self.execute("backup")

        @routes.post("/v1/backups/{key}/verify")
        def verify(key: str):
            return self.execute("verify", key)

        @routes.post("/v1/backups/{key}/restore")
        def restore(key: str):
            return self.execute("restore", key)
