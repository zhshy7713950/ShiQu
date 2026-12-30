"""Authenticated, immutable NAS snapshots. SQLite publishes only verified files."""

import hashlib
import json
import logging
import os
import threading
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from fastapi import HTTPException, Response
from pydantic import BaseModel, Field

from . import ai_comments, square
from .extract import canonicalize_url
from .net import FetchError
from .storage import _ensure_column, database


class Retention(BaseModel):
    permanent: bool


TTL = 30 * 86400


def discard(db, pid, ts):
    db.execute(
        """INSERT INTO archives(post_id,status,removed,tags,note,folder_id)
        SELECT post_id,'pending',?,tags,note,folder_id FROM saves WHERE post_id=?
        ON CONFLICT(post_id) DO UPDATE SET removed=excluded.removed,tags=excluded.tags,
        note=excluded.note,folder_id=excluded.folder_id""",
        (ts, pid),
    )


def restore(db, pid, ts, folder, specified):
    db.execute(
        "DELETE FROM archives WHERE post_id=? AND permanent=0 AND removed<=?",
        (pid, ts - TTL),
    )
    row = db.execute(
        "SELECT * FROM archives WHERE post_id=? AND removed IS NOT NULL", (pid,)
    ).fetchone()
    db.execute(
        "INSERT INTO saves(post_id,saved_at,folder_id,tags,note) VALUES(?,?,?,?,?)",
        (
            pid,
            ts,
            folder if specified or not row else row["folder_id"],
            row["tags"] if row else "[]",
            row["note"] if row else "",
        ),
    )
    if row:
        db.execute(
            "UPDATE archives SET removed=NULL,tags='[]',note='',folder_id=NULL WHERE post_id=?",
            (pid,),
        )
        db.execute("DELETE FROM archives WHERE post_id=? AND status='pending'", (pid,))


class Capacity(BaseModel):
    limit: int = Field(ge=1, le=2**60)


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS article_origins(
        post_id INTEGER REFERENCES posts(id) ON DELETE CASCADE, canonical TEXT,
        PRIMARY KEY(post_id,canonical))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS remember_origin AFTER INSERT ON entries BEGIN
        INSERT OR IGNORE INTO article_origins SELECT NEW.post,canonical_url FROM sources WHERE id=NEW.source_id;
        END""")
    db.execute("""INSERT OR IGNORE INTO article_origins SELECT post,canonical_url FROM entries e
        JOIN sources s ON e.source_id=s.id""")
    db.execute("""CREATE TABLE IF NOT EXISTS archives(
        post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,
        status TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', policy TEXT NOT NULL DEFAULT '',
        removed INTEGER, permanent INTEGER DEFAULT 0, tags TEXT DEFAULT '[]', note TEXT DEFAULT '',
        folder_id INTEGER REFERENCES folders(id) ON DELETE SET NULL)""")
    _ensure_column(db, "archives", "refresh_feed", "INTEGER NOT NULL DEFAULT 0")
    db.execute("""CREATE TABLE IF NOT EXISTS snapshots(
        id INTEGER PRIMARY KEY AUTOINCREMENT, post_id INTEGER REFERENCES archives(post_id) ON DELETE CASCADE,
        created INTEGER, status TEXT, digest TEXT, manifest TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS snapshots_post ON snapshots(post_id,id)")
    db.execute("""CREATE TABLE IF NOT EXISTS assets(
        version INTEGER REFERENCES snapshots(id) ON DELETE CASCADE,
        digest TEXT, size INTEGER, mime TEXT, PRIMARY KEY(version,digest))""")


def encode(value):
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verified(path, digest):
    try:
        data = path.read_bytes()
        if sha(data) == digest:
            return data
    except OSError:
        pass
    raise HTTPException(409, "归档校验失败，请重试或查看其他版本")


def publish(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            verified(temp, sha(data))
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def policy(db, pid, catalog):
    keys = db.execute(
        """SELECT canonical FROM article_origins WHERE post_id=?""",
        (pid,),
    ).fetchall()
    if len(keys) != 1:
        return None
    listing = catalog.get(keys[0][0])
    if listing and listing.admitted and listing.display == "feed" and listing.archive:
        return listing
    return None


def fingerprint(listing):
    return encode([listing.url, listing.comments, listing.attachments]).decode()


def redact(db, pid, blocked):
    for table in (
        "ai_jobs",
        "ai_results",
        "post_comments",
        "post_comment_sync",
        "post_scores",
    ):
        db.execute(f"DELETE FROM {table} WHERE post_id=?", (pid,))
    db.execute(
        """DELETE FROM event_clusters WHERE id IN
        (SELECT cluster_id FROM event_cluster_members WHERE post_id=?)""",
        (pid,),
    )
    db.execute(
        """UPDATE daily_edition_items SET translated_title=NULL,image=NULL,reason='权限变更',
        title=CASE WHEN ? THEN '来源已撤权' ELSE title END,link=CASE WHEN ? THEN NULL ELSE link END,
        discussion_url=NULL WHERE post_id=?""",
        (blocked, blocked, pid),
    )
    db.execute(
        """UPDATE posts SET body='',blocks='[]',image=NULL,excerpt='',author='',content_kind='summary',
        content_note='来源权限已变更',discussion_url=NULL, title=CASE WHEN ? THEN '来源已撤权' ELSE title END,
        link=CASE WHEN ? THEN NULL ELSE link END WHERE id=?""",
        (blocked, blocked, pid),
    )
    db.execute(
        "UPDATE entries SET discussion_url=NULL,item_url=NULL WHERE post=?", (pid,)
    )


def document(db, pid, listing):
    post = db.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
    doc = {
        k: post[k]
        for k in (
            "title",
            "body",
            "author",
            "published",
            "source",
            "link",
            "discussion_url",
            "image",
            "content_kind",
        )
    }
    doc["blocks"] = json.loads(post["blocks"] or "[]")
    doc["comments"] = []
    doc["translations"] = []
    if (
        listing.comments != "none"
        and ai_comments._resolve_post_comment_permission(db, post)["policy"] != "none"
    ):
        doc["comments"] = [
            dict(row)
            for row in db.execute(
                """SELECT author,body,url,published FROM post_comments
            WHERE post_id=? AND source_name=? ORDER BY id""",
                (pid, post["source"]),
            )
        ]
    # Copy only existing public results covered by the archive grant. Never enqueue AI work.
    doc["translations"] = [
        dict(row)
        for row in db.execute(
            """SELECT task_type,result_text FROM ai_results
        WHERE post_id=? AND status='ready' AND task_type IN ('summary','title_translate','full_translate')
        ORDER BY id""",
            (pid,),
        )
    ]
    return doc


def resources(doc, listing):
    if doc["image"]:
        yield doc, "image", "图片"
    for block in doc["blocks"]:
        if block.get("type") == "image" and block.get("url"):
            yield block, "url", "图片"
        if listing.attachments:
            for link in block.get("links", []):
                if link.get("url") and (
                    urlsplit(link["url"]).path.lower().endswith(".pdf")
                    or (
                        len(link["url"]) == 64
                        and all(c in "0123456789abcdef" for c in link["url"])
                    )
                ):
                    yield link, "url", "附件"


class Archive:
    def __init__(self, directory, scheduler, now, enabled):
        self.directory = directory
        self.root = Path(directory) / "archives"
        self.scheduler = scheduler
        self.now = now
        self.enabled = enabled
        self.lock = threading.Lock()

    def enforce(self):
        catalog = self.scheduler.catalog
        with database(self.directory) as db:
            db.execute("BEGIN IMMEDIATE")
            for key, entry in catalog.items():
                if entry.admitted and entry.display == "feed":
                    continue
                for row in db.execute(
                    "SELECT post_id FROM article_origins WHERE canonical=?", (key,)
                ).fetchall():
                    redact(db, row[0], not entry.admitted)
            for row in db.execute(
                "SELECT post_id,policy FROM archives WHERE status!='pending'"
            ).fetchall():
                pid = row["post_id"]
                listing = self.grant(db, pid)
                if (
                    not listing
                    or row["policy"]
                    and row["policy"] != fingerprint(listing)
                ):
                    db.execute("DELETE FROM snapshots WHERE post_id=?", (pid,))
                    db.execute(
                        """UPDATE archives SET status='link',reason='未获归档授权',policy=''
                        WHERE post_id=?""",
                        (pid,),
                    )
                elif listing and not row["policy"]:
                    db.execute(
                        "UPDATE archives SET status='failed',reason='请重试归档' WHERE post_id=?",
                        (pid,),
                    )
        if self.enabled and self.root.exists():
            self.collect()

    def grant(self, db, pid):
        return policy(db, pid, self.scheduler.catalog)

    def capture(self, pid, manual=False, refresh=False):
        if not self.enabled:
            return
        with self.lock:
            try:
                self.build(pid, manual, refresh)
                self.collect()
            except (OSError, ValueError, HTTPException, FetchError) as exc:
                logging.getLogger(__name__).warning(
                    "Archive failed %s", type(exc).__name__
                )
                with database(self.directory) as db:
                    if db.execute(
                        "SELECT 1 FROM saves WHERE post_id=?", (pid,)
                    ).fetchone():
                        db.execute(
                            """INSERT INTO archives(post_id,status,reason) VALUES(?,'failed','归档未完成')
                            ON CONFLICT(post_id) DO UPDATE SET status='failed',reason=excluded.reason""",
                            (pid,),
                        )

    def collect(self):
        with database(self.directory) as db:
            db.execute("BEGIN IMMEDIATE")
            versions = {
                str(r[0]) + ".json" for r in db.execute("SELECT id FROM snapshots")
            }
            assets = {r[0] for r in db.execute("SELECT DISTINCT digest FROM assets")}
            for kind, keep in (
                ("articles", versions),
                ("manifests", versions),
                ("assets", assets),
            ):
                for path in (self.root / kind).glob("*"):
                    managed = (
                        len(path.name) == 64
                        and all(c in "0123456789abcdef" for c in path.name)
                        if kind == "assets"
                        else path.stem.isdecimal() and path.suffix == ".json"
                    )
                    if managed and path.name not in keep and path.is_file():
                        path.unlink(missing_ok=True)

    def build(self, pid, manual, refresh):
        with database(self.directory) as db:
            if not db.execute("SELECT 1 FROM saves WHERE post_id=?", (pid,)).fetchone():
                return
            if (
                not manual
                and db.execute(
                    "SELECT 1 FROM archives WHERE post_id=?", (pid,)
                ).fetchone()
            ):
                return
            listing = self.grant(db, pid)
            if not listing:
                db.execute(
                    "INSERT OR IGNORE INTO archives(post_id,status,reason) VALUES(?,'link','仅保留链接，未获归档授权')",
                    (pid,),
                )
                return
            if refresh:
                db.execute("UPDATE archives SET refresh_feed=1 WHERE post_id=?", (pid,))
            else:
                refresh = bool(
                    db.execute(
                        "SELECT 1 FROM archives WHERE post_id=? AND refresh_feed=1",
                        (pid,),
                    ).fetchone()
                )
            doc = document(db, pid, listing)
        if refresh and doc["link"]:
            items = square.read_feed(self.scheduler, listing.url)
            item = next(
                (
                    item
                    for item in items
                    if item.get("link")
                    and canonicalize_url(item["link"]) == canonicalize_url(doc["link"])
                ),
                None,
            )
            if not item or not item["is_full"]:
                raise ValueError("订阅中没有可更新的正文")
            blocks, text, _, kind, _ = self.scheduler._resolve_content(item, False)
            doc.update(
                blocks=blocks,
                body=text,
                title=item["title"],
                author=item["author"],
                content_kind=kind,
                image=item.get("cover") or doc["image"],
            )
        usage = self.usage()
        remaining = usage["limit"] - usage["total"]
        errors = []
        files = {}
        if doc["content_kind"] == "summary":
            errors.append("仅提供摘要")
        for parent, field, kind in resources(doc, listing):
            url = parent[field]
            parent[field] = None
            try:
                if remaining <= 0:
                    errors.append(kind + "超过容量预警线，已暂停")
                    continue
                response = self.scheduler.fetch_resource(
                    url,
                    headers={
                        "Accept": "application/pdf" if kind == "附件" else "image/*"
                    },
                )
                data = response.body
                mime = response.headers.get("content-type", "").split(";")[0].lower()
                if response.status != 200 or not valid(data, mime, kind):
                    raise ValueError()
                key = sha(data)
                if key not in files and not (self.root / "assets" / key).exists():
                    if len(data) > remaining:
                        errors.append(kind + "超过容量预警线，已暂停")
                        continue
                    remaining -= len(data)
                files[key] = (data, mime)
                parent[field] = key
            except (TimeoutError, OSError, FetchError, ValueError, HTTPException):
                errors.append(f"{kind}获取失败")
        for block in doc["blocks"]:
            if "links" in block:
                block["links"] = [link for link in block["links"] if link.get("url")]
        status = "partial" if errors else "complete"
        if not doc["body"]:
            status = "failed"
            errors.append("正文缺失")
        with database(self.directory) as db:
            db.execute("BEGIN IMMEDIATE")
            if (
                self.grant(db, pid) != listing
                or not db.execute(
                    "SELECT 1 FROM saves WHERE post_id=?", (pid,)
                ).fetchone()
            ):
                return
            db.execute(
                """INSERT INTO archives(post_id,status,reason,policy) VALUES(?,?,?,?)
                ON CONFLICT(post_id) DO UPDATE SET status=excluded.status,reason=excluded.reason,policy=excluded.policy""",
                (pid, status, "、".join(errors), fingerprint(listing)),
            )
            if status != "failed":
                self.save(db, pid, doc, files, status, errors)

    def save(self, db, pid, doc, files, status, errors):
        body = encode(doc)
        digest = sha(body)
        latest = db.execute(
            "SELECT * FROM snapshots WHERE post_id=? ORDER BY id DESC LIMIT 1", (pid,)
        ).fetchone()
        if latest and latest["status"] == "complete" and status != "complete":
            return
        if latest and latest["digest"] == digest and latest["status"] == status:
            vid = latest["id"]
            verified(self.root / "manifests" / f"{vid}.json", latest["manifest"])
            article = self.root / "articles" / f"{vid}.json"
            if not article.exists() or sha(article.read_bytes()) != digest:
                publish(article, body)
            for key, (data, _) in files.items():
                path = self.root / "assets" / key
                if not path.exists() or sha(path.read_bytes()) != key:
                    publish(path, data)
            return
        created = int(self.now())
        version = db.execute(
            "INSERT INTO snapshots(post_id,created,status,digest) VALUES(?,?,?,?)",
            (pid, created, status, digest),
        ).lastrowid
        manifest = dict(
            post_id=pid,
            version=version,
            created=created,
            status=status,
            missing=errors,
            article=digest,
            assets={},
        )
        for key, (data, mime) in files.items():
            path = self.root / "assets" / key
            if not path.exists() or sha(path.read_bytes()) != key:
                publish(path, data)
            db.execute(
                "INSERT INTO assets VALUES(?,?,?,?)", (version, key, len(data), mime)
            )
            manifest["assets"][key] = dict(size=len(data), mime=mime)
        raw = encode(manifest)
        publish(self.root / "articles" / f"{version}.json", body)
        publish(self.root / "manifests" / f"{version}.json", raw)
        db.execute("UPDATE snapshots SET manifest=? WHERE id=?", (sha(raw), version))
        db.execute(
            """DELETE FROM snapshots WHERE post_id=? AND id!=(SELECT min(id) FROM snapshots WHERE post_id=?)
            AND id NOT IN (SELECT id FROM snapshots WHERE post_id=? ORDER BY id DESC LIMIT 2)""",
            (pid, pid, pid),
        )

    def entry(self, db, pid):
        row = db.execute(
            """SELECT * FROM archives WHERE post_id=? AND
            (removed IS NULL OR permanent OR removed>?)""",
            (pid, int(self.now()) - TTL),
        ).fetchone()
        if not self.enabled or not row:
            raise HTTPException(404, "暂无归档")
        return row

    def check(self, db, pid):
        row = self.entry(db, pid)
        listing = self.grant(db, pid)
        if not listing or row["policy"] and fingerprint(listing) != row["policy"]:
            raise HTTPException(403, "未获归档授权")
        return row

    def purge(self, all_items=False):
        with self.lock:
            with database(self.directory) as db:
                result = db.execute(
                    """DELETE FROM archives WHERE removed IS NOT NULL
                    AND (? OR (permanent=0 AND removed<=?))""",
                    (all_items, int(self.now()) - TTL),
                )
            if result.rowcount:
                self.collect()

    def tick(self):
        if not self.enabled:
            return
        self.purge()
        with database(self.directory) as db:
            backlog = db.execute("""SELECT post_id FROM saves WHERE post_id NOT IN
                (SELECT post_id FROM archives) ORDER BY saved_at DESC LIMIT 3""").fetchall()
        for row in backlog:
            self.capture(row[0])

    def usage(self):
        with database(self.directory) as db:
            row = db.execute(
                "SELECT value FROM meta WHERE key='archive_limit'"
            ).fetchone()
        sizes = {
            kind: sum(
                p.stat().st_size for p in (self.root / kind).glob("*") if p.is_file()
            )
            for kind in ("assets", "articles", "manifests")
        }
        total = sum(sizes.values())
        limit = int(row[0]) if row else 5 * 1024**3
        return dict(
            **sizes,
            total=total,
            limit=limit,
            warning=total >= limit,
            enabled=self.enabled,
        )

    def register(self, routes):
        @routes.get("/v1/archive-trash")
        def trash():
            if not self.enabled:
                return []
            self.purge()
            with database(self.directory) as db:
                return [
                    dict(r)
                    for r in db.execute("""SELECT p.id,p.title,a.removed,a.permanent,
                    coalesce(v.saved_version,0) saved_version FROM archives a JOIN posts p ON p.id=a.post_id
                    LEFT JOIN state_versions v ON v.post_id=p.id WHERE removed IS NOT NULL ORDER BY removed DESC""")
                ]

        @routes.put("/v1/archive-trash/{pid}")
        def retain(pid: int, payload: Retention):
            if not self.enabled:
                raise HTTPException(403, "归档未启用")
            self.purge()
            with database(self.directory) as db:
                if not db.execute(
                    "UPDATE archives SET permanent=? WHERE post_id=? AND removed IS NOT NULL",
                    (payload.permanent, pid),
                ).rowcount:
                    raise HTTPException(404, "回收站无此文章")
            return {"ok": True}

        @routes.delete("/v1/archive-trash")
        def clear(confirm: bool = False):
            if not confirm or not self.enabled:
                raise HTTPException(409, "请确认清空回收站（包括长期保留）")
            self.purge(True)
            return {"ok": True}

        @routes.get("/v1/archive-storage")
        def usage():
            return self.usage()

        @routes.put("/v1/archive-storage")
        def configure(payload: Capacity):
            if not self.enabled:
                raise HTTPException(403, "归档未启用")
            with database(self.directory) as db:
                db.execute(
                    "INSERT OR REPLACE INTO meta VALUES('archive_limit',?)",
                    (payload.limit,),
                )
            return self.usage()

        @routes.post("/v1/archives/{pid}")
        def retry(pid: int, refresh: bool = False):
            with database(self.directory) as db:
                if self.check(db, pid)["removed"] is not None:
                    raise HTTPException(409, "请先恢复收藏")
            self.capture(pid, True, refresh)
            return versions(pid)

        @routes.get("/v1/archives/{pid}")
        def versions(pid: int):
            with database(self.directory) as db:
                row = self.entry(db, pid)
                if not self.grant(db, pid):
                    return dict(
                        status="link", reason="未获归档授权", versions=[], retry=False
                    )
                rows = db.execute(
                    "SELECT * FROM snapshots WHERE post_id=? ORDER BY id DESC", (pid,)
                )
                return dict(
                    status=row["status"],
                    reason=row["reason"],
                    retry=row["removed"] is None,
                    versions=[
                        dict(
                            id=r["id"],
                            created=r["created"],
                            status=r["status"],
                            digest=r["digest"],
                            url=f"/v1/archives/{pid}/{r['id']}",
                        )
                        for r in rows
                    ],
                )

        @routes.get("/v1/archives/{pid}/{version}")
        def read(pid: int, version: int):
            with database(self.directory) as db:
                self.check(db, pid)
                row = db.execute(
                    "SELECT * FROM snapshots WHERE post_id=? AND id=?", (pid, version)
                ).fetchone()
                if not row:
                    raise HTTPException(404, "版本不存在")
                raw = verified(
                    self.root / "articles" / f"{version}.json", row["digest"]
                )
                manifest = json.loads(
                    verified(
                        self.root / "manifests" / f"{version}.json", row["manifest"]
                    )
                )
                doc = json.loads(raw)
                for parent, field, _ in resources(doc, self.grant(db, pid)):
                    if parent[field] in manifest["assets"]:
                        parent[field] = (
                            f"/v1/archives/{pid}/{version}/assets/{parent[field]}"
                        )
                if doc["comments"]:
                    post = db.execute(
                        "SELECT * FROM posts WHERE id=?", (pid,)
                    ).fetchone()
                    if (
                        ai_comments._resolve_post_comment_permission(db, post)["policy"]
                        == "none"
                    ):
                        doc["comments"] = []
                doc["manifest"] = manifest
                return doc

        @routes.get("/v1/archives/{pid}/{version}/assets/{digest}")
        def media(pid: int, version: int, digest: str):
            with database(self.directory) as db:
                self.check(db, pid)
                row = db.execute(
                    """SELECT mime FROM assets a JOIN snapshots s ON s.id=a.version
                    WHERE s.post_id=? AND a.version=? AND a.digest=?""",
                    (pid, version, digest),
                ).fetchone()
                if not row:
                    raise HTTPException(404, "附件不存在")
                return Response(
                    verified(self.root / "assets" / digest, digest),
                    media_type=row[0],
                    headers={
                        "Cache-Control": "no-store",
                        "X-Content-Type-Options": "nosniff",
                    },
                )


def valid(data, mime, kind):
    if kind == "附件":
        return (
            mime == "application/pdf"
            and data.startswith(b"%PDF-")
            and b"%%EOF" in data[-1024:]
        )
    return (
        (
            mime == "image/jpeg"
            and data.startswith(b"\xff\xd8")
            and data.endswith(b"\xff\xd9")
        )
        or (
            mime == "image/png"
            and data.startswith(b"\x89PNG")
            and b"IEND" in data[-12:]
        )
        or (
            mime == "image/webp"
            and data[8:12] == b"WEBP"
            and int.from_bytes(data[4:8], "little") + 8 == len(data)
        )
        or (mime == "image/gif" and data.startswith(b"GIF8") and data.endswith(b";"))
    )
