"""Card 43: Deterministic link dedup, 72-hour event clustering, recommend folding, and persistent manual splits."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from time import time

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import ai_providers, ai_reading, ai_runtime
from .storage import database

EVENT_WINDOW_SEC = 72 * 3600
EVENT_RULE_VERSION = "event_v1"
DEFAULT_EVENT_MAX_OUTPUT_TOKENS = 280

_EN_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "over", "after",
    "before", "about", "new", "how", "why", "what", "when", "your", "our", "its",
    "are", "was", "were", "have", "has", "had", "not", "but", "can", "will", "just",
    "more", "than", "out", "off", "via", "using", "says", "said", "post", "news",
    "review", "guide", "report", "launch", "launches", "update", "updates", "now",
}
_EN_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9.\-]{2,}", re.I)
_CJK_SEQ_RE = re.compile(r"[\u4e00-\u9fff]{2,}")


def _eff_time(row) -> int:
    pub = row["published"]
    if pub is not None:
        return int(pub)
    col = row["collected"]
    return int(col) if col is not None else 0


def _pair_key(a: int, b: int) -> tuple[int, int]:
    return (a, b) if a <= b else (b, a)


def _split_blocked(db, a: int, b: int) -> bool:
    if a == b:
        return False
    pa, pb = _pair_key(a, b)
    return (
        db.execute(
            "SELECT 1 FROM event_split_overrides WHERE post_a=? AND post_b=?", (pa, pb)
        ).fetchone()
        is not None
    )


def _members_blocked(db, ids_a: list[int], ids_b: list[int]) -> bool:
    for a in ids_a:
        for b in ids_b:
            if _split_blocked(db, a, b):
                return True
    return False


def _tokenize_event_text(title: str, excerpt: str) -> set[str]:
    text = f"{title or ''} {(excerpt or '')[:240]}"
    tokens: set[str] = set()
    for m in _EN_TOKEN_RE.findall(text.lower()):
        if m not in _EN_STOPWORDS and len(m) >= 3:
            tokens.add(m)
    for seq in _CJK_SEQ_RE.findall(text):
        for n in (2, 3):
            if len(seq) >= n:
                for i in range(len(seq) - n + 1):
                    tokens.add(seq[i : i + n])
    return tokens


def _lexical_event_candidate(post_a, post_b) -> tuple[bool, float]:
    """Return (is_candidate, overlap_score) for posts within the 72h event window."""
    if abs(_eff_time(post_a) - _eff_time(post_b)) > EVENT_WINDOW_SEC:
        return False, 0.0
    ta = _tokenize_event_text(str(post_a["title"] or ""), str(post_a["excerpt"] or ""))
    tb = _tokenize_event_text(str(post_b["title"] or ""), str(post_b["excerpt"] or ""))
    if not ta or not tb:
        return False, 0.0
    shared = ta & tb
    if not shared:
        return False, 0.0
    # Require >= 2 shared tokens AND non-trivial Jaccard overlap to avoid broad same-topic noise.
    union = ta | tb
    jaccard = len(shared) / max(1, len(union))
    if len(shared) >= 2 and (jaccard >= 0.14 or len(shared) >= 4):
        return True, round(jaccard, 4)
    return False, round(jaccard, 4)


def _pair_content_hash(post_a, post_b) -> str:
    items = sorted(
        [
            {"id": int(post_a["id"]), "t": str(post_a["title"] or ""), "e": str(post_a["excerpt"] or "")[:200]},
            {"id": int(post_b["id"]), "t": str(post_b["title"] or ""), "e": str(post_b["excerpt"] or "")[:200]},
        ],
        key=lambda x: x["id"],
    )
    return hashlib.sha256(json.dumps(items, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _pick_lead_post_id(db, member_ids: list[int]) -> int:
    ph = ",".join("?" for _ in member_ids)
    rows = db.execute(
        f"""SELECT p.id, coalesce(p.published, p.collected, 0) AS eff_ts, s.total_score
        FROM posts p LEFT JOIN post_scores s ON s.post_id = p.id
        WHERE p.id IN ({ph})""",
        member_ids,
    ).fetchall()
    best = max(
        rows,
        key=lambda r: (
            int(r["total_score"]) if r["total_score"] is not None else -1,
            int(r["eff_ts"]),
            int(r["id"]),
        ),
    )
    return int(best["id"])


def _merge_posts_into_cluster(
    db,
    pid_a: int,
    pid_b: int,
    *,
    method: str,
    title: str,
    summary: str,
    angles: dict[int, str],
    ts: int,
    provider_name: str = "",
    model_id: str = "",
) -> int | None:
    """Safely merge two posts (or their existing clusters) while preserving split overrides and post IDs."""
    m_a = db.execute("SELECT cluster_id FROM event_cluster_members WHERE post_id=?", (pid_a,)).fetchone()
    m_b = db.execute("SELECT cluster_id FROM event_cluster_members WHERE post_id=?", (pid_b,)).fetchone()
    cid_a = int(m_a["cluster_id"]) if m_a else None
    cid_b = int(m_b["cluster_id"]) if m_b else None

    if cid_a is not None and cid_a == cid_b:
        return cid_a

    ids_a = (
        [int(r["post_id"]) for r in db.execute("SELECT post_id FROM event_cluster_members WHERE cluster_id=?", (cid_a,)).fetchall()]
        if cid_a is not None
        else [pid_a]
    )
    ids_b = (
        [int(r["post_id"]) for r in db.execute("SELECT post_id FROM event_cluster_members WHERE cluster_id=?", (cid_b,)).fetchall()]
        if cid_b is not None
        else [pid_b]
    )
    if _members_blocked(db, ids_a, ids_b):
        return None

    all_ids = sorted(set(ids_a) | set(ids_b))
    if cid_a is not None:
        target_cid = cid_a
        if cid_b is not None:
            b_rows = db.execute(
                "SELECT post_id, angle FROM event_cluster_members WHERE cluster_id=?", (cid_b,)
            ).fetchall()
            for r in b_rows:
                db.execute(
                    "UPDATE event_cluster_members SET cluster_id=? WHERE post_id=?",
                    (target_cid, int(r["post_id"])),
                )
            db.execute("DELETE FROM event_clusters WHERE id=?", (cid_b,))
        else:
            db.execute(
                "INSERT OR IGNORE INTO event_cluster_members(cluster_id, post_id, angle, position, added_at) VALUES(?,?,?,?,?)",
                (target_cid, pid_b, angles.get(pid_b, "报道"), len(all_ids) - 1, ts),
            )
    elif cid_b is not None:
        target_cid = cid_b
        db.execute(
            "INSERT OR IGNORE INTO event_cluster_members(cluster_id, post_id, angle, position, added_at) VALUES(?,?,?,?,?)",
            (target_cid, pid_a, angles.get(pid_a, "报道"), len(all_ids) - 1, ts),
        )
    else:
        lead_id = _pick_lead_post_id(db, all_ids)
        cur = db.execute(
            """INSERT INTO event_clusters(
                title, summary, lead_post_id, method, window_hours, rule_version,
                provider_name, model_id, created_at, updated_at
            ) VALUES(?,?,?,?,72,?,?,?,?,?)""",
            (title, summary, lead_id, method, EVENT_RULE_VERSION, provider_name, model_id, ts, ts),
        )
        target_cid = int(cur.lastrowid)
        for pos, pid in enumerate(all_ids):
            db.execute(
                "INSERT OR IGNORE INTO event_cluster_members(cluster_id, post_id, angle, position, added_at) VALUES(?,?,?,?,?)",
                (target_cid, pid, angles.get(pid, "报道"), pos, ts),
            )
        return target_cid

    # Update angles & metadata on target cluster
    for pid, ang in angles.items():
        if ang and pid in all_ids:
            db.execute(
                "UPDATE event_cluster_members SET angle=? WHERE cluster_id=? AND post_id=?",
                (ang[:16], target_cid, pid),
            )
    lead_id = _pick_lead_post_id(db, all_ids)
    db.execute(
        """UPDATE event_clusters
        SET lead_post_id=?, title=CASE WHEN ?!='' THEN ? ELSE title END,
            summary=CASE WHEN ?!='' THEN ? ELSE summary END,
            method=CASE WHEN ?='ai' THEN 'ai' ELSE method END,
            provider_name=CASE WHEN ?!='' THEN ? ELSE provider_name END,
            model_id=CASE WHEN ?!='' THEN ? ELSE model_id END,
            updated_at=?
        WHERE id=?""",
        (
            lead_id,
            title, title,
            summary, summary,
            method,
            provider_name, provider_name,
            model_id, model_id,
            ts,
            target_cid,
        ),
    )
    return target_cid


def run_event_clustering(
    directory,
    *,
    post_ids: list[int] | None = None,
    transport,
    master_key: bytes | None,
    now=time,
) -> dict:
    """Stage 1: canonical URL dedup (0 AI). Stage 2: if AI off, stop. Stage 3: 72h candidates + AI judgment."""
    from .ai import _get_settings

    ts = int(now())
    deterministic_merges = 0
    ai_merges = 0
    ai_calls = 0
    skipped_by_split = 0
    candidate_pairs_checked = 0

    with database(directory) as db:
        if post_ids:
            ph = ",".join("?" for _ in post_ids)
            rows = db.execute(f"SELECT * FROM posts WHERE id IN ({ph}) ORDER BY id ASC", post_ids).fetchall()
        else:
            rows = db.execute("SELECT * FROM posts ORDER BY id DESC LIMIT 120").fetchall()
        row_by_id = {int(r["id"]): r for r in rows}

        # Stage 1: Deterministic canonical_url grouping (0 AI calls).
        by_canon: dict[str, list] = defaultdict(list)
        for r in rows:
            canon = str(r["canonical_url"] or "").strip()
            if canon:
                by_canon[canon].append(r)

        db.execute("BEGIN IMMEDIATE")
        for canon, grp in by_canon.items():
            if len(grp) < 2:
                continue
            anchor = grp[0]
            for other in grp[1:]:
                if _split_blocked(db, int(anchor["id"]), int(other["id"])):
                    skipped_by_split += 1
                    continue
                cid = _merge_posts_into_cluster(
                    db,
                    int(anchor["id"]),
                    int(other["id"]),
                    method="deterministic",
                    title=str(anchor["title"] or "同链接报道")[:80],
                    summary="同一原文链接的多来源收录",
                    angles={int(anchor["id"]): "原文", int(other["id"]): "同链收录"},
                    ts=ts,
                )
                if cid is not None:
                    deterministic_merges += 1
        db.execute("COMMIT")

        settings = _get_settings(db)
        ai_enabled = bool(settings["enabled"])

    if not ai_enabled:
        return {
            "ai_enabled": False,
            "deterministic_merges": deterministic_merges,
            "ai_merges": 0,
            "ai_calls": 0,
            "skipped_by_split": skipped_by_split,
            "candidate_pairs_checked": 0,
            "clusters": list_clusters(directory),
        }

    # Stage 3: Build 72h lexical candidate pairs (excluding already clustered same-group and split-overridden pairs).
    ids_sorted = sorted(row_by_id.keys())
    candidate_pairs: list[tuple[int, int, float]] = []
    with database(directory) as db:
        member_map = {
            int(r["post_id"]): int(r["cluster_id"])
            for r in db.execute("SELECT post_id, cluster_id FROM event_cluster_members").fetchall()
        }
        allow_map = {pid: ai_reading._check_source_allow_ai(db, row_by_id[pid]) for pid in ids_sorted}
        for i in range(len(ids_sorted)):
            pid_a = ids_sorted[i]
            if not allow_map[pid_a]:
                continue
            for j in range(i + 1, len(ids_sorted)):
                pid_b = ids_sorted[j]
                if not allow_map[pid_b]:
                    continue
                ca = member_map.get(pid_a)
                cb = member_map.get(pid_b)
                if ca is not None and ca == cb:
                    continue
                if _split_blocked(db, pid_a, pid_b):
                    skipped_by_split += 1
                    continue
                ok, overlap = _lexical_event_candidate(row_by_id[pid_a], row_by_id[pid_b])
                if ok:
                    candidate_pairs.append((pid_a, pid_b, overlap))

    for pid_a, pid_b, _overlap in candidate_pairs:
        candidate_pairs_checked += 1
        pa = row_by_id[pid_a]
        pb = row_by_id[pid_b]
        chash = _pair_content_hash(pa, pb)
        verdict = None
        provider_name = ""
        model_id = ""
        with database(directory) as db:
            # Check persistent split override again right before judging/merging.
            if _split_blocked(db, pid_a, pid_b):
                skipped_by_split += 1
                continue
            cached = db.execute(
                """SELECT result_json, provider_name, model_id FROM ai_results
                WHERE post_id=? AND task_type='event_judge' AND content_hash=? AND rule_version=? AND status='ready'
                ORDER BY id DESC LIMIT 1""",
                (min(pid_a, pid_b), chash, EVENT_RULE_VERSION),
            ).fetchone()
            if cached is not None and cached["result_json"]:
                verdict = ai_reading._safe_parse_json(cached["result_json"])
                provider_name = str(cached["provider_name"] or "")
                model_id = str(cached["model_id"] or "")

        if verdict is None:
            user_payload = json.dumps(
                {
                    "a": {
                        "id": pid_a,
                        "source": str(pa["source"] or ""),
                        "title": str(pa["title"] or ""),
                        "excerpt": str(pa["excerpt"] or "")[:200],
                        "published": _eff_time(pa),
                    },
                    "b": {
                        "id": pid_b,
                        "source": str(pb["source"] or ""),
                        "title": str(pb["title"] or ""),
                        "excerpt": str(pb["excerpt"] or "")[:200],
                        "published": _eff_time(pb),
                    },
                },
                ensure_ascii=False,
            )
            messages = [
                {
                    "role": "system",
                    "content": (
                        "Decide whether two news items report the EXACT SAME specific event. "
                        "Same broad topic or major distinct follow-up developments are NOT the same event (same_event=false). "
                        "Return JSON only: "
                        '{"same_event": true|false, "event_title": "...", "event_summary": "...", '
                        '"angle_a": "公告|报道|评测|讨论|分析", "angle_b": "公告|报道|评测|讨论|分析"}.'
                    ),
                },
                {"role": "user", "content": user_payload},
            ]
            try:
                res, settled, meta = ai_runtime.execute_routed_call(
                    directory,
                    task_type="event_judge",
                    post_id=min(pid_a, pid_b),
                    messages=messages,
                    max_tokens=DEFAULT_EVENT_MAX_OUTPUT_TOKENS,
                    est_input_tokens=ai_reading._estimate_input_tokens(user_payload),
                    transport=transport,
                    master_key=master_key,
                    now=now,
                    temperature=0.0,
                )
                ai_calls += 1
                verdict = ai_reading._safe_parse_json(res.text) or {"same_event": False}
                provider_name = meta["provider_name"]
                model_id = meta["model_id"]
                ts_save = int(now())
                with database(directory) as db:
                    db.execute(
                        """INSERT INTO ai_results(
                            post_id, task_type, target_lang, content_hash, rule_version,
                            source_text, result_text, result_json, status,
                            total_segments, completed_segments, input_basis,
                            provider_name, model_id, ledger_id, created_at, updated_at
                        ) VALUES(?,?,?,?,?,?,?,?,'ready',1,1,'event_pair',?,?,?,?,?)""",
                        (
                            min(pid_a, pid_b),
                            "event_judge",
                            "zh-Hans",
                            chash,
                            EVENT_RULE_VERSION,
                            f"{pid_a}:{pid_b}",
                            str(verdict.get("event_title") or ""),
                            json.dumps(verdict, ensure_ascii=False),
                            provider_name,
                            model_id,
                            settled["id"],
                            ts_save,
                            ts_save,
                        ),
                    )
            except ai_providers.ProviderError:
                continue

        if verdict and verdict.get("same_event") is True:
            ev_title = str(verdict.get("event_title") or pa["title"] or "同事件报道").strip()[:80]
            ev_sum = str(verdict.get("event_summary") or "同一事件的多角度报道").strip()[:200]
            angles = {
                pid_a: str(verdict.get("angle_a") or "报道").strip()[:12],
                pid_b: str(verdict.get("angle_b") or "报道").strip()[:12],
            }
            with database(directory) as db:
                db.execute("BEGIN IMMEDIATE")
                cid = _merge_posts_into_cluster(
                    db,
                    pid_a,
                    pid_b,
                    method="ai",
                    title=ev_title,
                    summary=ev_sum,
                    angles=angles,
                    ts=int(now()),
                    provider_name=provider_name,
                    model_id=model_id,
                )
                if cid is not None:
                    ai_merges += 1
                else:
                    skipped_by_split += 1
                db.execute("COMMIT")

    return {
        "ai_enabled": True,
        "deterministic_merges": deterministic_merges,
        "ai_merges": ai_merges,
        "ai_calls": ai_calls,
        "skipped_by_split": skipped_by_split,
        "candidate_pairs_checked": candidate_pairs_checked,
        "clusters": list_clusters(directory),
    }


def _cluster_dict(db, crow) -> dict:
    cid = int(crow["id"])
    mrows = db.execute(
        """SELECT m.post_id, m.angle, m.position,
            p.title, p.source, p.link, p.discussion_url, p.reply_count, p.published, p.collected,
            EXISTS(SELECT 1 FROM saves s WHERE s.post_id = p.id) AS saved,
            (SELECT h.read_at FROM read_history h WHERE h.post_id = p.id) AS read_at,
            (SELECT r.result_text FROM ai_results r
             WHERE r.post_id = p.id AND r.task_type = 'title_translate' AND r.status = 'ready'
             ORDER BY r.id DESC LIMIT 1) AS translated_title
        FROM event_cluster_members m
        JOIN posts p ON p.id = m.post_id
        WHERE m.cluster_id = ?
        ORDER BY CASE WHEN p.id = ? THEN 0 ELSE 1 END, m.position ASC, p.id ASC""",
        (cid, crow["lead_post_id"]),
    ).fetchall()
    members = [
        {
            "post_id": int(r["post_id"]),
            "title": str(r["title"] or ""),
            "translated_title": str(r["translated_title"]) if r["translated_title"] else None,
            "source": str(r["source"] or ""),
            "angle": str(r["angle"] or "报道"),
            "link": r["link"],
            "discussion_url": r["discussion_url"],
            "reply_count": r["reply_count"],
            "published": r["published"] or r["collected"],
            "saved": bool(r["saved"]),
            "read_at": r["read_at"],
        }
        for r in mrows
    ]
    return {
        "cluster_id": cid,
        "title": str(crow["title"] or ""),
        "summary": str(crow["summary"] or ""),
        "lead_post_id": crow["lead_post_id"],
        "member_count": len(members),
        "method": str(crow["method"] or "local"),
        "window_hours": int(crow["window_hours"] or 72),
        "provider_name": str(crow["provider_name"] or ""),
        "model_id": str(crow["model_id"] or ""),
        "members": members,
    }


def list_clusters(directory) -> list[dict]:
    with database(directory) as db:
        rows = db.execute("SELECT * FROM event_clusters ORDER BY updated_at DESC, id DESC").fetchall()
        out = [_cluster_dict(db, r) for r in rows]
        return [c for c in out if c["member_count"] > 1]


def get_cluster(directory, cluster_id: int) -> dict:
    with database(directory) as db:
        row = db.execute("SELECT * FROM event_clusters WHERE id=?", (cluster_id,)).fetchone()
        if not row:
            raise HTTPException(404, "找不到事件聚合")
        return _cluster_dict(db, row)


def split_cluster(directory, cluster_id: int, *, post_id: int | None = None, now=time) -> dict:
    """Persistently split a whole cluster or detach one member; post IDs, reads, and saves stay untouched."""
    ts = int(now())
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        crow = db.execute("SELECT * FROM event_clusters WHERE id=?", (cluster_id,)).fetchone()
        if not crow:
            raise HTTPException(404, "找不到事件聚合")
        mrows = db.execute(
            "SELECT post_id FROM event_cluster_members WHERE cluster_id=? ORDER BY post_id ASC",
            (cluster_id,),
        ).fetchall()
        member_ids = [int(r["post_id"]) for r in mrows]
        if post_id is not None and post_id not in member_ids:
            raise HTTPException(404, "该报道不在此聚合中")

        if post_id is None:
            for i in range(len(member_ids)):
                for j in range(i + 1, len(member_ids)):
                    pa, pb = _pair_key(member_ids[i], member_ids[j])
                    db.execute(
                        "INSERT OR IGNORE INTO event_split_overrides(post_a, post_b, reason, created_at) VALUES(?,?, 'user_split', ?)",
                        (pa, pb, ts),
                    )
            db.execute("DELETE FROM event_cluster_members WHERE cluster_id=?", (cluster_id,))
            db.execute("DELETE FROM event_clusters WHERE id=?", (cluster_id,))
            return {"ok": True, "split_post_ids": member_ids, "remaining_cluster_id": None}

        others = [m for m in member_ids if m != post_id]
        for other in others:
            pa, pb = _pair_key(post_id, other)
            db.execute(
                "INSERT OR IGNORE INTO event_split_overrides(post_a, post_b, reason, created_at) VALUES(?,?, 'user_split', ?)",
                (pa, pb, ts),
            )
        db.execute(
            "DELETE FROM event_cluster_members WHERE cluster_id=? AND post_id=?",
            (cluster_id, post_id),
        )
        if len(others) < 2:
            db.execute("DELETE FROM event_cluster_members WHERE cluster_id=?", (cluster_id,))
            db.execute("DELETE FROM event_clusters WHERE id=?", (cluster_id,))
            remaining_id = None
        else:
            lead_id = _pick_lead_post_id(db, others)
            db.execute(
                "UPDATE event_clusters SET lead_post_id=?, updated_at=? WHERE id=?",
                (lead_id, ts, cluster_id),
            )
            remaining_id = cluster_id
        return {"ok": True, "split_post_ids": [post_id], "remaining_cluster_id": remaining_id}


def fold_event_clusters_for_recommend(db, ranked_rows: list) -> list:
    if not ranked_rows:
        return []
    ids = [int(r["id"]) for r in ranked_rows]
    ph = ",".join("?" for _ in ids)
    mrows = db.execute(
        f"""SELECT m.post_id, m.cluster_id,
            (SELECT count(*) FROM event_cluster_members m2 WHERE m2.cluster_id = m.cluster_id) AS cnt
        FROM event_cluster_members m
        WHERE m.post_id IN ({ph})""",
        ids,
    ).fetchall()
    pid_to_cluster = {int(r["post_id"]): int(r["cluster_id"]) for r in mrows if int(r["cnt"]) > 1}
    if not pid_to_cluster:
        return ranked_rows
    seen_clusters: set[int] = set()
    folded: list = []
    for row in ranked_rows:
        pid = int(row["id"])
        cid = pid_to_cluster.get(pid)
        if cid is None:
            folded.append(row)
            continue
        if cid in seen_clusters:
            continue
        seen_clusters.add(cid)
        folded.append(row)
    return folded


def attach_event_clusters(db, items: list[dict], raw_rows: list) -> None:
    if not items or not raw_rows:
        return
    ids = [int(r["id"]) for r in raw_rows]
    ph = ",".join("?" for _ in ids)
    mrows = db.execute(
        f"SELECT post_id, cluster_id FROM event_cluster_members WHERE post_id IN ({ph})", ids
    ).fetchall()
    if not mrows:
        return
    cluster_ids = sorted({int(r["cluster_id"]) for r in mrows})
    cph = ",".join("?" for _ in cluster_ids)
    crows = db.execute(
        f"SELECT * FROM event_clusters WHERE id IN ({cph})", cluster_ids
    ).fetchall()
    cluster_map: dict[int, dict] = {}
    for crow in crows:
        cd = _cluster_dict(db, crow)
        if cd["member_count"] > 1:
            cluster_map[int(crow["id"])] = cd
    pid_to_cid = {int(r["post_id"]): int(r["cluster_id"]) for r in mrows}
    for item in items:
        cid = pid_to_cid.get(int(item["id"]))
        if cid is not None and cid in cluster_map:
            item["event_cluster"] = cluster_map[cid]


class EventClusterRunPayload(BaseModel):
    post_ids: list[int] | None = Field(default=None, max_length=120)


class EventSplitPayload(BaseModel):
    post_id: int | None = None


def register_events(routes, directory, *, now=time, transport, current_master_key):
    @routes.get("/v1/events")
    def get_events():
        return {"items": list_clusters(directory)}

    @routes.post("/v1/events/cluster")
    def post_cluster_events(payload: EventClusterRunPayload | None = None):
        opts = payload or EventClusterRunPayload()
        return run_event_clustering(
            directory,
            post_ids=opts.post_ids,
            transport=transport,
            master_key=current_master_key(),
            now=now,
        )

    @routes.get("/v1/events/{cluster_id}")
    def get_event_detail(cluster_id: int):
        return get_cluster(directory, cluster_id)

    @routes.post("/v1/events/{cluster_id}/split")
    def post_split_event(cluster_id: int, payload: EventSplitPayload | None = None):
        opts = payload or EventSplitPayload()
        return split_cluster(directory, cluster_id, post_id=opts.post_id, now=now)
