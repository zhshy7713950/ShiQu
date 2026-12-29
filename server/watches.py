"""Private, single-account subscription watches."""
import json
import re
import unicodedata
from functools import lru_cache
from typing import Literal

from fastapi import HTTPException, Query
from pydantic import BaseModel

from .storage import database


# A secondary link to the same URL must not expose a revoked publisher's body.
SUBSCRIBED = """SELECT e.post FROM entries e JOIN sources s ON e.source_id=s.id
    JOIN posts owner ON owner.id=e.post WHERE s.enabled AND owner.source=s.name"""


class State(BaseModel):
    paused: bool


class Terms(BaseModel):
    kind: Literal["关键词", "产品", "公司", "人物", "话题"]
    name: str
    aliases: list[str]


def normalize(value):
    return unicodedata.normalize("NFKC", value).casefold()


def get(db, wid):
    row = db.execute("SELECT * FROM watches WHERE id=?", (wid,)).fetchone()
    if not row:
        raise HTTPException(404, "追踪已删除")
    return present(row)


def present(row):
    return dict(id=row["id"], paused=bool(row["paused"]), kind=row["kind"],
                name=row["name"], aliases=json.loads(row["aliases"]))


def save(db, terms, wid=None):
    words = [word.strip() for word in [terms.name, *terms.aliases]]
    if not all(words):
        raise HTTPException(400, "追踪词和别名不能为空")
    if len(words) > 21 or any(len(word) > 80 for word in words):
        raise HTTPException(400, "最多 20 个别名，每个词限 80 字")
    if len(set(map(normalize, words))) != len(words):
        raise HTTPException(400, "追踪词和别名不能重复（忽略大小写）")
    key = normalize(words[0])
    db.execute("BEGIN IMMEDIATE")
    if db.execute("SELECT 1 FROM watches WHERE normalized=? AND id!=?", (key, wid or 0)).fetchone():
        raise HTTPException(409, "已追踪同名词条")
    values = terms.kind, words[0], key, json.dumps(words[1:])
    if wid is None:
        wid = db.execute("INSERT INTO watches(kind,name,normalized,aliases) VALUES(?,?,?,?)", values).lastrowid
    else:
        if get(db, wid)["paused"]:
            raise HTTPException(409, "请先恢复追踪再编辑")
        db.execute("UPDATE watches SET kind=?,name=?,normalized=?,aliases=? WHERE id=?", (*values, wid))
    watch = get(db, wid)
    db.execute("DELETE FROM watch_hits WHERE watch_id=?", (wid,))
    for post in db.execute(f"""SELECT id,title,body FROM posts WHERE id IN ({SUBSCRIBED})
            AND id NOT IN (SELECT post_id FROM watch_skips WHERE watch_id=?)""", (wid,)):
        index_post(db, watch, post)
    return watch


@lru_cache(maxsize=512)
def pattern(word):
    text = normalize(word)
    boundary = r"[a-z0-9_]"
    left = rf"(?<!{boundary})" if re.match(boundary, text[0]) else ""
    right = rf"(?!{boundary})" if re.match(boundary, text[-1]) else ""
    return re.compile(left + re.escape(text) + right)


def index_post(db, watch, post):
    reasons = []
    for field, label in (("title", "标题"), ("body", "正文")):
        text = normalize(post[field] or "")
        for word in [watch["name"], *watch["aliases"]]:
            if pattern(word).search(text):
                reasons.append(f"{label} · {word}")
    if reasons:
        db.execute("INSERT INTO watch_hits VALUES(?,?,?)", (watch["id"], post["id"], json.dumps(reasons)))


def collected(db, pid):
    active = db.execute("""SELECT * FROM watches WHERE
        (NOT paused OR id IN (SELECT watch_id FROM watch_hits WHERE post_id=?))
        AND id NOT IN (
        SELECT watch_id FROM watch_skips WHERE post_id=?)""", (pid, pid)).fetchall()
    if not active:
        return
    post = db.execute(f"""SELECT id,title,body FROM posts
        WHERE id=? AND EXISTS ({SUBSCRIBED} AND e.post=?)""", (pid, pid)).fetchone()
    for row in active:
        db.execute("DELETE FROM watch_hits WHERE post_id=? AND watch_id=?", (pid, row["id"]))
        if post:
            index_post(db, present(row), post)


def results(db, before, limit, *, wid=None, since=None):
    """Use collection order and a non-consuming cutoff for the private edition."""
    from . import library, recommendations, signals

    scope = "h.watch_id=:wid" if wid is not None else """
        NOT w.paused AND p.collected>:since AND r.post_id IS NULL"""
    blocked = recommendations.blocked_targets(db, "block_source")
    muted = recommendations.blocked_targets(db, "block_topic")
    features = ",p.title,p.body,s.tags_json" if muted else ""
    rows = db.execute(f"""SELECT p.id,p.source,p.topic,r.post_id AS seen,
        json_group_array(json(h.reasons)) AS hits {features}
        FROM watch_hits h JOIN posts p ON p.id=h.post_id JOIN watches w ON w.id=h.watch_id
        LEFT JOIN read_history r ON r.post_id=p.id LEFT JOIN post_scores s ON s.post_id=p.id
        WHERE {scope} AND p.topic NOT IN (SELECT topic FROM hidden_topics)
        AND EXISTS ({SUBSCRIBED} AND e.post=p.id)
        GROUP BY p.id ORDER BY p.id DESC""", dict(wid=wid, since=since))
    page = []
    reasons = []
    cursor = None
    unread = 0
    for row in rows:
        if row["source"] in blocked or row["topic"] in muted:
            continue
        if muted and muted.intersection(recommendations.topics(signals.dimensions(row), row["topic"])):
            continue
        unread += row["seen"] is None
        if row["id"] >= before:
            continue
        if len(page) == limit:
            cursor = page[-1]
            continue
        page.append(row["id"])
        reasons.append(list(dict.fromkeys(reason for hit in json.loads(row["hits"]) for reason in hit)))
    placeholders = ",".join("?" for _ in page)
    selected = db.execute(f"""SELECT {library.POST_COLUMNS} FROM posts
        WHERE id IN ({placeholders}) ORDER BY id DESC""", page).fetchall()
    posts = library.hydrate_posts(db, selected)
    items = []
    for post, why in zip(posts, reasons):
        post.pop("event_cluster", None)
        items.append(dict(post=post, reasons=why))
    return dict(next=cursor, items=items, unread=unread)


def register(routes, directory):
    @routes.get("/v1/watches")
    def listing():
        with database(directory) as db:
            db.execute("BEGIN")
            return [present(row) for row in db.execute("SELECT * FROM watches ORDER BY id DESC")]

    @routes.post("/v1/watches")
    def create(terms: Terms):
        with database(directory) as db:
            return save(db, terms)

    @routes.put("/v1/watches/{wid}")
    def edit(wid: int, terms: Terms):
        with database(directory) as db:
            return save(db, terms, wid)

    @routes.delete("/v1/watches/{wid}")
    def delete(wid: int):
        with database(directory) as db:
            db.execute("DELETE FROM watches WHERE id=?", (wid,))
            return {"deleted": True}

    @routes.get("/v1/watches/{wid}/matches")
    def matches(wid: int, before: int = Query(2**63-1, gt=0, lt=2**63), limit: int = Query(20, ge=1, le=50)):
        with database(directory) as db:
            db.execute("BEGIN")
            return dict(watch=get(db, wid), **results(db, before, limit, wid=wid))

    @routes.patch("/v1/watches/{wid}")
    def pause(wid: int, state: State):
        with database(directory) as db:
            db.execute("UPDATE watches SET paused=? WHERE id=?", (state.paused, wid))
            return get(db, wid)

    @routes.get("/v1/watches/updates")
    def updates(since: int = Query(ge=0, lt=2**63), before: int = Query(2**63-1, gt=0, lt=2**63),
                limit: int = Query(20, ge=1, le=50)):
        with database(directory) as db:
            db.execute("BEGIN")
            return results(db, before, limit, since=since)
