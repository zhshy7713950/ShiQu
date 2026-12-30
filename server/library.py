"""Personal state (history, likes, saves, folders), search, channels, masking, and ranking."""

from __future__ import annotations

import json
import zlib
from collections import defaultdict, deque
from time import time

from fastapi import BackgroundTasks, HTTPException, Query
from pydantic import BaseModel, Field

from . import archives, saved_search, signals, source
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


DAY = 86400


def recommendation_context(db, now_ts):
    # Count each active signal once. A frequently refreshed source gets no implicit votes.
    interests = defaultdict(int)
    mode = signals.mode(db)
    if not mode:
        for row in db.execute("""
            SELECT p.topic, p.source, sum(actions.weight) AS weight FROM (
                SELECT post_id, 1 AS weight FROM read_history WHERE coalesce(qualified_at, read_at) >= :cutoff
                UNION ALL SELECT post_id, 3 FROM likes WHERE liked_at >= :cutoff
                UNION ALL SELECT post_id, 4 FROM saves WHERE saved_at >= :cutoff
            ) actions JOIN posts p ON p.id = actions.post_id
            GROUP BY p.topic, p.source
        """, {"cutoff": now_ts - 30 * DAY}):
            interests[("topic", row["topic"])] += row["weight"]
            interests[("source", row["source"])] += row["weight"]
    elif mode != "disabled":
        for (dim, name), item in signals.aggregate(db, now_ts).items():
            if dim in ("channel", "source"):
                interests[("topic" if dim == "channel" else dim, name)] = signals.weight(item)
    return interests, recent_sources(db, now_ts)


def recent_sources(db, now_ts):
    return {r[0]: r[1] for r in db.execute(
        "SELECT name, max(subscribed_at) FROM sources WHERE enabled=1 AND subscribed_at > ? AND subscribed_at <= ? GROUP BY name",
        (now_ts - DAY, now_ts),
    )}


def eligible_for_recommendation(row, score, *, features=None):
    from . import ai_scoring

    if score.get("tier") == "low" or score.get("screen_status") in ("filtered_promo", "duplicate"):
        return False
    if score:
        return True
    if features is not None:
        return not features[row["id"]].promotional
    return not ai_scoring.is_promotional(row["title"] or "", row["body"] or "")


def rank_recommend(rows, score_map=None, *, now_ts=None, interests=None, new_sources=None, db=None, adjustments=None, features=None):
    from . import ai_events

    now_ts = int(time()) if now_ts is None else now_ts
    interests = interests or {}
    scores = score_map or {}
    recent = now_ts - 3 * DAY

    def sort_key(row):
        sc = scores.get(row["id"], {})
        tier = _TIER_RANK.get(sc.get("tier"), 2)
        quality = sc.get("total_score")
        affinity = min(6, interests.get(("topic", row["topic"]), 0))
        affinity += min(6, interests.get(("source", row["source"]), 0))
        affinity += (adjustments or {}).get(row["id"], 0)
        published = _eff_time(row)
        age_hours = max(0, now_ts - published) / 3600
        value = (60 if quality is None else quality) + affinity - age_hours / 2
        return (published < recent, tier, -value, -published, -row["id"])

    eligible = [r for r in rows if eligible_for_recommendation(r, scores.get(r["id"], {}), features=features)]
    ordered = sorted(eligible, key=sort_key)
    # Fold before filling pages, otherwise a collapsed event can break page quotas.
    if db is not None:
        ordered = ai_events.fold_event_clusters_for_recommend(db, ordered)

    queues = defaultdict(deque)
    for index, row in enumerate(ordered):
        queues[row["source"]].append((index, row))

    result = []
    new_sources = new_sources or {}
    unshown = queues.keys() & new_sources.keys()
    source_limit = 2
    topic_goal = 4
    first = 0
    taken = bytearray(len(ordered))
    while queues:
        counts = defaultdict(int)
        topics = set()
        for slot in range(10):
            if not queues:
                break
            # The first remaining row wins directly if no preference can
            # remove it. Otherwise evaluate the full source selection rules.
            while taken[first]:
                first += 1
            new_source_slot = slot in (2, 6)
            head = ordered[first]
            source_name = head["source"]
            if (counts[source_name] < source_limit and _eff_time(head) >= recent
                    and not (new_source_slot and unshown)
                    and (len(topics) >= topic_goal or head["topic"] not in topics)
                    and (not result or source_name != result[-1]["source"])):
                chosen = source_name
            else:
                # Relax the cap only once every remaining source has reached it.
                choices = [s for s in queues if counts[s] < source_limit] or list(queues)
                heads = {s: queues[s][0][1] for s in choices}
                fresh = [s for s in choices if _eff_time(heads[s]) >= recent]
                choices = fresh or choices
                if new_source_slot:
                    newcomers = [s for s in fresh if s in unshown and
                                 scores.get(heads[s]["id"], {}).get("tier") != "demoted"]
                    if newcomers:
                        # Prioritize the newest batch, then article quality within the batch.
                        newest = max(new_sources[s] for s in newcomers)
                        choices = [s for s in newcomers if new_sources[s] >= newest - 300]
                if len(topics) < topic_goal:
                    choices = [s for s in choices if heads[s]["topic"] not in topics] or choices
                if result:
                    choices = [s for s in choices if s != result[-1]["source"]] or choices
                chosen = min(choices, key=lambda s: queues[s][0][0])
            index, row = queues[chosen].popleft()
            taken[index] = 1
            if not queues[chosen]:
                del queues[chosen]
            result.append(row)
            unshown.discard(chosen)
            counts[chosen] += 1
            topics.add(row["topic"])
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
        r["post_id"]: (r["saved_at"], r["folder_id"], r["tags"],r["note"])
        for r in db.execute(
            f"SELECT post_id, saved_at, folder_id,tags,note FROM saves WHERE post_id IN ({placeholders})",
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
    revisions = {
        r["post_id"]: r for r in db.execute(
            f"SELECT * FROM state_versions WHERE post_id IN ({placeholders})", ids)
    }
    out: list[dict] = []
    for row in rows:
        item = source.present_post_row(dict(row), include_blocks=include_blocks)
        pid = int(item["id"])
        if include_blocks:
            position = db.execute("SELECT progress,generation FROM reading_position WHERE post_id=?", (pid,)).fetchone()
            item["progress"],item["generation"] = position or (0,0)
        revision = revisions.get(pid)
        item["saved_version"] = revision["saved_version"] if revision else 0
        item["liked_version"] = revision["liked_version"] if revision else 0
        save_info = save_map.get(pid)
        item["read_at"] = read_map.get(pid)
        item["liked"] = pid in like_set
        item["saved"] = save_info is not None
        if save_info:
            item.update(tags=json.loads(save_info[2]), note=save_info[3])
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


def load_feed_candidates(db, *, snapshot: int, mode: str, topic: str | None, now_ts=None, notes=None, comparison=None, feature_cache=None):
    clauses = ["id <= ?"]
    params: list = [snapshot]
    if mode == "recommend":
        clauses.append("""id NOT IN (SELECT post_id FROM read_history WHERE qualified_at>0
            OR (qualified_at IS NULL AND read_at>=?))""")
        params.append((int(time()) if now_ts is None else now_ts) - 30 * DAY)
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
            for srow in db.execute(
                "SELECT post_id, tier, total_score, screen_status, tags_json, reason FROM post_scores WHERE post_id <= ?",
                (snapshot,),
            ).fetchall():
                score_map[int(srow["post_id"])] = {
                    "tier": srow["tier"],
                    "total_score": srow["total_score"],
                    "screen_status": srow["screen_status"],
                    "tags_json": srow["tags_json"],
                    "reason": srow["reason"],
                }
        ts = int(time()) if now_ts is None else now_ts
        if signals.mode(db):
            interests, new_sources = {}, recent_sources(db, ts)
        else:
            interests, new_sources = recommendation_context(db, ts)
        from . import recommendations
        blocked = recommendations.blocked_targets(db, "block_source")
        rows = [r for r in rows if r["source"] not in blocked]
        features = None
        if feature_cache is not None:
            features = feature_cache.classify(rows, score_map)
        info = recommendations.describe(db, rows, score_map, ts, features)
        rows = [r for r in rows if r["id"] in info]
        changes = {pid: n["affinity"] + n["correction"] - 2*n["seen"] for pid,n in info.items()}
        ranked = rank_recommend(rows, score_map, now_ts=ts, adjustments=changes,
                                interests=interests,
                                new_sources=new_sources, db=db, features=features)
        ranked = recommendations.mix(ranked, info, recommendations.settings(db).ratios())
        if comparison is not None:
            comparison["generic"] = rank_recommend(ranked, score_map, now_ts=ts, new_sources=new_sources)
            comparison["timeline"] = rank_latest(ranked)
        if notes is not None:
            notes.update((r["id"], info[r["id"]]) for r in ranked)
        return ranked, all_hidden
    # shortcut: in-memory ranking is deterministic and exact for personal libraries; push sorting into SQLite when exceeding ~10k posts.
    return rank_rows(rows, mode), all_hidden


def _compress_reasons(ids, notes):
    # Keep one ordinary JSON array for older servers. A literal newline
    # cannot appear inside a JSON string, so it safely marks a batch.
    compressor = zlib.compressobj(level=1)
    output = bytearray(compressor.compress(b"["))
    for start in range(0, len(ids), 250):
        batch = [notes[pid] for pid in ids[start:start + 250]]
        inner = json.dumps(batch, ensure_ascii=False, separators=(",", ":"))[1:-1]
        output.extend(compressor.compress((b",\n" if start else b"") + inner.encode()))
    output.extend(compressor.compress(b"]"))
    output.extend(compressor.flush())
    return output


def _read_reasons(data):
    # Bound temporary allocations. Pre-V99 arrays have no batch separators
    # and are decoded as a single batch, exactly as before.
    decoder = zlib.decompressobj()
    pending = bytearray()
    prefix = b""
    while data:
        block = decoder.decompress(data, 65536)
        data = decoder.unconsumed_tail
        pending.extend(block)
        if b"\n" not in block:
            continue
        batches = pending.split(b",\n")
        pending = batches.pop()
        for batch in batches:
            yield from json.loads(prefix + batch + b"]")
            prefix = b"["
    if not decoder.eof:
        raise ValueError("Incomplete feed snapshot")
    yield from json.loads(prefix + pending)


def save_feed_snapshot(db, *, token: str, mode: str, topic: str | None, post_snapshot: int, ordered_ids: list[int], notes: dict, ts: int) -> None:
    # Preserve the original ID list for old clients and compress repeated explanations.
    reasons = _compress_reasons(ordered_ids, notes)
    db.execute(
        """INSERT OR REPLACE INTO feed_snapshots(
            token, mode, topic, post_snapshot, ordered_ids_json, created_at, reasons)
        VALUES(?,?,?,?,?,?,?)""",
        (token, mode, topic or "", post_snapshot, json.dumps(ordered_ids), ts,
         reasons),
    )
    old_rows = db.execute(
        "SELECT token FROM feed_snapshots ORDER BY created_at DESC, rowid DESC LIMIT -1 OFFSET 64"
    ).fetchall()
    if old_rows:
        db.executemany("DELETE FROM feed_snapshots WHERE token=?", [(r["token"],) for r in old_rows])


def load_feed_snapshot(db, *, token: str, mode: str):
    row = db.execute(
        "SELECT post_snapshot, ordered_ids_json, reasons FROM feed_snapshots WHERE token=? AND mode=?",
        (token, mode),
    ).fetchone()
    if not row:
        return None
    try:
        ids = [int(x) for x in json.loads(row["ordered_ids_json"])]
        notes = {}
        if row["reasons"]:
            notes = dict(zip(ids, _read_reasons(row["reasons"]), strict=True))
    except (ValueError, TypeError, zlib.error):
        return None
    return int(row["post_snapshot"]), ids, notes


def versions(db, pid):
    row = db.execute("SELECT liked_version,saved_version FROM state_versions WHERE post_id=?", (pid,)).fetchone()
    return dict(row) if row else dict(liked_version=0,saved_version=0)


class StateUpdate(BaseModel):
    tags: list[str] | None = Field(None,max_length=32)
    add_tags: list[str] = Field(default_factory=list,max_length=32)
    note: str | None = Field(None,max_length=4000)
    liked_version: int | None = None
    saved_version: int | None = None
    generation: int = 0
    reread: bool = False
    preview: bool = False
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


def register(routes, directory, now=time, archive=None):
    @routes.put("/v1/posts/{post_id}/state")
    def update_state(post_id: int, payload: StateUpdate, tasks: BackgroundTasks):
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
                    raise HTTPException(404, "文件夹已移除，请重新选择")
            current = versions(db,post_id)
            for field, expected in (("liked_version",payload.liked_version),("saved_version",payload.saved_version)):
                if expected is not None and expected != current[field]:
                    raise HTTPException(409,"另一设备已修改，请刷新后重试")
            if payload.reread:
                db.execute("INSERT OR IGNORE INTO reading_position(post_id) VALUES(?)",(post_id,))
                if not db.execute("""UPDATE reading_position SET progress=0,generation=generation+1
                        WHERE post_id=? AND generation=?""",(post_id,payload.generation)).rowcount:
                    raise HTTPException(409,"阅读位置已变更，请刷新")
            if payload.read is True:
                db.execute(
                    """INSERT INTO read_history(post_id, read_at, qualified_at) VALUES(?, ?, ?)
                    ON CONFLICT(post_id) DO UPDATE SET read_at=excluded.read_at,
                        qualified_at=CASE WHEN excluded.qualified_at=0
                            THEN coalesce(read_history.qualified_at, read_history.read_at)
                            ELSE excluded.qualified_at END""",
                    (post_id, ts, 0 if payload.preview else ts),
                )
            if payload.liked is True:
                inserted = db.execute(
                    """INSERT INTO likes(post_id, liked_at) VALUES(?, ?)
                    ON CONFLICT(post_id) DO NOTHING""",
                    (post_id, ts),
                )
                if inserted.rowcount:
                    signals.record(db, post_id, "liked", ts)
            elif payload.liked is False:
                signals.cancel(db, post_id, "liked")
                db.execute("DELETE FROM likes WHERE post_id=?", (post_id,))

            if payload.saved is False:
                signals.cancel(db, post_id, "saved")
                if archive and archive.enabled:
                    archives.discard(db,post_id,ts)
                db.execute("DELETE FROM saves WHERE post_id=?", (post_id,))
            elif payload.saved is True or folder_specified:
                exists = db.execute("SELECT 1 FROM saves WHERE post_id=?", (post_id,)).fetchone()
                if not exists:
                    archives.restore(db,post_id,ts,payload.folder_id,folder_specified)
                    signals.record(db, post_id, "saved", ts)
                elif folder_specified:
                    db.execute("UPDATE saves SET folder_id=? WHERE post_id=?", (payload.folder_id, post_id))

            if payload.tags is not None or payload.note is not None or payload.add_tags:
                previous = db.execute("SELECT tags,note FROM saves WHERE post_id=?",(post_id,)).fetchone()
                if not previous:
                    raise HTTPException(409,"文章已取消收藏，请刷新")
                base = payload.tags if payload.tags is not None else json.loads(previous["tags"])
                tags = list(dict.fromkeys(t.strip() for t in base + payload.add_tags if t.strip()))
                if len(tags)>32 or any(len(t)>40 for t in tags):
                    raise HTTPException(422,"最多 32 个标签，每个不超过 40 字")
                note = previous["note"] if payload.note is None else payload.note
                db.execute("UPDATE saves SET tags=?,note=? WHERE post_id=?",(json.dumps(tags,ensure_ascii=False),note,post_id))
            if archive and archive.enabled and (payload.saved is True or folder_specified):
                tasks.add_task(archive.capture,post_id)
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
                **versions(db,post_id),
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
    def saves(filters: saved_search.Filters = Query()):
        with database(directory) as db:
            total = db.execute("SELECT count(*) FROM saves").fetchone()[0]
            rows = filters.find(db, _prefixed_post_columns())
            items=hydrate_posts(db,rows,include_blocks=False)
            if archive and archive.enabled:
                states = {r["post_id"]: (r["status"], r["reason"]) for r in db.execute(
                    "SELECT post_id,status,reason FROM archives WHERE removed IS NULL")}
                for item in items:
                    item["archive_status"],item["archive_reason"]=states.get(item["id"],("pending","等待归档"))
            return {"items":items,"total":total}

    @routes.post("/v1/saves/rebuild")
    def rebuild():
        with database(directory) as db:
            saved_search.rebuild(db)
        return {"ok":True}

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
    def search(q: str = "", scope: str = "all",limit:int=-1,offset:int=0):
        if scope not in ("all", "saved"):
            raise HTTPException(400, "搜索范围无效")
        query = (q or "").strip()
        if not query:
            return {"items": [], "query": "", "scope": scope}
        if scope=="saved":
            return {**saves(saved_search.Filters(q=query,limit=limit,offset=offset)),"query":query,"scope":scope}
        needle = query.casefold()
        with database(directory) as db:
            cols = _prefixed_post_columns()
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
            db.execute("DELETE FROM feed_snapshots WHERE mode='recommend'")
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
            db.execute("DELETE FROM feed_snapshots WHERE mode='recommend'")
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
