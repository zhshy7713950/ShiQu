"""Multi-source collector, deduplicator, scheduler, and source management routes."""

from __future__ import annotations

from contextlib import contextmanager, nullcontext
import inspect
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from time import perf_counter, time
from urllib.parse import urljoin, urlsplit

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .extract import (
    LIMIT,
    blocks_to_text,
    canonicalize_url,
    extract_blocks,
    feed_size_limit,
    is_emoji_image_url,
    make_excerpt,
    parse_feed,
)
from .net import FetchError, FetchResponse, safe_fetch, validate_public_url
from .storage import database
from . import square, watches

FEED = "https://www.nasa.gov/news-release/feed/"
MAX_INTERVAL = 86400
MIN_INTERVAL = 60


def download(ip: str | None = None) -> bytes:
    """M1-compatible helper fetching the NASA feed via SSRF-safe pinned HTTPS."""
    overrides = {"www.nasa.gov": ip} if ip else None
    try:
        resp = safe_fetch(
            FEED,
            timeout=12.0,
            max_bytes=LIMIT,
            max_redirects=0,
            ip_overrides=overrides,
        )
    except FetchError as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc
    if resp.status != 200:
        raise HTTPException(502, "NASA 订阅请求失败，请稍后重试")
    return resp.body


def _adapt_fetch(fetch):
    """Wrap either a 0-arg M1 fetch() -> bytes or a multi-source fetch(url, headers=...) -> FetchResponse."""
    if fetch is None:

        def default_fetch(url: str, headers: dict[str, str] | None = None):
            return safe_fetch(url, headers=headers, timeout=12.0, max_bytes=feed_size_limit(url))

        return default_fetch
    sig = inspect.signature(fetch)
    params = list(sig.parameters.values())
    if not params:

        def legacy_fetch(url: str, headers: dict[str, str] | None = None):
            data = fetch()
            if isinstance(data, FetchResponse):
                return data
            return FetchResponse(200, url, {}, data)

        return legacy_fetch
    return fetch


def _backoff_seconds(failures: int, interval_sec: int, retry_after: str | None = None) -> int:
    if retry_after:
        try:
            seconds = int(retry_after.strip())
            if seconds > 0:
                return min(seconds, MAX_INTERVAL)
        except ValueError:
            pass
    base = max(min(interval_sec, 300), MIN_INTERVAL)
    return min(base * (2 ** max(0, failures - 1)), MAX_INTERVAL)


def _comment_options(entry, link_only=False, allow_ai=True):
    if link_only or (entry and (not entry.admitted or entry.comments == "none")):
        return ["none"]
    if not allow_ai or (entry and entry.comments == "read_only"):
        return ["none", "read_only"]
    return ["none", "read_only", "read_and_ai"]


def _source_dict(row, catalog) -> dict:
    entry = catalog.get(row["canonical_url"])
    return {
        "comment_options": _comment_options(entry, row["link_only"], row["allow_ai"]),
        "can_extract": not row["link_only"] and entry is None,
        "id": row["id"],
        "name": row["name"],
        "url": row["url"],
        "topic": row["topic"],
        "interval_sec": row["interval_sec"],
        "allow_extract": bool(row["allow_extract"]),
        "allow_ai": bool(row["allow_ai"]) if "allow_ai" in row.keys() else True,
        "comment_policy": str(row["comment_policy"] or "none") if "comment_policy" in row.keys() else "none",
        "comment_policy_note": str(row["comment_policy_note"] or "") if "comment_policy_note" in row.keys() else "",
        "enabled": bool(row["enabled"]),
        "next_due": row["next_due"],
        "failures": row["failures"],
        "last_success": row["last_success"],
        "last_attempt": row["last_attempt"],
        "last_error": row["last_error"],
        "last_added": row["last_added"],
    }


_ICON_MIME_TYPES = {
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
    "image/avif",
    "image/x-icon",
    "image/vnd.microsoft.icon",
}
_ICON_HOST_MAP = {
    "hn.algolia.com": "news.ycombinator.com",
}
_LINK_TAG_RE = re.compile(r"<link\b[^>]*>", re.I)
_ATTR_RE = re.compile(r"""([a-zA-Z_:][\w:.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""")
_SIZE_RE = re.compile(r"(\d+)\s*x\s*(\d+)", re.I)


def source_site_origin(source_url: str) -> str | None:
    parts = urlsplit((source_url or "").strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    host = parts.hostname.rstrip(".").lower()
    if host in _ICON_HOST_MAP:
        host = _ICON_HOST_MAP[host]
    else:
        for prefix in ("feeds.", "rss."):
            if host.startswith(prefix):
                candidate = host[len(prefix) :]
                if "." in candidate:
                    host = candidate
                    break
    port = parts.port
    default_port = 443 if parts.scheme == "https" else 80
    netloc = f"{host}:{port}" if (port and port != default_port) else host
    return f"{parts.scheme}://{netloc}"


def _sniff_icon_type(body: bytes, header_ctype: str) -> str | None:
    if len(body) < 100 or len(body) > 512_000:
        return None
    head = body[:64].lstrip().lower()
    if head.startswith((b"<svg", b"<?xml", b"<!doctype html", b"<html")):
        return None
    ctype = (header_ctype or "").split(";", 1)[0].strip().lower()
    if ctype in ("image/svg+xml", "text/html", "text/plain", "application/xml"):
        return None
    if body.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if body.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if body.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(body) >= 12 and body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp"
    if body.startswith(b"\x00\x00\x01\x00"):
        return "image/x-icon"
    if ctype in _ICON_MIME_TYPES:
        return ctype
    return None


def _parse_icon_candidates(html_head: str, base_url: str) -> list[str]:
    ranked: list[tuple[int, str]] = []
    seen: set[str] = set()
    for match in _LINK_TAG_RE.finditer(html_head):
        attrs: dict[str, str] = {}
        for am in _ATTR_RE.finditer(match.group(0)):
            val = am.group(2) if am.group(2) is not None else (am.group(3) if am.group(3) is not None else (am.group(4) or ""))
            attrs[am.group(1).lower()] = unescape(val.strip())
        rel = attrs.get("rel", "").lower()
        if "icon" not in rel:
            continue
        href = attrs.get("href", "")
        if not href:
            continue
        mime = attrs.get("type", "").lower()
        if "svg" in mime or urlsplit(href).path.lower().endswith(".svg"):
            continue
        resolved = urljoin(base_url, href)
        parts = urlsplit(resolved)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            continue
        if resolved in seen:
            continue
        seen.add(resolved)
        is_apple = "apple-touch-icon" in rel
        size_score = 0
        sizes_raw = attrs.get("sizes", "")
        sm = _SIZE_RE.search(sizes_raw)
        if sm:
            dim = max(int(sm.group(1)), int(sm.group(2)))
            if 48 <= dim <= 256:
                size_score = 200 - abs(dim - 128)
            elif dim > 256:
                size_score = 50
            else:
                size_score = dim
        score = (1000 if is_apple else 0) + size_score
        ranked.append((score, resolved))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [url for _, url in ranked]


def discover_source_icon(origin: str, fetch) -> tuple[bytes, str] | None:
    candidates: list[str] = []
    try:
        page = fetch(f"{origin}/", headers={"Accept": "text/html,application/xhtml+xml"})
        if page.status == 200 and page.body:
            html_head = page.body[:65536].decode("utf-8", errors="replace")
            base = page.url or f"{origin}/"
            candidates.extend(_parse_icon_candidates(html_head, base))
    except (FetchError, TimeoutError, OSError, HTTPException):
        pass
    for fallback in (f"{origin}/apple-touch-icon.png", f"{origin}/favicon.ico"):
        if fallback not in candidates:
            candidates.append(fallback)
    for cand_url in candidates[:6]:
        try:
            resp = fetch(cand_url, headers={"Accept": "image/*"})
        except (FetchError, TimeoutError, OSError, HTTPException):
            continue
        if resp.status != 200 or not resp.body:
            continue
        ctype = _sniff_icon_type(resp.body, resp.headers.get("content-type", ""))
        if ctype:
            return resp.body, ctype
    return None


def _rewrite_blocks_for_post(post_id: int, raw_blocks: str | None) -> list[dict]:
    if not raw_blocks:
        return []
    try:
        blocks = json.loads(raw_blocks)
    except (ValueError, TypeError):
        return []
    media_idx = 0
    pending_emoji = ""
    out: list[dict] = []
    for blk in blocks:
        if blk.get("type") == "image":
            raw_url = blk.get("url") or ""
            slot = media_idx
            media_idx += 1
            if is_emoji_image_url(raw_url):
                alt = (blk.get("alt") or "").strip()
                if alt:
                    pending_emoji = f"{pending_emoji}{alt} " if pending_emoji else f"{alt} "
                continue
            out.append(
                {
                    "type": "image",
                    "url": f"/v1/posts/{post_id}/media/{slot}",
                    "alt": blk.get("alt", ""),
                }
            )
        else:
            if pending_emoji and blk.get("type") in ("paragraph", "heading", "list_item"):
                blk = dict(blk, text=f"{pending_emoji}{blk.get('text') or ''}")
                pending_emoji = ""
            out.append(blk)
    return out


def present_post_row(item: dict, *, include_blocks: bool = False) -> dict:
    post_id = item["id"]
    image = item.get("image")
    if isinstance(image, str) and image.startswith(("http://", "https://")):
        item["image"] = f"/v1/posts/{post_id}/media/cover"
    raw_blocks = item.pop("blocks", None)
    if include_blocks:
        item["blocks"] = _rewrite_blocks_for_post(post_id, raw_blocks)
    return item


def media_url_for_slot(directory, post_id: int, slot: str) -> str | None:
    with database(directory) as db:
        row = db.execute(
            "SELECT image, blocks FROM posts WHERE id=?", (post_id,)
        ).fetchone()
    if not row:
        return None
    if slot == "cover":
        img = row["image"]
        if isinstance(img, str) and img.startswith(("http://", "https://")):
            return img
        return None
    try:
        index = int(slot)
    except ValueError:
        return None
    if not row["blocks"]:
        return None
    try:
        blocks = json.loads(row["blocks"])
    except (ValueError, TypeError):
        return None
    images = [b.get("url") for b in blocks if b.get("type") == "image" and b.get("url")]
    if 0 <= index < len(images):
        return images[index]
    return None


def discussions_for_post(directory, post_id: int) -> list[dict]:
    with database(directory) as db:
        rows = db.execute(
            "SELECT source, source_name, discussion_url, item_url, reply_count FROM entries WHERE post=? ORDER BY rowid ASC",
            (post_id,),
        ).fetchall()
        post_link = db.execute("SELECT link FROM posts WHERE id=?", (post_id,)).fetchone()
    seen: set[tuple[str, str]] = set()
    items: list[dict] = []
    for row in rows:
        name = row["source_name"] or row["source"] or "原站"
        target = row["discussion_url"] or row["item_url"] or (post_link["link"] if post_link else None)
        if not target:
            continue
        kind = "discussion" if row["discussion_url"] else "article"
        canon = canonicalize_url(target) or target
        key = (kind, canon) if kind == "article" else (name, canon)
        if key in seen:
            continue
        seen.add(key)
        items.append(
            {
                "source": name,
                "url": target,
                "kind": kind,
                "reply_count": row["reply_count"],
            }
        )
    return items


def _recompute_post_discussion_signals(db, post_id: int):
    post_row = db.execute("SELECT source FROM posts WHERE id=?", (post_id,)).fetchone()
    rows = db.execute(
        "SELECT source, source_name, discussion_url, reply_count, score FROM entries WHERE post=? ORDER BY rowid ASC",
        (post_id,),
    ).fetchall()
    primary_source = post_row["source"] if post_row else None
    primary_row = next(
        (r for r in rows if (r["source_name"] or r["source"]) == primary_source and r["reply_count"] is not None),
        None,
    )
    fallback_row = next((r for r in rows if r["reply_count"] is not None), None)
    chosen = primary_row or fallback_row
    disc_url = next((r["discussion_url"] for r in rows if r["discussion_url"]), None)
    db.execute(
        """UPDATE posts SET reply_count=?, score=?, discussion_url=coalesce(discussion_url, ?)
        WHERE id=?""",
        (
            int(chosen["reply_count"]) if chosen is not None else None,
            int(chosen["score"]) if (chosen is not None and chosen["score"] is not None) else None,
            disc_url,
            post_id,
        ),
    )


class Scheduler:
    def __init__(self, directory, fetch=None, now=time, max_workers: int = 2):
        self.directory = directory
        self.catalog = square.install(directory) if directory is not None else {}
        self.fetch = _adapt_fetch(fetch)
        self.now = now
        self.max_workers = min(2, max_workers)
        self._slots = threading.BoundedSemaphore(self.max_workers)
        self._lock = threading.Lock()
        self._in_flight: set[int] = set()
        self._host_locks: dict[str, threading.Lock] = {}

    def _host_lock(self, url: str) -> threading.Lock:
        host = (urlsplit(url).hostname or "").lower()
        with self._lock:
            lock = self._host_locks.get(host)
            if lock is None:
                lock = threading.Lock()
                self._host_locks[host] = lock
            return lock

    def preview_feed(self, url):
        return self.fetch_resource(url, headers={})

    def fetch_resource(self, url, *, headers):
        with self._host_lock(url), self._slots:
            return self.fetch(url, headers=headers)

    def _claim(self, source_id: int) -> bool:
        with self._lock:
            if source_id in self._in_flight:
                return False
            self._in_flight.add(source_id)
            return True

    def _release(self, source_id: int):
        with self._lock:
            self._in_flight.discard(source_id)

    @contextmanager
    def editing(self, source_id):
        if not self._claim(source_id):
            raise HTTPException(409, "正在更新此订阅，请稍后编辑")
        try:
            yield
        finally:
            self._release(source_id)

    def _resolve_content(self, item: dict, allow_extract: bool) -> tuple[list[dict], str, str, str, str]:
        """Return (blocks, body_text, excerpt, content_kind, content_note)."""
        title = item["title"]
        link = item["link"]
        summary_blocks = extract_blocks(item["summary_html"], link, title)
        summary_text = blocks_to_text(summary_blocks) or "订阅未提供摘要，请查看原文。"
        if item["is_full"]:
            blocks = extract_blocks(item["full_html"], link, title)
            if blocks:
                text = blocks_to_text(blocks) or summary_text
                return blocks, text, make_excerpt(blocks, text), "full", ""
        if allow_extract and link:
            try:
                page = self.fetch(link, headers={"Accept": "text/html,application/xhtml+xml"})
                if page.status == 200 and page.body:
                    charset = "utf-8"
                    ctype = page.headers.get("content-type", "")
                    if "charset=" in ctype.lower():
                        charset = ctype.lower().split("charset=", 1)[1].split(";", 1)[0].strip() or "utf-8"
                    try:
                        html_text = page.body.decode(charset, errors="replace")
                    except LookupError:
                        html_text = page.body.decode("utf-8", errors="replace")
                    extracted = extract_blocks(html_text, page.url or link, title)
                    if extracted and len(blocks_to_text(extracted)) >= 40:
                        text = blocks_to_text(extracted)
                        return extracted, text, make_excerpt(extracted, text), "extracted", ""
            except (FetchError, TimeoutError, OSError, HTTPException):
                pass
            return (
                summary_blocks,
                summary_text,
                make_excerpt(summary_blocks, summary_text),
                "summary",
                "正文提取失败，仅展示摘录",
            )
        return (
            summary_blocks,
            summary_text,
            make_excerpt(summary_blocks, summary_text),
            "summary",
            "未获正文提取授权，仅展示摘录",
        )

    def _record_failure(self, source_id: int, interval_sec: int, error_msg: str, retry_after: str | None = None):
        ts = int(self.now())
        with database(self.directory) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT failures FROM sources WHERE id=?", (source_id,)).fetchone()
            if not row:
                return
            failures = int(row["failures"]) + 1
            delay = _backoff_seconds(failures, interval_sec, retry_after)
            db.execute(
                """UPDATE sources SET rounds='[]', failures=?, last_attempt=?, last_error=?, next_due=?
                WHERE id=?""",
                (failures, ts, error_msg[:200], ts + delay, source_id),
            )

    def _record_success(
        self,
        source_id: int,
        interval_sec: int,
        added: int,
        *,
        stamp: int,
        start: float,
        items: list | None = None,
        etag: str = "",
        last_modified: str = "",
    ):
        ts = int(self.now())
        with database(self.directory) as db:
            previous = json.loads(db.execute("SELECT rounds FROM sources WHERE id=?", (source_id,)).fetchone()[0])
            sample = None
            if items:
                item = next((i for i in items if i["title"] and i["link"]), None)
                if item:
                    hit = db.execute("SELECT post FROM entries WHERE source_id=? AND guid=?",
                                     (source_id, item["guid"])).fetchone()
                    sample = hit[0] if hit else None
            record = dict(ts=stamp, ms=round(1000 * (perf_counter() - start)), sample=sample,
                          status=200 if items else 304, received=len(items or []), added=added)
            db.execute(
                """UPDATE sources SET rounds=?, failures=0, last_success=?, last_attempt=?,
                last_error='', last_added=?, next_due=?,
                etag=CASE WHEN ?!='' THEN ? ELSE etag END,
                last_modified=CASE WHEN ?!='' THEN ? ELSE last_modified END
                WHERE id=?""",
                (
                    json.dumps(previous[-1:] + [record]),
                    ts,
                    ts,
                    added,
                    ts + interval_sec,
                    etag,
                    etag,
                    last_modified,
                    last_modified,
                    source_id,
                ),
            )

    def _store_items(self, source_row, items: list[dict]) -> int:
        new_post_ids: list[int] = []
        if source_row["allow_extract"]:
            # Extraction may perform HTTP between reads and writes.
            added = self._store_batch(source_row, items, lambda: database(self.directory), new_post_ids)
        else:
            # One transaction per feed avoids rebuilding the WAL for every entry on NAS.
            with database(self.directory) as db:
                db.execute("BEGIN IMMEDIATE")
                added = self._store_batch(source_row, items, lambda: nullcontext(db), new_post_ids)
        if new_post_ids:
            from . import ai_reading

            allow_ai = bool(source_row["allow_ai"]) if "allow_ai" in source_row.keys() else True
            ai_reading.maybe_enqueue_auto_translations(
                self.directory, new_post_ids, source_allow_ai=allow_ai, now=self.now
            )
        return added

    def _store_batch(self, source_row, items, connection, new_post_ids: list[int] | None = None):
        source_id = source_row["id"]
        source_name = source_row["name"]
        topic = source_row["topic"]
        allow_extract = bool(source_row["allow_extract"])
        added = 0
        extract_budget = 10
        for item in items:
            guid = item["guid"]
            canonical = item["canonical_url"] or canonicalize_url(item["link"]) or item["link"]
            # Resolve content outside the DB write lock when extraction hits the network.
            with connection() as db:
                existing_entry = db.execute(
                    "SELECT post FROM entries WHERE source=? AND guid=?",
                    (source_name, guid),
                ).fetchone()
                existing_post = (
                    db.execute(
                        "SELECT id, title, content_kind, image FROM posts WHERE id=?",
                        (existing_entry["post"],),
                    ).fetchone()
                    if existing_entry
                    else db.execute(
                        "SELECT id, title, content_kind, image FROM posts WHERE canonical_url=?",
                        (canonical,),
                    ).fetchone()
                )
            can_extract_now = allow_extract and extract_budget > 0
            need_resolve = (
                existing_post is None
                or existing_post["content_kind"] == "summary"
                and (item["is_full"] or can_extract_now)
            )
            resolved = None
            if need_resolve:
                if can_extract_now and not item["is_full"]:
                    extract_budget -= 1
                resolved = self._resolve_content(item, can_extract_now)

            with connection() as db:
                if not db.in_transaction:
                    db.execute("BEGIN IMMEDIATE")
                entry_row = db.execute(
                    "SELECT post FROM entries WHERE source=? AND guid=?",
                    (source_name, guid),
                ).fetchone()
                if entry_row:
                    post_id = entry_row["post"]
                    owner_row = db.execute(
                        "SELECT source FROM posts WHERE id=?", (post_id,)
                    ).fetchone()
                    is_primary = bool(owner_row and owner_row["source"] == source_name)
                    if resolved:
                        blocks, body_text, excerpt, kind, note = resolved
                        if kind in ("full", "extracted"):
                            if is_primary:
                                db.execute(
                                    """UPDATE posts SET title=?, body=?, excerpt=?, content_kind=?,
                                    content_note=?, blocks=?, image=coalesce(image, ?) WHERE id=?""",
                                    (
                                        item["title"],
                                        body_text,
                                        excerpt,
                                        kind,
                                        note,
                                        json.dumps(blocks, ensure_ascii=False),
                                        item["cover"],
                                        post_id,
                                    ),
                                )
                            else:
                                db.execute(
                                    """UPDATE posts SET body=?, excerpt=?, content_kind=?,
                                    content_note=?, blocks=?, image=coalesce(image, ?) WHERE id=?""",
                                    (
                                        body_text,
                                        excerpt,
                                        kind,
                                        note,
                                        json.dumps(blocks, ensure_ascii=False),
                                        item["cover"],
                                        post_id,
                                    ),
                                )
                        elif is_primary:
                            db.execute("UPDATE posts SET title=? WHERE id=?", (item["title"], post_id))
                    elif is_primary:
                        db.execute("UPDATE posts SET title=? WHERE id=?", (item["title"], post_id))
                    db.execute(
                        """UPDATE entries SET source_id=?, source_name=?,
                        discussion_url=coalesce(?, discussion_url), item_url=?,
                        reply_count=coalesce(?, reply_count), score=coalesce(?, score)
                        WHERE source=? AND guid=?""",
                        (
                            source_id,
                            source_name,
                            item["discussion_url"],
                            item["link"],
                            item.get("reply_count"),
                            item.get("score"),
                            source_name,
                            guid,
                        ),
                    )
                    _recompute_post_discussion_signals(db, post_id)
                    watches.collected(db, post_id)
                    continue

                canon_row = db.execute(
                    "SELECT id, content_kind, image FROM posts WHERE canonical_url=?",
                    (canonical,),
                ).fetchone()
                if canon_row:
                    post_id = canon_row["id"]
                    if resolved and canon_row["content_kind"] == "summary":
                        blocks, body_text, excerpt, kind, note = resolved
                        if kind in ("full", "extracted"):
                            db.execute(
                                """UPDATE posts SET body=?, excerpt=?, content_kind=?,
                                content_note=?, blocks=?, image=coalesce(image, ?) WHERE id=?""",
                                (
                                    body_text,
                                    excerpt,
                                    kind,
                                    note,
                                    json.dumps(blocks, ensure_ascii=False),
                                    item["cover"],
                                    post_id,
                                ),
                            )
                    db.execute(
                        """INSERT INTO entries(source, guid, post, source_id, source_name, discussion_url, item_url, reply_count, score)
                        VALUES(?,?,?,?,?,?,?,?,?)""",
                        (
                            source_name,
                            guid,
                            post_id,
                            source_id,
                            source_name,
                            item["discussion_url"],
                            item["link"],
                            item.get("reply_count"),
                            item.get("score"),
                        ),
                    )
                    _recompute_post_discussion_signals(db, post_id)
                    watches.collected(db, post_id)
                    continue

                blocks, body_text, excerpt, kind, note = resolved or self._resolve_content(
                    item, allow_extract
                )
                image_url = item["cover"]
                if not image_url:
                    first_img = next((b["url"] for b in blocks if b.get("type") == "image"), None)
                    image_url = first_img
                collected_ts = int(self.now())
                cur = db.execute(
                    """INSERT INTO posts(title, body, author, source, topic, published, collected, image, link,
                    canonical_url, excerpt, content_kind, content_note, blocks,
                    post_kind, discussion_url, reply_count, score)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        item["title"],
                        body_text,
                        item["author"],
                        source_name,
                        topic,
                        item["published"],
                        collected_ts,
                        image_url,
                        item["link"],
                        canonical,
                        excerpt,
                        kind,
                        note,
                        json.dumps(blocks, ensure_ascii=False),
                        item.get("post_kind") or "article",
                        item.get("discussion_url"),
                        item.get("reply_count"),
                        item.get("score"),
                    ),
                )
                db.execute(
                    """INSERT INTO entries(source, guid, post, source_id, source_name, discussion_url, item_url, reply_count, score)
                    VALUES(?,?,?,?,?,?,?,?,?)""",
                    (
                        source_name,
                        guid,
                        cur.lastrowid,
                        source_id,
                        source_name,
                        item["discussion_url"],
                        item["link"],
                        item.get("reply_count"),
                        item.get("score"),
                    ),
                )
                watches.collected(db, cur.lastrowid)
                if new_post_ids is not None:
                    new_post_ids.append(int(cur.lastrowid))
                added += 1
        return added

    def refresh_source(self, source_id: int, *, raise_errors: bool = True) -> dict:
        claimed = self._claim(source_id)
        try:
            with database(self.directory) as db:
                row = db.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
                if not row:
                    if raise_errors:
                        raise HTTPException(404, "找不到订阅源")
                    return {"added": 0, "error": "找不到订阅源"}
                if not claimed or not row["enabled"]:
                    return {"added": 0, "skipped": True, "source": _source_dict(row, self.catalog)}
                # A 304 cannot repopulate a feed emptied by retention.
                populated = db.execute(
                    "SELECT 1 FROM entries WHERE source_id=? AND post IS NOT NULL LIMIT 1",
                    (source_id,),
                ).fetchone()
            with self._host_lock(row["url"]), self._slots:
                stamp, start = int(self.now()), perf_counter()
                req_headers = {}
                if populated and row["etag"]:
                    req_headers["If-None-Match"] = row["etag"]
                if populated and row["last_modified"]:
                    req_headers["If-Modified-Since"] = row["last_modified"]
                try:
                    resp = self.fetch(row["url"], headers=req_headers)
                except TimeoutError:
                    msg = f"{row['name']} 订阅请求超时"
                    self._record_failure(source_id, row["interval_sec"], msg)
                    if raise_errors:
                        raise HTTPException(504, msg)
                    return {"added": 0, "error": msg}
                except FetchError as exc:
                    self._record_failure(source_id, row["interval_sec"], exc.detail)
                    if raise_errors:
                        raise HTTPException(exc.status_code, exc.detail)
                    return {"added": 0, "error": exc.detail}
                except HTTPException as exc:
                    self._record_failure(source_id, row["interval_sec"], str(exc.detail))
                    if raise_errors:
                        raise
                    return {"added": 0, "error": str(exc.detail)}
                except OSError:
                    msg = f"无法连接 {row['name']}"
                    self._record_failure(source_id, row["interval_sec"], msg)
                    if raise_errors:
                        raise HTTPException(502, msg)
                    return {"added": 0, "error": msg}

                if resp.status == 304 and req_headers:
                    self._record_success(source_id, row["interval_sec"], 0, stamp=stamp, start=start)
                    with database(self.directory) as db:
                        updated = db.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
                    return {"added": 0, "received": 0, "unchanged": True, "source": _source_dict(updated, self.catalog)}

                if resp.status == 429:
                    msg = f"{row['name']} 触发限流 (HTTP 429)"
                    self._record_failure(
                        source_id,
                        row["interval_sec"],
                        msg,
                        retry_after=resp.headers.get("retry-after"),
                    )
                    if raise_errors:
                        raise HTTPException(502, msg)
                    return {"added": 0, "error": msg}

                if resp.status != 200:
                    msg = f"{row['name']} 返回 HTTP {resp.status}"
                    self._record_failure(source_id, row["interval_sec"], msg)
                    if raise_errors:
                        raise HTTPException(502, msg)
                    return {"added": 0, "error": msg}

                try:
                    items = parse_feed(resp.body, int(self.now()), row["name"], resp.url or row["url"])
                    if not items:
                        raise ValueError("订阅内容为空")
                except (ValueError, OverflowError):
                    msg = f"{row['name']} 订阅内容无效"
                    self._record_failure(source_id, row["interval_sec"], msg)
                    if raise_errors:
                        raise HTTPException(502, msg)
                    return {"added": 0, "error": msg}

                entry = self.catalog.get(row["canonical_url"])
                if row["link_only"] or (entry and entry.display == "link"):
                    for item in items:
                        item.update(summary_html="", full_html="", is_full=False, cover=None, author=row["name"])
                        if entry and entry.category == "海外社区":
                            item["discussion_url"] = item["link"]
                added = self._store_items(row, items)
                self._record_success(
                    source_id,
                    row["interval_sec"],
                    added,
                    stamp=stamp, start=start, items=items,
                    etag=resp.headers.get("etag", ""),
                    last_modified=resp.headers.get("last-modified", ""),
                )
                with database(self.directory) as db:
                    updated = db.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
                return {"added": added, "received": len(items), "source": _source_dict(updated, self.catalog)}
        finally:
            if claimed:
                self._release(source_id)

    def tick(self) -> list[dict]:
        ts = int(self.now())
        with database(self.directory) as db:
            due_ids = [
                r["id"]
                for r in db.execute(
                    "SELECT id FROM sources WHERE enabled=1 AND next_due<=? ORDER BY next_due ASC, id ASC",
                    (ts,),
                )
            ]
        if not due_ids:
            return []
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = [pool.submit(self.refresh_source, sid, raise_errors=False) for sid in due_ids]
            return [f.result() for f in futures]


class SourceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    url: str = Field(min_length=1, max_length=512)
    topic: str = Field(default="未分类", min_length=1, max_length=32)
    interval_sec: int = Field(default=7200, ge=MIN_INTERVAL, le=MAX_INTERVAL)
    allow_extract: bool = False
    allow_ai: bool = False
    comment_policy: str | None = Field(default=None, max_length=32)
    comment_policy_note: str | None = Field(default=None, max_length=300)


class SourceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    url: str | None = Field(default=None, min_length=1, max_length=512)
    topic: str | None = Field(default=None, min_length=1, max_length=32)
    interval_sec: int | None = Field(default=None, ge=MIN_INTERVAL, le=MAX_INTERVAL)
    allow_extract: bool | None = None
    allow_ai: bool | None = None
    comment_policy: str | None = Field(default=None, max_length=32)
    comment_policy_note: str | None = Field(default=None, max_length=300)
    enabled: bool | None = None


class SourceCatalogImport(BaseModel):
    sources: list[SourceCreate] = Field(min_length=1, max_length=100)


def import_catalog(directory, entries: list[dict], now=time, *, catalog=None) -> dict:
    """Validate an entire source catalog before inserting missing entries idempotently."""
    if catalog is None:
        catalog = square.install(directory)
    validated: list[tuple[str, str, str, str, int, int]] = []
    for raw in entries:
        item = raw if isinstance(raw, SourceCreate) else SourceCreate.model_validate(raw)
        try:
            url = validate_public_url(item.url)
        except FetchError as exc:
            raise HTTPException(exc.status_code, exc.detail) from exc
        canonical = canonicalize_url(url)
        if not canonical:
            raise HTTPException(400, f"订阅地址无效：{item.url}")
        name = item.name.strip()
        topic = item.topic.strip() or "未分类"
        if not name:
            raise HTTPException(400, "请输入来源名称")
        listing = square.require_access(catalog, canonical)
        validated.append((name, listing.url if listing else url, canonical, topic, item.interval_sec, int(item.allow_extract)))

    ts = int(now())
    added = 0
    skipped = 0
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        for name, url, canonical, topic, interval_sec, allow_extract in validated:
            exists = db.execute(
                "SELECT 1 FROM sources WHERE canonical_url=? OR url=?", (canonical, url)
            ).fetchone()
            if exists:
                skipped += 1
                continue
            db.execute(
                """INSERT INTO sources(name, url, canonical_url, topic, interval_sec, allow_extract, allow_ai, enabled, next_due, subscribed_at)
                VALUES(?,?,?,?,?,?,?,1,?,?)""",
                (name, url, canonical, topic, interval_sec, 0 if canonical in catalog else allow_extract,
                 canonical in catalog and catalog[canonical].allows_ai, ts, ts),
            )
            added += 1
        total = db.execute("SELECT count(*) FROM sources").fetchone()[0]
    return {"added": added, "skipped": skipped, "total": total}


def register(routes, directory, fetch, now) -> Scheduler:
    scheduler = Scheduler(directory, fetch=fetch, now=now)

    def present(row):
        return _source_dict(row, scheduler.catalog)

    square.register(routes, scheduler, present)

    @routes.get("/v1/status")
    def status():
        with database(directory) as db:
            row = db.execute(
                """SELECT max(last_success) AS last_success,
                count(*) AS total,
                sum(CASE WHEN enabled=1 AND failures=0 AND last_success IS NOT NULL
                  AND EXISTS (SELECT 1 FROM entries WHERE source_id=sources.id AND post IS NOT NULL)
                  THEN 1 ELSE 0 END) AS usable,
                sum(CASE WHEN enabled=1 THEN 1 ELSE 0 END) AS enabled,
                sum(CASE WHEN enabled=1 AND failures>0 THEN 1 ELSE 0 END) AS failing
                FROM sources"""
            ).fetchone()
        return {
            "last_success": row["last_success"],
            "total": row["total"] or 0,
            "usable": row["usable"] or 0,
            "enabled": row["enabled"] or 0,
            "failing": row["failing"] or 0,
        }

    @routes.get("/v1/sources")
    def list_sources():
        with database(directory) as db:
            rows = db.execute("""SELECT sources.*, (SELECT p.id FROM entries e JOIN posts p ON p.id=e.post
                WHERE e.source_id=sources.id
                ORDER BY (trim(p.body) NOT IN ('', '订阅未提供摘要，请查看原文。')) DESC, p.id DESC
                LIMIT 1) AS sample_id FROM sources ORDER BY id""")
            return [dict(present(row), sample_id=row["sample_id"]) for row in rows]

    @routes.post("/v1/sources/import")
    def import_sources_route(payload: SourceCatalogImport):
        return import_catalog(directory, payload.sources, now=now, catalog=scheduler.catalog)

    @routes.post("/v1/sources")
    def create_source(payload: SourceCreate):
        try:
            url = validate_public_url(payload.url)
        except FetchError as exc:
            raise HTTPException(exc.status_code, exc.detail)
        canonical = canonicalize_url(url)
        if not canonical:
            raise HTTPException(400, "订阅地址无效")
        name = payload.name.strip()
        topic = payload.topic.strip() or "未分类"
        if not name:
            raise HTTPException(400, "请输入来源名称")
        from . import ai_comments

        entry = square.require_access(scheduler.catalog, canonical)
        if entry:
            url = entry.url
            payload.allow_extract = False
            payload.allow_ai = entry.allows_ai and ("allow_ai" not in payload.model_fields_set or payload.allow_ai)
            if payload.comment_policy is None:
                payload.comment_policy = entry.comments
            elif payload.comment_policy not in _comment_options(entry):
                raise HTTPException(403, "该来源未开放评论读取，仅可查看原讨论" if entry.comments == "none" else "该来源仅支持阅读评论，不能发送给 AI")
            payload.comment_policy_note = entry.basis
        if payload.comment_policy is not None:
            c_policy = payload.comment_policy.strip()
            if c_policy not in ai_comments.VALID_COMMENT_POLICIES:
                raise HTTPException(400, "评论授权策略无效")
            c_note = (payload.comment_policy_note or "").strip()
        else:
            c_policy, auto_note = ai_comments.default_comment_policy_for_url(url)
            c_note = (payload.comment_policy_note or "").strip() or auto_note
            if "allow_ai" not in payload.model_fields_set and urlsplit(url).hostname == "hn.algolia.com":
                payload.allow_ai = c_policy == "read_and_ai"
        with database(directory) as db:
            if db.execute(
                "SELECT 1 FROM sources WHERE canonical_url=? OR url=?", (canonical, url)
            ).fetchone():
                raise HTTPException(409, "该订阅地址已存在")
            ts = int(now())
            cur = db.execute(
                """INSERT INTO sources(name, url, canonical_url, topic, interval_sec, allow_extract, allow_ai, comment_policy, comment_policy_note, enabled, next_due, subscribed_at)
                VALUES(?,?,?,?,?,?,?,?,?,1,?,?)""",
                (name, url, canonical, topic, payload.interval_sec, int(payload.allow_extract), int(payload.allow_ai), c_policy, c_note, ts, ts),
            )
            row = db.execute("SELECT * FROM sources WHERE id=?", (cur.lastrowid,)).fetchone()
        return present(row)

    @routes.patch("/v1/sources/{source_id}")
    def update_source(source_id: int, payload: SourceUpdate):
        with scheduler.editing(source_id), database(directory) as db:
            row = db.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
            if not row:
                raise HTTPException(404, "找不到订阅源")
            name = payload.name.strip() if payload.name is not None else row["name"]
            if not name:
                raise HTTPException(400, "请输入来源名称")
            url = row["url"]
            canonical = row["canonical_url"]
            if payload.url is not None:
                try:
                    url = validate_public_url(payload.url)
                except FetchError as exc:
                    raise HTTPException(exc.status_code, exc.detail)
                canonical = canonicalize_url(url)
                if not canonical:
                    raise HTTPException(400, "订阅地址无效")
                dup = db.execute(
                    "SELECT 1 FROM sources WHERE (canonical_url=? OR url=?) AND id!=?",
                    (canonical, url, source_id),
                ).fetchone()
                if dup:
                    raise HTTPException(409, "该订阅地址已存在")
            topic = (payload.topic.strip() or "未分类") if payload.topic is not None else row["topic"]
            interval_sec = payload.interval_sec if payload.interval_sec is not None else row["interval_sec"]
            allow_extract = int(payload.allow_extract) if payload.allow_extract is not None else row["allow_extract"]
            allow_ai = int(payload.allow_ai) if payload.allow_ai is not None else row["allow_ai"]
            old_c_policy = str(row["comment_policy"] or "none") if "comment_policy" in row.keys() else "none"
            c_policy = old_c_policy
            c_note = str(row["comment_policy_note"] or "") if "comment_policy_note" in row.keys() else ""
            if payload.comment_policy is not None:
                from . import ai_comments

                cand_p = payload.comment_policy.strip()
                if cand_p not in ai_comments.VALID_COMMENT_POLICIES:
                    raise HTTPException(400, "评论授权策略无效")
                c_policy = cand_p
            if payload.comment_policy_note is not None:
                c_note = payload.comment_policy_note.strip()
            enabled = int(payload.enabled) if payload.enabled is not None else row["enabled"]
            entry = scheduler.catalog.get(canonical)
            if row["link_only"] and (allow_ai or allow_extract or c_policy != "none"):
                raise HTTPException(403, "仅允许标题和链接")
            if entry:
                url = entry.url
                if enabled:
                    square.require_access(scheduler.catalog, canonical)
                if allow_extract:
                    raise HTTPException(403, "该广场来源不支持补全正文")
                if allow_ai and not entry.allows_ai and (payload.allow_ai or canonical == row["canonical_url"]):
                    raise HTTPException(403, "该广场来源未开放文章 AI 处理")
                if c_policy not in _comment_options(entry):
                    raise HTTPException(403, "该来源未开放评论读取，仅可查看原讨论" if entry.comments == "none" else "该来源仅支持阅读评论，不能发送给 AI")
            failures = row["failures"]
            next_due = row["next_due"]
            if enabled and not row["enabled"]:
                failures = 0
                next_due = int(now())
            if row["url"] != url:
                # Consent for an old endpoint cannot follow an edit to a new publisher.
                allow_ai = allow_extract = 0
                c_policy, c_note = "none", "地址已更改，需重新核验权限"
                failures = 0
                next_due = int(now())
                db.execute("""UPDATE sources SET rounds='[]', etag='', last_modified='', last_added=0,
                           last_error='', last_attempt=NULL, last_success=NULL WHERE id=?""", (source_id,))
                # Keep the original article and discussion, but do not let its GUID
                # or sample become evidence for a different endpoint.
                db.execute("""UPDATE entries SET source_id=NULL, source='archived:' || rowid || ':' || source
                           WHERE source_id=?""", (source_id,))
            old_name = row["name"]
            if name != old_name:
                # Blocks use display names. Preserve a shared old name and merge an existing target.
                if db.execute("SELECT 1 FROM sources WHERE name=? AND id!=?", (old_name, source_id)).fetchone():
                    db.execute("""INSERT OR IGNORE INTO recommendation_feedback(action,target,label,ts)
                        SELECT action,?,?,ts FROM recommendation_feedback
                        WHERE action='block_source' AND target=?""", (name, name, old_name))
                else:
                    db.execute("""UPDATE OR IGNORE recommendation_feedback SET target=?,label=?
                        WHERE action='block_source' AND target=?""", (name, name, old_name))
                    db.execute("DELETE FROM recommendation_feedback WHERE action='block_source' AND target=?", (old_name,))
                # Keep source_id-linked entries aligned so renaming never duplicates discussions
                db.execute(
                    "UPDATE entries SET source_name=? WHERE source_id=?",
                    (name, source_id),
                )
                db.execute(
                    "UPDATE posts SET source=? WHERE source=? AND id IN (SELECT post FROM entries WHERE source_id=?)",
                    (name, old_name, source_id),
                )
                # Ensure entries created before source_id was populated also migrate cleanly
                db.execute(
                    """UPDATE entries SET source_id=?, source_name=?
                    WHERE source=? AND source_id IS NULL""",
                    (source_id, name, old_name),
                )
                db.execute(
                    "UPDATE OR IGNORE entries SET source=? WHERE source_id=?",
                    (name, source_id),
                )
                # Re-sync post key uniqueness if an entry still carried the old source PK
                old_rows = db.execute(
                    "SELECT guid, post FROM entries WHERE source=? AND source_id=?",
                    (old_name, source_id),
                ).fetchall()
                for er in old_rows:
                    db.execute(
                        "DELETE FROM entries WHERE source=? AND guid=?",
                        (old_name, er["guid"]),
                    )
            db.execute(
                """UPDATE sources SET name=?, url=?, canonical_url=?, topic=?, interval_sec=?,
                allow_extract=?, allow_ai=?, comment_policy=?, comment_policy_note=?, enabled=?, failures=?, next_due=? WHERE id=?""",
                (name, url, canonical, topic, interval_sec, allow_extract, allow_ai, c_policy, c_note, enabled, failures, next_due, source_id),
            )
            if enabled and not row["enabled"]:
                for entry in db.execute("SELECT DISTINCT post FROM entries WHERE source_id=?", (source_id,)):
                    watches.collected(db, entry[0])
            if c_policy == "none" and old_c_policy != "none":
                from . import ai_comments

                ai_comments.revoke_source_comments(db, source_id, name, int(now()))
            updated = db.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
        return present(updated)

    @routes.delete("/v1/sources/{source_id}")
    def delete_source(source_id: int):
        with scheduler.editing(source_id), database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT id FROM sources WHERE id=?", (source_id,)).fetchone()
            if not row:
                raise HTTPException(404, "找不到订阅源")
            db.execute("UPDATE entries SET source_id=NULL WHERE source_id=?", (source_id,))
            db.execute("DELETE FROM sources WHERE id=?", (source_id,))
        return {"ok": True}

    @routes.post("/v1/sources/{source_id}/refresh")
    def refresh_one(source_id: int):
        with database(directory) as db:
            row = db.execute("SELECT enabled FROM sources WHERE id=?", (source_id,)).fetchone()
            if not row:
                raise HTTPException(404, "找不到订阅源")
            if not row["enabled"]:
                raise HTTPException(400, "该订阅已暂停，请先恢复再刷新")
        return scheduler.refresh_source(source_id, raise_errors=True)

    @routes.post("/v1/refresh")
    def refresh_all():
        with database(directory) as db:
            ids = [r["id"] for r in db.execute("SELECT id FROM sources WHERE enabled=1 ORDER BY id ASC")]
        if not ids:
            return 0
        total = 0
        last_error: HTTPException | None = None
        succeeded = 0
        for sid in ids:
            try:
                res = scheduler.refresh_source(sid, raise_errors=True)
                total += int(res.get("added", 0))
                succeeded += 1
            except HTTPException as exc:
                last_error = exc
        if succeeded == 0 and last_error is not None:
            raise last_error
        return total

    return scheduler
