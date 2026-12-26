"""Cards 41 & 42: Authorized representative comments, on-demand translation, and dissent-preserving discussion overview."""

from __future__ import annotations

import hashlib
import html
import json
import re
from time import time

from fastapi import HTTPException
from pydantic import BaseModel

from . import ai_providers, ai_reading, ai_runtime
from .net import FetchError
from .storage import database

COMMENT_TRANSLATE_RULE_VERSION = "comment_tr_v1"
DISCUSSION_OVERVIEW_RULE_VERSION = "discussion_v1"
VALID_COMMENT_POLICIES = ("none", "read_only", "read_and_ai")
MAX_DISPLAY_COMMENTS = 5

COMMENT_SOURCE_POLICIES: dict[str, dict] = {
    "hacker_news": {
        "platform": "hacker_news",
        "name": "Hacker News",
        "policy": "read_and_ai",
        "read_allowed": True,
        "retain_allowed": True,
        "ai_allowed": True,
        "reliable_likes": False,
        "signal_mode": "local_selected",
        "basis": "HN 官方公开 Algolia API（无需密钥），保留作者与原讨论链接，无可靠赞数字段故隐藏赞数，允许个人阅读与按需翻译总结",
    },
    "lobsters": {
        "platform": "lobsters",
        "name": "Lobsters",
        "policy": "read_only",
        "read_allowed": True,
        "retain_allowed": True,
        "ai_allowed": False,
        "reliable_likes": True,
        "signal_mode": "platform_hot",
        "basis": "Lobsters 官方公开 JSON 接口（无需密钥），允许展示带出处原评论并保留赞数与原帖链接，默认不发送至第三方 AI",
    },
    "v2ex": {
        "platform": "v2ex",
        "name": "V2EX",
        "policy": "none",
        "read_allowed": False,
        "retain_allowed": False,
        "ai_allowed": False,
        "reliable_likes": False,
        "signal_mode": "none",
        "basis": "V2EX 回复接口需个人令牌且受站方条款限制，未获免密评论授权，仅保留原讨论入口",
    },
}

_TAG_RE = re.compile(r"<[^>]+>")
_HN_ITEM_RE = re.compile(r"news\.ycombinator\.com/item\?id=(\d+)", re.I)
_LOBSTERS_STORY_RE = re.compile(r"lobste\.rs/s/([a-zA-Z0-9]+)", re.I)
_DISSENT_RE = re.compile(
    r"\b(however|disagree|actually|counterpoint|downside|problem is|not convinced|worse|mistake|skeptical|concern|critique|caveat|unlike|flaw)\b|"
    r"(但是|不过|反对|不同意|问题在于|风险|局限|缺点|质疑|恰恰相反|并不认同|未必|其实不然)",
    re.I,
)


def default_comment_policy_for_url(url: str) -> tuple[str, str]:
    low = (url or "").lower()
    if "hn.algolia.com" in low or "news.ycombinator.com" in low:
        spec = COMMENT_SOURCE_POLICIES["hacker_news"]
        return spec["policy"], spec["basis"]
    if "lobste.rs" in low:
        spec = COMMENT_SOURCE_POLICIES["lobsters"]
        return spec["policy"], spec["basis"]
    if "v2ex.com" in low:
        spec = COMMENT_SOURCE_POLICIES["v2ex"]
        return spec["policy"], spec["basis"]
    return "none", "未核实评论读取授权，仅保留原讨论入口"


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    s = re.sub(r"<(p|br|div|li)\b[^>]*>", "\n", raw, flags=re.I)
    s = _TAG_RE.sub("", s)
    s = html.unescape(s)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.splitlines()]
    return "\n".join(ln for ln in lines if ln).strip()


def _detect_platform(discussion_url: str, source_url: str = "") -> str:
    combo = f"{discussion_url} {source_url}".lower()
    if "news.ycombinator.com" in combo or "hn.algolia.com" in combo:
        return "hacker_news"
    if "lobste.rs" in combo:
        return "lobsters"
    if "v2ex.com" in combo:
        return "v2ex"
    return "unknown"


def _extract_hn_story_id(discussion_url: str) -> str | None:
    m = _HN_ITEM_RE.search(discussion_url or "")
    return m.group(1) if m else None


def _extract_lobsters_id(discussion_url: str) -> str | None:
    m = _LOBSTERS_STORY_RE.search(discussion_url or "")
    return m.group(1) if m else None


def _sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _resolve_post_comment_permission(db, post_row) -> dict:
    pid = int(post_row["id"])
    disc_url = str(post_row["discussion_url"] or "").strip()
    entries = db.execute(
        """SELECT e.source_id, e.source_name, e.source, e.discussion_url,
            s.url AS source_url, s.allow_ai, s.comment_policy, s.comment_policy_note
        FROM entries e
        LEFT JOIN sources s ON s.id = e.source_id
        WHERE e.post = ?
        ORDER BY CASE WHEN e.discussion_url IS NOT NULL AND e.discussion_url != '' THEN 0 ELSE 1 END, e.rowid ASC""",
        (pid,),
    ).fetchall()

    chosen_src = None
    chosen_disc = disc_url
    for e in entries:
        if e["discussion_url"] and not chosen_disc:
            chosen_disc = str(e["discussion_url"])
        if e["source_id"] is not None:
            if e["discussion_url"] or chosen_src is None:
                chosen_src = e
                if e["discussion_url"]:
                    chosen_disc = str(e["discussion_url"])
                    break

    if chosen_src is None and post_row["source"]:
        srow = db.execute(
            "SELECT id AS source_id, name AS source_name, url AS source_url, allow_ai, comment_policy, comment_policy_note FROM sources WHERE name=? LIMIT 1",
            (post_row["source"],),
        ).fetchone()
        if srow is not None:
            chosen_src = srow

    source_url = str(chosen_src["source_url"] or "") if chosen_src is not None else ""
    source_name = (
        str(chosen_src["source_name"] or chosen_src["source"] or post_row["source"] or "")
        if chosen_src is not None
        else str(post_row["source"] or "")
    )
    platform = _detect_platform(chosen_disc, source_url)
    if chosen_src is not None:
        policy = str(chosen_src["comment_policy"] or "none")
        note = str(chosen_src["comment_policy_note"] or "")
        allow_ai = bool(chosen_src["allow_ai"])
    else:
        policy = "none"
        note = "未找到来源授权记录，仅保留原讨论入口"
        allow_ai = False
    if policy not in VALID_COMMENT_POLICIES:
        policy = "none"

    signal_mode = "platform_hot" if platform == "lobsters" else "local_selected"
    return {
        "policy": policy,
        "policy_note": note,
        "allow_ai": allow_ai,
        "can_ai": policy == "read_and_ai" and allow_ai,
        "source_name": source_name,
        "source_url": source_url,
        "platform": platform,
        "discussion_url": chosen_disc,
        "signal_mode": signal_mode,
        "reliable_likes": platform == "lobsters",
    }


def revoke_source_comments(db, source_id: int, source_name: str, ts: int) -> int:
    """Purge cached comments immediately when a source's comment authorization is revoked."""
    post_rows = db.execute(
        """SELECT DISTINCT post AS pid FROM entries WHERE source_id=?
        UNION
        SELECT id AS pid FROM posts WHERE source=?""",
        (source_id, source_name),
    ).fetchall()
    pids = [int(r["pid"]) for r in post_rows if r["pid"] is not None]
    if not pids:
        return 0
    ph = ",".join("?" for _ in pids)
    cur = db.execute(f"DELETE FROM post_comments WHERE post_id IN ({ph})", pids)
    db.execute(
        f"""UPDATE post_comment_sync
        SET status='revoked', policy='none', displayed_count=0,
            policy_note='评论授权已撤回，已清理本地缓存并回退原讨论链接',
            fetched_at=?
        WHERE post_id IN ({ph})""",
        [ts, *pids],
    )
    return int(cur.rowcount)


def select_representative_comments(raw_comments: list[dict], *, signal_mode: str) -> list[dict]:
    """Select 3-5 representative comments (or all if fewer) with honest signal attribution."""
    cleaned: list[dict] = []
    seen_ext: set[str] = set()
    for c in raw_comments:
        ext_id = str(c.get("external_id") or "").strip()
        body = str(c.get("body") or "").strip()
        author = str(c.get("author") or "").strip()
        url = str(c.get("url") or "").strip()
        if not ext_id or ext_id in seen_ext or not body or not author or not url:
            continue
        if body.lower() in ("[deleted]", "[dead]", "[flagged]", "[removed]"):
            continue
        if len(body) < 12:
            continue
        seen_ext.add(ext_id)
        item = dict(c)
        item["body"] = body[:1200]
        cleaned.append(item)

    if not cleaned:
        return []

    if len(cleaned) <= MAX_DISPLAY_COMMENTS:
        out = []
        for c in cleaned:
            row = dict(c)
            row["signal_kind"] = signal_mode if (signal_mode == "platform_hot" and row.get("likes") is not None) else "local_selected"
            row["selection_reason"] = (
                "原站热门（按公开赞数）" if row["signal_kind"] == "platform_hot" else "本地选取（样本较少，按实展示）"
            )
            out.append(row)
        return out

    if signal_mode == "platform_hot" and any(c.get("likes") is not None for c in cleaned):
        ranked = sorted(
            cleaned,
            key=lambda x: (int(x["likes"]) if x.get("likes") is not None else -10**9, len(x["body"])),
            reverse=True,
        )
        picked = list(ranked[:MAX_DISPLAY_COMMENTS])
        if not any(_DISSENT_RE.search(c["body"]) for c in picked):
            dissent = next((c for c in ranked[MAX_DISPLAY_COMMENTS:15] if _DISSENT_RE.search(c["body"])), None)
            if dissent is not None:
                picked[-1] = dissent
        out = []
        for c in picked:
            row = dict(c)
            row["signal_kind"] = "platform_hot" if row.get("likes") is not None else "local_selected"
            row["selection_reason"] = (
                "原站热门（保留不同观点）" if _DISSENT_RE.search(c["body"]) else "原站热门（按公开赞数）"
            )
            out.append(row)
        return out

    # Local representative selection: balance substantive clarity, sub-reply depth, and viewpoint diversity.
    def _score(c: dict) -> tuple[int, int]:
        blen = len(c["body"])
        len_pts = 3 if 60 <= blen <= 900 else (2 if blen >= 30 else 1)
        sub_pts = min(4, int(c.get("child_count") or 0))
        dissent_pts = 1 if _DISSENT_RE.search(c["body"]) else 0
        return (len_pts + sub_pts + dissent_pts, min(blen, 600))

    ranked = sorted(cleaned, key=_score, reverse=True)
    picked = list(ranked[:MAX_DISPLAY_COMMENTS])
    if not any(_DISSENT_RE.search(c["body"]) for c in picked):
        dissent = next((c for c in ranked[MAX_DISPLAY_COMMENTS:] if _DISSENT_RE.search(c["body"])), None)
        if dissent is not None:
            picked[-1] = dissent
    out = []
    for c in picked:
        row = dict(c)
        row["signal_kind"] = "local_selected"
        if _DISSENT_RE.search(c["body"]):
            row["selection_reason"] = "本地选取（呈现不同意见）"
        elif int(c.get("child_count") or 0) > 0:
            row["selection_reason"] = "本地选取（引发后续讨论）"
        else:
            row["selection_reason"] = "本地选取（信息密度较高）"
        out.append(row)
    return out


def _fetch_hn_comments(story_id: str, fetch, source_name: str) -> list[dict]:
    url = f"https://hn.algolia.com/api/v1/items/{story_id}"
    resp = fetch(url, headers={"Accept": "application/json"})
    if resp.status != 200:
        raise FetchError(resp.status, f"HN 评论接口返回 HTTP {resp.status}")
    payload = json.loads(resp.body.decode("utf-8"))
    children = payload.get("children") if isinstance(payload, dict) else []
    out: list[dict] = []
    for ch in children or []:
        if not isinstance(ch, dict):
            continue
        cid = str(ch.get("id") or "").strip()
        text = _strip_html(str(ch.get("text") or ""))
        author = str(ch.get("author") or "").strip()
        if not cid or not text or not author:
            continue
        raw_pts = ch.get("points")
        likes = int(raw_pts) if isinstance(raw_pts, int) and not isinstance(raw_pts, bool) else None
        sub = ch.get("children")
        child_count = len(sub) if isinstance(sub, list) else 0
        pub = ch.get("created_at_i")
        published = int(pub) if isinstance(pub, (int, float)) and not isinstance(pub, bool) else None
        out.append(
            {
                "external_id": cid,
                "source_platform": "hacker_news",
                "source_name": source_name or "Hacker News",
                "author": author,
                "body": text,
                "url": f"https://news.ycombinator.com/item?id={cid}",
                "published": published,
                "likes": likes,  # HN Algolia returns null -> stays None (hidden in UI)
                "child_count": child_count,
            }
        )
    return out


def _fetch_lobsters_comments(story_id: str, fetch, source_name: str) -> list[dict]:
    url = f"https://lobste.rs/s/{story_id}.json"
    resp = fetch(url, headers={"Accept": "application/json"})
    if resp.status != 200:
        raise FetchError(resp.status, f"Lobsters 评论接口返回 HTTP {resp.status}")
    payload = json.loads(resp.body.decode("utf-8"))
    comments = payload.get("comments") if isinstance(payload, dict) else []
    out: list[dict] = []
    for c in comments or []:
        if not isinstance(c, dict):
            continue
        if c.get("is_deleted") or c.get("is_moderated"):
            continue
        cid = str(c.get("short_id") or "").strip()
        raw_body = str(c.get("comment_plain") or c.get("comment") or "")
        text = raw_body.strip() if c.get("comment_plain") else _strip_html(raw_body)
        sub_user = c.get("commenting_user")
        if isinstance(sub_user, dict):
            author = str(sub_user.get("username") or "").strip()
        else:
            author = str(sub_user or "").strip()
        if not cid or not text or not author:
            continue
        c_url = str(c.get("url") or f"https://lobste.rs/c/{cid}").strip()
        raw_score = c.get("score")
        likes = int(raw_score) if isinstance(raw_score, int) and not isinstance(raw_score, bool) else None
        out.append(
            {
                "external_id": cid,
                "source_platform": "lobsters",
                "source_name": source_name or "Lobsters",
                "author": author,
                "body": text,
                "url": c_url,
                "published": None,
                "likes": likes,
                "child_count": 0,
            }
        )
    return out


def _comments_hash(comment_rows: list) -> str:
    payload = [
        {"id": str(r["external_id"]), "body": str(r["body"])}
        for r in comment_rows
    ]
    return _sha16(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def _format_comment_row(row, translations: dict[str, str] | None = None) -> dict:
    ext = str(row["external_id"])
    return {
        "id": int(row["id"]),
        "external_id": ext,
        "source_platform": str(row["source_platform"]),
        "source_name": str(row["source_name"]),
        "author": str(row["author"]),
        "body": str(row["body"]),
        "translated_body": (translations or {}).get(ext),
        "url": str(row["url"]),
        "published": row["published"],
        "likes": row["likes"],
        "signal_kind": str(row["signal_kind"]),
        "selection_reason": str(row["selection_reason"]),
    }


def _load_cached_translations(db, post_id: int, chash: str) -> dict[str, str]:
    row = db.execute(
        """SELECT result_json FROM ai_results
        WHERE post_id=? AND task_type='comment_translate' AND content_hash=? AND rule_version=? AND status='ready'
        ORDER BY id DESC LIMIT 1""",
        (post_id, chash, COMMENT_TRANSLATE_RULE_VERSION),
    ).fetchone()
    if not row or not row["result_json"]:
        return {}
    parsed = ai_reading._safe_parse_json(row["result_json"]) or {}
    items = parsed.get("translations")
    if not isinstance(items, dict):
        return {}
    return {str(k): str(v) for k, v in items.items() if str(v).strip()}


def _load_cached_overview(db, post_id: int, chash: str) -> dict | None:
    row = db.execute(
        """SELECT * FROM ai_results
        WHERE post_id=? AND task_type='discussion_overview' AND content_hash=? AND rule_version=? AND status='ready'
        ORDER BY id DESC LIMIT 1""",
        (post_id, chash, DISCUSSION_OVERVIEW_RULE_VERSION),
    ).fetchone()
    if not row or not row["result_json"]:
        return None
    parsed = ai_reading._safe_parse_json(row["result_json"]) or {}
    return _format_overview(row, parsed, cached=True)


def _format_overview(row, parsed: dict, *, cached: bool) -> dict:
    viewpoints = parsed.get("viewpoints") if isinstance(parsed.get("viewpoints"), list) else []
    cleaned_vp = []
    for vp in viewpoints[:6]:
        if isinstance(vp, dict) and str(vp.get("point") or "").strip():
            cleaned_vp.append(
                {
                    "stance": str(vp.get("stance") or "neutral").strip(),
                    "point": str(vp["point"]).strip(),
                }
            )
    return {
        "result_id": int(row["id"]) if row is not None else None,
        "summary": str(parsed.get("summary") or (row["result_text"] if row is not None else "") or ""),
        "sample_count": int(parsed.get("sample_count") or 0),
        "sufficient_sample": bool(parsed.get("sufficient_sample", False)),
        "has_dissent": bool(parsed.get("has_dissent", False)),
        "viewpoints": cleaned_vp,
        "notice": str(parsed.get("notice") or ""),
        "provider_name": str(row["provider_name"] or "") if row is not None else "local",
        "model_id": str(row["model_id"] or "") if row is not None else "local-rule",
        "rule_version": DISCUSSION_OVERVIEW_RULE_VERSION,
        "cached": bool(cached),
        "created_at": int(row["created_at"]) if row is not None else 0,
    }


def _fetch_and_store_comments(directory, post_id: int, perm: dict, fetch, now_ts: int) -> tuple[str, str]:
    platform = perm["platform"]
    disc_url = perm["discussion_url"]
    if platform == "hacker_news":
        sid = _extract_hn_story_id(disc_url)
        if not sid:
            return "empty", "无法识别 HN 讨论 ID"
        raw = _fetch_hn_comments(sid, fetch, perm["source_name"])
    elif platform == "lobsters":
        sid = _extract_lobsters_id(disc_url)
        if not sid:
            return "empty", "无法识别 Lobsters 讨论 ID"
        raw = _fetch_lobsters_comments(sid, fetch, perm["source_name"])
    else:
        return "unauthorized", "该来源暂未支持免密评论抓取"

    selected = select_representative_comments(raw, signal_mode=perm["signal_mode"])
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM post_comments WHERE post_id=?", (post_id,))
        for c in selected:
            db.execute(
                """INSERT OR REPLACE INTO post_comments(
                    post_id, source_platform, source_name, external_id, author, body,
                    url, published, likes, signal_kind, selection_reason, fetched_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    post_id,
                    c["source_platform"],
                    c["source_name"],
                    c["external_id"],
                    c["author"],
                    c["body"],
                    c["url"],
                    c.get("published"),
                    c.get("likes"),
                    c["signal_kind"],
                    c["selection_reason"],
                    now_ts,
                ),
            )
        status = "ready" if selected else "empty"
        db.execute(
            """INSERT OR REPLACE INTO post_comment_sync(
                post_id, status, policy, policy_note, source_platform, discussion_url,
                total_sampled, displayed_count, signal_mode, error_message, fetched_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (
                post_id,
                status,
                perm["policy"],
                perm["policy_note"],
                platform,
                disc_url,
                len(raw),
                len(selected),
                perm["signal_mode"],
                "",
                now_ts,
            ),
        )
    return status, ""


def get_comments_for_post(
    directory,
    post_id: int,
    *,
    fetch=None,
    refresh: bool = False,
    now=time,
) -> dict:
    from .ai import _get_settings

    ts = int(now())
    with database(directory) as db:
        prow = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        if not prow:
            raise HTTPException(404, "找不到文章")
        perm = _resolve_post_comment_permission(db, prow)
        sync_row = db.execute("SELECT * FROM post_comment_sync WHERE post_id=?", (post_id,)).fetchone()
        ai_enabled = bool(_get_settings(db)["enabled"])

        # Live authorization enforcement: if revoked or unauthorized, clear cached comments immediately.
        if perm["policy"] == "none":
            had_cache = db.execute("SELECT 1 FROM post_comments WHERE post_id=? LIMIT 1", (post_id,)).fetchone() is not None
            was_synced = sync_row is not None and sync_row["status"] in ("ready", "revoked")
            if had_cache:
                db.execute("DELETE FROM post_comments WHERE post_id=?", (post_id,))
            status = "revoked" if (was_synced or had_cache) else "unauthorized"
            if was_synced or had_cache:
                db.execute(
                    """INSERT OR REPLACE INTO post_comment_sync(
                        post_id, status, policy, policy_note, source_platform, discussion_url,
                        total_sampled, displayed_count, signal_mode, error_message, fetched_at
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        post_id,
                        status,
                        "none",
                        perm["policy_note"],
                        perm["platform"],
                        perm["discussion_url"],
                        0,
                        0,
                        "none",
                        "",
                        ts,
                    ),
                )
            return {
                "post_id": post_id,
                "status": status,
                "policy": "none",
                "policy_note": perm["policy_note"],
                "can_ai": False,
                "ai_enabled": ai_enabled,
                "source_platform": perm["platform"],
                "source_name": perm["source_name"],
                "discussion_url": perm["discussion_url"],
                "signal_mode": "none",
                "reliable_likes": False,
                "total_sampled": 0,
                "displayed_count": 0,
                "error_message": "",
                "comments": [],
                "overview": None,
                "fetched_at": int(sync_row["fetched_at"]) if sync_row else None,
            }

    should_fetch = fetch is not None and (refresh or sync_row is None)
    if should_fetch:
        try:
            _fetch_and_store_comments(directory, post_id, perm, fetch, ts)
        except (FetchError, TimeoutError, OSError, ValueError, KeyError) as exc:
            err_msg = str(getattr(exc, "detail", None) or exc or "获取评论失败")[:200]
            with database(directory) as db:
                db.execute(
                    """INSERT OR REPLACE INTO post_comment_sync(
                        post_id, status, policy, policy_note, source_platform, discussion_url,
                        total_sampled, displayed_count, signal_mode, error_message, fetched_at
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        post_id,
                        "failed",
                        perm["policy"],
                        perm["policy_note"],
                        perm["platform"],
                        perm["discussion_url"],
                        0,
                        0,
                        perm["signal_mode"],
                        err_msg,
                        ts,
                    ),
                )

    with database(directory) as db:
        sync_row = db.execute("SELECT * FROM post_comment_sync WHERE post_id=?", (post_id,)).fetchone()
        rows = db.execute(
            "SELECT * FROM post_comments WHERE post_id=? ORDER BY id ASC", (post_id,)
        ).fetchall()
        chash = _comments_hash(rows) if rows else ""
        # Strictly withhold AI outputs for read_only sources.
        translations = _load_cached_translations(db, post_id, chash) if (perm["policy"] == "read_and_ai" and rows) else {}
        overview = _load_cached_overview(db, post_id, chash) if (perm["policy"] == "read_and_ai" and rows) else None
        comments = [_format_comment_row(r, translations) for r in rows]
        status = str(sync_row["status"]) if sync_row else ("ready" if comments else "empty")
        return {
            "post_id": post_id,
            "status": status,
            "policy": perm["policy"],
            "policy_note": perm["policy_note"],
            "can_ai": perm["can_ai"],
            "ai_enabled": ai_enabled,
            "source_platform": perm["platform"],
            "source_name": perm["source_name"],
            "discussion_url": perm["discussion_url"],
            "signal_mode": perm["signal_mode"],
            "reliable_likes": perm["reliable_likes"],
            "total_sampled": int(sync_row["total_sampled"]) if sync_row else len(comments),
            "displayed_count": len(comments),
            "error_message": str(sync_row["error_message"] or "") if sync_row else "",
            "comments": comments,
            "overview": overview,
            "fetched_at": int(sync_row["fetched_at"]) if sync_row else None,
        }


def run_comment_translate(
    directory,
    post_id: int,
    *,
    force: bool = False,
    transport,
    master_key: bytes | None,
    now=time,
) -> dict:
    from .ai import _get_settings

    with database(directory) as db:
        prow = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        if not prow:
            raise HTTPException(404, "找不到文章")
        perm = _resolve_post_comment_permission(db, prow)
        if perm["policy"] != "read_and_ai":
            raise HTTPException(403, "该评论来源仅允许阅读或未授权，禁止发送至第三方 AI")
        if not perm["allow_ai"]:
            raise HTTPException(403, "该来源已关闭 AI 处理，仅展示原评论")
        rows = db.execute(
            "SELECT * FROM post_comments WHERE post_id=? ORDER BY id ASC", (post_id,)
        ).fetchall()
        if not rows:
            raise HTTPException(400, "暂无可翻译的已获取评论")
        chash = _comments_hash(rows)
        if not force:
            cached = _load_cached_translations(db, post_id, chash)
            if cached:
                return {
                    "post_id": post_id,
                    "cached": True,
                    "translations": cached,
                    "comments": [_format_comment_row(r, cached) for r in rows],
                }
        settings = _get_settings(db)
        if not bool(settings["enabled"]):
            raise HTTPException(409, "AI 功能已关闭，当前展示原评论")

    foreign_rows = [r for r in rows if ai_reading.is_foreign_text(str(r["body"]))]
    if not foreign_rows:
        return {
            "post_id": post_id,
            "cached": True,
            "translations": {},
            "comments": [_format_comment_row(r) for r in rows],
        }

    items_payload = [{"id": str(r["external_id"]), "text": str(r["body"])[:800]} for r in foreign_rows]
    user_content = json.dumps({"comments": items_payload}, ensure_ascii=False)
    messages = [
        {
            "role": "system",
            "content": (
                "Translate each public forum comment into concise, faithful Simplified Chinese. "
                "Preserve skepticism, dissent, names, and numbers accurately. "
                'Return JSON only: {"translations": {"<id>": "<zh>"}}.'
            ),
        },
        {"role": "user", "content": user_content},
    ]
    try:
        res, settled, meta = ai_runtime.execute_routed_call(
            directory,
            task_type="comment_translate",
            post_id=post_id,
            messages=messages,
            max_tokens=900,
            est_input_tokens=ai_reading._estimate_input_tokens(user_content),
            transport=transport,
            master_key=master_key,
            now=now,
            temperature=0.2,
        )
    except ai_providers.ProviderError as err:
        raise HTTPException(err.http_status or 502, err.message) from err

    parsed = ai_reading._safe_parse_json(res.text) or {}
    raw_map = parsed.get("translations")
    if isinstance(raw_map, dict):
        tr_map = {str(k): str(v).strip() for k, v in raw_map.items() if str(v).strip()}
    else:
        tr_map = {str(foreign_rows[0]["external_id"]): res.text.strip()}

    ts = int(now())
    result_json = json.dumps({"translations": tr_map}, ensure_ascii=False)
    with database(directory) as db:
        db.execute(
            """INSERT INTO ai_results(
                post_id, task_type, target_lang, content_hash, rule_version,
                source_text, result_text, result_json, status,
                total_segments, completed_segments, input_basis,
                provider_name, model_id, ledger_id, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,'ready',1,1,'comments',?,?,?,?,?)""",
            (
                post_id,
                "comment_translate",
                "zh-Hans",
                chash,
                COMMENT_TRANSLATE_RULE_VERSION,
                f"{len(foreign_rows)} comments",
                f"已翻译 {len(tr_map)} 条评论",
                result_json,
                meta["provider_name"],
                meta["model_id"],
                settled["id"],
                ts,
                ts,
            ),
        )
    return {
        "post_id": post_id,
        "cached": False,
        "provider_name": meta["provider_name"],
        "model_id": meta["model_id"],
        "translations": tr_map,
        "comments": [_format_comment_row(r, tr_map) for r in rows],
    }


def run_discussion_overview(
    directory,
    post_id: int,
    *,
    force: bool = False,
    transport,
    master_key: bytes | None,
    now=time,
) -> dict:
    from .ai import _get_settings

    with database(directory) as db:
        prow = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        if not prow:
            raise HTTPException(404, "找不到文章")
        perm = _resolve_post_comment_permission(db, prow)
        if perm["policy"] != "read_and_ai":
            raise HTTPException(403, "该评论来源仅允许阅读或未授权，禁止发送至第三方 AI")
        if not perm["allow_ai"]:
            raise HTTPException(403, "该来源已关闭 AI 处理，仅展示原评论")
        rows = db.execute(
            "SELECT * FROM post_comments WHERE post_id=? ORDER BY id ASC", (post_id,)
        ).fetchall()
        sample_count = len(rows)
        if sample_count == 0:
            raise HTTPException(400, "暂无可总结的评论")
        chash = _comments_hash(rows)
        if not force:
            cached = _load_cached_overview(db, post_id, chash)
            if cached is not None:
                return cached

        # Insufficient sample (< 2 comments): zero AI calls, never infer site-wide consensus.
        if sample_count < 2:
            notice = f"当前仅采样到 {sample_count} 条评论，样本不足，不推断全站多数意见，请直接阅读原评论。"
            parsed = {
                "summary": notice,
                "sample_count": sample_count,
                "sufficient_sample": False,
                "has_dissent": False,
                "viewpoints": [],
                "notice": notice,
            }
            return _format_overview(None, parsed, cached=False)

        settings = _get_settings(db)
        if not bool(settings["enabled"]):
            raise HTTPException(409, "AI 功能已关闭，当前展示原评论")

    public_comments = [
        {"author": str(r["author"]), "text": str(r["body"])[:600]}
        for r in rows
    ]
    user_content = json.dumps(
        {"sample_count": sample_count, "comments": public_comments},
        ensure_ascii=False,
    )
    messages = [
        {
            "role": "system",
            "content": (
                "Summarize the sampled public comments in Simplified Chinese. "
                f"Explicitly mention the sample size ({sample_count} 条) and NEVER claim it represents the whole site majority. "
                "Preserve disagreements and opposing viewpoints. Return JSON only: "
                '{"summary": "...", "has_dissent": true|false, '
                '"viewpoints": [{"stance": "support"|"dissent"|"question"|"neutral", "point": "..."}]}.'
            ),
        },
        {"role": "user", "content": user_content},
    ]
    try:
        res, settled, meta = ai_runtime.execute_routed_call(
            directory,
            task_type="discussion_overview",
            post_id=post_id,
            messages=messages,
            max_tokens=560,
            est_input_tokens=ai_reading._estimate_input_tokens(user_content),
            transport=transport,
            master_key=master_key,
            now=now,
            temperature=0.2,
        )
    except ai_providers.ProviderError as err:
        raise HTTPException(err.http_status or 502, err.message) from err

    parsed = ai_reading._safe_parse_json(res.text) or {}
    summary = str(parsed.get("summary") or res.text.strip()).strip()
    if f"{sample_count}" not in summary:
        summary = f"基于 {sample_count} 条采样评论：{summary}"
    viewpoints = parsed.get("viewpoints") if isinstance(parsed.get("viewpoints"), list) else []
    has_dissent = bool(
        parsed.get("has_dissent")
        or any(isinstance(v, dict) and v.get("stance") in ("dissent", "question") for v in viewpoints)
    )
    sufficient = sample_count >= 3
    notice = (
        f"仅基于 {sample_count} 条采样评论，不代表全站多数意见。"
        if sufficient
        else f"当前仅采样到 {sample_count} 条评论，样本偏少，不推断全站多数意见。"
    )
    store_obj = {
        "summary": summary,
        "sample_count": sample_count,
        "sufficient_sample": sufficient,
        "has_dissent": has_dissent,
        "viewpoints": viewpoints,
        "notice": notice,
    }
    ts = int(now())
    with database(directory) as db:
        cur = db.execute(
            """INSERT INTO ai_results(
                post_id, task_type, target_lang, content_hash, rule_version,
                source_text, result_text, result_json, status,
                total_segments, completed_segments, input_basis,
                provider_name, model_id, ledger_id, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,'ready',1,1,'comments',?,?,?,?,?)""",
            (
                post_id,
                "discussion_overview",
                "zh-Hans",
                chash,
                DISCUSSION_OVERVIEW_RULE_VERSION,
                f"{sample_count} comments",
                summary,
                json.dumps(store_obj, ensure_ascii=False),
                meta["provider_name"],
                meta["model_id"],
                settled["id"],
                ts,
                ts,
            ),
        )
        row = db.execute("SELECT * FROM ai_results WHERE id=?", (cur.lastrowid,)).fetchone()
    return _format_overview(row, store_obj, cached=False)


class CommentActionPayload(BaseModel):
    force: bool = False


def register_comments(routes, directory, *, now=time, fetch=None, transport, current_master_key):
    @routes.get("/v1/comments/policies")
    def list_comment_policies():
        return {"policies": list(COMMENT_SOURCE_POLICIES.values())}

    @routes.get("/v1/posts/{post_id}/comments")
    def get_post_comments(post_id: int, fetch_remote: int = 0):
        return get_comments_for_post(
            directory,
            post_id,
            fetch=fetch if fetch_remote else None,
            refresh=bool(fetch_remote),
            now=now,
        )

    @routes.post("/v1/posts/{post_id}/comments/refresh")
    def refresh_post_comments(post_id: int):
        return get_comments_for_post(directory, post_id, fetch=fetch, refresh=True, now=now)

    @routes.post("/v1/posts/{post_id}/ai/comments-translate")
    def post_translate_comments(post_id: int, payload: CommentActionPayload | None = None):
        opts = payload or CommentActionPayload()
        return run_comment_translate(
            directory,
            post_id,
            force=opts.force,
            transport=transport,
            master_key=current_master_key(),
            now=now,
        )

    @routes.post("/v1/posts/{post_id}/ai/discussion-overview")
    def post_discussion_overview(post_id: int, payload: CommentActionPayload | None = None):
        opts = payload or CommentActionPayload()
        return run_discussion_overview(
            directory,
            post_id,
            force=opts.force,
            transport=transport,
            master_key=current_master_key(),
            now=now,
        )
