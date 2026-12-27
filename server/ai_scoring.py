"""Card 39: Local candidate screening, calibrated 6-dimension scoring, and score attachment."""

from __future__ import annotations

import hashlib
import json
import re
from time import time

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import ai_providers, ai_reading, ai_runtime, article_features
from .storage import database

SCORE_RULE_VERSION = "score_v1"
SCORE_WEIGHTS: dict[str, int] = {
    "info_value": 25,
    "depth": 20,
    "credibility": 20,
    "novelty": 15,
    "utility": 10,
    "expression": 10,
}
assert sum(SCORE_WEIGHTS.values()) == 100

DIMENSION_ORDER = ("info_value", "depth", "credibility", "novelty", "utility", "expression")
DIMENSION_LABELS = {
    "info_value": "信息价值",
    "depth": "深度",
    "credibility": "可信度",
    "novelty": "新颖度",
    "utility": "实用性",
    "expression": "表达",
}
TIER_LABELS = {
    "top_candidate": "优先入选",
    "priority": "优先推荐",
    "normal": "普通展示",
    "demoted": "降权展示",
    "low": "仅最新/搜索",
    "insufficient_evidence": "证据不足",
}
DEFAULT_SCORE_MAX_OUTPUT_TOKENS = 420

_PROMO_RE = re.compile(
    r"(推广|广告|软文|限时优惠|优惠码|领券|抽奖|点击购买|立即下单|sponsored|affiliate|"
    r"promo\s*code|buy\s+now|limited[- ]time\s+offer)",
    re.I,
)
_REPRINT_RE = re.compile(r"(^\s*(?:转载自|转自|来源[：:]\s*转载|本文转自|reprinted\s+from))", re.I)
_TITLE_NORM_RE = re.compile(r"[\W_]+", re.UNICODE)


def tier_for_score(total: int | None) -> str:
    if total is None:
        return "insufficient_evidence"
    if total >= 85:
        return "top_candidate"
    if total >= 70:
        return "priority"
    if total >= 50:
        return "normal"
    if total >= 30:
        return "demoted"
    return "low"


def _effective_text(post_row) -> str:
    return ai_reading._effective_body_text(post_row).strip()


def _compact_len(text: str) -> int:
    return len(re.sub(r"\s+", "", text or ""))


def _norm_title(title: str) -> str:
    cleaned = _TITLE_NORM_RE.sub("", (title or "").lower())
    return cleaned[:80]


def _compute_score_hash(post_row) -> str:
    keys = set(post_row.keys())
    payload = {
        "t": str(post_row["title"] or "").strip(),
        "ck": str(post_row["content_kind"] or "summary") if "content_kind" in keys else "summary",
        "pk": str(post_row["post_kind"] or "article") if "post_kind" in keys else "article",
        "b": _effective_text(post_row)[:4000],
        "rc": post_row["reply_count"] if "reply_count" in keys else None,
        "sc": post_row["score"] if "score" in keys else None,
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def is_promotional(title: str, body: str) -> bool:
    return bool(_PROMO_RE.search(f"{title}\n{body[:500]}"))


def screen_post_locally(db, post_row) -> dict:
    """Run deterministic local dedup/promo/reprint/evidence screening before any AI call."""
    pid = int(post_row["id"])
    keys = set(post_row.keys())
    title = str(post_row["title"] or "").strip()
    body = _effective_text(post_row)
    clen = _compact_len(body)
    post_kind = str(post_row["post_kind"] or "article") if "post_kind" in keys else "article"
    reply_count = post_row["reply_count"] if "reply_count" in keys else None
    canon = str(post_row["canonical_url"] or "").strip() if "canonical_url" in keys else ""

    # 1. Duplicate check: same canonical URL or identical normalized title with an earlier/richer post.
    if canon:
        dup = db.execute(
            "SELECT id, length(coalesce(body, '')) AS blen FROM posts WHERE canonical_url=? AND id!=? ORDER BY id ASC LIMIT 1",
            (canon, pid),
        ).fetchone()
        if dup is not None and (int(dup["id"]) < pid or int(dup["blen"]) > len(body) + 120):
            return {
                "screen_status": "duplicate",
                "is_candidate": False,
                "screen_reason": f"与已收录条目 #{dup['id']} 链接重复",
            }
    nt = _norm_title(title)
    if len(nt) >= 12:
        peers = db.execute(
            "SELECT id, title FROM posts WHERE id < ? ORDER BY id DESC LIMIT 120", (pid,)
        ).fetchall()
        for peer in peers:
            if _norm_title(str(peer["title"] or "")) == nt:
                return {
                    "screen_status": "duplicate",
                    "is_candidate": False,
                    "screen_reason": f"与已收录条目 #{peer['id']} 标题高度重复",
                }

    # 2. Promotional / ad filter.
    if is_promotional(title, body):
        return {
            "screen_status": "filtered_promo",
            "is_candidate": False,
            "screen_reason": "命中推广/优惠/广告关键词，仅在最新与搜索可见",
        }

    # 3. Bare reprint without discussion signals.
    if _REPRINT_RE.search(body) and clen < 450 and (reply_count is None or int(reply_count) < 5):
        return {
            "screen_status": "reprint",
            "is_candidate": False,
            "screen_reason": "简短转载内容，缺乏原创分析或讨论信号",
        }

    # 4. Insufficient evidence (avoid scoring missing-body posts as zero).
    if clen < 20 and not (post_kind == "discussion" and reply_count is not None and int(reply_count) >= 3):
        return {
            "screen_status": "insufficient_evidence",
            "is_candidate": False,
            "screen_reason": "正文与摘录信息不足，暂不评分",
        }

    # Short discussions and substantive posts pass candidate screening equally.
    return {
        "screen_status": "candidate",
        "is_candidate": True,
        "screen_reason": "短帖/讨论具备有效信息，纳入候选" if (post_kind == "discussion" and clen < 200) else "通过本地初筛",
    }


def _clamp_dimensions(raw_dims: dict | None) -> dict[str, int]:
    dims: dict[str, int] = {}
    src = raw_dims if isinstance(raw_dims, dict) else {}
    for key in DIMENSION_ORDER:
        max_w = SCORE_WEIGHTS[key]
        val = src.get(key)
        try:
            num = int(round(float(val)))
        except (TypeError, ValueError):
            num = max_w // 2
        dims[key] = max(0, min(max_w, num))
    return dims


def _clean_tags(raw_tags, *, fallback_topic: str = "") -> list[str]:
    out: list[str] = []
    if isinstance(raw_tags, list):
        for item in raw_tags:
            t = str(item or "").strip().lstrip("#").strip()
            if t and t not in out:
                out.append(t[:10])
            if len(out) >= 2:
                break
    if not out and fallback_topic.strip():
        out.append(fallback_topic.strip()[:10])
    return out[:2]


def score_post_locally(db, post_row, screen: dict) -> dict:
    """Deterministic local rule scoring (0 outbound AI calls)."""
    keys = set(post_row.keys())
    title = str(post_row["title"] or "").strip()
    topic = str(post_row["topic"] or "").strip()
    source_name = str(post_row["source"] or "").strip()
    body = _effective_text(post_row)
    clen = _compact_len(body)
    post_kind = str(post_row["post_kind"] or "article") if "post_kind" in keys else "article"
    content_kind = str(post_row["content_kind"] or "summary") if "content_kind" in keys else "summary"
    reply_count = post_row["reply_count"] if "reply_count" in keys else None
    has_code = "```" in body or '"type": "code"' in str(post_row["blocks"] or "") if "blocks" in keys else False
    has_numbers = bool(re.search(r"\d+(?:\.\d+)?%?", body))
    has_question = ("?" in title or "？" in title)
    status = screen["screen_status"]

    if status == "insufficient_evidence":
        return {
            "screen_status": status,
            "screen_reason": screen["screen_reason"],
            "is_candidate": False,
            "source_kind": "local",
            "total_score": None,
            "tier": "insufficient_evidence",
            "dimensions": {k: None for k in DIMENSION_ORDER},
            "tags": _clean_tags([], fallback_topic=topic),
            "reason": "信息不足，暂不评分，避免误判为低分",
            "evidence_note": "正文与摘录信息不足，暂不评分（不判零分）",
            "provider_name": "local",
            "model_id": "local-rule",
            "result_id": None,
        }

    if status in ("filtered_promo", "duplicate"):
        dims = {
            "info_value": 5,
            "depth": 3,
            "credibility": 5 if status == "duplicate" else 3,
            "novelty": 2,
            "utility": 3,
            "expression": 5,
        }
        total = sum(dims.values())
        return {
            "screen_status": status,
            "screen_reason": screen["screen_reason"],
            "is_candidate": False,
            "source_kind": "local",
            "total_score": total,
            "tier": tier_for_score(total),
            "dimensions": dims,
            "tags": ["重复" if status == "duplicate" else "推广"],
            "reason": screen["screen_reason"],
            "evidence_note": "本地初筛规则判定",
            "provider_name": "local",
            "model_id": "local-rule",
            "result_id": None,
        }

    if status == "reprint":
        dims = {
            "info_value": 10,
            "depth": 6,
            "credibility": 9,
            "novelty": 4,
            "utility": 5,
            "expression": 6,
        }
        total = sum(dims.values())
        return {
            "screen_status": status,
            "screen_reason": screen["screen_reason"],
            "is_candidate": False,
            "source_kind": "local",
            "total_score": total,
            "tier": tier_for_score(total),
            "dimensions": dims,
            "tags": ["转载"],
            "reason": screen["screen_reason"],
            "evidence_note": "本地初筛规则判定",
            "provider_name": "local",
            "model_id": "local-rule",
            "result_id": None,
        }

    # Candidate posts: short discussions are evaluated fairly on signal & clarity, NOT length.
    if post_kind == "discussion" and clen < 220:
        rc = int(reply_count or 0)
        info = 16 + (4 if rc >= 20 else (2 if rc >= 5 else 0))
        depth = 12 + (3 if rc >= 15 else (1 if rc >= 5 else 0))
        cred = 13 + (3 if rc >= 10 else 1)
        novelty = 10 + (2 if has_question else 0)
        utility = 7 + (1 if rc >= 10 else 0)
        expr = 7 + (1 if 12 <= len(title) <= 60 else 0)
        dims = _clamp_dimensions(
            {
                "info_value": info,
                "depth": depth,
                "credibility": cred,
                "novelty": novelty,
                "utility": utility,
                "expression": expr,
            }
        )
        total = sum(dims.values())
        tags = _clean_tags(["社区讨论", topic] if topic else ["社区讨论"])
        reason = (
            f"短帖不因篇幅降分；{source_name or '社区'} 讨论明确"
            + (f"（{rc} 条回复）" if rc > 0 else "")
        )
        return {
            "screen_status": status,
            "screen_reason": screen["screen_reason"],
            "is_candidate": True,
            "source_kind": "local",
            "total_score": total,
            "tier": tier_for_score(total),
            "dimensions": dims,
            "tags": tags,
            "reason": reason,
            "evidence_note": "基于短帖讨论信号与本地规则评估",
            "provider_name": "local",
            "model_id": "local-rule",
            "result_id": None,
        }

    # Substantive articles, guides, tools, and longer excerpts.
    depth_bonus = 4 if clen >= 600 else (2 if clen >= 220 else 0)
    struct_bonus = 2 if (has_code or "##" in body or "tutorial" in title.lower() or "教程" in title or "工具" in title or "开源" in title) else 0
    num_bonus = 2 if has_numbers else 0
    full_bonus = 2 if content_kind in ("full", "extracted") else 0
    rc_bonus = 2 if (reply_count is not None and int(reply_count) >= 15) else 0
    dims = _clamp_dimensions(
        {
            "info_value": 16 + num_bonus + full_bonus + (2 if clen >= 400 else 0),
            "depth": 11 + depth_bonus + struct_bonus,
            "credibility": 14 + (2 if source_name else 0) + (2 if content_kind in ("full", "extracted") else 0),
            "novelty": 9 + rc_bonus + (2 if re.search(r"202[5-9]|发布|release|new|v\d", title, re.I) else 0),
            "utility": 6 + struct_bonus + (1 if topic in ("动手做", "工具", "技术") else 0),
            "expression": 7 + (1 if 8 <= len(title) <= 72 else 0),
        }
    )
    total = sum(dims.values())
    raw_tags: list[str] = []
    if has_code or topic in ("动手做", "工具"):
        raw_tags.append("实用工具")
    elif clen >= 600:
        raw_tags.append("深度解读")
    if topic:
        raw_tags.append(topic)
    tags = _clean_tags(raw_tags, fallback_topic=topic)
    evidence_note = "基于全文本地规则评估" if content_kind in ("full", "extracted") else "仅基于摘录本地规则评估"
    reason_bits = []
    if clen >= 400:
        reason_bits.append("内容较完整")
    if has_code or struct_bonus:
        reason_bits.append("具备实践或结构化信息")
    if has_numbers:
        reason_bits.append("含具体数据")
    if not reason_bits:
        reason_bits.append("信息明确且通过本地初筛")
    return {
        "screen_status": status,
        "screen_reason": screen["screen_reason"],
        "is_candidate": True,
        "source_kind": "local",
        "total_score": total,
        "tier": tier_for_score(total),
        "dimensions": dims,
        "tags": tags,
        "reason": "，".join(reason_bits[:2]),
        "evidence_note": evidence_note,
        "provider_name": "local",
        "model_id": "local-rule",
        "result_id": None,
    }


def _dimensions_list(dims: dict) -> list[dict]:
    return [
        {
            "key": k,
            "label": DIMENSION_LABELS[k],
            "score": dims.get(k),
            "weight": SCORE_WEIGHTS[k],
        }
        for k in DIMENSION_ORDER
    ]


def _article_features(post, tags=None):
    return article_features.classify(
        post["title"] or "", _effective_text(post),
        tags or _clean_tags([], fallback_topic=post["topic"] or ""),
    )


def _format_score_row(row, post_row, *, cached: bool = True) -> dict:
    keys = set(row.keys())
    dims = {
        "info_value": row["dim_info_value"],
        "depth": row["dim_depth"],
        "credibility": row["dim_credibility"],
        "novelty": row["dim_novelty"],
        "utility": row["dim_utility"],
        "expression": row["dim_expression"],
    }
    try:
        tags = json.loads(row["tags_json"] or "[]")
        if not isinstance(tags, list):
            tags = []
    except ValueError:
        tags = []
    tags = [str(t).strip() for t in tags if str(t).strip()][:2]
    total = int(row["total_score"]) if row["total_score"] is not None else None
    tier = str(row["tier"] or tier_for_score(total))
    current_hash = _compute_score_hash(post_row)
    is_stale = (
        str(row["content_hash"]) != current_hash
        or str(row["rule_version"] or "") != SCORE_RULE_VERSION
    )
    return {
        "post_id": int(row["post_id"]),
        "screen_status": str(row["screen_status"] or "candidate"),
        "screen_reason": str(row["screen_reason"] or ""),
        "is_candidate": bool(row["is_candidate"]),
        "source_kind": str(row["source_kind"] or "local"),
        "total_score": total,
        "tier": tier,
        "tier_label": TIER_LABELS.get(tier, "普通展示"),
        "dimensions": _dimensions_list(dims),
        "weights": dict(SCORE_WEIGHTS),
        "features": _article_features(post_row, None if is_stale else tags),
        "tags": tags,
        "reason": str(row["reason"] or ""),
        "evidence_note": str(row["evidence_note"] or ""),
        "rule_version": str(row["rule_version"] or SCORE_RULE_VERSION),
        "provider_name": str(row["provider_name"] or ""),
        "model_id": str(row["model_id"] or ""),
        "result_id": row["result_id"] if "result_id" in keys else None,
        "content_hash": str(row["content_hash"] or ""),
        "is_stale": bool(is_stale),
        "cached": bool(cached),
        "updated_at": int(row["updated_at"] or row["created_at"]),
    }


def _persist_score(db, post_id: int, content_hash: str, data: dict, ts: int) -> None:
    dims = data["dimensions"]
    db.execute(
        """INSERT INTO post_scores(
            post_id, content_hash, rule_version, screen_status, screen_reason,
            is_candidate, source_kind, total_score, tier,
            dim_info_value, dim_depth, dim_credibility, dim_novelty, dim_utility, dim_expression,
            tags_json, reason, evidence_note, provider_name, model_id, result_id,
            created_at, updated_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(post_id) DO UPDATE SET
            content_hash=excluded.content_hash,
            rule_version=excluded.rule_version,
            screen_status=excluded.screen_status,
            screen_reason=excluded.screen_reason,
            is_candidate=excluded.is_candidate,
            source_kind=excluded.source_kind,
            total_score=excluded.total_score,
            tier=excluded.tier,
            dim_info_value=excluded.dim_info_value,
            dim_depth=excluded.dim_depth,
            dim_credibility=excluded.dim_credibility,
            dim_novelty=excluded.dim_novelty,
            dim_utility=excluded.dim_utility,
            dim_expression=excluded.dim_expression,
            tags_json=excluded.tags_json,
            reason=excluded.reason,
            evidence_note=excluded.evidence_note,
            provider_name=excluded.provider_name,
            model_id=excluded.model_id,
            result_id=excluded.result_id,
            updated_at=excluded.updated_at""",
        (
            post_id,
            content_hash,
            SCORE_RULE_VERSION,
            data["screen_status"],
            data["screen_reason"],
            int(bool(data["is_candidate"])),
            data["source_kind"],
            data["total_score"],
            data["tier"],
            dims.get("info_value"),
            dims.get("depth"),
            dims.get("credibility"),
            dims.get("novelty"),
            dims.get("utility"),
            dims.get("expression"),
            json.dumps(data["tags"][:2], ensure_ascii=False),
            data["reason"],
            data["evidence_note"],
            data["provider_name"],
            data["model_id"],
            data.get("result_id"),
            ts,
            ts,
        ),
    )


def _parse_ai_score_response(raw_text: str, *, fallback_topic: str) -> dict | None:
    parsed = ai_reading._safe_parse_json(raw_text)
    if not parsed:
        return None
    if parsed.get("insufficient_evidence") is True:
        return {
            "insufficient_evidence": True,
            "dimensions": {k: None for k in DIMENSION_ORDER},
            "total_score": None,
            "tier": "insufficient_evidence",
            "tags": _clean_tags(parsed.get("tags"), fallback_topic=fallback_topic),
            "reason": str(parsed.get("reason") or "模型判定证据不足，暂不评分").strip()[:160],
        }
    dims_raw = parsed.get("dimensions") or parsed.get("scores")
    if not isinstance(dims_raw, dict):
        return None
    dims = _clamp_dimensions(dims_raw)
    total = sum(dims.values())
    return {
        "insufficient_evidence": False,
        "dimensions": dims,
        "total_score": total,
        "tier": tier_for_score(total),
        "tags": _clean_tags(parsed.get("tags"), fallback_topic=fallback_topic),
        "reason": str(parsed.get("reason") or "综合多维度评估生成").strip()[:160],
    }


def _allows_scoring(db, post_id: int) -> bool:
    # A display name is not proof of provenance. Every linked source must consent.
    row = db.execute("""SELECT min(coalesce(s.allow_ai, 0)) FROM entries e
        LEFT JOIN sources s ON s.id=e.source_id WHERE e.post=?""", (post_id,)).fetchone()
    return row[0] == 1


def run_post_score(
    directory,
    post_id: int,
    *,
    force: bool = False,
    transport,
    master_key: bytes | None,
    now=time,
    job_id: int | None = None,
    check_cancel=None,
) -> dict:
    from .ai import _get_settings

    ts = int(now())
    with database(directory) as db:
        post = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        if not post:
            raise HTTPException(404, "找不到文章")
        content_hash = _compute_score_hash(post)
        if not force:
            existing = db.execute("SELECT * FROM post_scores WHERE post_id=?", (post_id,)).fetchone()
            if (
                existing is not None
                and str(existing["content_hash"]) == content_hash
                and str(existing["rule_version"]) == SCORE_RULE_VERSION
            ):
                return _format_score_row(existing, post, cached=True)
        screen = screen_post_locally(db, post)
        settings = _get_settings(db)
        ai_enabled = bool(settings["enabled"])
        allow_ai = _allows_scoring(db, post_id)
        local_data = score_post_locally(db, post, screen)

        if not screen["is_candidate"] or not ai_enabled or not allow_ai:
            _persist_score(db, post_id, content_hash, local_data, ts)
            row = db.execute("SELECT * FROM post_scores WHERE post_id=?", (post_id,)).fetchone()
            return _format_score_row(row, post, cached=False)

        if not force:
            shared = db.execute("""SELECT * FROM post_scores
                WHERE content_hash=? AND rule_version=? AND source_kind='ai'
                ORDER BY updated_at DESC LIMIT 1""", (content_hash, SCORE_RULE_VERSION)).fetchone()
            if shared:
                data = dict(shared)
                data["tags"] = json.loads(shared["tags_json"])
                data["dimensions"] = {key: shared["dim_" + key] for key in DIMENSION_ORDER}
                # Keep the original ledger/result owned by its article.
                data["result_id"] = None
                _persist_score(db, post_id, content_hash, data, ts)
                row = db.execute("SELECT * FROM post_scores WHERE post_id=?", (post_id,)).fetchone()
                return _format_score_row(row, post)

    # Candidate + AI enabled + source allowed: call AI with public content only.
    title = str(post["title"] or "").strip()
    topic = str(post["topic"] or "").strip()
    post_kind = str(post["post_kind"] or "article")
    content_kind = str(post["content_kind"] or "summary")
    body = _effective_text(post)[:4000]
    user_payload = json.dumps(
        {
            "title": title,
            "post_kind": post_kind,
            "content_kind": content_kind,
            "text": body,
        },
        ensure_ascii=False,
    )
    messages = [
        {
            "role": "system",
            "content": (
                "Evaluate article reading worthiness in Simplified Chinese. "
                "Do NOT penalize short forum posts for length. If text is genuinely insufficient, "
                'return {"insufficient_evidence": true, "tags": [], "reason": "..."}. '
                "Otherwise return JSON only with: "
                '"dimensions": {"info_value": 0-25, "depth": 0-20, "credibility": 0-20, '
                '"novelty": 0-15, "utility": 0-10, "expression": 0-10}, '
                '"tags": [max 2 concise Chinese value tags], "reason": "one specific sentence".'
            ),
        },
        {"role": "user", "content": user_payload},
    ]

    try:
        res, settled, meta = ai_runtime.execute_routed_call(
            directory,
            task_type="score",
            post_id=post_id,
            messages=messages,
            max_tokens=DEFAULT_SCORE_MAX_OUTPUT_TOKENS,
            est_input_tokens=ai_reading._estimate_input_tokens(user_payload),
            transport=transport,
            master_key=master_key,
            now=now,
            temperature=0.1,
            job_id=job_id,
            check_cancel=check_cancel,
        )
        parsed = _parse_ai_score_response(res.text, fallback_topic=topic)
        if parsed is None:
            raise ai_providers.ProviderError("format_error", "评分结果格式无效", error_code="bad_response")
    except ai_providers.ProviderError as err:
        if job_id is not None and err.category == "cancelled":
            raise HTTPException(err.http_status or 502, err.message) from err
        with database(directory) as db:
            fallback = dict(local_data)
            fallback["evidence_note"] = "AI 评分不可用，已回退本地规则"
            _persist_score(db, post_id, content_hash, fallback, int(now()))
            row = db.execute("SELECT * FROM post_scores WHERE post_id=?", (post_id,)).fetchone()
        if job_id is not None and err.billing_uncertain:
            # Keep the local result readable while the worker tracks unsettled charges.
            raise HTTPException(err.http_status or 502, err.message) from err
        return _format_score_row(row, post, cached=False)

    ts_done = int(now())
    score_data = {
        "screen_status": "insufficient_evidence" if parsed["insufficient_evidence"] else "candidate",
        "screen_reason": screen["screen_reason"],
        "is_candidate": not parsed["insufficient_evidence"],
        "source_kind": "ai",
        "total_score": parsed["total_score"],
        "tier": parsed["tier"],
        "dimensions": parsed["dimensions"],
        "tags": parsed["tags"],
        "reason": parsed["reason"],
        "evidence_note": (
            "信息不足，暂不评分（不判零分）"
            if parsed["insufficient_evidence"]
            else ("基于全文评估" if content_kind in ("full", "extracted") else "仅基于摘录评估")
        ),
        "provider_name": meta["provider_name"],
        "model_id": meta["model_id"],
        "result_id": None,
    }
    result_payload = json.dumps(
        {
            "total_score": score_data["total_score"],
            "tier": score_data["tier"],
            "dimensions": score_data["dimensions"],
            "tags": score_data["tags"],
            "reason": score_data["reason"],
        },
        ensure_ascii=False,
    )
    with database(directory) as db:
        cur = db.execute(
            """INSERT INTO ai_results(
                post_id, task_type, target_lang, content_hash, rule_version,
                source_text, result_text, result_json, status,
                total_segments, completed_segments, input_basis,
                provider_name, model_id, ledger_id, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,'ready',1,1,?,?,?,?,?,?)""",
            (
                post_id,
                "score",
                "zh-Hans",
                content_hash,
                SCORE_RULE_VERSION,
                title,
                score_data["reason"],
                result_payload,
                content_kind,
                meta["provider_name"],
                meta["model_id"],
                settled["id"],
                ts_done,
                ts_done,
            ),
        )
        score_data["result_id"] = int(cur.lastrowid)
        _persist_score(db, post_id, content_hash, score_data, ts_done)
        row = db.execute("SELECT * FROM post_scores WHERE post_id=?", (post_id,)).fetchone()
    return _format_score_row(row, post, cached=False)


def run_batch_screening_and_scoring(
    directory,
    *,
    post_ids: list[int] | None = None,
    include_summary: bool = True,
    force: bool = False,
    transport,
    master_key: bytes | None,
    now=time,
) -> dict:
    from .ai import _get_settings

    with database(directory) as db:
        settings = _get_settings(db)
        ai_enabled = bool(settings["enabled"])
        if post_ids:
            placeholders = ",".join("?" for _ in post_ids)
            rows = db.execute(
                f"SELECT * FROM posts WHERE id IN ({placeholders}) ORDER BY id ASC",
                post_ids,
            ).fetchall()
        else:
            rows = db.execute("SELECT * FROM posts ORDER BY id DESC LIMIT 50").fetchall()

    counts = {
        "total": len(rows),
        "candidates": 0,
        "skipped_duplicate": 0,
        "skipped_promo": 0,
        "skipped_reprint": 0,
        "skipped_insufficient": 0,
        "summary_calls_made": 0,
        "summary_calls_saved": 0,
        "ai_scored": 0,
        "local_scored": 0,
    }
    items: list[dict] = []
    for row in rows:
        pid = int(row["id"])
        with database(directory) as db:
            screen = screen_post_locally(db, row)
            allow_ai = _allows_scoring(db, pid)
        if not screen["is_candidate"]:
            st = screen["screen_status"]
            if st == "duplicate":
                counts["skipped_duplicate"] += 1
            elif st == "filtered_promo":
                counts["skipped_promo"] += 1
            elif st == "reprint":
                counts["skipped_reprint"] += 1
            elif st == "insufficient_evidence":
                counts["skipped_insufficient"] += 1
            counts["summary_calls_saved"] += 1
            scored = run_post_score(
                directory, pid, force=force, transport=transport, master_key=master_key, now=now
            )
            counts["local_scored"] += 1
            items.append(scored)
            continue

        counts["candidates"] += 1
        if include_summary and ai_enabled and allow_ai:
            try:
                s_res = ai_reading.run_summary(
                    directory, pid, force=False, transport=transport, master_key=master_key, now=now
                )
                if not s_res.get("cached") and s_res.get("model_id") != "local-rule":
                    counts["summary_calls_made"] += 1
            except HTTPException:
                pass
        scored = run_post_score(
            directory, pid, force=force, transport=transport, master_key=master_key, now=now
        )
        if scored["source_kind"] == "ai":
            counts["ai_scored"] += 1
        else:
            counts["local_scored"] += 1
        items.append(scored)

    return {"rule_version": SCORE_RULE_VERSION, "weights": dict(SCORE_WEIGHTS), **counts, "items": items}


def attach_scores(db, items: list[dict], raw_rows: list) -> None:
    if not items or not raw_rows:
        return
    row_by_id = {int(r["id"]): r for r in raw_rows}
    ids = list(row_by_id.keys())
    placeholders = ",".join("?" for _ in ids)
    score_rows = db.execute(
        f"SELECT * FROM post_scores WHERE post_id IN ({placeholders})", ids
    ).fetchall()
    by_pid = {int(r["post_id"]): r for r in score_rows}
    for item in items:
        pid = int(item["id"])
        srow = by_pid.get(pid)
        if srow is not None:
            item["ai_score"] = _format_score_row(srow, row_by_id.get(pid), cached=True)


class ScoreActionPayload(BaseModel):
    force: bool = False


class ScreeningRunPayload(BaseModel):
    post_ids: list[int] | None = Field(default=None, max_length=100)
    include_summary: bool = True
    force: bool = False


def register_scoring(routes, directory, *, now=time, transport, current_master_key):
    @routes.get("/v1/posts/{post_id}/ai/score")
    def get_post_score(post_id: int):
        with database(directory) as db:
            prow = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
            if not prow:
                raise HTTPException(404, "找不到文章")
            srow = db.execute("SELECT * FROM post_scores WHERE post_id=?", (post_id,)).fetchone()
        result = _format_score_row(srow, prow) if srow is not None else None
        return {
            "result": result,
            "features": result["features"] if result else _article_features(prow),
            "rule_version": SCORE_RULE_VERSION,
            "weights": dict(SCORE_WEIGHTS),
        }

    @routes.post("/v1/posts/{post_id}/ai/score")
    def post_post_score(post_id: int, payload: ScoreActionPayload | None = None):
        opts = payload or ScoreActionPayload()
        return run_post_score(
            directory,
            post_id,
            force=opts.force,
            transport=transport,
            master_key=current_master_key(),
            now=now,
        )

    @routes.post("/v1/ai/screening/run")
    def post_screening_run(payload: ScreeningRunPayload | None = None):
        opts = payload or ScreeningRunPayload()
        return run_batch_screening_and_scoring(
            directory,
            post_ids=opts.post_ids,
            include_summary=opts.include_summary,
            force=opts.force,
            transport=transport,
            master_key=current_master_key(),
            now=now,
        )
