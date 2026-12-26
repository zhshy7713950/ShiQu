"""Personal state (history, likes, saves, folders), search, channels, masking, and ranking."""

from __future__ import annotations

import json
from collections import defaultdict, deque
from time import time

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import source
from .storage import database

VALID_MODES = {"recommend", "latest", "hot"}
POST_COLUMNS = """id, title, body, author, source, topic, published, collected, image, link,
    excerpt, content_kind, content_note, blocks, post_kind, discussion_url, reply_count, score"""


def _prefixed_post_columns(alias: str = "p") -> str:
    return ", ".join(f"{alias}.{c.strip()}" for c in POST_COLUMNS.split(","))


def _eff_time(row) -> int:
    pub = row["published"]
    if pub is not None:
        return int(pub)
    col = row["collected"]
    return int(col) if col is not None else 0


def rank_latest(rows: list) -> list:
    return sorted(rows, key=lambda r: (_eff_time(r), int(r["id"])), reverse=True)


_TIER_RANK = {
    "top_candidate": 0,
    "priority": 1,
    "normal": 2,
    "insufficient_evidence": 2,
    "demoted": 3,
}


def rank_recommend(rows: list, score_map: dict[int, dict] | None = None) -> list:
    if not score_map:
        ordered = rank_latest(rows)
        buckets: dict[str, deque] = defaultdict(deque)
        for r in ordered:
            buckets[r["source"] or ""].append(r)

        result: list = []
        last_source: str | None = None
        while buckets:
            candidates = [
                (src, q[0])
                for src, q in buckets.items()
                if src != last_source
            ]
            if not candidates:
                candidates = [(src, q[0]) for src, q in buckets.items()]
            chosen_src, chosen_row = max(
                candidates,
                key=lambda pair: (_eff_time(pair[1]), int(pair[1]["id"])),
            )
            buckets[chosen_src].popleft()
            if not buckets[chosen_src]:
                del buckets[chosen_src]
            result.append(chosen_row)
            last_source = chosen_src
        return result

    eligible = []
    for r in rows:
        sc = score_map.get(int(r["id"]))
        if sc is not None:
            if sc.get("tier") == "low" or sc.get("screen_status") in ("filtered_promo", "duplicate"):
                continue
        eligible.append(r)

    def _sort_key(row):
        sc = score_map.get(int(row["id"]))
        if sc is None:
            return (2, -60, -_eff_time(row), -int(row["id"]))
        tr = _TIER_RANK.get(str(sc.get("tier") or "normal"), 2)
        total = sc.get("total_score")
        score_num = int(total) if total is not None else 60
        return (tr, -score_num, -_eff_time(row), -int(row["id"]))

    ordered = sorted(eligible, key=_sort_key)
    buckets: dict[str, deque] = defaultdict(deque)
    for r in ordered:
        buckets[r["source"] or ""].append(r)

    result: list = []
    last_source: str | None = None
    while buckets:
        best_tier = min(_sort_key(q[0])[0] for q in buckets.values())
        tier_heads = [(src, q[0]) for src, q in buckets.items() if _sort_key(q[0])[0] == best_tier]
        non_repeat = [(src, r) for src, r in tier_heads if src != last_source]
        candidates = non_repeat or tier_heads
        chosen_src, chosen_row = min(candidates, key=lambda pair: _sort_key(pair[1]))
        buckets[chosen_src].popleft()
        if not buckets[chosen_src]:
            del buckets[chosen_src]
        result.append(chosen_row)
        last_source = chosen_src
    return result


def rank_hot(rows: list) -> list:
    eligible = [r for r in rows if r["reply_count"] is not None]
    if not eligible:
        return []
    ref_time = max(_eff_time(r) for r in eligible)

    def heat(row) -> float:
        age_days = max(0.0, (ref_time - _eff_time(row)) / 86400.0)
        return (int(row["reply_count"]) + 0.1) / (age_days + 1.0)

    by_source: dict[str, list] = defaultdict(list)
    for r in eligible:
        by_source[r["source"] or ""].append(r)

    for src_rows in by_source.values():
        src_rows.sort(
            key=lambda r: (heat(r), int(r["reply_count"]), _eff_time(r), int(r["id"])),
            reverse=True,
        )

    source_order = sorted(
        by_source.keys(),
        key=lambda s: (
            heat(by_source[s][0]),
            int(by_source[s][0]["reply_count"]),
            _eff_time(by_source[s][0]),
            int(by_source[s][0]["id"]),
        ),
        reverse=True,
    )

    result: list = []
    round_idx = 0
    while True:
        added_any = False
        for src in source_order:
            src_rows = by_source[src]
            if round_idx < len(src_rows):
                result.append(src_rows[round_idx])
                added_any = True
        if not added_any:
            break
        round_idx += 1
    return result


def rank_rows(rows: list, mode: str) -> list:
    if mode == "recommend":
        return rank_recommend(rows)
    if mode == "hot":
        return rank_hot(rows)
    return rank_latest(rows)


def hidden_topics_list(db) -> list[str]:
    return [
        r["topic"]
        for r in db.execute(
            "SELECT topic FROM hidden_topics ORDER BY topic ASC"
        ).fetchall()
    ]


def stats_dict(db) -> dict[str, int]:
    read_count = db.execute("SELECT count(*) FROM read_history").fetchone()[0]
    saved_count = db.execute("SELECT count(*) FROM saves").fetchone()[0]
    liked_count = db.execute("SELECT count(*) FROM likes").fetchone()[0]
    return {"read": read_count, "saved": saved_count, "liked": liked_count}


def hydrate_posts(db, rows: list, *, include_blocks: bool = False) -> list[dict]:
    if not rows:
        return []
    ids = [int(r["id"]) for r in rows]
    placeholders = ",".join("?" for _ in ids)
    read_map = {
        r["post_id"]: r["read_at"]
        for r in db.execute(
            f"SELECT post_id, read_at FROM read_history WHERE post_id IN ({placeholders})",
            ids,
        ).fetchall()
    }
    like_set = {
        r["post_id"]
        for r in db.execute(
            f"SELECT post_id FROM likes WHERE post_id IN ({placeholders})",
            ids,
        ).fetchall()
    }
    save_map = {
        r["post_id"]: (r["saved_at"], r["folder_id"])
        for r in db.execute(
            f"SELECT post_id, saved_at, folder_id FROM saves WHERE post_id IN ({placeholders})",
            ids,
        ).fetchall()
    }
    source_by_name = {
        r["name"]: int(r["id"])
        for r in db.execute("SELECT id, name FROM sources").fetchall()
    }
    entry_source_by_post: dict[int, int] = {}
    for r in db.execute(
        f"SELECT post, source_id FROM entries WHERE post IN ({placeholders}) AND source_id IS NOT NULL ORDER BY rowid ASC",
        ids,
    ).fetchall():
        entry_source_by_post.setdefault(int(r["post"]), int(r["source_id"]))
    out: list[dict] = []
    for row in rows:
        item = source.present_post_row(dict(row), include_blocks=include_blocks)
        pid = int(item["id"])
        save_info = save_map.get(pid)
        item["read_at"] = read_map.get(pid)
        item["liked"] = pid in like_set
        item["saved"] = save_info is not None
        item["saved_at"] = save_info[0] if save_info else None
        item["folder_id"] = save_info[1] if save_info else None
        item["post_kind"] = item.get("post_kind") or "article"
        sid = source_by_name.get(item.get("source") or "") or entry_source_by_post.get(pid)
        item["source_icon"] = f"/v1/sources/{sid}/icon" if sid is not None else None
        out.append(item)
    from . import ai_events, ai_reading, ai_scoring

    ai_reading.attach_ai_results(db, out, rows, include_full=include_blocks)
    ai_scoring.attach_scores(db, out, rows)
    ai_events.attach_event_clusters(db, out, rows)
    return out


def _blocks_plain_text(raw_blocks: str | None) -> str:
    if not raw_blocks:
        return ""
    try:
        blocks = json.loads(raw_blocks)
    except (ValueError, TypeError):
        return ""
    return " ".join(
        str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("text")
    )


def parse_cursor(cursor: str | None, mode: str) -> tuple[int | None, int, str | None]:
    if not cursor:
        return None, 0, None
    parts = cursor.split(".")
    snap_token: str | None = None
    try:
        if len(parts) == 2:
            snapshot, offset = map(int, parts)
        elif len(parts) == 3:
            cursor_mode, snap_s, off_s = parts
            if cursor_mode != mode:
                raise HTTPException(400, "翻页标签不匹配")
            snapshot, offset = int(snap_s), int(off_s)
        elif len(parts) == 4:
            cursor_mode, snap_s, off_s, token_s = parts
            if cursor_mode != mode:
                raise HTTPException(400, "翻页标签不匹配")
            snapshot, offset = int(snap_s), int(off_s)
            if not (1 <= len(token_s) <= 40) or not all(ch.isalnum() or ch in ("_", "-") for ch in token_s):
                raise ValueError
            snap_token = token_s
        else:
            raise ValueError
        if not (0 <= snapshot < 2**63 and 0 <= offset < 2**63):
            raise ValueError
    except ValueError:
        raise HTTPException(400, "无效的翻页位置")
    return snapshot, offset, snap_token


def load_feed_candidates(db, *, snapshot: int, mode: str, topic: str | None):
    clauses = ["id <= ?"]
    params: list = [snapshot]
    all_hidden = False
    if topic:
        clauses.append("topic = ?")
        params.append(topic)
    else:
        hidden = hidden_topics_list(db)
        if hidden:
            placeholders = ",".join("?" for _ in hidden)
            clauses.append(f"topic NOT IN ({placeholders})")
            params.extend(hidden)
            total_posts = db.execute("SELECT count(*) FROM posts").fetchone()[0]
            if total_posts > 0:
                visible_count = db.execute(
                    f"SELECT count(*) FROM posts WHERE topic NOT IN ({placeholders})",
                    hidden,
                ).fetchone()[0]
                all_hidden = visible_count == 0
    rows = db.execute(
        f"SELECT {POST_COLUMNS} FROM posts WHERE {' AND '.join(clauses)}",
        params,
    ).fetchall()
    if mode == "recommend":
        score_map: dict[int, dict] = {}
        if rows:
            ids = [int(r["id"]) for r in rows]
            placeholders = ",".join("?" for _ in ids)
            for srow in db.execute(
                f"SELECT post_id, tier, total_score, screen_status FROM post_scores WHERE post_id IN ({placeholders})",
                ids,
            ).fetchall():
                score_map[int(srow["post_id"])] = {
                    "tier": srow["tier"],
                    "total_score": srow["total_score"],
                    "screen_status": srow["screen_status"],
                }
        ranked = rank_recommend(rows, score_map=score_map or None)
        from . import ai_events

        ranked = ai_events.fold_event_clusters_for_recommend(db, ranked)
        return ranked, all_hidden
    # shortcut: in-memory ranking is deterministic and exact for personal libraries; push sorting into SQLite when exceeding ~10k posts.
    return rank_rows(rows, mode), all_hidden


def save_feed_snapshot(db, *, token: str, mode: str, topic: str | None, post_snapshot: int, ordered_ids: list[int], ts: int) -> None:
    db.execute(
        """INSERT OR REPLACE INTO feed_snapshots(token, mode, topic, post_snapshot, ordered_ids_json, created_at)
        VALUES(?,?,?,?,?,?)""",
        (token, mode, topic or "", post_snapshot, json.dumps(ordered_ids), ts),
    )
    old_rows = db.execute(
        "SELECT token FROM feed_snapshots ORDER BY created_at DESC, rowid DESC LIMIT -1 OFFSET 64"
    ).fetchall()
    if old_rows:
        db.executemany("DELETE FROM feed_snapshots WHERE token=?", [(r["token"],) for r in old_rows])


def load_feed_snapshot(db, *, token: str, mode: str) -> tuple[int, list[int]] | None:
    row = db.execute(
        "SELECT post_snapshot, ordered_ids_json FROM feed_snapshots WHERE token=? AND mode=?",
        (token, mode),
    ).fetchone()
    if not row:
        return None
    try:
        ids = [int(x) for x in json.loads(row["ordered_ids_json"])]
    except (ValueError, TypeError):
        return None
    return int(row["post_snapshot"]), ids


class StateUpdate(BaseModel):
    read: bool | None = None
    liked: bool | None = None
    saved: bool | None = None
    folder_id: int | None = None


class FolderPayload(BaseModel):
    name: str = Field(max_length=64)


class TopicMaskPayload(BaseModel):
    topic: str = Field(min_length=1, max_length=64)
    hidden: bool


class HiddenTopicsPayload(BaseModel):
    hidden_topics: list[str] = Field(max_length=200)


def _folder_dict(row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "created_at": row["created_at"],
        "count": row["count"],
    }


def _clean_folder_name(raw: str) -> str:
    name = (raw or "").strip()
    if not (1 <= len(name) <= 32):
        raise HTTPException(400, "文件夹名称需为 1～32 个字符")
    return name


def register(routes, directory, now=time):
    @routes.put("/v1/posts/{post_id}/state")
    def update_state(post_id: int, payload: StateUpdate):
        ts = int(now())
        folder_specified = "folder_id" in payload.model_fields_set
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM posts WHERE id=?", (post_id,)).fetchone():
                raise HTTPException(404, "找不到文章")
            if folder_specified and payload.folder_id is not None:
                if not db.execute(
                    "SELECT 1 FROM folders WHERE id=?", (payload.folder_id,)
                ).fetchone():
                    raise HTTPException(404, "找不到文件夹")
            if payload.read is True:
                db.execute(
                    """INSERT INTO read_history(post_id, read_at) VALUES(?, ?)
                    ON CONFLICT(post_id) DO UPDATE SET read_at=excluded.read_at""",
                    (post_id, ts),
                )
            if payload.liked is True:
                db.execute(
                    """INSERT INTO likes(post_id, liked_at) VALUES(?, ?)
                    ON CONFLICT(post_id) DO NOTHING""",
                    (post_id, ts),
                )
            elif payload.liked is False:
                db.execute("DELETE FROM likes WHERE post_id=?", (post_id,))

            if payload.saved is False:
                db.execute("DELETE FROM saves WHERE post_id=?", (post_id,))
            elif payload.saved is True:
                exists = db.execute(
                    "SELECT 1 FROM saves WHERE post_id=?", (post_id,)
                ).fetchone()
                if not exists:
                    db.execute(
                        "INSERT INTO saves(post_id, saved_at, folder_id) VALUES(?, ?, ?)",
                        (post_id, ts, payload.folder_id if folder_specified else None),
                    )
                elif folder_specified:
                    db.execute(
                        "UPDATE saves SET folder_id=? WHERE post_id=?",
                        (payload.folder_id, post_id),
                    )
            elif folder_specified:
                exists = db.execute(
                    "SELECT 1 FROM saves WHERE post_id=?", (post_id,)
                ).fetchone()
                if not exists:
                    db.execute(
                        "INSERT INTO saves(post_id, saved_at, folder_id) VALUES(?, ?, ?)",
                        (post_id, ts, payload.folder_id),
                    )
                else:
                    db.execute(
                        "UPDATE saves SET folder_id=? WHERE post_id=?",
                        (payload.folder_id, post_id),
                    )

            read_row = db.execute(
                "SELECT read_at FROM read_history WHERE post_id=?", (post_id,)
            ).fetchone()
            like_row = db.execute(
                "SELECT 1 FROM likes WHERE post_id=?", (post_id,)
            ).fetchone()
            save_row = db.execute(
                "SELECT saved_at, folder_id FROM saves WHERE post_id=?", (post_id,)
            ).fetchone()
            return {
                "post_id": post_id,
                "read_at": read_row["read_at"] if read_row else None,
                "liked": like_row is not None,
                "saved": save_row is not None,
                "saved_at": save_row["saved_at"] if save_row else None,
                "folder_id": save_row["folder_id"] if save_row else None,
                "stats": stats_dict(db),
            }

    @routes.get("/v1/stats")
    def stats():
        with database(directory) as db:
            return stats_dict(db)

    @routes.get("/v1/history")
    def history():
        with database(directory) as db:
            rows = db.execute(
                f"""SELECT {_prefixed_post_columns()}
                FROM read_history h JOIN posts p ON p.id = h.post_id
                ORDER BY h.read_at DESC, p.id DESC"""
            ).fetchall()
            return hydrate_posts(db, rows, include_blocks=False)

    @routes.get("/v1/likes")
    def likes():
        with database(directory) as db:
            rows = db.execute(
                f"""SELECT {_prefixed_post_columns()}
                FROM likes l JOIN posts p ON p.id = l.post_id
                ORDER BY l.liked_at DESC, p.id DESC"""
            ).fetchall()
            return hydrate_posts(db, rows, include_blocks=False)

    @routes.get("/v1/saves")
    def saves(folder_id: int | None = None, order: str = "newest"):
        if order not in ("newest", "oldest"):
            raise HTTPException(400, "排序参数无效")
        direction = "DESC" if order == "newest" else "ASC"
        with database(directory) as db:
            total = db.execute("SELECT count(*) FROM saves").fetchone()[0]
            cols = _prefixed_post_columns()
            if folder_id is not None:
                rows = db.execute(
                    f"""SELECT {cols} FROM saves s JOIN posts p ON p.id = s.post_id
                    WHERE s.folder_id = ?
                    ORDER BY s.saved_at {direction}, p.id {direction}""",
                    (folder_id,),
                ).fetchall()
            else:
                rows = db.execute(
                    f"""SELECT {cols} FROM saves s JOIN posts p ON p.id = s.post_id
                    ORDER BY s.saved_at {direction}, p.id {direction}"""
                ).fetchall()
            return {
                "items": hydrate_posts(db, rows, include_blocks=False),
                "total": total,
            }

    @routes.get("/v1/folders")
    def list_folders():
        with database(directory) as db:
            rows = db.execute(
                """SELECT f.id, f.name, f.created_at, count(s.post_id) AS count
                FROM folders f LEFT JOIN saves s ON s.folder_id = f.id
                GROUP BY f.id
                ORDER BY f.created_at ASC, f.id ASC"""
            ).fetchall()
            return [_folder_dict(r) for r in rows]

    @routes.post("/v1/folders")
    def create_folder(payload: FolderPayload):
        name = _clean_folder_name(payload.name)
        ts = int(now())
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM folders WHERE name=?", (name,)).fetchone():
                raise HTTPException(409, "文件夹名称已存在")
            cur = db.execute(
                "INSERT INTO folders(name, created_at) VALUES(?, ?)", (name, ts)
            )
            return {"id": cur.lastrowid, "name": name, "created_at": ts, "count": 0}

    @routes.patch("/v1/folders/{folder_id}")
    def rename_folder(folder_id: int, payload: FolderPayload):
        name = _clean_folder_name(payload.name)
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT id, created_at FROM folders WHERE id=?", (folder_id,)
            ).fetchone()
            if not row:
                raise HTTPException(404, "找不到文件夹")
            dup = db.execute(
                "SELECT 1 FROM folders WHERE name=? AND id!=?", (name, folder_id)
            ).fetchone()
            if dup:
                raise HTTPException(409, "文件夹名称已存在")
            db.execute("UPDATE folders SET name=? WHERE id=?", (name, folder_id))
            count = db.execute(
                "SELECT count(*) FROM saves WHERE folder_id=?", (folder_id,)
            ).fetchone()[0]
            return {
                "id": folder_id,
                "name": name,
                "created_at": row["created_at"],
                "count": count,
            }

    @routes.delete("/v1/folders/{folder_id}")
    def delete_folder(folder_id: int):
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute(
                "SELECT 1 FROM folders WHERE id=?", (folder_id,)
            ).fetchone():
                raise HTTPException(404, "找不到文件夹")
            db.execute("UPDATE saves SET folder_id=NULL WHERE folder_id=?", (folder_id,))
            db.execute("DELETE FROM folders WHERE id=?", (folder_id,))
        return {"ok": True}

    @routes.get("/v1/search")
    def search(q: str = "", scope: str = "all"):
        if scope not in ("all", "saved"):
            raise HTTPException(400, "搜索范围无效")
        query = (q or "").strip()
        if not query:
            return {"items": [], "query": "", "scope": scope}
        needle = query.casefold()
        # shortcut: Python casefold scan handles CJK and mixed-case English simply; move to FTS5 if library exceeds ~10k posts.
        with database(directory) as db:
            cols = _prefixed_post_columns()
            if scope == "saved":
                rows = db.execute(
                    f"""SELECT {cols} FROM saves s JOIN posts p ON p.id = s.post_id
                    ORDER BY s.saved_at DESC, p.id DESC"""
                ).fetchall()
            else:
                rows = db.execute(
                    f"""SELECT {cols} FROM posts p
                    ORDER BY coalesce(p.published, p.collected, 0) DESC, p.id DESC"""
                ).fetchall()
            tr_titles: dict[int, str] = {}
            if rows:
                for tr in db.execute(
                    """SELECT post_id, result_text FROM ai_results
                    WHERE task_type='title_translate' AND status='ready'
                    ORDER BY id ASC"""
                ).fetchall():
                    if tr["result_text"]:
                        tr_titles[int(tr["post_id"])] = str(tr["result_text"])
            matched = []
            for row in rows:
                haystack = " ".join(
                    [
                        str(row["title"] or ""),
                        tr_titles.get(int(row["id"]), ""),
                        str(row["body"] or ""),
                        str(row["excerpt"] or ""),
                        str(row["source"] or ""),
                        str(row["topic"] or ""),
                        _blocks_plain_text(row["blocks"]),
                    ]
                ).casefold()
                if needle in haystack:
                    matched.append(row)
            return {
                "items": hydrate_posts(db, matched, include_blocks=False),
                "query": query,
                "scope": scope,
            }

    @routes.get("/v1/channels")
    def channels():
        with database(directory) as db:
            hidden = set(hidden_topics_list(db))
            counts: dict[str, int] = defaultdict(int)
            for row in db.execute(
                "SELECT topic, count(*) AS cnt FROM posts WHERE topic IS NOT NULL AND trim(topic)!='' GROUP BY topic"
            ).fetchall():
                counts[row["topic"]] += int(row["cnt"])
            for row in db.execute(
                "SELECT DISTINCT topic FROM sources WHERE topic IS NOT NULL AND trim(topic)!=''"
            ).fetchall():
                counts.setdefault(row["topic"], 0)
            items = [
                {"topic": topic, "count": cnt, "hidden": topic in hidden}
                for topic, cnt in sorted(
                    counts.items(), key=lambda pair: (-pair[1], pair[0])
                )
            ]
            return {"channels": items, "hidden_topics": sorted(hidden)}

    @routes.get("/v1/preferences")
    def preferences():
        with database(directory) as db:
            return {"hidden_topics": hidden_topics_list(db)}

    @routes.put("/v1/preferences/topic")
    def set_topic_hidden(payload: TopicMaskPayload):
        topic = payload.topic.strip()
        if not topic:
            raise HTTPException(400, "频道名称不能为空")
        ts = int(now())
        with database(directory) as db:
            if payload.hidden:
                db.execute(
                    """INSERT INTO hidden_topics(topic, hidden_at) VALUES(?, ?)
                    ON CONFLICT(topic) DO NOTHING""",
                    (topic, ts),
                )
            else:
                db.execute("DELETE FROM hidden_topics WHERE topic=?", (topic,))
            return {"hidden_topics": hidden_topics_list(db)}

    @routes.put("/v1/preferences/hidden-topics")
    def replace_hidden_topics(payload: HiddenTopicsPayload):
        ts = int(now())
        cleaned = sorted(
            {t.strip() for t in payload.hidden_topics if t and 1 <= len(t.strip()) <= 64}
        )
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM hidden_topics")
            db.executemany(
                "INSERT INTO hidden_topics(topic, hidden_at) VALUES(?, ?)",
                [(t, ts) for t in cleaned],
            )
            return {"hidden_topics": cleaned}

    @routes.get("/v1/discover/hot")
    def discover_hot(offset: int = 0, limit: int = 3, snapshot: int | None = None):
        if offset < 0 or not (1 <= limit <= 10) or (snapshot is not None and snapshot < 0):
            raise HTTPException(400, "分页参数无效")
        with database(directory) as db:
            active_snapshot = (
                snapshot
                if snapshot is not None
                else db.execute("SELECT coalesce(max(id), 0) FROM posts").fetchone()[0]
            )
            ranked, _ = load_feed_candidates(
                db, snapshot=active_snapshot, mode="hot", topic=None
            )
            total = len(ranked)
            slice_rows = ranked[offset : offset + limit]
            next_offset = offset + limit if offset + limit < total else None
            return {
                "items": hydrate_posts(db, slice_rows, include_blocks=False),
                "offset": offset,
                "next_offset": next_offset,
                "has_more": next_offset is not None,
                "total": total,
                "snapshot": active_snapshot,
            }
