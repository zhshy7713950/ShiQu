"""M8 Chinese reading, caching, auto title translation, bilingual full translation, dual-layer summary, and local feedback."""

from __future__ import annotations

import hashlib
import json
import re
from time import time

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import ai_providers, ai_runtime, source
from .storage import database

TITLE_RULE_VERSION = "title_v1"
FULL_RULE_VERSION = "full_v1"
SUMMARY_RULE_VERSION = "summary_v1"

PLACEHOLDER_BODY = "订阅未提供摘要，请查看原文。"
DEFAULT_TITLE_MAX_OUTPUT_TOKENS = 256
DEFAULT_SEGMENT_MAX_OUTPUT_TOKENS = 512
DEFAULT_SUMMARY_MAX_OUTPUT_TOKENS = 512

VALID_TARGET_TYPES = (
    "title_translate",
    "full_translate",
    "summary",
    "score",
    "comments",
    "events",
    "edition",
)
VALID_ISSUE_TYPES = (
    "inaccurate",
    "omission",
    "hallucination",
    "bad_format",
    "tone",
    "other",
)

_TRANSLATABLE_BLOCK_TYPES = {"heading", "paragraph", "list_item", "blockquote"}
_KANA_HANGUL_RE = re.compile(r"[\u3040-\u30ff\uac00-\ud7af]")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_NON_CJK_ALPHA_RE = re.compile(r"[A-Za-z\u00c0-\u024f\u0400-\u04ff]")


def _rule_version_for(task_type: str) -> str:
    if task_type == "title_translate":
        return TITLE_RULE_VERSION
    if task_type == "full_translate":
        return FULL_RULE_VERSION
    if task_type == "summary":
        return SUMMARY_RULE_VERSION
    return "v1"


def _sha16(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _estimate_input_tokens(text: str) -> int:
    return max(16, (len(text.encode("utf-8")) + 2) // 3 + 48)


def _clean_short_excerpt(post_row) -> str:
    title = str(post_row["title"] or "").strip()
    raw = str(post_row["excerpt"] or "").strip()
    if not raw:
        body = str(post_row["body"] or "").strip()
        if body and body != PLACEHOLDER_BODY and len(body) <= 300:
            raw = body
    if not raw or raw == PLACEHOLDER_BODY or raw == title or title.startswith(raw):
        return ""
    return raw[:300]


def _effective_blocks(post_row) -> list[dict]:
    post_id = int(post_row["id"])
    raw_blocks = post_row["blocks"] if "blocks" in post_row.keys() else None
    blocks = source._rewrite_blocks_for_post(post_id, raw_blocks) if raw_blocks else []
    if blocks:
        return blocks
    body = str(post_row["body"] or "").strip()
    if not body or body == PLACEHOLDER_BODY:
        return []
    parts = [p.strip() for p in re.split(r"\n{2,}", body) if p.strip()]
    if not parts:
        parts = [body]
    return [{"type": "paragraph", "text": p} for p in parts]


def _effective_body_text(post_row) -> str:
    blocks = _effective_blocks(post_row)
    text_parts = [
        str(b.get("text") or "").strip()
        for b in blocks
        if b.get("type") in _TRANSLATABLE_BLOCK_TYPES and str(b.get("text") or "").strip()
    ]
    if text_parts:
        return "\n\n".join(text_parts)
    body = str(post_row["body"] or "").strip()
    if body == PLACEHOLDER_BODY:
        body = ""
    if body:
        return body
    return _clean_short_excerpt(post_row)


def compute_content_hash(post_row, task_type: str) -> str:
    if task_type == "title_translate":
        title = str(post_row["title"] or "").strip()
        excerpt = _clean_short_excerpt(post_row)
        raw = json.dumps({"t": title, "e": excerpt}, ensure_ascii=False, sort_keys=True)
        return _sha16(raw)
    if task_type == "full_translate":
        blocks = _effective_blocks(post_row)
        trans_texts = [
            {"i": idx, "type": b.get("type"), "text": str(b.get("text") or "").strip()}
            for idx, b in enumerate(blocks)
            if b.get("type") in _TRANSLATABLE_BLOCK_TYPES and str(b.get("text") or "").strip()
        ]
        raw = json.dumps(trans_texts, ensure_ascii=False, sort_keys=True)
        return _sha16(raw)
    if task_type == "summary":
        title = str(post_row["title"] or "").strip()
        ck = str(post_row["content_kind"] or "summary") if "content_kind" in post_row.keys() else "summary"
        pk = str(post_row["post_kind"] or "article") if "post_kind" in post_row.keys() else "article"
        body = _effective_body_text(post_row)
        raw = json.dumps({"t": title, "ck": ck, "pk": pk, "b": body}, ensure_ascii=False, sort_keys=True)
        return _sha16(raw)
    return _sha16(str(post_row["title"] or "").strip())


def is_foreign_text(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return False
    if _KANA_HANGUL_RE.search(s):
        return True
    cjk_count = len(_CJK_RE.findall(s))
    alpha_count = len(_NON_CJK_ALPHA_RE.findall(s))
    total = cjk_count + alpha_count
    if total == 0:
        return False
    ratio = cjk_count / total
    if (cjk_count >= 2 and ratio >= 0.25) or (cjk_count >= 4 and ratio >= 0.15):
        return False
    return alpha_count >= 3


def needs_auto_title_translate(title: str, excerpt: str) -> bool:
    return is_foreign_text(title) or is_foreign_text(excerpt)


def _check_source_allow_ai(db, post_row) -> bool:
    post_id = int(post_row["id"])
    src_row = db.execute(
        """SELECT coalesce(s.allow_ai, 0) AS allow_ai FROM entries e
        LEFT JOIN sources s ON s.id = e.source_id
        WHERE e.post = ? ORDER BY s.allow_ai ASC LIMIT 1""",
        (post_id,),
    ).fetchone()
    if src_row is None and post_row["source"]:
        src_row = db.execute(
            "SELECT allow_ai FROM sources WHERE name = ? LIMIT 1",
            (post_row["source"],),
        ).fetchone()
    if src_row is None:
        return True
    return bool(src_row["allow_ai"])


def _safe_parse_json(raw_text: str) -> dict | None:
    text = (raw_text or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
        text = re.sub(r"\s*```$", "", text).strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        pass
    m = re.search(r"\{.*\}", text, flags=re.S)
    if m:
        try:
            parsed = json.loads(m.group(0))
            return parsed if isinstance(parsed, dict) else None
        except ValueError:
            pass
    return None


def _is_legacy_title_fresh(row, post_row) -> bool:
    if row["task_type"] != "title_translate" or row["result_json"]:
        return False
    title = str(post_row["title"] or "").strip()
    return row["source_text"] == title and row["content_hash"] == _sha16(title)


def find_cached_result(
    db,
    post_id: int,
    task_type: str,
    target_lang: str,
    content_hash: str,
    rule_version: str,
    *,
    post_row=None,
    statuses: tuple[str, ...] = ("ready",),
):
    placeholders = ",".join("?" for _ in statuses)
    row = db.execute(
        f"""SELECT r.*, l.input_tokens, l.output_tokens, l.reasoning_tokens,
            l.actual_micro_yuan, l.pricing_tier
        FROM ai_results r
        LEFT JOIN ai_ledger l ON l.id = r.ledger_id
        WHERE r.post_id = ? AND r.task_type = ? AND r.target_lang = ?
            AND r.content_hash = ? AND r.rule_version = ?
            AND r.status IN ({placeholders})
        ORDER BY r.id DESC LIMIT 1""",
        [post_id, task_type, target_lang, content_hash, rule_version, *statuses],
    ).fetchone()
    if row is not None:
        return row
    if task_type == "title_translate" and post_row is not None and "ready" in statuses:
        title = str(post_row["title"] or "").strip()
        legacy_hash = _sha16(title)
        legacy = db.execute(
            """SELECT r.*, l.input_tokens, l.output_tokens, l.reasoning_tokens,
                l.actual_micro_yuan, l.pricing_tier
            FROM ai_results r
            LEFT JOIN ai_ledger l ON l.id = r.ledger_id
            WHERE r.post_id = ? AND r.task_type = 'title_translate' AND r.target_lang = ?
                AND r.content_hash = ? AND r.result_json IS NULL AND r.status = 'ready'
            ORDER BY r.id DESC LIMIT 1""",
            (post_id, target_lang, legacy_hash),
        ).fetchone()
        if legacy is not None and legacy["source_text"] == title:
            return legacy
    return None


def _format_title_result(row, post_row, *, cached: bool = False) -> dict:
    current_hash = compute_content_hash(post_row, "title_translate")
    keys = set(row.keys())
    rule_ver = str(row["rule_version"]) if "rule_version" in keys and row["rule_version"] else TITLE_RULE_VERSION
    is_stale = (row["content_hash"] != current_hash or rule_ver != TITLE_RULE_VERSION) and not _is_legacy_title_fresh(row, post_row)
    parsed = _safe_parse_json(row["result_json"]) if ("result_json" in keys and row["result_json"]) else None
    translated_title = (parsed.get("translated_title") if parsed else None) or row["result_text"]
    original_title = (parsed.get("original_title") if parsed else None) or row["source_text"]
    original_excerpt = (parsed.get("original_excerpt") if parsed else None) or ""
    translated_excerpt = (parsed.get("translated_excerpt") if parsed else None) or ""
    in_tok = int(row["input_tokens"] or 0) if "input_tokens" in keys else 0
    out_tok = int(row["output_tokens"] or 0) if "output_tokens" in keys else 0
    reason_tok = int(row["reasoning_tokens"] or 0) if "reasoning_tokens" in keys else 0
    actual_micro = row["actual_micro_yuan"] if "actual_micro_yuan" in keys else None
    pricing_tier = (row["pricing_tier"] or "unknown") if "pricing_tier" in keys else "unknown"
    return {
        "id": int(row["id"]),
        "post_id": int(row["post_id"]),
        "original_title": str(original_title),
        "translated_title": str(translated_title),
        "original_excerpt": str(original_excerpt),
        "translated_excerpt": str(translated_excerpt),
        "provider_name": str(row["provider_name"] or ""),
        "model_id": str(row["model_id"] or ""),
        "pricing_tier": str(pricing_tier),
        "content_hash": str(row["content_hash"]),
        "current_content_hash": current_hash,
        "rule_version": rule_ver,
        "is_stale": bool(is_stale),
        "cached": bool(cached),
        "ledger_id": row["ledger_id"],
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "reasoning_tokens": reason_tok,
        "actual_micro_yuan": actual_micro,
        "created_at": int(row["created_at"]),
        "usage": {
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "reasoning_tokens": reason_tok,
            "actual_micro_yuan": actual_micro,
        },
    }


def _format_full_result(row, post_row, *, cached: bool = False) -> dict:
    current_hash = compute_content_hash(post_row, "full_translate")
    keys = set(row.keys())
    rule_ver = str(row["rule_version"]) if "rule_version" in keys and row["rule_version"] else FULL_RULE_VERSION
    status = str(row["status"]) if "status" in keys and row["status"] else "ready"
    is_stale = row["content_hash"] != current_hash or rule_ver != FULL_RULE_VERSION
    parsed = _safe_parse_json(row["result_json"]) if ("result_json" in keys and row["result_json"]) else {}
    parsed = parsed or {}
    segments = parsed.get("segments") if isinstance(parsed.get("segments"), list) else []
    total_seg = int(row["total_segments"]) if "total_segments" in keys else len(segments)
    done_seg = int(row["completed_segments"]) if "completed_segments" in keys else len(segments)
    err_code = str(parsed.get("error_code") or "")
    err_msg = str(parsed.get("error_message") or "")
    in_tok = int(row["input_tokens"] or 0) if "input_tokens" in keys else 0
    out_tok = int(row["output_tokens"] or 0) if "output_tokens" in keys else 0
    reason_tok = int(row["reasoning_tokens"] or 0) if "reasoning_tokens" in keys else 0
    actual_micro = row["actual_micro_yuan"] if "actual_micro_yuan" in keys else None
    pricing_tier = (row["pricing_tier"] or "unknown") if "pricing_tier" in keys else "unknown"
    return {
        "id": int(row["id"]),
        "post_id": int(row["post_id"]),
        "target_lang": str(row["target_lang"] or "zh-Hans"),
        "status": status,
        "segments": segments,
        "total_segments": total_seg,
        "completed_segments": done_seg,
        "can_resume": status == "partial" and done_seg < total_seg and not is_stale,
        "error_code": err_code,
        "error_message": err_msg,
        "provider_name": str(row["provider_name"] or ""),
        "model_id": str(row["model_id"] or ""),
        "pricing_tier": str(pricing_tier),
        "content_hash": str(row["content_hash"]),
        "current_content_hash": current_hash,
        "rule_version": rule_ver,
        "is_stale": bool(is_stale),
        "cached": bool(cached),
        "created_at": int(row["created_at"]),
        "updated_at": int(row["updated_at"] or row["created_at"]) if "updated_at" in keys else int(row["created_at"]),
        "usage": {
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "reasoning_tokens": reason_tok,
            "actual_micro_yuan": actual_micro,
        },
    }


def _format_summary_result(row, post_row, *, cached: bool = False) -> dict:
    current_hash = compute_content_hash(post_row, "summary")
    keys = set(row.keys())
    rule_ver = str(row["rule_version"]) if "rule_version" in keys and row["rule_version"] else SUMMARY_RULE_VERSION
    is_stale = row["content_hash"] != current_hash or rule_ver != SUMMARY_RULE_VERSION
    parsed = _safe_parse_json(row["result_json"]) if ("result_json" in keys and row["result_json"]) else {}
    parsed = parsed or {}
    basis = str(parsed.get("basis") or (row["input_basis"] if "input_basis" in keys else "") or "excerpt_only")
    basis_label = str(parsed.get("basis_label") or _basis_label(basis))
    points = parsed.get("key_points") if isinstance(parsed.get("key_points"), list) else []
    in_tok = int(row["input_tokens"] or 0) if "input_tokens" in keys else 0
    out_tok = int(row["output_tokens"] or 0) if "output_tokens" in keys else 0
    reason_tok = int(row["reasoning_tokens"] or 0) if "reasoning_tokens" in keys else 0
    actual_micro = row["actual_micro_yuan"] if "actual_micro_yuan" in keys else None
    pricing_tier = (row["pricing_tier"] or "unknown") if "pricing_tier" in keys else "unknown"
    return {
        "id": int(row["id"]),
        "post_id": int(row["post_id"]),
        "basis": basis,
        "basis_label": basis_label,
        "short_summary": str(parsed.get("short_summary") or row["result_text"] or ""),
        "key_points": points,
        "short_post_original": str(parsed.get("short_post_original") or ""),
        "preserve_original": bool(parsed.get("preserve_original", False)),
        "notice": str(parsed.get("notice") or ""),
        "provider_name": str(row["provider_name"] or ""),
        "model_id": str(row["model_id"] or ""),
        "pricing_tier": str(pricing_tier),
        "content_hash": str(row["content_hash"]),
        "current_content_hash": current_hash,
        "rule_version": rule_ver,
        "is_stale": bool(is_stale),
        "cached": bool(cached),
        "created_at": int(row["created_at"]),
        "usage": {
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "reasoning_tokens": reason_tok,
            "actual_micro_yuan": actual_micro,
        },
    }


def _basis_label(basis: str) -> str:
    return {
        "full": "基于全文",
        "extracted": "基于已补全正文",
        "excerpt_only": "基于摘录",
        "short_post": "短帖原文",
        "insufficient": "内容不足",
    }.get(basis, "基于摘录")


def attach_ai_results(db, items: list[dict], raw_rows: list, *, include_full: bool = False) -> None:
    """Batch-attach cached ai_title, ai_summary (and optionally ai_full_translation) to hydrated posts."""
    if not items or not raw_rows:
        return
    row_by_id = {int(r["id"]): r for r in raw_rows}
    ids = list(row_by_id.keys())
    placeholders = ",".join("?" for _ in ids)
    tasks = ("title_translate", "summary", "full_translate") if include_full else ("title_translate", "summary")
    t_ph = ",".join("?" for _ in tasks)
    rows = db.execute(
        f"""SELECT r.*, l.input_tokens, l.output_tokens, l.reasoning_tokens,
            l.actual_micro_yuan, l.pricing_tier
        FROM ai_results r
        LEFT JOIN ai_ledger l ON l.id = r.ledger_id
        WHERE r.post_id IN ({placeholders}) AND r.task_type IN ({t_ph})
        ORDER BY r.id DESC""",
        [*ids, *tasks],
    ).fetchall()
    latest: dict[tuple[int, str], object] = {}
    for r in rows:
        key = (int(r["post_id"]), str(r["task_type"]))
        if key not in latest:
            latest[key] = r
    for item in items:
        pid = int(item["id"])
        prow = row_by_id.get(pid)
        if prow is None:
            continue
        t_row = latest.get((pid, "title_translate"))
        if t_row is not None:
            item["ai_title"] = _format_title_result(t_row, prow, cached=True)
        s_row = latest.get((pid, "summary"))
        if s_row is not None:
            item["ai_summary"] = _format_summary_result(s_row, prow, cached=True)
        if include_full:
            f_row = latest.get((pid, "full_translate"))
            if f_row is not None:
                item["ai_full_translation"] = _format_full_result(f_row, prow, cached=True)


def get_post_ai_bundle(directory, post_id: int, target_lang: str = "zh-Hans") -> dict:
    with database(directory) as db:
        prow = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        if not prow:
            raise HTTPException(404, "找不到文章")
        out = {}
        for ttype, fmt_fn, key in (
            ("title_translate", _format_title_result, "title_translate"),
            ("full_translate", _format_full_result, "full_translate"),
            ("summary", _format_summary_result, "summary"),
        ):
            r = db.execute(
                """SELECT r.*, l.input_tokens, l.output_tokens, l.reasoning_tokens,
                    l.actual_micro_yuan, l.pricing_tier
                FROM ai_results r
                LEFT JOIN ai_ledger l ON l.id = r.ledger_id
                WHERE r.post_id = ? AND r.task_type = ? AND r.target_lang = ?
                ORDER BY r.id DESC LIMIT 1""",
                (post_id, ttype, target_lang),
            ).fetchone()
            out[key] = fmt_fn(r, prow, cached=True) if r is not None else None
        return out


# ---------------- Card 35: Auto Title & Short Excerpt Translation ----------------


def maybe_enqueue_auto_translations(
    directory,
    new_post_ids: list[int],
    *,
    source_allow_ai: bool,
    now=time,
) -> int:
    """Enqueue background title translations ONLY for newly inserted, permitted foreign posts."""
    if not new_post_ids or not source_allow_ai:
        return 0
    with database(directory) as db:
        settings = db.execute("SELECT enabled FROM ai_settings WHERE id=1").fetchone()
        if not settings or not bool(settings["enabled"]):
            return 0
        placeholders = ",".join("?" for _ in new_post_ids)
        rows = db.execute(
            f"SELECT id, title, excerpt, body FROM posts WHERE id IN ({placeholders}) ORDER BY id ASC",
            new_post_ids,
        ).fetchall()
    enqueued = 0
    for row in rows:
        title = str(row["title"] or "").strip()
        excerpt = _clean_short_excerpt(row)
        if not needs_auto_title_translate(title, excerpt):
            continue
        _job, deduped = ai_runtime.enqueue_job(
            directory,
            post_id=int(row["id"]),
            task_type="title_translate",
            target_lang="zh-Hans",
            text=json.dumps({"t": title, "e": excerpt}, ensure_ascii=False),
            interactive=False,
            priority=ai_runtime.DEFAULT_TASK_PRIORITY["title_translate"],
            now=now,
        )
        if not deduped:
            enqueued += 1
    return enqueued


def _parse_title_excerpt_response(
    raw_text: str, *, expect_excerpt: bool
) -> tuple[str, str]:
    if expect_excerpt:
        parsed = _safe_parse_json(raw_text)
        if parsed and parsed.get("title"):
            return str(parsed.get("title") or "").strip(), str(parsed.get("excerpt") or "").strip()
    return raw_text.strip(), ""


def run_title_translate(
    directory,
    post_id: int,
    *,
    target_lang: str = "zh-Hans",
    force: bool = False,
    transport,
    master_key: bytes | None,
    now=time,
    job_id: int | None = None,
    check_cancel=None,
) -> dict:
    from .ai import _get_settings

    with database(directory) as db:
        post = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        if not post:
            raise HTTPException(404, "找不到文章")
        title_text = str(post["title"] or "").strip()
        if not title_text:
            raise HTTPException(400, "文章标题为空")
        excerpt_text = _clean_short_excerpt(post)
        content_hash = compute_content_hash(post, "title_translate")

        # Card 34: Cache hit works even if default model changed, key rotated, or AI switched off.
        if not force:
            cached = find_cached_result(
                db,
                post_id,
                "title_translate",
                target_lang,
                content_hash,
                TITLE_RULE_VERSION,
                post_row=post,
            )
            if cached is not None:
                return _format_title_result(cached, post, cached=True)

        settings = _get_settings(db)
        if not settings["enabled"]:
            raise HTTPException(409, "AI 功能已关闭，当前保留原文")
        if not _check_source_allow_ai(db, post):
            raise HTTPException(403, "该来源未允许 AI 处理，当前保留原文")

    translate_excerpt = bool(excerpt_text and is_foreign_text(excerpt_text))
    if translate_excerpt:
        user_payload = json.dumps({"title": title_text, "excerpt": excerpt_text}, ensure_ascii=False)
        messages = [
            {
                "role": "system",
                "content": (
                    "Translate the news title and short excerpt into concise, natural Simplified Chinese. "
                    'Return JSON only: {"title": "...", "excerpt": "..."}.'
                ),
            },
            {"role": "user", "content": user_payload},
        ]
        est_text = user_payload
    else:
        messages = [
            {
                "role": "system",
                "content": "Translate the given news headline into concise, natural Simplified Chinese. Return only the translated headline.",
            },
            {"role": "user", "content": title_text},
        ]
        est_text = title_text

    try:
        result, settled, meta = ai_runtime.execute_routed_call(
            directory,
            task_type="title_translate",
            post_id=post_id,
            messages=messages,
            max_tokens=DEFAULT_TITLE_MAX_OUTPUT_TOKENS,
            est_input_tokens=_estimate_input_tokens(est_text),
            transport=transport,
            master_key=master_key,
            now=now,
            temperature=0.2,
            job_id=job_id,
            check_cancel=check_cancel,
        )
    except ai_providers.ProviderError as err:
        status = err.http_status or (504 if err.error_code == "timeout" else 502)
        raise HTTPException(status, err.message) from err

    translated_title, translated_excerpt = _parse_title_excerpt_response(
        result.text, expect_excerpt=translate_excerpt
    )
    if not translated_title:
        translated_title = result.text.strip()

    ts = int(now())
    result_payload = json.dumps(
        {
            "original_title": title_text,
            "translated_title": translated_title,
            "original_excerpt": excerpt_text if translate_excerpt else "",
            "translated_excerpt": translated_excerpt,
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
            ) VALUES(?,?,?,?,?,?,?,?,'ready',1,1,'title',?,?,?,?,?)""",
            (
                post_id,
                "title_translate",
                target_lang,
                content_hash,
                TITLE_RULE_VERSION,
                title_text,
                translated_title,
                result_payload,
                meta["provider_name"],
                meta["model_id"],
                settled["id"],
                ts,
                ts,
            ),
        )
        row = db.execute(
            """SELECT r.*, l.input_tokens, l.output_tokens, l.reasoning_tokens,
                l.actual_micro_yuan, l.pricing_tier
            FROM ai_results r LEFT JOIN ai_ledger l ON l.id = r.ledger_id
            WHERE r.id=?""",
            (cur.lastrowid,),
        ).fetchone()
    return _format_title_result(row, post, cached=False)


# ---------------- Card 36: On-Demand Segmented Full-Text Translation ----------------


def build_translation_segments(post_row) -> list[dict]:
    """Build ordered translation segments skipping image and code blocks."""
    blocks = _effective_blocks(post_row)
    items = []
    for idx, blk in enumerate(blocks):
        btype = blk.get("type")
        text = str(blk.get("text") or "").strip()
        if btype in _TRANSLATABLE_BLOCK_TYPES and text:
            items.append({"block_index": idx, "type": btype, "text": text})
    if not items:
        return []
    # 1 block per segment up to 15 blocks for exact 1:1 streaming display; group adjacent pairs beyond 15.
    if len(items) <= 15:
        return [{"segment_index": i, "items": [it]} for i, it in enumerate(items)]
    grouped = []
    seg_idx = 0
    for i in range(0, len(items), 2):
        grouped.append({"segment_index": seg_idx, "items": items[i : i + 2]})
        seg_idx += 1
    return grouped


def _parse_grouped_translation(raw_text: str, seg_items: list[dict]) -> list[str]:
    if len(seg_items) == 1:
        return [raw_text.strip()]
    parsed = _safe_parse_json(raw_text)
    if parsed and isinstance(parsed.get("items"), list) and len(parsed["items"]) == len(seg_items):
        return [str(x).strip() for x in parsed["items"]]
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    if len(lines) == len(seg_items):
        return lines
    return [raw_text.strip()] + [""] * (len(seg_items) - 1)


def _persist_full_progress(
    db,
    *,
    result_row_id: int | None,
    post_id: int,
    target_lang: str,
    content_hash: str,
    segments_done: list[dict],
    total_segments: int,
    status: str,
    provider_name: str,
    model_id: str,
    ledger_id: int | None,
    error_code: str = "",
    error_message: str = "",
    ts: int,
) -> int:
    combined_text = "\n\n".join(s.get("translated", "") for s in segments_done if s.get("translated"))
    payload = json.dumps(
        {
            "segments": segments_done,
            "error_code": error_code,
            "error_message": error_message,
        },
        ensure_ascii=False,
    )
    if result_row_id is not None:
        db.execute(
            """UPDATE ai_results SET result_text=?, result_json=?, status=?,
                total_segments=?, completed_segments=?,
                provider_name=?, model_id=?, ledger_id=coalesce(?, ledger_id), updated_at=?
            WHERE id=?""",
            (
                combined_text,
                payload,
                status,
                total_segments,
                len(segments_done),
                provider_name,
                model_id,
                ledger_id,
                ts,
                result_row_id,
            ),
        )
        return result_row_id
    cur = db.execute(
        """INSERT INTO ai_results(
            post_id, task_type, target_lang, content_hash, rule_version,
            source_text, result_text, result_json, status,
            total_segments, completed_segments, input_basis,
            provider_name, model_id, ledger_id, created_at, updated_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            post_id,
            "full_translate",
            target_lang,
            content_hash,
            FULL_RULE_VERSION,
            f"{total_segments} segments",
            combined_text,
            payload,
            status,
            total_segments,
            len(segments_done),
            "full",
            provider_name,
            model_id,
            ledger_id,
            ts,
            ts,
        ),
    )
    return int(cur.lastrowid)


def run_full_translate(
    directory,
    post_id: int,
    *,
    target_lang: str = "zh-Hans",
    force: bool = False,
    transport,
    master_key: bytes | None,
    now=time,
    job_id: int | None = None,
    check_cancel=None,
) -> dict:
    from .ai import _get_settings

    with database(directory) as db:
        post = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        if not post:
            raise HTTPException(404, "找不到文章")
        content_hash = compute_content_hash(post, "full_translate")
        seg_defs = build_translation_segments(post)
        if not seg_defs:
            raise HTTPException(400, "文章暂无可翻译正文")

        result_row_id: int | None = None
        done_items: list[dict] = []
        done_seg_count = 0
        last_provider = ""
        last_model = ""
        last_ledger_id: int | None = None

        if not force:
            cached = find_cached_result(
                db, post_id, "full_translate", target_lang, content_hash, FULL_RULE_VERSION
            )
            if cached is not None:
                return _format_full_result(cached, post, cached=True)
            partial = find_cached_result(
                db,
                post_id,
                "full_translate",
                target_lang,
                content_hash,
                FULL_RULE_VERSION,
                statuses=("partial",),
            )
            if partial is not None:
                parsed_p = _safe_parse_json(partial["result_json"]) or {}
                existing_segs = parsed_p.get("segments") if isinstance(parsed_p.get("segments"), list) else []
                done_seg_count = int(partial["completed_segments"] or 0)
                if 0 < done_seg_count < len(seg_defs):
                    result_row_id = int(partial["id"])
                    done_items = list(existing_segs)
                    last_provider = str(partial["provider_name"] or "")
                    last_model = str(partial["model_id"] or "")
                    last_ledger_id = partial["ledger_id"]

        settings = _get_settings(db)
        if not settings["enabled"]:
            raise HTTPException(409, "AI 功能已关闭，当前保留原文")
        if not _check_source_allow_ai(db, post):
            raise HTTPException(403, "该来源未允许 AI 处理，当前保留原文")

    total_segs = len(seg_defs)
    if job_id is not None:
        with database(directory) as db:
            db.execute(
                "UPDATE ai_jobs SET total_segments=?, completed_segments=?, updated_at=? WHERE id=?",
                (total_segs, done_seg_count, int(now()), job_id),
            )

    for seg_idx in range(done_seg_count, total_segs):
        if check_cancel is not None and check_cancel():
            raise HTTPException(409, "任务已取消")
        seg_items = seg_defs[seg_idx]["items"]
        if len(seg_items) == 1:
            user_content = seg_items[0]["text"]
            messages = [
                {
                    "role": "system",
                    "content": "Translate the given paragraph into natural, accurate Simplified Chinese. Keep names, numbers, negations, and uncertainties exact. Return only the translated text.",
                },
                {"role": "user", "content": user_content},
            ]
        else:
            user_content = json.dumps(
                {"items": [it["text"] for it in seg_items]}, ensure_ascii=False
            )
            messages = [
                {
                    "role": "system",
                    "content": (
                        "Translate each text item in the JSON array into natural Simplified Chinese. "
                        'Keep exact order and count. Return JSON only: {"items": ["...", "..."]}.'
                    ),
                },
                {"role": "user", "content": user_content},
            ]

        try:
            res, settled, meta = ai_runtime.execute_routed_call(
                directory,
                task_type="full_translate",
                post_id=post_id,
                messages=messages,
                max_tokens=DEFAULT_SEGMENT_MAX_OUTPUT_TOKENS,
                est_input_tokens=_estimate_input_tokens(user_content),
                transport=transport,
                master_key=master_key,
                now=now,
                temperature=0.2,
                job_id=job_id,
                check_cancel=check_cancel,
                is_segmented=True,
            )
        except ai_providers.ProviderError as err:
            if len(done_items) > 0:
                ts = int(now())
                with database(directory) as db:
                    result_row_id = _persist_full_progress(
                        db,
                        result_row_id=result_row_id,
                        post_id=post_id,
                        target_lang=target_lang,
                        content_hash=content_hash,
                        segments_done=done_items,
                        total_segments=total_segs,
                        status="partial",
                        provider_name=last_provider,
                        model_id=last_model,
                        ledger_id=last_ledger_id,
                        error_code=err.error_code,
                        error_message=err.message,
                        ts=ts,
                    )
                    if job_id is not None:
                        db.execute(
                            "UPDATE ai_jobs SET result_id=?, completed_segments=?, updated_at=? WHERE id=?",
                            (result_row_id, seg_idx, ts, job_id),
                        )
                    row = db.execute(
                        """SELECT r.*, l.input_tokens, l.output_tokens, l.reasoning_tokens,
                            l.actual_micro_yuan, l.pricing_tier
                        FROM ai_results r LEFT JOIN ai_ledger l ON l.id = r.ledger_id
                        WHERE r.id=?""",
                        (result_row_id,),
                    ).fetchone()
                return _format_full_result(row, post, cached=False)
            status = err.http_status or (504 if err.error_code == "timeout" else 502)
            raise HTTPException(status, err.message) from err

        translated_list = _parse_grouped_translation(res.text, seg_items)
        for it, tr in zip(seg_items, translated_list):
            done_items.append(
                {
                    "block_index": it["block_index"],
                    "segment_index": seg_idx,
                    "original": it["text"],
                    "translated": tr,
                }
            )
        last_provider = meta["provider_name"]
        last_model = meta["model_id"]
        last_ledger_id = settled["id"]
        new_done = seg_idx + 1
        status_now = "ready" if new_done >= total_segs else "partial"
        ts = int(now())
        with database(directory) as db:
            result_row_id = _persist_full_progress(
                db,
                result_row_id=result_row_id,
                post_id=post_id,
                target_lang=target_lang,
                content_hash=content_hash,
                segments_done=done_items,
                total_segments=total_segs,
                status=status_now,
                provider_name=last_provider,
                model_id=last_model,
                ledger_id=last_ledger_id,
                ts=ts,
            )
            if job_id is not None:
                db.execute(
                    "UPDATE ai_jobs SET completed_segments=?, result_id=?, updated_at=? WHERE id=?",
                    (new_done, result_row_id, ts, job_id),
                )

    with database(directory) as db:
        row = db.execute(
            """SELECT r.*, l.input_tokens, l.output_tokens, l.reasoning_tokens,
                l.actual_micro_yuan, l.pricing_tier
            FROM ai_results r LEFT JOIN ai_ledger l ON l.id = r.ledger_id
            WHERE r.id=?""",
            (result_row_id,),
        ).fetchone()
    return _format_full_result(row, post, cached=False)


# ---------------- Card 37: Card Short Summary & Detail Key Points ----------------


def classify_summary_input(post_row) -> tuple[str, str]:
    """Return (basis, effective_text) where basis is insufficient/short_post/excerpt_only/full/extracted."""
    text = _effective_body_text(post_row).strip()
    compact_len = len(re.sub(r"\s+", "", text))
    ck = str(post_row["content_kind"] or "summary") if "content_kind" in post_row.keys() else "summary"
    pk = str(post_row["post_kind"] or "article") if "post_kind" in post_row.keys() else "article"
    if compact_len < 20:
        return "insufficient", text
    if pk == "discussion" and compact_len <= 180:
        return "short_post", text
    if ck in ("full", "extracted") and compact_len <= 160:
        return "short_post", text
    if ck == "summary":
        return "excerpt_only", text
    return ck if ck in ("full", "extracted") else "excerpt_only", text


def _parse_summary_response(raw_text: str) -> tuple[str, list[dict]]:
    parsed = _safe_parse_json(raw_text)
    if parsed:
        short = str(parsed.get("short_summary") or parsed.get("summary") or "").strip()
        raw_pts = parsed.get("key_points") or parsed.get("points") or []
        points = []
        if isinstance(raw_pts, list):
            for p in raw_pts[:5]:
                if isinstance(p, dict) and str(p.get("text") or "").strip():
                    kind = str(p.get("kind") or "fact").strip().lower()
                    if kind not in ("fact", "opinion", "speculation"):
                        kind = "fact"
                    points.append({"kind": kind, "text": str(p["text"]).strip()})
                elif isinstance(p, str) and p.strip():
                    points.append({"kind": "fact", "text": p.strip()})
        if short or points:
            return short, points
    lines = [ln.lstrip("•-*0123456789. ").strip() for ln in raw_text.splitlines() if ln.strip()]
    if not lines:
        return raw_text.strip(), []
    return lines[0][:100], [{"kind": "fact", "text": ln} for ln in lines[1:6]]


def run_summary(
    directory,
    post_id: int,
    *,
    target_lang: str = "zh-Hans",
    force: bool = False,
    transport,
    master_key: bytes | None,
    now=time,
    job_id: int | None = None,
    check_cancel=None,
) -> dict:
    from .ai import _get_settings

    with database(directory) as db:
        post = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        if not post:
            raise HTTPException(404, "找不到文章")
        content_hash = compute_content_hash(post, "summary")
        if not force:
            cached = find_cached_result(
                db, post_id, "summary", target_lang, content_hash, SUMMARY_RULE_VERSION
            )
            if cached is not None:
                return _format_summary_result(cached, post, cached=True)

        basis, effective_text = classify_summary_input(post)
        ts = int(now())

        # Local-only zero-call handling for insufficient or short posts
        if basis == "insufficient":
            payload = json.dumps(
                {
                    "basis": "insufficient",
                    "basis_label": _basis_label("insufficient"),
                    "short_summary": "",
                    "key_points": [],
                    "short_post_original": "",
                    "preserve_original": False,
                    "notice": "正文与摘录信息不足，不进行推测或补写，请直接查看原文。",
                },
                ensure_ascii=False,
            )
            cur = db.execute(
                """INSERT INTO ai_results(
                    post_id, task_type, target_lang, content_hash, rule_version,
                    source_text, result_text, result_json, status,
                    total_segments, completed_segments, input_basis,
                    provider_name, model_id, ledger_id, created_at, updated_at
                ) VALUES(?,?,?,?,?,?,?,?,'ready',1,1,'insufficient','local','local-rule',NULL,?,?)""",
                (post_id, "summary", target_lang, content_hash, SUMMARY_RULE_VERSION, effective_text, "", payload, ts, ts),
            )
            row = db.execute("SELECT * FROM ai_results WHERE id=?", (cur.lastrowid,)).fetchone()
            return _format_summary_result(row, post, cached=False)

        if basis == "short_post":
            payload = json.dumps(
                {
                    "basis": "short_post",
                    "basis_label": _basis_label("short_post"),
                    "short_summary": effective_text,
                    "key_points": [],
                    "short_post_original": effective_text,
                    "preserve_original": True,
                    "notice": "短帖保留原帖内容，不强行压缩改写。",
                },
                ensure_ascii=False,
            )
            cur = db.execute(
                """INSERT INTO ai_results(
                    post_id, task_type, target_lang, content_hash, rule_version,
                    source_text, result_text, result_json, status,
                    total_segments, completed_segments, input_basis,
                    provider_name, model_id, ledger_id, created_at, updated_at
                ) VALUES(?,?,?,?,?,?,?,?,'ready',1,1,'short_post','local','local-rule',NULL,?,?)""",
                (
                    post_id,
                    "summary",
                    target_lang,
                    content_hash,
                    SUMMARY_RULE_VERSION,
                    effective_text,
                    effective_text,
                    payload,
                    ts,
                    ts,
                ),
            )
            row = db.execute("SELECT * FROM ai_results WHERE id=?", (cur.lastrowid,)).fetchone()
            return _format_summary_result(row, post, cached=False)

        settings = _get_settings(db)
        if not settings["enabled"]:
            raise HTTPException(409, "AI 功能已关闭，当前保留原文")
        if not _check_source_allow_ai(db, post):
            raise HTTPException(403, "该来源未允许 AI 处理，当前保留原文")

    title = str(post["title"] or "").strip()
    source_label = "仅订阅摘录" if basis == "excerpt_only" else "全文"
    user_payload = f"标题：{title}\n内容类型：{source_label}\n内容：\n{effective_text[:6000]}"
    messages = [
        {
            "role": "system",
            "content": (
                "Summarize the article in Simplified Chinese in a single JSON response with: "
                '"short_summary" (40-80 Chinese chars) and "key_points" (3-5 items, each '
                '{"kind": "fact"|"opinion"|"speculation", "text": "..."}). '
                "Preserve names, numbers, negations, and uncertainties strictly. "
                "Do not invent facts absent from the provided text. Return JSON only."
            ),
        },
        {"role": "user", "content": user_payload},
    ]
    try:
        res, settled, meta = ai_runtime.execute_routed_call(
            directory,
            task_type="summary",
            post_id=post_id,
            messages=messages,
            max_tokens=DEFAULT_SUMMARY_MAX_OUTPUT_TOKENS,
            est_input_tokens=_estimate_input_tokens(user_payload),
            transport=transport,
            master_key=master_key,
            now=now,
            temperature=0.1,
            job_id=job_id,
            check_cancel=check_cancel,
        )
    except ai_providers.ProviderError as err:
        status = err.http_status or (504 if err.error_code == "timeout" else 502)
        raise HTTPException(status, err.message) from err

    short_summary, key_points = _parse_summary_response(res.text)
    notice = "仅基于订阅摘录生成，未包含原文未披露信息。" if basis == "excerpt_only" else ""
    payload = json.dumps(
        {
            "basis": basis,
            "basis_label": _basis_label(basis),
            "short_summary": short_summary,
            "key_points": key_points,
            "short_post_original": "",
            "preserve_original": False,
            "notice": notice,
        },
        ensure_ascii=False,
    )
    ts = int(now())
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
                "summary",
                target_lang,
                content_hash,
                SUMMARY_RULE_VERSION,
                effective_text[:1000],
                short_summary,
                payload,
                basis,
                meta["provider_name"],
                meta["model_id"],
                settled["id"],
                ts,
                ts,
            ),
        )
        row = db.execute(
            """SELECT r.*, l.input_tokens, l.output_tokens, l.reasoning_tokens,
                l.actual_micro_yuan, l.pricing_tier
            FROM ai_results r LEFT JOIN ai_ledger l ON l.id = r.ledger_id
            WHERE r.id=?""",
            (cur.lastrowid,),
        ).fetchone()
    return _format_summary_result(row, post, cached=False)


# ---------------- Card 38: Local Feedback & Safe Regeneration ----------------


def _feedback_dict(row) -> dict:
    keys = set(row.keys())
    return {
        "id": int(row["id"]),
        "post_id": int(row["post_id"] or 0),
        "post_title": str(row["post_title"]) if "post_title" in keys else "",
        "result_id": row["result_id"],
        "target_type": str(row["target_type"]),
        "issue_type": str(row["issue_type"]),
        "note": str(row["note"]),
        "result_model_id": str(row["result_model_id"]),
        "result_content_hash": str(row["result_content_hash"]),
        "result_rule_version": str(row["result_rule_version"]),
        "created_at": int(row["created_at"]),
    }


def _preflight_regeneration(directory, post_id: int, target_type: str, master_key: bytes | None, now_ts: int) -> None:
    """Verify switch, source permission, candidate availability, and budget BEFORE any outbound call."""
    from .ai import _day_usage, _get_settings, _month_usage, _period_keys

    with database(directory) as db:
        settings = _get_settings(db)
        if not bool(settings["enabled"]):
            raise HTTPException(409, "AI 功能已关闭，无法重新生成")
        post = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        if not post:
            raise HTTPException(404, "找不到文章")
        if not _check_source_allow_ai(db, post):
            raise HTTPException(403, "该来源未允许 AI 处理")
        cands, diag = ai_runtime.select_candidates(db, master_key, target_type, now_ts=now_ts)
        if not cands:
            if diag.get("free_exhausted"):
                raise HTTPException(402, "免费额度已耗尽，请开启付费授权或等待恢复")
            if diag.get("secret_unavailable"):
                raise HTTPException(503, "缺少解密材料，无法调用模型")
            raise HTTPException(402, "当前没有可用的模型配置")
        cand = cands[0]
        day_key, month_key = _period_keys(now_ts)
        day = _day_usage(db, day_key)
        if settings["daily_request_limit"] is not None and day["requests"] + 1 > int(settings["daily_request_limit"]):
            raise HTTPException(402, "已达到今日请求上限")
        if cand["pricing_tier"] != "free_verified":
            month = _month_usage(db, month_key)
            if month["committed_micro_yuan"] >= int(settings["monthly_budget_micro_yuan"]):
                raise HTTPException(402, "本月预算不足，已保留旧结果")


class ReadingActionPayload(BaseModel):
    target_lang: str = Field(default="zh-Hans", max_length=16)
    force: bool = False
    async_mode: bool = False


class FeedbackCreatePayload(BaseModel):
    post_id: int
    result_id: int | None = None
    target_type: str = Field(default="title_translate", max_length=32)
    issue_type: str = Field(default="inaccurate", max_length=32)
    note: str = Field(default="", max_length=1000)


class RegeneratePayload(BaseModel):
    target_type: str = Field(max_length=32)
    target_lang: str = Field(default="zh-Hans", max_length=16)
    async_mode: bool = False


def _latest_full_job(db, post_id: int, target_lang: str) -> dict | None:
    row = db.execute(
        """SELECT j.*, coalesce(p.title, '') AS post_title
        FROM ai_jobs j LEFT JOIN posts p ON p.id = j.post_id
        WHERE j.post_id=? AND j.task_type='full_translate' AND j.target_lang=?
        ORDER BY j.id DESC LIMIT 1""",
        (post_id, target_lang),
    ).fetchone()
    return ai_runtime._job_dict(row) if row is not None else None


def register_reading(routes, directory, *, now=time, transport, current_master_key, on_enqueue=None):
    @routes.get("/v1/posts/{post_id}/ai/results")
    def get_ai_results(post_id: int, target_lang: str = "zh-Hans"):
        return get_post_ai_bundle(directory, post_id, target_lang=target_lang.strip() or "zh-Hans")

    @routes.get("/v1/posts/{post_id}/ai/full-translate")
    def get_full_translate(post_id: int, target_lang: str = "zh-Hans"):
        lang = target_lang.strip() or "zh-Hans"
        bundle = get_post_ai_bundle(directory, post_id, target_lang=lang)
        with database(directory) as db:
            job = _latest_full_job(db, post_id, lang)
        return {"result": bundle["full_translate"], "job": job}

    @routes.post("/v1/posts/{post_id}/ai/full-translate")
    def post_full_translate(post_id: int, payload: ReadingActionPayload | None = None):
        from .ai import _get_settings

        opts = payload or ReadingActionPayload()
        if opts.async_mode:
            partial_result = None
            with database(directory) as db:
                post = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
                if not post:
                    raise HTTPException(404, "找不到文章")
                content_hash = compute_content_hash(post, "full_translate")
                if not opts.force:
                    cached = find_cached_result(
                        db, post_id, "full_translate", opts.target_lang, content_hash, FULL_RULE_VERSION
                    )
                    if cached is not None:
                        return {
                            "result": _format_full_result(cached, post, cached=True),
                            "job": None,
                            "deduplicated": False,
                        }
                settings = _get_settings(db)
                if not settings["enabled"]:
                    raise HTTPException(409, "AI 功能已关闭，当前保留原文")
                if not _check_source_allow_ai(db, post):
                    raise HTTPException(403, "该来源未允许 AI 处理，当前保留原文")
                segs = build_translation_segments(post)
                if not segs:
                    raise HTTPException(400, "文章暂无可翻译正文")
                if not opts.force:
                    partial = find_cached_result(
                        db,
                        post_id,
                        "full_translate",
                        opts.target_lang,
                        content_hash,
                        FULL_RULE_VERSION,
                        statuses=("partial",),
                    )
                    if partial is not None:
                        partial_result = _format_full_result(partial, post, cached=True)
            job, deduped = ai_runtime.enqueue_job(
                directory,
                post_id=post_id,
                task_type="full_translate",
                target_lang=opts.target_lang,
                text=content_hash,
                interactive=True,
                total_segments=len(segs),
                force=opts.force,
                now=now,
            )
            if on_enqueue is not None:
                on_enqueue()
            return {"result": partial_result, "job": job, "deduplicated": deduped}
        return run_full_translate(
            directory,
            post_id,
            target_lang=opts.target_lang,
            force=opts.force,
            transport=transport,
            master_key=current_master_key(),
            now=now,
        )

    @routes.get("/v1/posts/{post_id}/ai/summary")
    def get_summary(post_id: int, target_lang: str = "zh-Hans"):
        bundle = get_post_ai_bundle(directory, post_id, target_lang=target_lang.strip() or "zh-Hans")
        return {"result": bundle["summary"]}

    @routes.post("/v1/posts/{post_id}/ai/summary")
    def post_summary(post_id: int, payload: ReadingActionPayload | None = None):
        opts = payload or ReadingActionPayload()
        if opts.async_mode:
            with database(directory) as db:
                post = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
                if not post:
                    raise HTTPException(404, "找不到文章")
                content_hash = compute_content_hash(post, "summary")
                if not opts.force:
                    cached = find_cached_result(
                        db, post_id, "summary", opts.target_lang, content_hash, SUMMARY_RULE_VERSION
                    )
                    if cached is not None:
                        return {"result": _format_summary_result(cached, post, cached=True), "job": None}
            job, deduped = ai_runtime.enqueue_job(
                directory,
                post_id=post_id,
                task_type="summary",
                target_lang=opts.target_lang,
                text=content_hash,
                interactive=True,
                force=opts.force,
                now=now,
            )
            return {"result": None, "job": job, "deduplicated": deduped}
        return run_summary(
            directory,
            post_id,
            target_lang=opts.target_lang,
            force=opts.force,
            transport=transport,
            master_key=current_master_key(),
            now=now,
        )

    @routes.post("/v1/ai/feedback")
    def create_feedback(payload: FeedbackCreatePayload):
        target = payload.target_type.strip()
        if target not in VALID_TARGET_TYPES:
            raise HTTPException(400, "不支持的反馈对象类型")
        issue = payload.issue_type.strip()
        if issue not in VALID_ISSUE_TYPES:
            raise HTTPException(400, "不支持的反馈问题类型")
        ts = int(now())
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM posts WHERE id=?", (payload.post_id,)).fetchone():
                raise HTTPException(404, "找不到文章")
            rrow = None
            if payload.result_id is not None:
                rrow = db.execute(
                    "SELECT id, model_id, content_hash, rule_version FROM ai_results WHERE id=? AND post_id=?",
                    (payload.result_id, payload.post_id),
                ).fetchone()
            elif target in ("title_translate", "full_translate", "summary", "score"):
                rrow = db.execute(
                    """SELECT id, model_id, content_hash, rule_version FROM ai_results
                    WHERE post_id=? AND task_type=? ORDER BY id DESC LIMIT 1""",
                    (payload.post_id, target),
                ).fetchone()
            elif target == "comments":
                rrow = db.execute(
                    """SELECT id, model_id, content_hash, rule_version FROM ai_results
                    WHERE post_id=? AND task_type IN ('discussion_overview', 'comment_translate')
                    ORDER BY CASE WHEN task_type='discussion_overview' THEN 0 ELSE 1 END, id DESC LIMIT 1""",
                    (payload.post_id,),
                ).fetchone()
            elif target == "events":
                rrow = db.execute(
                    """SELECT id, model_id, content_hash, rule_version FROM ai_results
                    WHERE post_id=? AND task_type IN ('event_judge', 'events') ORDER BY id DESC LIMIT 1""",
                    (payload.post_id,),
                ).fetchone()
            cur = db.execute(
                """INSERT INTO ai_feedback(
                    post_id, result_id, target_type, issue_type, note,
                    result_model_id, result_content_hash, result_rule_version, created_at
                ) VALUES(?,?,?,?,?,?,?,?,?)""",
                (
                    payload.post_id,
                    int(rrow["id"]) if rrow else None,
                    target,
                    issue,
                    payload.note.strip()[:1000],
                    str(rrow["model_id"]) if rrow else "",
                    str(rrow["content_hash"]) if rrow else "",
                    str(rrow["rule_version"]) if rrow else "",
                    ts,
                ),
            )
            created = db.execute(
                """SELECT f.*, coalesce(
                    (SELECT r.result_text FROM ai_results r WHERE r.post_id = p.id AND r.task_type = 'title_translate' AND r.status = 'ready' ORDER BY r.id DESC LIMIT 1),
                    p.title, '原文已过期'
                ) AS post_title
                FROM ai_feedback f LEFT JOIN posts p ON p.id = f.post_id
                WHERE f.id=?""",
                (cur.lastrowid,),
            ).fetchone()
        return _feedback_dict(created)

    @routes.get("/v1/ai/feedback")
    def list_feedback(post_id: int | None = None, target_type: str | None = None, limit: int = 100):
        lim = max(1, min(int(limit), 200))
        clauses = []
        params: list = []
        if post_id is not None:
            clauses.append("f.post_id = ?")
            params.append(post_id)
        if target_type:
            clauses.append("f.target_type = ?")
            params.append(target_type.strip())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with database(directory) as db:
            rows = db.execute(
                f"""SELECT f.*, coalesce(
                    (SELECT r.result_text FROM ai_results r WHERE r.post_id = p.id AND r.task_type = 'title_translate' AND r.status = 'ready' ORDER BY r.id DESC LIMIT 1),
                    p.title, '原文已过期'
                ) AS post_title
                FROM ai_feedback f LEFT JOIN posts p ON p.id = f.post_id
                {where} ORDER BY f.id DESC LIMIT ?""",
                [*params, lim],
            ).fetchall()
        return [_feedback_dict(r) for r in rows]

    @routes.delete("/v1/ai/feedback/{feedback_id}")
    def delete_feedback(feedback_id: int):
        with database(directory) as db:
            cur = db.execute("DELETE FROM ai_feedback WHERE id=?", (feedback_id,))
            if cur.rowcount == 0:
                raise HTTPException(404, "找不到反馈记录")
        return {"ok": True}

    @routes.delete("/v1/ai/feedback")
    def clear_feedback(post_id: int | None = None):
        with database(directory) as db:
            if post_id is not None:
                cur = db.execute("DELETE FROM ai_feedback WHERE post_id=?", (post_id,))
            else:
                cur = db.execute("DELETE FROM ai_feedback")
        return {"ok": True, "deleted": int(cur.rowcount)}

    @routes.post("/v1/posts/{post_id}/ai/regenerate")
    def regenerate_result(post_id: int, payload: RegeneratePayload):
        target = payload.target_type.strip()
        if target not in ("title_translate", "full_translate", "summary", "score", "comments"):
            raise HTTPException(400, "暂仅支持重新生成标题译文、全文译文、摘要、评分或讨论速览")
        master_key = current_master_key()
        _preflight_regeneration(directory, post_id, target, master_key, int(now()))
        # Feedback text is NEVER read or included in any outbound AI request.
        if target == "title_translate":
            return run_title_translate(
                directory,
                post_id,
                target_lang=payload.target_lang,
                force=True,
                transport=transport,
                master_key=master_key,
                now=now,
            )
        if target == "full_translate":
            return run_full_translate(
                directory,
                post_id,
                target_lang=payload.target_lang,
                force=True,
                transport=transport,
                master_key=master_key,
                now=now,
            )
        if target == "score":
            from . import ai_scoring

            return ai_scoring.run_post_score(
                directory,
                post_id,
                force=True,
                transport=transport,
                master_key=master_key,
                now=now,
            )
        if target == "comments":
            from . import ai_comments

            return ai_comments.run_discussion_overview(
                directory,
                post_id,
                force=True,
                transport=transport,
                master_key=master_key,
                now=now,
            )
        return run_summary(
            directory,
            post_id,
            target_lang=payload.target_lang,
            force=True,
            transport=transport,
            master_key=master_key,
            now=now,
        )
