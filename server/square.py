"""NAS-managed catalogue. A subscription never implies article or model rights."""
import json
import logging
from datetime import date
from time import time
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .extract import canonicalize_url
from .net import FetchError, validate_public_url
from .storage import database


class Listing(BaseModel, extra="forbid"):
    name: str = Field(min_length=1, max_length=64)
    url: str = Field(max_length=512)
    category: str = Field(min_length=1, max_length=32)
    language: Literal["zh", "en"]
    region: str
    batch: str
    topic: str = Field(min_length=1, max_length=32)
    interval_sec: int = Field(ge=60, le=86400)
    checked: date
    basis: str
    display: Literal["feed", "link", "blocked"]
    fetch: Literal["subscription", "none"]
    comments: Literal["none", "read_only", "read_and_ai"]
    model: bool = Field(strict=True)
    archive: bool
    attachments: bool = False
    export: bool = Field(strict=True)

    @property
    def allows_ai(self):
        return self.admitted and self.display == "feed" and self.model

    @property
    def admitted(self):
        return bool(self.basis.strip() and self.fetch == "subscription" and self.display != "blocked")


def decode(data):
    rows = {}
    items = json.loads(data)
    if not isinstance(items, list):
        raise ValueError("目录必须为列表")
    names = set()
    for item in items:
        entry = Listing.model_validate(item)
        key = canonicalize_url(validate_public_url(entry.url))
        if not key or key in rows or not entry.name.strip() or entry.name in names:
            raise ValueError("无效或重复的目录项")
        names.add(entry.name)
        rows[key] = entry
    if not rows:
        raise ValueError("空目录")
    return rows


def install(directory):
    bundled = Path(__file__).with_name("square.json")
    override = Path(directory) / "square.json"
    with database(directory) as db:
        previous = db.execute("SELECT value FROM meta WHERE key='square'").fetchone()
        defaults = bundled.read_text()
        data = previous[0] if previous else defaults
        # Upgrade the old bundled snapshot only. Keep operator overrides and revocations.
        if previous and not override.exists() and json.loads(data) == [
            dict(item, model=False) for item in json.loads(defaults)
        ]:
            data = defaults
        rows = decode(data)
        prior = (rows if previous[0] == data else decode(previous[0])) if previous else {}
        try:
            candidate = override.read_text() if override.exists() else data
            updated = decode(candidate)
            if rows.keys() - updated.keys():
                raise ValueError("撤权应显式停用来源")
            rows, data = updated, candidate
        except (ValueError, TypeError, OSError, FetchError):
            logging.warning("目录更新失败，沿用上版")
        db.execute("INSERT OR REPLACE INTO meta VALUES('square',?)", (data,))
        from .ai_comments import revoke_source_comments

        for source in db.execute("SELECT * FROM sources").fetchall():
            entry = rows.get(source["canonical_url"])
            if not entry:
                continue
            policy = source["comment_policy"]
            if not entry.admitted or entry.comments == "none":
                if policy != "none":
                    revoke_source_comments(db, source["id"], source["name"], int(time()))
                policy = "none"
            elif entry.comments == "read_only" and policy == "read_and_ai":
                policy = "read_only"
            old = prior.get(source["canonical_url"])
            allow_ai = entry.allows_ai and not source["link_only"] and (
                source["allow_ai"] or old is None or not old.allows_ai
            )
            db.execute("""UPDATE sources SET allow_ai=?,allow_extract=0,comment_policy=?,
                comment_policy_note=?,enabled=enabled AND ? WHERE id=?""",
                (allow_ai, policy, entry.basis, entry.admitted, source["id"]))
    return rows


def require_access(rows, canonical):
    entry = rows.get(canonical)
    if entry and not entry.admitted:
        raise HTTPException(403, "来源尚未获准或已撤权")
    return entry


class Preview(BaseModel):
    url: str = Field(max_length=512)


def read_feed(scheduler, url):
    from .extract import parse_feed

    try:
        response = scheduler.preview_feed(url)
        if response.status != 200:
            raise HTTPException(502, f"访问受限或不可用（HTTP {response.status}）")
        now = int(scheduler.now())
        items = parse_feed(response.body, now, "", response.url or url)
        if not items:
            raise ValueError
    except FetchError as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc
    except OSError as exc:
        raise HTTPException(502, "连接失败，请稍后重试") from exc
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, "无有效订阅内容") from exc
    return items


def register(routes, scheduler, present):
    @routes.get("/v1/square")
    def listings():
        with database(scheduler.directory) as db:
            sources = db.execute("SELECT * FROM sources").fetchall()
            current = {s["canonical_url"]: present(s) for s in sources}
            history = {s["canonical_url"]: json.loads(s["rounds"]) for s in sources}
        return [dict(entry.model_dump(), source=current.get(key), rounds=history.get(key, []), admitted=entry.admitted)
                for key, entry in scheduler.catalog.items()]

    @routes.post("/v1/square/preview")
    def preview(payload: Preview):
        entry = next((e for e in scheduler.catalog.values() if e.url == payload.url), None)
        if not entry or not entry.admitted:
            raise HTTPException(403, "来源暂不可用")
        items = read_feed(scheduler, entry.url)
        dates = sorted({i["published"] for i in items if 0 < i["published"] < int(scheduler.now())})
        gap = (dates[-1] - dates[0]) / (len(dates) - 1) if len(dates) > 1 else None
        latest = sorted(items, key=lambda i: i["published"], reverse=True)[:5]
        return {"gap": gap, "items": [{"title": i["title"], "link": i["link"]} for i in latest]}

    @routes.post("/v1/square/subscribe")
    def subscribe(payload: Subscriptions):
        results = []
        for url in payload.urls:
            try:
                results.append(add(scheduler, url))
            except (FetchError, HTTPException) as exc:
                results.append(dict(url=url, status="failed", message=exc.detail))
            except ValueError:
                results.append(dict(url=url, status="failed", message="地址格式无效"))
        return results


class Subscriptions(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=100)


def add(scheduler, url):
    from urllib.parse import urlsplit

    if len(url) > 512:
        raise ValueError
    url = validate_public_url(url)
    key = canonicalize_url(url)
    entry = require_access(scheduler.catalog, key)
    with database(scheduler.directory) as db:
        existing = db.execute("SELECT name,enabled FROM sources WHERE canonical_url=?", (key,)).fetchone()
    if existing:
        state = "已订阅" if existing["enabled"] else "已暂停，未自动恢复"
        return dict(url=url, status="existing", message=existing["name"] + " · " + state)
    if entry:
        name, topic, interval = entry.name, entry.topic, entry.interval_sec
        url, policy, note = entry.url, entry.comments, entry.basis
    else:
        read_feed(scheduler, url)
        name, topic, interval = urlsplit(url).hostname[:64], "未分类", 7200
        policy, note = "none", "手动公开订阅，仅保留标题和链接"
    now = int(scheduler.now())
    with database(scheduler.directory) as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM sources WHERE canonical_url=?", (key,)).fetchone():
            return dict(url=url, status="existing", message=name + " · 已订阅")
        base = name
        suffix = 1
        while db.execute("SELECT 1 FROM sources WHERE name=?", (name,)).fetchone():
            suffix += 1
            name = f"{base[:55]} ({suffix})"
        db.execute("""INSERT INTO sources(name,url,canonical_url,topic,interval_sec,allow_extract,
            allow_ai,comment_policy,comment_policy_note,enabled,next_due,subscribed_at,link_only)
            VALUES(?,?,?,?,?,0,?,?,?,1,?,?,?)""",
            (name, url, key, topic, interval, bool(entry and entry.allows_ai), policy, note, now, now, not entry))
    return dict(url=url, status="added", message=name + " · 新增成功")
