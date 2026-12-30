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
from . import VERSION, signals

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
        _expire_ai(db, ts)
        _respect_permissions(db)
        old_ids = [
            r["id"]
            for r in db.execute(
                """SELECT id FROM posts
                WHERE coalesce(collected, published, 0) < ?
                AND id NOT IN (SELECT post_id FROM saves)
                AND id NOT IN (SELECT post_id FROM archives WHERE removed IS NOT NULL)
                AND NOT EXISTS (SELECT 1 FROM ai_jobs WHERE post_id=posts.id AND status='running')""",
                (cutoff,),
            ).fetchall()
        ]
        signals.retain_windows(db, ts, old_ids)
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
            _forget_completed(db, f"post_id IN ({placeholders})", old_ids)
            db.execute(f"""UPDATE ai_jobs SET post_id=NULL, payload_json='{{}}', safe_to_retry=0,
                status=CASE WHEN status='queued' THEN 'cancelled' ELSE status END
                WHERE post_id IN ({placeholders})""", old_ids)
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


LEGACY_COUNTS = {"posts", "sources", "entries", "saves", "folders", "read_history",
                 "likes", "hidden_topics", "sessions"}
PHASE2_COUNTS = {"ai_jobs", "ai_ledger", "ai_results", "ai_feedback", "ai_monthly_archive",
                 "daily_editions", "daily_edition_items", "post_comments", "ai_keys", "ai_models",
                 "ai_settings", "ai_providers", "ai_key_models", "post_scores"}


def _collect_counts(conn: sqlite3.Connection) -> dict[str, int]:
    tables = sorted(LEGACY_COUNTS | PHASE2_COUNTS)
    existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return {
        t: int(conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]) for t in tables if t in existing
    }


def backup_library(source_dir, output_path, now=time, version: str = VERSION) -> dict:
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
            if dst_conn.execute("SELECT 1 FROM sqlite_master WHERE name='snapshots'").fetchone() and dst_conn.execute("SELECT 1 FROM snapshots LIMIT 1").fetchone():
                raise ValueError("旧包无法包含归档，请用 --output 指定新版备份目录")
            counts = _collect_counts(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        manifest = {
            "version": version,
            "count_tables": sorted(counts),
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

    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest) as tmpdir:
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
                    if m.name in names:
                        raise ValueError("备份包有重复条目")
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
        except (tarfile.TarError, EOFError, OSError) as exc:
            raise ValueError("备份文件格式无效或已损坏") from exc

        manifest_path = stage / "manifest.json"
        snap_path = stage / "reader.sqlite"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError("备份清单 manifest.json 已损坏") from exc

        if not isinstance(manifest, dict) or not isinstance(manifest.get("version"), str):
            raise ValueError("备份版本缺失")
        version = manifest["version"].split(".")
        if (len(version) != 3 or not all(v.isdecimal() for v in version)
                or tuple(map(int, version)) > tuple(map(int, VERSION.split(".")))):
            raise ValueError("不支持的备份版本")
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

        # Migrate and verify the isolated copy before publishing any database.
        try:
            migrate(stage)
            with database(stage) as db:
                counts = _collect_counts(db)
                expected = manifest.get("counts")
                if not (LEGACY_COUNTS | PHASE2_COUNTS) <= counts.keys():
                    raise ValueError("恢复后缺少必要数据表")
                if (not isinstance(expected, dict) or not LEGACY_COUNTS <= expected.keys()
                        or manifest.get("count_tables", sorted(expected)) != sorted(expected)
                        or any(counts.get(k) != v for k, v in expected.items())):
                    raise ValueError("恢复计数与清单不符")
                if db.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("恢复后存在失效关联")
        except sqlite3.DatabaseError as exc:
            raise ValueError("备份迁移失败") from exc
        if _target_has_db(dest):
            raise ValueError("目标目录已存在数据，拒绝覆盖")
        os.chmod(snap_path, 0o600)
        try:
            os.link(snap_path, dest / "reader.sqlite")
        except FileExistsError as exc:
            raise ValueError("目标目录已存在数据，拒绝覆盖") from exc
    return {"manifest": manifest, "counts": counts}


def storage_usage(directory, media_max_bytes=None):
    """Logical payload sizes, excluding SQLite page overhead and free space."""
    groups = {
        'posts': ('posts', 'entries'), 'results': ('ai_results', 'post_scores'),
        'comments': ('post_comments', 'post_comment_sync'), 'jobs': ('ai_jobs',),
        'ledger': ('ai_ledger',), 'feedback': ('ai_feedback',),
        'editions': ('daily_editions', 'daily_edition_items', 'briefs', 'brief_items'),
    }
    with database(directory) as db:
        db.execute('BEGIN')
        report = {}
        for group, tables in groups.items():
            size = 0
            for table in tables:
                fields = db.execute(f'PRAGMA table_info({table})')
                expr = '+'.join(f'coalesce(length(cast("{r["name"]}" as blob)),0)' for r in fields)
                count, payload = db.execute(f'SELECT count(*),sum({expr}) FROM {table}').fetchone()
                if table == tables[0]:
                    report[group] = {'count': count}
                elif table == 'briefs':
                    report[group]['count'] += count
                size += payload or 0
            report[group]['bytes'] = size
        report['media'] = dict(db.execute("""SELECT count(*) AS count,
            coalesce(sum(size_bytes),0) AS bytes FROM media_cache""").fetchone())
        report['media_limit'] = DEFAULT_MEDIA_MAX_BYTES if media_max_bytes is None else media_max_bytes
        return report


def _forget_completed(db, condition, params=()):
    db.execute(f"""UPDATE ai_jobs SET dedupe_key='', result_id=NULL, payload_json='{{}}'
        WHERE status='succeeded' AND {condition}""", params)


def clear_ai_cache(directory):
    with database(directory) as db:
        db.execute('BEGIN IMMEDIATE')
        _forget_completed(db, "post_id NOT IN (SELECT post_id FROM saves)")
        db.execute("""UPDATE daily_edition_items SET translated_title=NULL
            WHERE post_id IS NOT NULL AND post_id NOT IN (SELECT post_id FROM saves)""")
        for table in ('ai_results', 'post_comments', 'post_comment_sync', 'post_scores'):
            db.execute(f'DELETE FROM {table} WHERE post_id NOT IN (SELECT post_id FROM saves)')
        _respect_permissions(db)


def _expire_ai(db, ts):
    from . import briefs
    from .ai_edition import _beijing_dt, beijing_date_key

    cutoff = ts - 30 * 86400
    db.execute("DELETE FROM briefs WHERE day < ?", (briefs.first_day(_beijing_dt(ts)),))
    db.execute("DELETE FROM daily_editions WHERE date_key < ?", (beijing_date_key(ts-29*86400),))
    db.execute("""DELETE FROM ai_jobs WHERE
        ((status='succeeded' AND updated_at < ?) OR
         (status IN ('failed','cancelled') AND updated_at < ?))
        AND NOT EXISTS (SELECT 1 FROM ai_ledger WHERE id=ai_jobs.last_ledger_id
                        AND status IN ('reserved','pending_reconcile'))""", (ts-7*86400, cutoff))
    db.execute("DELETE FROM ai_routing_events WHERE created_at < ?", (cutoff,))
    closed = "status IN ('settled','reconciled','released') AND updated_at < ?"
    db.execute(f"""INSERT INTO ai_monthly_archive
        SELECT month_key, count(*), sum(coalesce(actual_micro_yuan,0)),
            sum(CASE WHEN status='released' THEN 0 ELSE input_tokens+output_tokens+reasoning_tokens END)
        FROM ai_ledger WHERE {closed} GROUP BY month_key
        ON CONFLICT(month_key) DO UPDATE SET requests=requests+excluded.requests,
            settled_micro=settled_micro+excluded.settled_micro, tokens=tokens+excluded.tokens""", (cutoff,))
    db.execute(f"DELETE FROM ai_ledger WHERE {closed}", (cutoff,))


def _respect_permissions(db):
    from .ai_comments import _resolve_post_comment_permission
    from .ai_reading import _check_source_allow_ai

    posts = db.execute("""SELECT id, source, discussion_url FROM posts WHERE id IN (
        SELECT post_id FROM ai_results UNION SELECT post_id FROM post_comments
        UNION SELECT post_id FROM post_scores WHERE source_kind='ai'
        UNION SELECT post_id FROM daily_edition_items WHERE translated_title IS NOT NULL)""").fetchall()
    for post in posts:
        pid = (post["id"],)
        permission = _resolve_post_comment_permission(db, post)
        if permission["policy"] == "none":
            db.execute("DELETE FROM post_comments WHERE post_id=?", pid)
        if not _check_source_allow_ai(db, post):
            _forget_completed(db, "post_id=?", pid)
            db.execute("DELETE FROM post_scores WHERE post_id=? AND source_kind='ai'", pid)
            db.execute("UPDATE daily_edition_items SET translated_title=NULL WHERE post_id=?", pid)
            db.execute("DELETE FROM ai_results WHERE post_id=?", pid)
        elif not permission["can_ai"]:
            _forget_completed(db, "post_id=? AND task_type IN ('comment_translate','discussion_overview')", pid)
            db.execute("""DELETE FROM ai_results WHERE post_id=?
                AND task_type IN ('comment_translate','discussion_overview')""", pid)
