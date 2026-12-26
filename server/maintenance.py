"""Retention cleanup, bounded disk media cache, consistent backup, and safe restore."""

from __future__ import annotations

import hashlib
import io
import json
import os
import sqlite3
import tarfile
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time

from .storage import database, migrate

DEFAULT_RETENTION_DAYS = 30
DEFAULT_MEDIA_MAX_BYTES = 2 * 1024 * 1024 * 1024  # 2 GB
CLEANUP_INTERVAL_SEC = 6 * 3600
MAX_BACKUP_MEMBER_BYTES = 512 * 1024 * 1024  # 512 MB per archive member
REQUIRED_TABLES = {
    "account",
    "posts",
    "sources",
    "saves",
    "folders",
    "read_history",
    "likes",
    "hidden_topics",
}


def _cache_dir(directory) -> Path:
    path = Path(directory) / "media_cache"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def _media_key(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@contextmanager
def _cache_write(db):
    # Optional cache maintenance must not block a reader during feed ingestion.
    db.execute("PRAGMA busy_timeout=150")
    try:
        yield
        db.commit()
    except sqlite3.OperationalError as error:
        db.rollback()
        if getattr(error, "sqlite_errorcode", 0) & 255 != sqlite3.SQLITE_BUSY:
            raise


def get_cached_media(directory, url: str, now=time) -> tuple[bytes, str] | None:
    key = _media_key(url)
    file_path = _cache_dir(directory) / f"{key}.bin"
    with database(directory) as db:
        row = db.execute(
            "SELECT content_type FROM media_cache WHERE key=?", (key,)
        ).fetchone()
        if not row or not file_path.is_file():
            if row:
                with _cache_write(db):
                    db.execute("DELETE FROM media_cache WHERE key=?", (key,))
            return None
        try:
            body = file_path.read_bytes()
        except OSError:
            return None
        with _cache_write(db):
            db.execute("UPDATE media_cache SET accessed_at=? WHERE key=? AND accessed_at<?",
                       (int(now()), key, int(now()) - 60))
        return body, row["content_type"]


def put_cached_media(
    directory,
    url: str,
    post_id: int | None,
    content_type: str,
    body: bytes,
    *,
    now=time,
    max_bytes: int | None = None,
) -> None:
    cap = DEFAULT_MEDIA_MAX_BYTES if max_bytes is None else max_bytes
    if cap <= 0 or len(body) > cap:
        return
    key = _media_key(url)
    cdir = _cache_dir(directory)
    target = cdir / f"{key}.bin"
    tmp = cdir / f"{key}.tmp"
    over_limit = False
    with database(directory) as db, _cache_write(db):
        db.execute("BEGIN IMMEDIATE")
        tmp.write_bytes(body)
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
        ts = int(now())
        db.execute(
            """INSERT INTO media_cache(key, url, post_id, content_type, size_bytes, accessed_at)
            VALUES(?,?,?,?,?,?)
            ON CONFLICT(key) DO UPDATE SET
                post_id=coalesce(excluded.post_id, media_cache.post_id),
                content_type=excluded.content_type,
                size_bytes=excluded.size_bytes,
                accessed_at=excluded.accessed_at""",
            (key, url, post_id, content_type, len(body), ts),
        )
        over_limit = db.execute("SELECT sum(size_bytes) FROM media_cache").fetchone()[0] > cap
    if over_limit:
        prune_media_cache(directory, max_bytes=cap)


def prune_media_cache(directory, max_bytes: int | None = None) -> tuple[int, int]:
    cap = DEFAULT_MEDIA_MAX_BYTES if max_bytes is None else max_bytes
    cdir = _cache_dir(directory)
    deleted = 0
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        # Drop rows whose referenced post was removed
        orphan_rows = db.execute(
            """SELECT key FROM media_cache
            WHERE post_id IS NOT NULL AND post_id NOT IN (SELECT id FROM posts)"""
        ).fetchall()
        for row in orphan_rows:
            fp = cdir / f"{row['key']}.bin"
            if fp.exists():
                fp.unlink(missing_ok=True)
            db.execute("DELETE FROM media_cache WHERE key=?", (row["key"],))
            deleted += 1

        # Remove untracked .bin / stale .tmp files
        tracked_keys = {
            r["key"] for r in db.execute("SELECT key FROM media_cache").fetchall()
        }
        for fp in cdir.iterdir():
            if fp.suffix == ".tmp":
                fp.unlink(missing_ok=True)
            elif fp.suffix == ".bin" and fp.stem not in tracked_keys:
                fp.unlink(missing_ok=True)
                deleted += 1
        # Drop rows whose files disappeared on disk
        for key in list(tracked_keys):
            if not (cdir / f"{key}.bin").is_file():
                db.execute("DELETE FROM media_cache WHERE key=?", (key,))
                deleted += 1

        rows = db.execute(
            """SELECT m.key, m.size_bytes, m.accessed_at,
                CASE WHEN s.post_id IS NOT NULL THEN 1 ELSE 0 END AS is_saved
            FROM media_cache m
            LEFT JOIN saves s ON s.post_id = m.post_id
            ORDER BY is_saved ASC, m.accessed_at ASC, m.key ASC"""
        ).fetchall()
        total = sum(int(r["size_bytes"]) for r in rows)
        for row in rows:
            if total <= cap:
                break
            fp = cdir / f"{row['key']}.bin"
            fp.unlink(missing_ok=True)
            db.execute("DELETE FROM media_cache WHERE key=?", (row["key"],))
            total -= int(row["size_bytes"])
            deleted += 1
    return deleted, max(0, total)


def cleanup(
    directory,
    *,
    now=time,
    retention_days: int | None = None,
    media_max_bytes: int | None = None,
) -> dict:
    days = DEFAULT_RETENTION_DAYS if retention_days is None else retention_days
    cap = DEFAULT_MEDIA_MAX_BYTES if media_max_bytes is None else media_max_bytes
    ts = int(now())
    cutoff = ts - max(1, days) * 86400
    entries_deleted = 0
    posts_deleted = 0
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        old_ids = [
            r["id"]
            for r in db.execute(
                """SELECT id FROM posts
                WHERE coalesce(collected, published, 0) < ?
                AND id NOT IN (SELECT post_id FROM saves)""",
                (cutoff,),
            ).fetchall()
        ]
        if old_ids:
            placeholders = ",".join("?" for _ in old_ids)
            # Preserve any ready title translation snapshot on daily_edition_items before post deletion
            has_edition_items = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_edition_items'"
            ).fetchone()
            if has_edition_items:
                db.execute(
                    f"""UPDATE daily_edition_items
                    SET translated_title = (
                        SELECT r.result_text FROM ai_results r
                        WHERE r.post_id = daily_edition_items.post_id
                          AND r.task_type = 'title_translate' AND r.status = 'ready'
                        ORDER BY r.id DESC LIMIT 1
                    )
                    WHERE post_id IN ({placeholders})
                      AND (translated_title IS NULL OR trim(translated_title) = '')""",
                    old_ids,
                )
            # entries.post references posts(id) without ON DELETE CASCADE, so delete entries first
            entries_deleted = db.execute(
                f"DELETE FROM entries WHERE post IN ({placeholders})", old_ids
            ).rowcount
            posts_deleted = db.execute(
                f"DELETE FROM posts WHERE id IN ({placeholders})", old_ids
            ).rowcount
        db.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES('last_cleanup', ?)",
            (str(ts),),
        )
        posts_remaining = db.execute("SELECT count(*) FROM posts").fetchone()[0]
        saves_remaining = db.execute("SELECT count(*) FROM saves").fetchone()[0]
    media_deleted, media_bytes = prune_media_cache(directory, max_bytes=cap)
    return {
        "cutoff": cutoff,
        "posts_deleted": posts_deleted,
        "entries_deleted": entries_deleted,
        "media_deleted": media_deleted,
        "media_bytes": media_bytes,
        "posts_remaining": posts_remaining,
        "saves_remaining": saves_remaining,
    }


def _collect_counts(conn: sqlite3.Connection) -> dict[str, int]:
    tables = [
        "posts",
        "sources",
        "entries",
        "saves",
        "folders",
        "read_history",
        "likes",
        "hidden_topics",
        "sessions",
    ]
    return {
        t: int(conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]) for t in tables
    }


def backup_library(source_dir, output_path, now=time, version: str = "1.0.1") -> dict:
    src_db = Path(source_dir) / "reader.sqlite"
    if not src_db.is_file():
        raise ValueError(f"找不到源数据库：{src_db}")
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory() as tmpdir:
        snap_path = Path(tmpdir) / "reader.sqlite"
        src_conn = sqlite3.connect(src_db, timeout=10.0)
        dst_conn = sqlite3.connect(snap_path)
        try:
            src_conn.backup(dst_conn)
            check = dst_conn.execute("PRAGMA integrity_check").fetchone()[0]
            if check != "ok":
                raise ValueError(f"数据库完整性校验失败：{check}")
            counts = _collect_counts(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        manifest = {
            "version": version,
            "created_at": int(now()),
            "sha256": _sha256_file(snap_path),
            "counts": counts,
        }
        manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode(
            "utf-8"
        )

        tmp_archive = out.with_suffix(out.suffix + ".tmp")
        with tarfile.open(tmp_archive, "w:gz") as tar:
            m_info = tarfile.TarInfo("manifest.json")
            m_info.size = len(manifest_bytes)
            m_info.mode = 0o600
            tar.addfile(m_info, io.BytesIO(manifest_bytes))
            tar.add(snap_path, arcname="reader.sqlite")
        os.chmod(tmp_archive, 0o600)
        os.replace(tmp_archive, out)
    return manifest


def _target_has_db(dest: Path) -> bool:
    return any(
        (dest / name).exists()
        for name in ("reader.sqlite", "reader.sqlite-wal", "reader.sqlite-shm")
    )


def restore_library(backup_path, target_dir) -> dict:
    archive = Path(backup_path)
    if not archive.is_file():
        raise ValueError(f"备份文件不存在：{archive}")
    dest = Path(target_dir)
    if _target_has_db(dest):
        raise ValueError("目标目录已存在数据，拒绝覆盖；请指定空目录或独立测试卷")

    with TemporaryDirectory() as tmpdir:
        stage = Path(tmpdir)
        try:
            with tarfile.open(archive, "r:gz") as tar:
                members = tar.getmembers()
                names = set()
                for m in members:
                    if (
                        m.name.startswith("/")
                        or ".." in Path(m.name).parts
                        or not m.isfile()
                        or m.issym()
                        or m.islnk()
                    ):
                        raise ValueError(f"备份包包含不安全条目：{m.name}")
                    if m.name not in ("manifest.json", "reader.sqlite"):
                        raise ValueError(f"备份包包含未知条目：{m.name}")
                    max_size = 1_000_000 if m.name == "manifest.json" else MAX_BACKUP_MEMBER_BYTES
                    if m.size < 0 or m.size > max_size:
                        raise ValueError(f"备份条目超出大小限制：{m.name}")
                    names.add(m.name)
                if names != {"manifest.json", "reader.sqlite"}:
                    raise ValueError("备份包缺少必要文件（manifest.json 或 reader.sqlite）")
                for m in members:
                    fobj = tar.extractfile(m)
                    if fobj is None:
                        raise ValueError(f"无法读取备份条目：{m.name}")
                    max_size = 1_000_000 if m.name == "manifest.json" else MAX_BACKUP_MEMBER_BYTES
                    total_read = 0
                    out_file = stage / m.name
                    with out_file.open("wb") as dst_fh:
                        while True:
                            chunk = fobj.read(65536)
                            if not chunk:
                                break
                            total_read += len(chunk)
                            if total_read > max_size:
                                raise ValueError(f"备份条目解压超出大小限制：{m.name}")
                            dst_fh.write(chunk)
        except tarfile.TarError as exc:
            raise ValueError("备份文件格式无效或已损坏") from exc

        manifest_path = stage / "manifest.json"
        snap_path = stage / "reader.sqlite"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError("备份清单 manifest.json 已损坏") from exc

        expected_hash = str(manifest.get("sha256") or "")
        actual_hash = _sha256_file(snap_path)
        if not expected_hash or actual_hash != expected_hash:
            raise ValueError("备份校验和不匹配，已中止恢复")

        try:
            conn = sqlite3.connect(snap_path)
            try:
                check = conn.execute("PRAGMA integrity_check").fetchone()[0]
                if check != "ok":
                    raise ValueError(f"备份库完整性校验失败：{check}")
                existing_tables = {
                    r[0]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                missing = REQUIRED_TABLES - existing_tables
                if missing:
                    raise ValueError(f"备份库缺少核心表：{sorted(missing)}")
            finally:
                conn.close()
        except sqlite3.DatabaseError as exc:
            raise ValueError("备份数据库无法读取或已损坏") from exc

        # Re-check right before installing into target directory
        if _target_has_db(dest):
            raise ValueError("目标目录已存在数据，拒绝覆盖；请指定空目录或独立测试卷")
        dest.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp_dest = dest / "reader.sqlite.restoring"
        tmp_dest.write_bytes(snap_path.read_bytes())
        os.chmod(tmp_dest, 0o600)
        os.replace(tmp_dest, dest / "reader.sqlite")

    migrate(dest)
    with database(dest) as db:
        counts = _collect_counts(db)
    return {"manifest": manifest, "counts": counts}
