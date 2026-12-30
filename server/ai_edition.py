"""M10 Daily Edition (Edition A): explainable selection, Beijing-time schedule, 30-day archive, and safe supplement."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from time import time

from fastapi import HTTPException
from pydantic import BaseModel

from . import ai_events, ai_providers, ai_reading, ai_runtime, ai_scoring, library, source
from .storage import database

TZ_CN = timezone(timedelta(hours=8))
EDITION_RULE_VERSION = "edition_v1"
ARCHIVE_MAX_DAYS = 30
MAX_EDITION_ITEMS = 10
MAX_PER_SOURCE = 2
MAX_PER_TOPIC = 3
MAX_PER_EVENT = 1
MIN_QUALITY_SCORE = 50
WINDOW_PRIMARY_SEC = 24 * 3600
WINDOW_RELAXED_SEC = 48 * 3600
ARCHIVED_NOTICE = "原文已按保留策略清理，可前往原站查看"
WEEKDAY_LABELS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")

SCHEDULE_PREPARE_MIN = 6 * 60 + 30  # 06:30
SCHEDULE_CURATE_MIN = 6 * 60 + 45   # 06:45
SCHEDULE_PUBLISH_MIN = 7 * 60       # 07:00
BACKFILL_GRACE_MIN = 7 * 60 + 5     # >= 07:05 counts as backfilled today

_DATE_KEY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_WORD_RE = re.compile(r"[A-Za-z0-9]+")


def _beijing_dt(now_ts: float) -> datetime:
    return datetime.fromtimestamp(int(now_ts), tz=TZ_CN)


def _date_key_of(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d")


def beijing_date_key(ts: float | None = None) -> str:
    return _date_key_of(_beijing_dt(time() if ts is None else ts))


def _beijing_hm(dt: datetime) -> int:
    return dt.hour * 60 + dt.minute


def _beijing_time_str(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def _parse_date_key(raw: str) -> date:
    s = (raw or "").strip()
    if not _DATE_KEY_RE.match(s):
        raise HTTPException(400, "日期格式无效，应为 YYYY-MM-DD")
    try:
        return date.fromisoformat(s)
    except ValueError as exc:
        raise HTTPException(400, "日期格式无效，应为 YYYY-MM-DD") from exc


def _date_labels(date_key: str) -> tuple[str, str]:
    d = date.fromisoformat(date_key)
    return f"{d.month} 月 {d.day} 日", WEEKDAY_LABELS[d.weekday()]


def _archive_min_date_key(dt: datetime, days: int = ARCHIVE_MAX_DAYS) -> str:
    return (dt.date() - timedelta(days=max(1, int(days)) - 1)).strftime("%Y-%m-%d")


def _eff_time(row) -> int:
    pub = row["published"]
    if pub is not None:
        return int(pub)
    col = row["collected"]
    return int(col) if col is not None else 0


def _estimate_reading_minutes(post_row) -> int:
    text = ai_reading._effective_body_text(post_row)
    if not text:
        text = str(post_row["title"] or "")
    cjk_count = len(_CJK_RE.findall(text))
    word_count = len(_WORD_RE.findall(text))
    raw = cjk_count / 350.0 + word_count / 200.0
    return max(1, min(60, int(round(raw)) if raw >= 1.0 else 1))


def _present_image(post_id: int, raw_image: str | None) -> str | None:
    if not raw_image:
        return None
    if isinstance(raw_image, str) and raw_image.startswith(("http://", "https://")):
        return f"/v1/posts/{post_id}/media/cover"
    return str(raw_image)


def _clean_local_reason(post_row, score_info: dict) -> str:
    src = str(post_row["source"] or "").strip() or "收录来源"
    topic = str(post_row["topic"] or "").strip() or "精选"
    raw_reason = str(score_info.get("reason") or "").strip().rstrip("。.")
    score = score_info.get("total_score")
    score_suffix = f"（评分 {score}）" if score is not None else ""
    if raw_reason and raw_reason not in ("通过本地初筛", "综合多维度评估生成"):
        return f"来自 {src}（{topic}），{raw_reason}{score_suffix}。"[:96]
    return f"来自 {src} 的「{topic}」内容，通过本地质量筛选且信息清晰{score_suffix}。"[:96]


def _get_score_for_post(db, post_row) -> dict:
    """Return existing post_scores metadata or compute local rule score without any outbound AI."""
    pid = int(post_row["id"])
    srow = db.execute("SELECT * FROM post_scores WHERE post_id=?", (pid,)).fetchone()
    if srow is not None:
        try:
            tags = json.loads(srow["tags_json"] or "[]")
            if not isinstance(tags, list):
                tags = []
        except ValueError:
            tags = []
        return {
            "screen_status": str(srow["screen_status"] or "candidate"),
            "screen_reason": str(srow["screen_reason"] or ""),
            "is_candidate": bool(srow["is_candidate"]),
            "total_score": int(srow["total_score"]) if srow["total_score"] is not None else None,
            "tier": str(srow["tier"] or ai_scoring.tier_for_score(srow["total_score"])),
            "tags": [str(t) for t in tags if str(t).strip()][:2],
            "reason": str(srow["reason"] or ""),
        }
    screen = ai_scoring.screen_post_locally(db, post_row)
    local = ai_scoring.score_post_locally(db, post_row, screen)
    return {
        "screen_status": local["screen_status"],
        "screen_reason": local["screen_reason"],
        "is_candidate": bool(local["is_candidate"]),
        "total_score": local["total_score"],
        "tier": local["tier"],
        "tags": list(local["tags"]),
        "reason": local["reason"],
    }


def _latest_ready_title_translation(db, post_id: int) -> str | None:
    row = db.execute(
        """SELECT result_text FROM ai_results
        WHERE post_id=? AND task_type='title_translate' AND status='ready'
        ORDER BY id DESC LIMIT 1""",
        (post_id,),
    ).fetchone()
    if row and str(row["result_text"] or "").strip():
        return str(row["result_text"]).strip()
    return None


def _build_empty_reason(window_hours: int, candidate_count: int, excluded_counts: dict[str, int]) -> str:
    if candidate_count == 0:
        return f"最近 {window_hours} 小时内暂无新收录文章，今日未生成精选条目。"
    parts: list[str] = []
    if excluded_counts["already_published"] > 0:
        parts.append(f"{excluded_counts['already_published']} 篇已在往期入选")
    if excluded_counts["hidden_topic"] > 0:
        parts.append(f"{excluded_counts['hidden_topic']} 篇属于已屏蔽频道")
    if excluded_counts["below_quality"] > 0:
        parts.append(f"{excluded_counts['below_quality']} 篇未达质量门槛或信息不足")
    if excluded_counts["same_event"] > 0:
        parts.append(f"{excluded_counts['same_event']} 篇属同事件重复报道")
    detail = f"（{'、'.join(parts)}）" if parts else ""
    return f"最近 {window_hours} 小时共评估 {candidate_count} 篇候选，均未满足入选条件{detail}，不为凑数降低质量。"


def select_candidates_for_edition(db, *, date_key: str, now_ts: int) -> dict:
    """Card 44: Explainable deterministic selection preferring 24h, relaxing to 48h only if <10 qualify."""
    cutoff_24h = now_ts - WINDOW_PRIMARY_SEC
    cutoff_48h = now_ts - WINDOW_RELAXED_SEC

    rows_all = db.execute(
        """SELECT * FROM posts
        WHERE coalesce(published, collected, 0) >= ?
        ORDER BY coalesce(published, collected, 0) DESC, id DESC""",
        (cutoff_48h,),
    ).fetchall()

    rows_24h = [r for r in rows_all if _eff_time(r) >= cutoff_24h]
    rows_48h = [r for r in rows_all if cutoff_48h <= _eff_time(r) < cutoff_24h]

    already_published_ids = {
        int(r["original_post_id"])
        for r in db.execute(
            """SELECT i.original_post_id
            FROM daily_edition_items i
            JOIN daily_editions e ON e.id = i.edition_id
            WHERE e.status = 'published' AND e.date_key != ?""",
            (date_key,),
        ).fetchall()
    }
    hidden_topics = set(library.hidden_topics_list(db))

    # Map post_id -> event cluster_id for active multi-member clusters
    cluster_rows = db.execute(
        """SELECT m.post_id, m.cluster_id,
            (SELECT count(*) FROM event_cluster_members m2 WHERE m2.cluster_id = m.cluster_id) AS cnt
        FROM event_cluster_members m"""
    ).fetchall()
    pid_to_cluster = {int(r["post_id"]): int(r["cluster_id"]) for r in cluster_rows if int(r["cnt"]) > 1}

    excluded_counts = {
        "already_published": 0,
        "source_cap": 0,
        "topic_cap": 0,
        "same_event": 0,
        "below_quality": 0,
        "hidden_topic": 0,
    }
    source_counts: dict[str, int] = defaultdict(int)
    topic_counts: dict[str, int] = defaultdict(int)
    used_clusters: set[int] = set()
    candidates_log: list[dict] = []
    selected: list[dict] = []

    def _evaluate_window(window_rows: list, window_label: str) -> None:
        qualified: list[tuple[tuple, object, dict]] = []
        for row in window_rows:
            pid = int(row["id"])
            title = str(row["title"] or "").strip()
            src = str(row["source"] or "").strip()
            topic = str(row["topic"] or "").strip()
            score_info = _get_score_for_post(db, row)
            score = score_info["total_score"]
            tier = score_info["tier"]
            screen_status = score_info["screen_status"]

            if pid in already_published_ids:
                excluded_counts["already_published"] += 1
                candidates_log.append(
                    {
                        "post_id": pid,
                        "title": title,
                        "source": src,
                        "topic": topic,
                        "window": window_label,
                        "score": score,
                        "tier": tier,
                        "status": "excluded",
                        "reason": "已在往期每日精选发布，不重复入选",
                    }
                )
                continue

            if topic and topic in hidden_topics:
                excluded_counts["hidden_topic"] += 1
                candidates_log.append(
                    {
                        "post_id": pid,
                        "title": title,
                        "source": src,
                        "topic": topic,
                        "window": window_label,
                        "score": score,
                        "tier": tier,
                        "status": "excluded",
                        "reason": "所属频道已屏蔽",
                    }
                )
                continue

            is_low_quality = (
                screen_status in ("filtered_promo", "duplicate", "reprint", "insufficient_evidence")
                or tier in ("low", "demoted", "insufficient_evidence")
                or score is None
                or int(score) < MIN_QUALITY_SCORE
            )
            if is_low_quality:
                excluded_counts["below_quality"] += 1
                if screen_status in ("filtered_promo", "duplicate", "reprint"):
                    q_reason = score_info["screen_reason"] or "初筛过滤，未达精选标准"
                elif score is None or tier == "insufficient_evidence":
                    q_reason = "正文信息不足，暂未评分"
                else:
                    q_reason = f"评分 {score}（{tier}）低于入选门槛 {MIN_QUALITY_SCORE} 分"
                candidates_log.append(
                    {
                        "post_id": pid,
                        "title": title,
                        "source": src,
                        "topic": topic,
                        "window": window_label,
                        "score": score,
                        "tier": tier,
                        "status": "excluded",
                        "reason": q_reason,
                    }
                )
                continue

            qualified.append(((int(score), _eff_time(row), pid), row, score_info))

        qualified.sort(key=lambda item: item[0], reverse=True)

        for _sort_key, row, score_info in qualified:
            pid = int(row["id"])
            title = str(row["title"] or "").strip()
            src = str(row["source"] or "").strip()
            topic = str(row["topic"] or "").strip()
            src_key = src or "未知来源"
            topic_key = topic or "未分类"
            score = int(score_info["total_score"])
            tier = score_info["tier"]
            cid = pid_to_cluster.get(pid)

            if len(selected) >= MAX_EDITION_ITEMS:
                candidates_log.append(
                    {
                        "post_id": pid,
                        "title": title,
                        "source": src,
                        "topic": topic,
                        "window": window_label,
                        "score": score,
                        "tier": tier,
                        "status": "excluded",
                        "reason": f"已满 {MAX_EDITION_ITEMS} 篇精选上限",
                    }
                )
                continue

            if cid is not None and cid in used_clusters:
                excluded_counts["same_event"] += 1
                candidates_log.append(
                    {
                        "post_id": pid,
                        "title": title,
                        "source": src,
                        "topic": topic,
                        "window": window_label,
                        "score": score,
                        "tier": tier,
                        "status": "excluded",
                        "reason": "同事件仅保留 1 条代表报道",
                    }
                )
                continue

            if source_counts[src_key] >= MAX_PER_SOURCE:
                excluded_counts["source_cap"] += 1
                candidates_log.append(
                    {
                        "post_id": pid,
                        "title": title,
                        "source": src,
                        "topic": topic,
                        "window": window_label,
                        "score": score,
                        "tier": tier,
                        "status": "excluded",
                        "reason": f"同来源「{src_key}」已达最多 {MAX_PER_SOURCE} 篇上限",
                    }
                )
                continue

            if topic_counts[topic_key] >= MAX_PER_TOPIC:
                excluded_counts["topic_cap"] += 1
                candidates_log.append(
                    {
                        "post_id": pid,
                        "title": title,
                        "source": src,
                        "topic": topic,
                        "window": window_label,
                        "score": score,
                        "tier": tier,
                        "status": "excluded",
                        "reason": f"同主题「{topic_key}」已达最多 {MAX_PER_TOPIC} 篇上限",
                    }
                )
                continue

            source_counts[src_key] += 1
            topic_counts[topic_key] += 1
            if cid is not None:
                used_clusters.add(cid)
            allow_ai = ai_reading._check_source_allow_ai(db, row)
            tr_title = _latest_ready_title_translation(db, pid)
            local_reason = _clean_local_reason(row, score_info)
            selected.append(
                {
                    "post_id": pid,
                    "original_post_id": pid,
                    "title": title,
                    "translated_title": tr_title,
                    "source": src,
                    "topic": topic,
                    "link": row["link"],
                    "discussion_url": row["discussion_url"],
                    "image": _present_image(pid, row["image"]),
                    "published": _eff_time(row) or None,
                    "estimated_minutes": _estimate_reading_minutes(row),
                    "reason": local_reason,
                    "reason_source": "local_rule",
                    "score_snapshot": score,
                    "tier_snapshot": tier,
                    "excerpt": ai_reading._clean_short_excerpt(row),
                    "allow_ai": allow_ai,
                    "window": window_label,
                }
            )
            candidates_log.append(
                {
                    "post_id": pid,
                    "title": title,
                    "source": src,
                    "topic": topic,
                    "window": window_label,
                    "score": score,
                    "tier": tier,
                    "status": "selected",
                    "reason": f"入选（{window_label} 窗口，评分 {score}）",
                }
            )

    _evaluate_window(rows_24h, "24h")
    window_hours = 24
    if len(selected) < MAX_EDITION_ITEMS:
        if rows_48h:
            window_hours = 48
            _evaluate_window(rows_48h, "48h")
        elif len(selected) == 0:
            window_hours = 48

    candidate_count = len(candidates_log)
    empty_reason = "" if selected else _build_empty_reason(window_hours, candidate_count, excluded_counts)
    selection_stats = {
        "window_hours": window_hours,
        "candidate_count": candidate_count,
        "selected_count": len(selected),
        "excluded_counts": dict(excluded_counts),
        "source_counts": dict(sorted(source_counts.items())),
        "topic_counts": dict(sorted(topic_counts.items())),
    }
    return {
        "window_hours": window_hours,
        "selected": selected,
        "candidates": candidates_log,
        "selection_stats": selection_stats,
        "empty_reason": empty_reason,
    }


def _generate_reasons_batch(
    directory,
    selected: list[dict],
    *,
    transport,
    master_key: bytes | None,
    now=time,
) -> tuple[str, str, str, str]:
    """Generate one-sentence selection reasons via a single batched AI call (public fields only).

    Mutates `selected` item `reason` and `reason_source` in place when AI succeeds.
    Returns (generation_mode, fallback_note, provider_name, model_id).
    Never holds any DB transaction during outbound network calls.
    """
    from .ai import _get_settings

    if not selected:
        return "local_rule", "", "", ""

    with database(directory) as db:
        settings = _get_settings(db)
        ai_enabled = bool(settings["enabled"])

    if not ai_enabled:
        return "local_rule", "AI 总开关已关闭，使用本地规则生成本期精选", "", ""

    eligible = [item for item in selected if item.get("allow_ai", True)]
    if not eligible:
        return "local_rule", "本期入选来源均未授权 AI 处理，已使用本地规则生成", "", ""

    # Strictly public article fields ONLY — NO personal read history, saves, likes, feedback, or credentials.
    public_items = [
        {
            "post_id": int(item["post_id"]),
            "title": str(item["title"] or ""),
            "source": str(item["source"] or ""),
            "topic": str(item["topic"] or ""),
            "excerpt": str(item.get("excerpt") or "")[:200],
        }
        for item in eligible
    ]
    user_payload = json.dumps({"items": public_items}, ensure_ascii=False)
    messages = [
        {
            "role": "system",
            "content": (
                "Write one concise, concrete Simplified Chinese editorial reason (20-50 chars) "
                "for each selected article explaining why it is worth reading today. "
                "Base reasons ONLY on the provided title, source, topic, and excerpt. "
                'Return JSON only: {"reasons": {"<post_id>": "..."}}.'
            ),
        },
        {"role": "user", "content": user_payload},
    ]
    max_tokens = min(1024, max(256, 96 * len(eligible) + 128))
    try:
        res, _settled, meta = ai_runtime.execute_routed_call(
            directory,
            task_type="edition",
            post_id=None,
            messages=messages,
            max_tokens=max_tokens,
            est_input_tokens=ai_reading._estimate_input_tokens(user_payload),
            transport=transport,
            master_key=master_key,
            now=now,
            temperature=0.2,
        )
    except ai_providers.ProviderError as err:
        return "local_rule", f"AI 不可用（{err.message}），已按本地规则准时出刊", "", ""

    parsed = ai_reading._safe_parse_json(res.text)
    raw_reasons = (parsed.get("reasons") if isinstance(parsed, dict) else None) if parsed else None
    if not isinstance(raw_reasons, dict):
        return "local_rule", "AI 返回格式无效，已回退本地规则出刊", "", ""

    applied = 0
    for item in eligible:
        pid_str = str(item["post_id"])
        txt = raw_reasons.get(pid_str)
        if txt is None:
            txt = raw_reasons.get(item["post_id"])
        cleaned = str(txt or "").strip()
        if cleaned:
            item["reason"] = cleaned[:120]
            item["reason_source"] = "ai"
            applied += 1

    if applied == 0:
        return "local_rule", "AI 未返回有效入选理由，已回退本地规则出刊", "", ""

    return "ai", "", str(meta.get("provider_name") or ""), str(meta.get("model_id") or "")


def _hydrate_edition_items(db, edition_id: int) -> list[dict]:
    item_rows = db.execute(
        """SELECT * FROM daily_edition_items
        WHERE edition_id = ?
        ORDER BY position ASC, id ASC""",
        (edition_id,),
    ).fetchall()
    if not item_rows:
        return []

    live_ids = sorted({int(r["post_id"]) for r in item_rows if r["post_id"] is not None})
    live_posts: dict[int, object] = {}
    read_map: dict[int, int] = {}
    save_set: set[int] = set()
    like_set: set[int] = set()
    live_tr_map: dict[int, str] = {}
    cluster_by_pid: dict[int, dict] = {}

    if live_ids:
        ph = ",".join("?" for _ in live_ids)
        for prow in db.execute(
            f"SELECT id, title, image, link, discussion_url, published, collected FROM posts WHERE id IN ({ph})",
            live_ids,
        ).fetchall():
            live_posts[int(prow["id"])] = prow

        existing_ids = list(live_posts.keys())
        if existing_ids:
            eph = ",".join("?" for _ in existing_ids)
            read_map = {
                int(r["post_id"]): int(r["read_at"])
                for r in db.execute(
                    f"SELECT post_id, read_at FROM read_history WHERE post_id IN ({eph})",
                    existing_ids,
                ).fetchall()
            }
            save_set = {
                int(r["post_id"])
                for r in db.execute(
                    f"SELECT post_id FROM saves WHERE post_id IN ({eph})", existing_ids
                ).fetchall()
            }
            like_set = {
                int(r["post_id"])
                for r in db.execute(
                    f"SELECT post_id FROM likes WHERE post_id IN ({eph})", existing_ids
                ).fetchall()
            }
            for tr in db.execute(
                f"""SELECT post_id, result_text FROM ai_results
                WHERE post_id IN ({eph}) AND task_type='title_translate' AND status='ready'
                ORDER BY id ASC""",
                existing_ids,
            ).fetchall():
                if tr["result_text"] and str(tr["result_text"]).strip():
                    live_tr_map[int(tr["post_id"])] = str(tr["result_text"]).strip()

            mrows = db.execute(
                f"SELECT post_id, cluster_id FROM event_cluster_members WHERE post_id IN ({eph})",
                existing_ids,
            ).fetchall()
            if mrows:
                cids = sorted({int(r["cluster_id"]) for r in mrows})
                cph = ",".join("?" for _ in cids)
                cmap: dict[int, dict] = {}
                for crow in db.execute(
                    f"SELECT * FROM event_clusters WHERE id IN ({cph})", cids
                ).fetchall():
                    cd = ai_events._cluster_dict(db, crow)
                    if cd["member_count"] > 1:
                        cmap[int(crow["id"])] = cd
                for mr in mrows:
                    cid = int(mr["cluster_id"])
                    if cid in cmap:
                        cluster_by_pid[int(mr["post_id"])] = cmap[cid]

    out: list[dict] = []
    from .library import versions
    for r in item_rows:
        pid = int(r["post_id"]) if r["post_id"] is not None else None
        live_post = live_posts.get(pid) if pid is not None else None
        available = live_post is not None
        title = str(r["title"] or "")
        snap_tr = str(r["translated_title"]).strip() if r["translated_title"] else None
        if available and pid is not None:
            tr_title = live_tr_map.get(pid) or snap_tr
            img = _present_image(pid, live_post["image"]) or (str(r["image"]) if r["image"] else None)
            read_at = read_map.get(pid)
            saved = pid in save_set
            liked = pid in like_set
            archived_notice = ""
            ev_cluster = cluster_by_pid.get(pid)
            out_pid: int | None = pid
        else:
            tr_title = snap_tr
            img = None
            read_at = None
            saved = False
            liked = False
            archived_notice = ARCHIVED_NOTICE
            ev_cluster = None
            out_pid = None

        is_translated = bool(tr_title and tr_title != title.strip())
        out.append(
            {
                "position": int(r["position"]),
                "post_id": out_pid,
                "original_post_id": int(r["original_post_id"]),
                "article_available": available,
                "archived_notice": archived_notice,
                "title": title,
                "translated_title": tr_title,
                "is_translated": is_translated,
                "source": str(r["source"] or ""),
                "topic": str(r["topic"] or ""),
                "link": r["link"],
                "discussion_url": r["discussion_url"],
                "image": img,
                "published": r["published"],
                "estimated_minutes": int(r["estimated_minutes"] or 1),
                "reason": str(r["reason"] or ""),
                "reason_source": str(r["reason_source"] or "local_rule"),
                "score_snapshot": r["score_snapshot"],
                "tier_snapshot": str(r["tier_snapshot"] or ""),
                "read_at": read_at,
                **versions(db, out_pid),
                "saved": saved,
                "liked": liked,
                "event_cluster": ev_cluster,
            }
        )
    return out


def _edition_summary_from_row(db, erow, items: list[dict] | None = None) -> dict:
    hydrated = items if items is not None else _hydrate_edition_items(db, int(erow["id"]))
    date_key = str(erow["date_key"])
    date_label, weekday_label = _date_labels(date_key)
    read_count = sum(1 for it in hydrated if it["read_at"] is not None)
    total_minutes = sum(int(it["estimated_minutes"]) for it in hydrated)
    lead_title = ""
    if hydrated:
        lead_title = hydrated[0]["translated_title"] or hydrated[0]["title"]
    return {
        "id": int(erow["id"]),
        "date_key": date_key,
        "date_label": date_label,
        "weekday_label": weekday_label,
        "status": str(erow["status"]),
        "generation_mode": str(erow["generation_mode"] or "local_rule"),
        "fallback_note": str(erow["fallback_note"] or ""),
        "empty_reason": str(erow["empty_reason"] or ""),
        "window_hours": int(erow["window_hours"] or 24),
        "backfilled": bool(erow["backfilled"]),
        "item_count": len(hydrated),
        "read_count": read_count,
        "total_minutes": total_minutes,
        "lead_title": lead_title,
        "published_at": erow["published_at"],
    }


def _edition_detail_from_row(db, erow) -> dict:
    items = _hydrate_edition_items(db, int(erow["id"]))
    summary = _edition_summary_from_row(db, erow, items=items)
    try:
        selection_stats = json.loads(erow["selection_stats_json"] or "{}")
        if not isinstance(selection_stats, dict):
            selection_stats = {}
    except ValueError:
        selection_stats = {}
    selection_stats.setdefault("window_hours", summary["window_hours"])
    selection_stats.setdefault("candidate_count", 0)
    selection_stats.setdefault("selected_count", len(items))
    selection_stats.setdefault(
        "excluded_counts",
        {
            "already_published": 0,
            "source_cap": 0,
            "topic_cap": 0,
            "same_event": 0,
            "below_quality": 0,
            "hidden_topic": 0,
        },
    )
    selection_stats.setdefault("source_counts", {})
    selection_stats.setdefault("topic_counts", {})
    try:
        candidates = json.loads(erow["candidates_json"] or "[]")
        if not isinstance(candidates, list):
            candidates = []
    except ValueError:
        candidates = []

    return {
        **summary,
        "rule_version": str(erow["rule_version"] or EDITION_RULE_VERSION),
        "provider_name": str(erow["provider_name"] or ""),
        "model_id": str(erow["model_id"] or ""),
        "selection_stats": selection_stats,
        "candidates": candidates,
        "items": items,
    }


def _upsert_edition_record(
    db,
    *,
    date_key: str,
    status: str,
    generation_mode: str,
    fallback_note: str,
    empty_reason: str,
    window_hours: int,
    backfilled: bool,
    provider_name: str,
    model_id: str,
    selection_stats: dict,
    candidates: list[dict],
    selected_items: list[dict],
    published_at: int | None,
    ts: int,
) -> tuple[object, bool]:
    """Atomically upsert daily_editions & items. Returns (row, already_published).

    Strictly preserves an already-published edition without overwriting or reordering.
    """
    existing = db.execute(
        "SELECT * FROM daily_editions WHERE date_key=?", (date_key,)
    ).fetchone()
    if existing is not None and str(existing["status"]) == "published":
        return existing, True

    stats_json = json.dumps(selection_stats, ensure_ascii=False)
    cands_json = json.dumps(candidates, ensure_ascii=False)

    if existing is None:
        cur = db.execute(
            """INSERT INTO daily_editions(
                date_key, status, generation_mode, fallback_note, empty_reason,
                window_hours, backfilled, rule_version, provider_name, model_id,
                selection_stats_json, candidates_json, published_at, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                date_key,
                status,
                generation_mode,
                fallback_note,
                empty_reason,
                int(window_hours),
                int(bool(backfilled)),
                EDITION_RULE_VERSION,
                provider_name,
                model_id,
                stats_json,
                cands_json,
                published_at,
                ts,
                ts,
            ),
        )
        edition_id = int(cur.lastrowid)
    else:
        edition_id = int(existing["id"])
        db.execute(
            """UPDATE daily_editions SET
                status=?, generation_mode=?, fallback_note=?, empty_reason=?,
                window_hours=?, backfilled=?, rule_version=?, provider_name=?, model_id=?,
                selection_stats_json=?, candidates_json=?, published_at=?, updated_at=?
            WHERE id=?""",
            (
                status,
                generation_mode,
                fallback_note,
                empty_reason,
                int(window_hours),
                int(bool(backfilled)),
                EDITION_RULE_VERSION,
                provider_name,
                model_id,
                stats_json,
                cands_json,
                published_at,
                ts,
                edition_id,
            ),
        )
        db.execute("DELETE FROM daily_edition_items WHERE edition_id=?", (edition_id,))

    for idx, item in enumerate(selected_items, start=1):
        db.execute(
            """INSERT INTO daily_edition_items(
                edition_id, position, post_id, original_post_id, title, translated_title,
                source, topic, link, discussion_url, image, published, estimated_minutes,
                reason, reason_source, score_snapshot, tier_snapshot, created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                edition_id,
                idx,
                item["post_id"],
                item["original_post_id"],
                item["title"],
                item.get("translated_title"),
                item.get("source", ""),
                item.get("topic", ""),
                item.get("link"),
                item.get("discussion_url"),
                item.get("image"),
                item.get("published"),
                int(item.get("estimated_minutes") or 1),
                item.get("reason", ""),
                item.get("reason_source", "local_rule"),
                item.get("score_snapshot"),
                item.get("tier_snapshot", ""),
                ts,
            ),
        )
    row = db.execute("SELECT * FROM daily_editions WHERE id=?", (edition_id,)).fetchone()
    return row, False


def _pending_message_for(status: str | None) -> str:
    return {
        "before_schedule": "今日精选将于北京时间 07:00 出刊，可先浏览推荐、最新或往期。",
        "preparing": "正在整理最近 24～48 小时候选文章，预计 07:00 出刊。",
        "curating": "正在筛选今日条目并生成入选理由，预计 07:00 出刊。",
        "failed": "今日精选生成遇到异常，可先阅读推荐、最新或往期内容。",
    }.get(status or "", "")


def run_edition_tick(
    directory,
    *,
    force_publish: bool = False,
    transport,
    master_key: bytes | None,
    now=time,
) -> dict:
    """Card 45: Beijing-time schedule state machine (06:30 preparing -> 06:45 curating -> 07:00 publish/backfill today only)."""
    now_ts = int(now())
    dt = _beijing_dt(now_ts)
    today_key = _date_key_of(dt)
    hm = _beijing_hm(dt)
    bj_time = _beijing_time_str(dt)

    # Fast check: already published today -> strictly idempotent no-op.
    with database(directory) as db:
        existing = db.execute(
            "SELECT * FROM daily_editions WHERE date_key=?", (today_key,)
        ).fetchone()
        if existing is not None and str(existing["status"]) == "published":
            detail = _edition_detail_from_row(db, existing)
            return {
                "date_key": today_key,
                "beijing_time": bj_time,
                "action": "already_published",
                "today_published": True,
                "pending_status": None,
                "pending_message": "",
                "edition": detail,
            }

    # Before 06:30 (and not forced): nothing to prepare or publish.
    if not force_publish and hm < SCHEDULE_PREPARE_MIN:
        return {
            "date_key": today_key,
            "beijing_time": bj_time,
            "action": "before_schedule",
            "today_published": False,
            "pending_status": "before_schedule",
            "pending_message": _pending_message_for("before_schedule"),
            "edition": None,
        }

    # 06:30..06:44: preparing stage (local candidate screening only, 0 AI calls).
    if not force_publish and hm < SCHEDULE_CURATE_MIN:
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            sel = select_candidates_for_edition(db, date_key=today_key, now_ts=now_ts)
            row, already_pub = _upsert_edition_record(
                db,
                date_key=today_key,
                status="preparing",
                generation_mode="local_rule",
                fallback_note="",
                empty_reason=sel["empty_reason"],
                window_hours=sel["window_hours"],
                backfilled=False,
                provider_name="",
                model_id="",
                selection_stats=sel["selection_stats"],
                candidates=sel["candidates"],
                selected_items=sel["selected"],
                published_at=None,
                ts=now_ts,
            )
            if already_pub:
                detail = _edition_detail_from_row(db, row)
                return {
                    "date_key": today_key,
                    "beijing_time": bj_time,
                    "action": "already_published",
                    "today_published": True,
                    "pending_status": None,
                    "pending_message": "",
                    "edition": detail,
                }
        return {
            "date_key": today_key,
            "beijing_time": bj_time,
            "action": "preparing",
            "today_published": False,
            "pending_status": "preparing",
            "pending_message": _pending_message_for("preparing"),
            "edition": None,
        }

    # 06:45..06:59: curating stage (try AI reasons once, save draft without publishing yet).
    if not force_publish and hm < SCHEDULE_PUBLISH_MIN:
        with database(directory) as db:
            existing = db.execute(
                "SELECT * FROM daily_editions WHERE date_key=?", (today_key,)
            ).fetchone()
            if (
                existing is not None
                and str(existing["status"]) == "curating"
                and str(existing["generation_mode"]) == "ai"
            ):
                return {
                    "date_key": today_key,
                    "beijing_time": bj_time,
                    "action": "curating",
                    "today_published": False,
                    "pending_status": "curating",
                    "pending_message": _pending_message_for("curating"),
                    "edition": None,
                }
            sel = select_candidates_for_edition(db, date_key=today_key, now_ts=now_ts)

        # Outbound AI call outside any DB transaction!
        gen_mode, fallback_note, prov_name, model_id = _generate_reasons_batch(
            directory,
            sel["selected"],
            transport=transport,
            master_key=master_key,
            now=now,
        )
        ts_save = int(now())
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            row, already_pub = _upsert_edition_record(
                db,
                date_key=today_key,
                status="curating",
                generation_mode=gen_mode,
                fallback_note=fallback_note,
                empty_reason=sel["empty_reason"],
                window_hours=sel["window_hours"],
                backfilled=False,
                provider_name=prov_name,
                model_id=model_id,
                selection_stats=sel["selection_stats"],
                candidates=sel["candidates"],
                selected_items=sel["selected"],
                published_at=None,
                ts=ts_save,
            )
            if already_pub:
                detail = _edition_detail_from_row(db, row)
                return {
                    "date_key": today_key,
                    "beijing_time": bj_time,
                    "action": "already_published",
                    "today_published": True,
                    "pending_status": None,
                    "pending_message": "",
                    "edition": detail,
                }
        return {
            "date_key": today_key,
            "beijing_time": bj_time,
            "action": "curating",
            "today_published": False,
            "pending_status": "curating",
            "pending_message": _pending_message_for("curating"),
            "edition": None,
        }

    # Publish stage: >= 07:00 or force_publish=True. NEVER backfills yesterday or earlier.
    is_backfilled = (not force_publish) and (hm >= BACKFILL_GRACE_MIN)

    # If a valid AI-curated draft already exists for today, finalize it atomically (0 extra AI calls).
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute(
            "SELECT * FROM daily_editions WHERE date_key=?", (today_key,)
        ).fetchone()
        if existing is not None and str(existing["status"]) == "published":
            detail = _edition_detail_from_row(db, existing)
            return {
                "date_key": today_key,
                "beijing_time": bj_time,
                "action": "already_published",
                "today_published": True,
                "pending_status": None,
                "pending_message": "",
                "edition": detail,
            }
        if (
            existing is not None
            and str(existing["status"]) == "curating"
            and str(existing["generation_mode"]) == "ai"
        ):
            db.execute(
                """UPDATE daily_editions
                SET status='published', backfilled=?, published_at=?, updated_at=?
                WHERE id=?""",
                (int(is_backfilled), now_ts, now_ts, int(existing["id"])),
            )
            pub_row = db.execute(
                "SELECT * FROM daily_editions WHERE id=?", (int(existing["id"]),)
            ).fetchone()
            detail = _edition_detail_from_row(db, pub_row)
            return {
                "date_key": today_key,
                "beijing_time": bj_time,
                "action": "published",
                "today_published": True,
                "pending_status": None,
                "pending_message": "",
                "edition": detail,
            }

    # Otherwise select candidates & generate reasons (outside DB write txn), then publish atomically.
    with database(directory) as db:
        sel = select_candidates_for_edition(db, date_key=today_key, now_ts=now_ts)

    gen_mode, fallback_note, prov_name, model_id = _generate_reasons_batch(
        directory,
        sel["selected"],
        transport=transport,
        master_key=master_key,
        now=now,
    )
    ts_pub = int(now())
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        row, already_pub = _upsert_edition_record(
            db,
            date_key=today_key,
            status="published",
            generation_mode=gen_mode,
            fallback_note=fallback_note,
            empty_reason=sel["empty_reason"],
            window_hours=sel["window_hours"],
            backfilled=is_backfilled,
            provider_name=prov_name,
            model_id=model_id,
            selection_stats=sel["selection_stats"],
            candidates=sel["candidates"],
            selected_items=sel["selected"],
            published_at=ts_pub,
            ts=ts_pub,
        )
        detail = _edition_detail_from_row(db, row)
    return {
        "date_key": today_key,
        "beijing_time": bj_time,
        "action": "already_published" if already_pub else "published",
        "today_published": True,
        "pending_status": None,
        "pending_message": "",
        "edition": detail,
    }


def get_today_edition_response(
    directory,
    *,
    auto_tick: bool = True,
    transport,
    master_key: bytes | None,
    now=time,
) -> dict:
    now_ts = int(now())
    dt = _beijing_dt(now_ts)
    today_key = _date_key_of(dt)
    hm = _beijing_hm(dt)
    bj_time = _beijing_time_str(dt)
    min_archive_key = _archive_min_date_key(dt, ARCHIVE_MAX_DAYS)

    tick_error = False
    if auto_tick and hm >= SCHEDULE_PUBLISH_MIN:
        try:
            run_edition_tick(
                directory,
                force_publish=False,
                transport=transport,
                master_key=master_key,
                now=now,
            )
        except Exception:
            tick_error = True

    with database(directory) as db:
        today_row = db.execute(
            "SELECT * FROM daily_editions WHERE date_key=?", (today_key,)
        ).fetchone()
        latest_row = db.execute(
            """SELECT * FROM daily_editions
            WHERE status='published' AND date_key >= ? AND date_key <= ?
            ORDER BY date_key DESC LIMIT 1""",
            (min_archive_key, today_key),
        ).fetchone()
        archive_count = int(
            db.execute(
                """SELECT count(*) FROM daily_editions
                WHERE status='published' AND date_key >= ? AND date_key <= ?""",
                (min_archive_key, today_key),
            ).fetchone()[0]
        )
        latest_published = _edition_summary_from_row(db, latest_row) if latest_row is not None else None

        if today_row is not None and str(today_row["status"]) == "published":
            detail = _edition_detail_from_row(db, today_row)
            return {
                "date_key": today_key,
                "beijing_time": bj_time,
                "today_published": True,
                "pending_status": None,
                "pending_message": "",
                "next_publish_time": "07:00",
                "edition": detail,
                "latest_published": latest_published,
                "archive_count": archive_count,
            }

    if tick_error or (today_row is not None and str(today_row["status"]) == "failed"):
        p_status = "failed"
    elif hm < SCHEDULE_PREPARE_MIN:
        p_status = "before_schedule"
    elif hm < SCHEDULE_CURATE_MIN:
        p_status = "preparing"
    elif hm < SCHEDULE_PUBLISH_MIN:
        p_status = "curating"
    else:
        existing_st = str(today_row["status"]) if today_row is not None else ""
        p_status = existing_st if existing_st in ("preparing", "curating", "failed") else "curating"

    return {
        "date_key": today_key,
        "beijing_time": bj_time,
        "today_published": False,
        "pending_status": p_status,
        "pending_message": _pending_message_for(p_status),
        "next_publish_time": "07:00",
        "edition": None,
        "latest_published": latest_published,
        "archive_count": archive_count,
    }


def list_editions(directory, *, days: int = ARCHIVE_MAX_DAYS, now=time) -> dict:
    if not (1 <= int(days) <= ARCHIVE_MAX_DAYS):
        raise HTTPException(400, f"查询天数须在 1～{ARCHIVE_MAX_DAYS} 之间")
    dt = _beijing_dt(int(now()))
    today_key = _date_key_of(dt)
    min_key = _archive_min_date_key(dt, int(days))
    with database(directory) as db:
        rows = db.execute(
            """SELECT * FROM daily_editions
            WHERE status='published' AND date_key >= ? AND date_key <= ?
            ORDER BY date_key DESC""",
            (min_key, today_key),
        ).fetchall()
        editions = [_edition_summary_from_row(db, r) for r in rows]
    return {
        "days": int(days),
        "today_date_key": today_key,
        "editions": editions,
    }


def get_edition_by_date(directory, date_key: str, *, now=time) -> dict:
    _parse_date_key(date_key)
    dt = _beijing_dt(int(now()))
    today_key = _date_key_of(dt)
    min_key = _archive_min_date_key(dt, ARCHIVE_MAX_DAYS)
    if date_key < min_key or date_key > today_key:
        raise HTTPException(404, "找不到该日期的每日精选或已超出 30 天回看范围")
    with database(directory) as db:
        row = db.execute(
            "SELECT * FROM daily_editions WHERE date_key=? AND status='published'",
            (date_key,),
        ).fetchone()
        if not row:
            raise HTTPException(404, "找不到该日期的每日精选")
        return _edition_detail_from_row(db, row)


def supplement_edition(
    directory,
    date_key: str,
    *,
    transport,
    master_key: bytes | None,
    now=time,
) -> dict:
    """Card 45/48: Supplement missing title translations & summaries ONLY; NEVER reorder or alter edition structure."""
    from .ai import _get_settings

    _parse_date_key(date_key)
    dt = _beijing_dt(int(now()))
    today_key = _date_key_of(dt)
    min_key = _archive_min_date_key(dt, ARCHIVE_MAX_DAYS)
    if date_key < min_key or date_key > today_key:
        raise HTTPException(404, "找不到该日期的每日精选或已超出 30 天回看范围")

    with database(directory) as db:
        erow = db.execute(
            "SELECT * FROM daily_editions WHERE date_key=? AND status='published'",
            (date_key,),
        ).fetchone()
        if not erow:
            raise HTTPException(404, "找不到该日期的每日精选")
        edition_id = int(erow["id"])
        item_rows = db.execute(
            "SELECT position, post_id FROM daily_edition_items WHERE edition_id=? ORDER BY position ASC",
            (edition_id,),
        ).fetchall()
        settings = _get_settings(db)
        ai_enabled = bool(settings["enabled"])

    if not ai_enabled:
        return {
            "date_key": date_key,
            "supplemented_titles": 0,
            "supplemented_summaries": 0,
            "skipped": len(item_rows),
            "edition": get_edition_by_date(directory, date_key, now=now),
        }

    supplemented_titles = 0
    supplemented_summaries = 0
    skipped = 0
    stop_all = False

    for idx, ir in enumerate(item_rows):
        if stop_all:
            skipped += 1
            continue
        pos = int(ir["position"])
        pid = ir["post_id"]
        if pid is None:
            skipped += 1
            continue
        pid = int(pid)

        with database(directory) as db:
            prow = db.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
            if prow is None:
                skipped += 1
                continue
            if not ai_reading._check_source_allow_ai(db, prow):
                skipped += 1
                continue
            title_text = str(prow["title"] or "").strip()
            excerpt_text = ai_reading._clean_short_excerpt(prow)
            need_title = ai_reading.needs_auto_title_translate(title_text, excerpt_text)
            title_hash = ai_reading.compute_content_hash(prow, "title_translate")
            has_title = (
                ai_reading.find_cached_result(
                    db, pid, "title_translate", "zh-Hans", title_hash, ai_reading.TITLE_RULE_VERSION, post_row=prow
                )
                is not None
            )
            summary_hash = ai_reading.compute_content_hash(prow, "summary")
            has_summary = (
                ai_reading.find_cached_result(
                    db, pid, "summary", "zh-Hans", summary_hash, ai_reading.SUMMARY_RULE_VERSION
                )
                is not None
            )

        did_any = False

        if need_title and not has_title:
            try:
                tr_res = ai_reading.run_title_translate(
                    directory,
                    pid,
                    target_lang="zh-Hans",
                    force=False,
                    transport=transport,
                    master_key=master_key,
                    now=now,
                )
                if tr_res and not tr_res.get("cached"):
                    supplemented_titles += 1
                    did_any = True
                tr_text = (tr_res or {}).get("translated_title")
                if tr_text:
                    with database(directory) as db:
                        db.execute(
                            "UPDATE daily_edition_items SET translated_title=? WHERE edition_id=? AND position=?",
                            (str(tr_text), edition_id, pos),
                        )
            except HTTPException as exc:
                if exc.status_code in (402, 409, 503):
                    stop_all = True
                    skipped += 1
                    continue

        if not has_summary:
            try:
                sum_res = ai_reading.run_summary(
                    directory,
                    pid,
                    target_lang="zh-Hans",
                    force=False,
                    transport=transport,
                    master_key=master_key,
                    now=now,
                )
                if sum_res and not sum_res.get("cached"):
                    supplemented_summaries += 1
                    did_any = True
            except HTTPException as exc:
                if exc.status_code in (402, 409, 503):
                    stop_all = True
                    if not did_any:
                        skipped += 1
                    continue

        if not did_any:
            skipped += 1

    return {
        "date_key": date_key,
        "supplemented_titles": supplemented_titles,
        "supplemented_summaries": supplemented_summaries,
        "skipped": skipped,
        "edition": get_edition_by_date(directory, date_key, now=now),
    }


def safe_background_tick(
    directory,
    *,
    now=time,
    ai_transport=None,
    secret_key=None,
    secret_key_path=None,
    lock=None,
) -> dict | None:
    """Called safely from server/app.py background loop; never raises into the scheduler."""
    from .ai import _default_transport, _load_master_key

    acquired = False
    if lock is not None:
        acquired = lock.acquire(blocking=False)
        if not acquired:
            return None
    try:
        transport = ai_transport or _default_transport
        master_key = _load_master_key(directory, secret_key=secret_key, secret_key_path=secret_key_path)
        return run_edition_tick(
            directory,
            force_publish=False,
            transport=transport,
            master_key=master_key,
            now=now,
        )
    except Exception:
        return None
    finally:
        if acquired and lock is not None:
            lock.release()


class EditionTickPayload(BaseModel):
    force_publish: bool = False


def register_edition(routes, directory, *, now=time, transport, current_master_key):
    @routes.get("/v1/editions/today")
    def get_today_edition(auto_tick: bool = True):
        return get_today_edition_response(
            directory,
            auto_tick=auto_tick,
            transport=transport,
            master_key=current_master_key(),
            now=now,
        )

    @routes.get("/v1/editions")
    def get_editions(days: int = ARCHIVE_MAX_DAYS):
        return list_editions(directory, days=days, now=now)

    @routes.get("/v1/editions/{date_key}")
    def get_edition_detail(date_key: str):
        return get_edition_by_date(directory, date_key, now=now)

    @routes.post("/v1/editions/tick")
    def post_edition_tick(payload: EditionTickPayload | None = None):
        opts = payload or EditionTickPayload()
        return run_edition_tick(
            directory,
            force_publish=opts.force_publish,
            transport=transport,
            master_key=current_master_key(),
            now=now,
        )

    @routes.post("/v1/editions/{date_key}/supplement")
    def post_edition_supplement(date_key: str):
        return supplement_edition(
            directory,
            date_key,
            transport=transport,
            master_key=current_master_key(),
            now=now,
        )
