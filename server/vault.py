"""Each point names its complete set of immutable blocks. No parent chain to replay."""

import fcntl
import hashlib
import json
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time

from . import VERSION, archives, maintenance, square
from .archives import encode, sha
from uuid import uuid4
from .storage import database, migrate

BLOCK = 4 * 1024**2
MAX_TOTAL = 128 * 1024**3
MAX_INDEX = 32 * 1024**2
HASH = r"[0-9a-f]{64}"


def require(ok, reason="备份校验失败"):
    if not ok:
        raise ValueError(reason)


def counts(db):
    require(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "数据库损坏")
    require(not db.execute("PRAGMA foreign_key_check").fetchone(), "外键损坏")
    result = maintenance._collect_counts(db)
    require(maintenance.LEGACY_COUNTS <= result.keys())
    for table in (
        "archives",
        "snapshots",
        "assets",
        "article_origins",
        "briefs",
        "brief_items",
    ):
        result[table] = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    return result


def references(db):
    refs = {}
    for vid, digest, manifest in db.execute("SELECT id,digest,manifest FROM snapshots"):
        require(type(vid) is int and vid > 0)
        refs[f"archives/articles/{vid}.json"] = digest
        refs[f"archives/manifests/{vid}.json"] = manifest
    for (key,) in db.execute("SELECT DISTINCT digest FROM assets"):
        require(re.fullmatch(HASH, key))
        refs["archives/assets/" + key] = key
    return refs


def check_assets(db, base):
    for vid, pid, created, status, digest in db.execute(
        "SELECT id,post_id,created,status,digest FROM snapshots"
    ):
        path = base / f"archives/manifests/{vid}.json"
        require(path.stat().st_size <= MAX_INDEX)
        m = json.loads(path.read_bytes())
        require(
            (m["version"], m["post_id"], m["created"], m["status"], m["article"])
            == (vid, pid, created, status, digest)
        )
        assets = {}
        for key, size, mime in db.execute(
            "SELECT digest,size,mime FROM assets WHERE version=?", (vid,)
        ):
            require((base / "archives/assets" / key).stat().st_size == size)
            assets[key] = dict(size=size, mime=mime)
        require(m["assets"] == assets, "归档引用不一致")


@contextmanager
def locked(root, volume=None):
    # Pin writes to the original directory even if a bind mount disappears.
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if volume:
            with os.fdopen(
                os.open(".shiqu-volume", os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
            ) as marker:
                require(marker.read().strip() == volume, "挂载发生变化")
        with os.fdopen(
            os.open(
                ".vault.lock",
                os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW,
                0o600,
                dir_fd=fd,
            ),
            "w",
        ) as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield fd
    finally:
        os.close(fd)


def store(fd, name, data):
    tmp = "." + uuid4().hex
    with os.fdopen(
        os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=fd), "wb"
    ) as stream:
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)
        except BaseException:
            os.unlink(tmp, dir_fd=fd)
            raise


def exists(fd, name, key):
    try:
        with os.fdopen(
            os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd), "rb"
        ) as f:
            return sha(f.read(BLOCK + 1)) == key
    except FileNotFoundError:
        return False


def backup(source, root, now=time):
    root = Path(root)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with locked(root) as fd:
        return snapshot(Path(source), fd, now)


def snapshot(source, fd, now):
    require((source / "reader.sqlite").is_file(), "缺少数据库")
    import stat

    try:
        os.mkdir("blocks", mode=0o700, dir_fd=fd)
    except FileExistsError:
        require(
            stat.S_ISDIR(os.stat("blocks", dir_fd=fd, follow_symlinks=False).st_mode)
        )
    point = dict(
        schema=3,
        version=VERSION,
        created=int(now()),
        block=BLOCK,
        files={},
        total=0,
        new_bytes=0,
    )
    with TemporaryDirectory(dir=source) as tmp:
        snap = Path(tmp) / "reader.sqlite"
        with closing(sqlite3.connect(snap)) as db:
            with database(source) as live:
                live.backup(db, pages=512)
            point["counts"] = counts(db)
            refs = references(db)
            check_assets(db, source)
        # Files are immutable. Concurrent reclamation fails the point before publication.
        for name, expected in {"reader.sqlite": None, **refs}.items():
            path = snap if expected is None else source / name
            require(not path.is_symlink())
            keys = []
            digest = hashlib.sha256()
            size = 0
            with path.open("rb") as f:
                for data in iter(lambda: f.read(BLOCK), b""):
                    size += len(data)
                    point["total"] += len(data)
                    require(point["total"] <= MAX_TOTAL, "备份超过总量限制")
                    digest.update(data)
                    key = sha(data)
                    keys.append(key)
                    target = "blocks/" + key
                    if not exists(fd, target, key):
                        store(fd, target, data)
                        point["new_bytes"] += len(data)
            require(expected is None or digest.hexdigest() == expected, "归档校验失败")
            point["files"][name] = dict(
                size=size, digest=digest.hexdigest(), blocks=keys
            )
        raw = encode(point)
        require(len(raw) <= MAX_INDEX, "清单过大")
        key = sha(raw)
        store(fd, key + ".json", raw)
        return dict(point, id=key)


def supported(m, schema):
    require(
        m["schema"] == schema
        and re.fullmatch(r"\d+\.\d+\.\d+", m["version"])
        and tuple(map(int, m["version"].split(".")))
        <= tuple(map(int, VERSION.split("."))),
        "不支持的版本",
    )


def index(path):
    require(
        re.fullmatch(HASH, path.stem)
        and not path.is_symlink()
        and path.stat().st_size <= MAX_INDEX
    )
    raw = path.read_bytes()
    require(sha(raw) == path.stem, "清单损坏")
    m = json.loads(raw)
    supported(m, 3)
    require(m["block"] == BLOCK and 0 < m["total"] <= MAX_TOTAL)
    total = 0
    for name, entry in m["files"].items():
        require(
            re.fullmatch(
                r"reader\.sqlite|archives/(?:(?:articles|manifests)/[0-9]+\.json|assets/"
                + HASH
                + ")",
                name,
            )
        )
        size = entry["size"]
        require(size > 0 and len(entry["blocks"]) == (size + BLOCK - 1) // BLOCK)
        require(all(re.fullmatch(HASH, k) for k in entry["blocks"]))
        total += size
    require(total == m["total"] and "reader.sqlite" in m["files"])
    return m


def unpack(path, stage):
    m = index(path)
    for name, entry in m["files"].items():
        target = stage / name
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        digest = hashlib.sha256()
        remaining = entry["size"]
        with target.open("xb") as output:
            for key in entry["blocks"]:
                block = path.parent / "blocks" / key
                require(
                    not block.is_symlink()
                    and block.is_file()
                    and block.stat().st_size == min(remaining, BLOCK),
                    "块缺失或大小错误",
                )
                data = block.read_bytes()
                require(sha(data) == key, "块校验失败")
                digest.update(data)
                output.write(data)
                remaining -= len(data)
        require(not remaining and digest.hexdigest() == entry["digest"])
    with database(stage) as db:
        require(counts(db) == m["counts"], "数据库计数不符")
        require(
            references(db)
            == {k: v["digest"] for k, v in m["files"].items() if k != "reader.sqlite"},
            "归档引用不符",
        )
        check_assets(db, stage)
    migrate(stage)
    return m["counts"]


def current_catalog(source):
    path = Path(source) / "square.json"
    if path.is_file():
        return square.decode(path.read_text())
    if (Path(source) / "reader.sqlite").is_file():
        with database(source) as db:
            row = db.execute("SELECT value FROM meta WHERE key='square'").fetchone()
            if row:
                return square.decode(row[0])
    return square.decode(Path(square.__file__).with_name("square.json").read_text())


def enforce(stage, catalog):
    from types import SimpleNamespace

    with database(stage) as db:
        db.execute("DELETE FROM sessions")
        db.execute("DELETE FROM media_cache")
        db.execute(
            "INSERT OR REPLACE INTO meta VALUES('square',?)",
            (encode([e.model_dump(mode="json") for e in catalog.values()]).decode(),),
        )
        for pid, key in db.execute("SELECT post_id,canonical FROM article_origins"):
            if key not in catalog:
                archives.redact(db, pid, True)
    square.install(stage)
    archives.Archive(stage, SimpleNamespace(catalog=catalog), time, True).enforce()
    with database(stage) as db:
        return counts(db)


def restore(path, target, catalog):
    import zipfile
    from .portable import unpack_collection

    path, target = Path(path), Path(target)
    require(not target.is_symlink() and not target.exists(), "目标已存在，拒绝覆盖")
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "copy"
        stage.mkdir(mode=0o700)
        try:
            if path.suffix == ".json":
                original = unpack(path, stage)
            elif zipfile.is_zipfile(path):
                result = unpack_collection(path, stage, catalog)
                original = None
            else:
                original = maintenance.restore_library(path, stage)["counts"]
                with database(stage) as db:
                    require(not references(db), "旧包缺少归档，请使用新版备份")
            if original is not None:
                result = dict(original=original, counts=enforce(stage, catalog))
                os.chmod(stage / "reader.sqlite", 0o600)
        except (
            KeyError,
            TypeError,
            AttributeError,
            sqlite3.DatabaseError,
            zipfile.BadZipFile,
            FileNotFoundError,
        ) as exc:
            raise ValueError("备份不完整或已损坏") from exc
        require(not target.exists() and not target.is_symlink(), "拒绝覆盖")
        stage.rename(target)
        return result
