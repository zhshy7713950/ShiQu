"""M7 routing engine, health/cooldown state machine, and persistent single-concurrency job queue."""

from __future__ import annotations

import hashlib
import json
import threading
from time import time

from . import ai_providers
from .ai_providers import ProviderError, ProviderResult
from .storage import database

VALID_FEATURES = ("translate", "summary", "score", "comments", "events", "edition")
VALID_POLICY_MODES = ("auto", "pinned", "no_fallback", "disabled")
TASK_TYPE_TO_FEATURE = {
    "title_translate": "translate",
    "full_translate": "translate",
    "translate": "translate",
    "summary": "summary",
    "score": "score",
    "comments": "comments",
    "comment_translate": "comments",
    "discussion_overview": "comments",
    "events": "events",
    "event_judge": "events",
    "edition": "edition",
}
DEFAULT_TASK_PRIORITY = {
    "interactive": 10,
    "reading": 20,
    "edition": 30,
    "title_translate": 40,
    "background": 50,
}
DEFAULT_MODEL_COOLDOWN_SEC = 300
DEFAULT_SHARED_COOLDOWN_SEC = 300
DEFAULT_PROVIDER_COOLDOWN_SEC = 60
MAX_PROVIDER_COOLDOWN_SEC = 600
DEFAULT_RATE_LIMIT_COOLDOWN_SEC = 30
MAX_ATTEMPTS = 3


def feature_for_task(task_type: str) -> str:
    return TASK_TYPE_TO_FEATURE.get(task_type, "translate")


def _parse_json_list(raw: str | None) -> list:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return parsed
    except ValueError:
        pass
    return []


def _get_policy_row(db, feature: str) -> dict:
    row = db.execute(
        "SELECT feature, mode, primary_binding_id, fallback_binding_ids, updated_at FROM ai_task_policies WHERE feature=?",
        (feature,),
    ).fetchone()
    if not row:
        return {
            "feature": feature,
            "mode": "auto",
            "primary_binding_id": None,
            "fallback_binding_ids": [],
            "updated_at": 0,
        }
    return {
        "feature": row["feature"],
        "mode": row["mode"],
        "primary_binding_id": row["primary_binding_id"],
        "fallback_binding_ids": [int(x) for x in _parse_json_list(row["fallback_binding_ids"]) if str(x).isdigit()],
        "updated_at": int(row["updated_at"]),
    }


def list_policies(db) -> list[dict]:
    return [_get_policy_row(db, f) for f in VALID_FEATURES]


def _candidate_scopes(row) -> list[tuple[str, str]]:
    scopes = [
        ("provider", str(int(row["provider_id"]))),
        ("key", str(int(row["key_id"]))),
        ("binding", str(int(row["binding_id"]))),
    ]
    qg = (row["quota_group"] or "").strip() if "quota_group" in row.keys() else ""
    if qg:
        scopes.insert(1, ("quota_group", qg))
    return scopes


def _load_health_map(db) -> dict[tuple[str, str], dict]:
    rows = db.execute("SELECT * FROM ai_health_state").fetchall()
    return {
        (r["scope_type"], str(r["scope_id"])): {
            "scope_type": r["scope_type"],
            "scope_id": str(r["scope_id"]),
            "state": r["state"],
            "cooldown_until": r["cooldown_until"],
            "reason_code": r["reason_code"],
            "reason_message": r["reason_message"],
            "half_open_in_flight": int(r["half_open_in_flight"]),
            "consecutive_failures": int(r["consecutive_failures"]),
            "updated_at": int(r["updated_at"]),
        }
        for r in rows
    }


def _binding_label(row) -> str:
    return f"{row['provider_name']}/{row['key_name']}/{row['model_code']}"


def _evaluate_health(row, health_map: dict[tuple[str, str], dict], now_ts: int) -> tuple[bool, bool, str]:
    """Return (available, needs_half_open_probe, skip_reason)."""
    needs_probe = False
    for scope in _candidate_scopes(row):
        h = health_map.get(scope)
        if not h or h["state"] == "healthy":
            continue
        scope_label = f"{scope[0]}:{scope[1]}"
        if h["state"] == "disabled":
            return False, False, f"{scope_label} 已停用（{h['reason_code'] or 'disabled'}）"
        if h["state"] in ("cooldown", "half_open"):
            until = int(h["cooldown_until"] or 0)
            if now_ts < until:
                return False, False, f"{scope_label} 冷却中，剩 {until - now_ts}s（{h['reason_code'] or 'cooldown'}）"
            if h["half_open_in_flight"]:
                return False, False, f"{scope_label} 半开探测占用中"
            needs_probe = True
    return True, needs_probe, ""


def _record_routing_event(
    db,
    *,
    job_id: int | None,
    task_type: str,
    attempt_no: int,
    from_binding_id: int | None,
    from_label: str,
    to_binding_id: int | None,
    to_label: str,
    action: str,
    reason_code: str,
    reason_message: str,
    ts: int,
) -> None:
    db.execute(
        """INSERT INTO ai_routing_events(
            job_id, task_type, attempt_no, from_binding_id, from_label,
            to_binding_id, to_label, action, reason_code, reason_message, created_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (
            job_id,
            task_type,
            int(attempt_no),
            from_binding_id,
            from_label[:160],
            to_binding_id,
            to_label[:160],
            action,
            reason_code[:64],
            reason_message[:240],
            ts,
        ),
    )


def _upsert_health(
    db,
    scope_type: str,
    scope_id: str,
    *,
    state: str,
    cooldown_until: int | None,
    reason_code: str,
    reason_message: str,
    half_open_in_flight: int = 0,
    bump_failures: bool = False,
    ts: int,
) -> None:
    existing = db.execute(
        "SELECT consecutive_failures FROM ai_health_state WHERE scope_type=? AND scope_id=?",
        (scope_type, scope_id),
    ).fetchone()
    failures = int(existing["consecutive_failures"]) if existing else 0
    if bump_failures:
        failures += 1
    elif state == "healthy":
        failures = 0
    db.execute(
        """INSERT INTO ai_health_state(
            scope_type, scope_id, state, cooldown_until, reason_code,
            reason_message, half_open_in_flight, consecutive_failures, updated_at
        ) VALUES(?,?,?,?,?,?,?,?,?)
        ON CONFLICT(scope_type, scope_id) DO UPDATE SET
            state=excluded.state,
            cooldown_until=excluded.cooldown_until,
            reason_code=excluded.reason_code,
            reason_message=excluded.reason_message,
            half_open_in_flight=excluded.half_open_in_flight,
            consecutive_failures=excluded.consecutive_failures,
            updated_at=excluded.updated_at""",
        (
            scope_type,
            scope_id,
            state,
            cooldown_until,
            reason_code[:64],
            reason_message[:240],
            int(half_open_in_flight),
            failures,
            ts,
        ),
    )


def reset_key_health(db, key_id: int, ts: int) -> None:
    db.execute(
        """UPDATE ai_health_state SET state='healthy', cooldown_until=NULL,
            reason_code='', reason_message='', half_open_in_flight=0,
            consecutive_failures=0, updated_at=?
        WHERE scope_type='key' AND scope_id=?""",
        (ts, str(key_id)),
    )


def reset_health(db, scope_type: str | None = None, scope_id: str | None = None, ts: int | None = None) -> int:
    stamp = int(ts if ts is not None else time())
    if scope_type and scope_id is not None:
        cur = db.execute(
            """UPDATE ai_health_state SET state='healthy', cooldown_until=NULL,
                reason_code='', reason_message='', half_open_in_flight=0,
                consecutive_failures=0, updated_at=?
            WHERE scope_type=? AND scope_id=?""",
            (stamp, scope_type, str(scope_id)),
        )
        return cur.rowcount
    cur = db.execute(
        """UPDATE ai_health_state SET state='healthy', cooldown_until=NULL,
            reason_code='', reason_message='', half_open_in_flight=0,
            consecutive_failures=0, updated_at=?""",
        (stamp,),
    )
    return cur.rowcount


def record_failure_health(db, candidate, err: ProviderError, now_ts: int) -> tuple[str, str]:
    """Update health state for the appropriate scope and return (scope_type, scope_id)."""
    pid = str(int(candidate["provider_id"]))
    kid = str(int(candidate["key_id"]))
    bid = str(int(candidate["binding_id"]))
    qg = (candidate["quota_group"] or "").strip() if "quota_group" in candidate.keys() else ""

    # Release any half_open slot on the scopes we're updating
    if err.category == "content_filtered":
        return "", ""

    if err.category == "key_invalid":
        _upsert_health(
            db,
            "key",
            kid,
            state="disabled",
            cooldown_until=None,
            reason_code=err.category,
            reason_message=err.message,
            half_open_in_flight=0,
            bump_failures=True,
            ts=now_ts,
        )
        return "key", kid

    if err.category == "permission_denied":
        _upsert_health(
            db,
            "binding",
            bid,
            state="disabled",
            cooldown_until=None,
            reason_code=err.category,
            reason_message=err.message,
            half_open_in_flight=0,
            bump_failures=True,
            ts=now_ts,
        )
        return "binding", bid

    if err.category == "shared_quota_exhausted" and qg:
        sec = err.retry_after_sec or DEFAULT_SHARED_COOLDOWN_SEC
        _upsert_health(
            db,
            "quota_group",
            qg,
            state="cooldown",
            cooldown_until=now_ts + sec,
            reason_code=err.category,
            reason_message=err.message,
            half_open_in_flight=0,
            bump_failures=True,
            ts=now_ts,
        )
        return "quota_group", qg

    if err.category == "model_quota_exhausted":
        sec = err.retry_after_sec or DEFAULT_MODEL_COOLDOWN_SEC
        _upsert_health(
            db,
            "binding",
            bid,
            state="cooldown",
            cooldown_until=now_ts + sec,
            reason_code=err.category,
            reason_message=err.message,
            half_open_in_flight=0,
            bump_failures=True,
            ts=now_ts,
        )
        return "binding", bid

    if err.category == "rate_limit":
        sec = err.retry_after_sec or DEFAULT_RATE_LIMIT_COOLDOWN_SEC
        _upsert_health(
            db,
            "binding",
            bid,
            state="cooldown",
            cooldown_until=now_ts + sec,
            reason_code=err.category,
            reason_message=err.message,
            half_open_in_flight=0,
            bump_failures=True,
            ts=now_ts,
        )
        return "binding", bid

    if err.category == "provider_error":
        existing = db.execute(
            "SELECT consecutive_failures FROM ai_health_state WHERE scope_type='provider' AND scope_id=?",
            (pid,),
        ).fetchone()
        prev_fail = int(existing["consecutive_failures"]) if existing else 0
        sec = err.retry_after_sec or min(
            DEFAULT_PROVIDER_COOLDOWN_SEC * (2 ** min(prev_fail, 4)),
            MAX_PROVIDER_COOLDOWN_SEC,
        )
        _upsert_health(
            db,
            "provider",
            pid,
            state="cooldown",
            cooldown_until=now_ts + sec,
            reason_code=err.category,
            reason_message=err.message,
            half_open_in_flight=0,
            bump_failures=True,
            ts=now_ts,
        )
        return "provider", pid

    # bad_response does not permanently disable healthy scopes; just release half_open slot
    _release_half_open(db, candidate, now_ts)
    return "", ""


def _release_half_open(db, candidate, now_ts: int) -> None:
    for st, sid in _candidate_scopes(candidate):
        db.execute(
            """UPDATE ai_health_state SET half_open_in_flight=0, updated_at=?
            WHERE scope_type=? AND scope_id=? AND half_open_in_flight=1""",
            (now_ts, st, sid),
        )


def _claim_half_open_if_needed(db, candidate, now_ts: int) -> bool:
    """Return True if candidate may proceed; atomically marks half_open_in_flight=1 for expired cooldowns."""
    for st, sid in _candidate_scopes(candidate):
        row = db.execute(
            "SELECT state, cooldown_until, half_open_in_flight FROM ai_health_state WHERE scope_type=? AND scope_id=?",
            (st, sid),
        ).fetchone()
        if not row or row["state"] == "healthy":
            continue
        if row["state"] == "disabled":
            return False
        if row["state"] in ("cooldown", "half_open"):
            until = int(row["cooldown_until"] or 0)
            if now_ts < until:
                return False
            if int(row["half_open_in_flight"]):
                return False
            db.execute(
                """UPDATE ai_health_state SET state='half_open', half_open_in_flight=1, updated_at=?
                WHERE scope_type=? AND scope_id=?""",
                (now_ts, st, sid),
            )
    return True


def record_success_health(
    db, candidate, now_ts: int, *, job_id: int | None = None, task_type: str = "", attempt_no: int = 1
) -> None:
    recovered = False
    for st, sid in _candidate_scopes(candidate):
        row = db.execute(
            "SELECT state FROM ai_health_state WHERE scope_type=? AND scope_id=?",
            (st, sid),
        ).fetchone()
        if row and row["state"] != "healthy":
            _upsert_health(
                db,
                st,
                sid,
                state="healthy",
                cooldown_until=None,
                reason_code="",
                reason_message="",
                half_open_in_flight=0,
                bump_failures=False,
                ts=now_ts,
            )
            recovered = True
    if recovered:
        _record_routing_event(
            db,
            job_id=job_id,
            task_type=task_type or "routing",
            attempt_no=attempt_no,
            from_binding_id=int(candidate["binding_id"]),
            from_label=_binding_label(candidate),
            to_binding_id=int(candidate["binding_id"]),
            to_label=_binding_label(candidate),
            action="recovered",
            reason_code="half_open_ok",
            reason_message="冷却结束，小流量验证通过并恢复健康",
            ts=now_ts,
        )


def _fetch_all_enabled_rows(db):
    return db.execute(
        """SELECT
            b.id AS binding_id, b.priority AS binding_priority,
            p.id AS provider_id, p.name AS provider_name, p.kind AS provider_kind,
            p.base_url AS base_url, p.priority AS provider_priority,
            k.id AS key_id, k.name AS key_name, k.provider_id AS k_provider_id,
            k.quota_group AS quota_group,
            k.secret_ciphertext, k.secret_nonce, k.secret_tag, k.secret_key_id,
            k.key_version, k.priority AS key_priority,
            m.id AS model_row_id, m.model_id AS model_code, m.display_name,
            m.is_endpoint, m.capabilities, m.pricing_tier,
            m.input_price_micro_per_1k, m.output_price_micro_per_1k,
            m.reasoning_price_micro_per_1k, m.max_context_tokens,
            m.max_output_tokens, m.thinking_supported, m.priority AS model_priority
        FROM ai_key_models b
        JOIN ai_keys k ON k.id = b.key_id
        JOIN ai_models m ON m.id = b.model_id
        JOIN ai_providers p ON p.id = k.provider_id AND p.id = m.provider_id
        WHERE b.enabled = 1 AND k.enabled = 1 AND m.enabled = 1 AND p.enabled = 1
        ORDER BY
            CASE WHEN m.pricing_tier = 'free_verified' THEN 0 ELSE 1 END ASC,
            b.priority ASC, m.priority ASC, k.priority ASC, p.priority ASC, b.id ASC"""
    ).fetchall()


def _capability_matches(capabilities_raw: str | None, task_type: str, feature: str) -> bool:
    caps = _parse_json_list(capabilities_raw)
    if not caps:
        caps = ["title_translate"]
    cap_set = {str(x).strip() for x in caps if str(x).strip()}
    if task_type in cap_set or feature in cap_set:
        return True
    if feature == "translate" and ("title_translate" in cap_set or "full_translate" in cap_set):
        return True
    return False


def select_candidates(
    db,
    master_key: bytes | None,
    task_type: str,
    *,
    now_ts: int,
    exclude_binding_ids: set[int] | None = None,
    secret_state_fn=None,
) -> tuple[list, dict]:
    """Return ordered eligible candidates and diagnostic summary for routing."""
    from .ai import _get_settings, _secret_state

    state_fn = secret_state_fn or _secret_state
    excluded = exclude_binding_ids or set()
    settings = _get_settings(db)
    feature = feature_for_task(task_type)
    policy = _get_policy_row(db, feature)
    diag = {
        "feature": feature,
        "policy_mode": policy["mode"],
        "ai_disabled": not bool(settings["enabled"]),
        "feature_disabled": False,
        "secret_unavailable": False,
        "free_exhausted": False,
        "all_cooling_down": False,
        "skipped_reasons": [],
    }
    if policy["mode"] == "disabled":
        diag["feature_disabled"] = True
        return [], diag

    paid_allowed = bool(settings["paid_enabled"])
    rows = _fetch_all_enabled_rows(db)
    health_map = _load_health_map(db)

    by_id = {int(r["binding_id"]): r for r in rows}
    if policy["mode"] == "pinned":
        ordered_ids: list[int] = []
        if policy["primary_binding_id"] is not None:
            ordered_ids.append(int(policy["primary_binding_id"]))
        for fid in policy["fallback_binding_ids"]:
            if int(fid) not in ordered_ids:
                ordered_ids.append(int(fid))
        ordered_rows = [by_id[bid] for bid in ordered_ids if bid in by_id]
    elif policy["mode"] == "no_fallback":
        if policy["primary_binding_id"] is not None:
            ordered_rows = [by_id[int(policy["primary_binding_id"])]] if int(policy["primary_binding_id"]) in by_id else []
        else:
            ordered_rows = list(rows[:1])
    else:
        ordered_rows = list(rows)

    eligible = []
    has_paid_option = False
    free_seen = 0
    free_blocked_health = 0
    unreadable_seen = 0
    ready_seen = 0

    for r in ordered_rows:
        bid = int(r["binding_id"])
        if bid in excluded:
            continue
        if not _capability_matches(r["capabilities"], task_type, feature):
            continue
        tier = r["pricing_tier"]
        if tier == "unknown":
            diag["skipped_reasons"].append(f"{r['model_code']}: 价格未知已跳过")
            continue
        sec = state_fn(master_key, r)
        if sec != "ready":
            if sec == "unreadable":
                unreadable_seen += 1
            diag["skipped_reasons"].append(f"{r['model_code']}: 密钥{sec}")
            continue
        ready_seen += 1
        if tier == "free_verified":
            free_seen += 1
        else:
            has_paid_option = True
            if not paid_allowed:
                diag["skipped_reasons"].append(f"{r['model_code']}: 付费未授权")
                continue

        healthy, _needs_probe, reason = _evaluate_health(r, health_map, now_ts)
        if not healthy:
            if tier == "free_verified":
                free_blocked_health += 1
            diag["skipped_reasons"].append(f"{r['model_code']}: {reason}")
            continue
        eligible.append(r)

    if policy["mode"] == "no_fallback" and len(eligible) > 1:
        eligible = eligible[:1]

    if unreadable_seen > 0 and ready_seen == 0:
        diag["secret_unavailable"] = True
    if not eligible and not paid_allowed and has_paid_option and (free_seen == 0 or free_blocked_health >= free_seen):
        diag["free_exhausted"] = True
    if not eligible and free_blocked_health > 0 and not diag["free_exhausted"]:
        diag["all_cooling_down"] = True

    return eligible, diag


def execute_routed_call(
    directory,
    *,
    task_type: str,
    post_id: int | None,
    messages: list[dict[str, str]],
    max_tokens: int,
    est_input_tokens: int,
    transport,
    master_key: bytes | None,
    now=time,
    temperature: float = 0.2,
    job_id: int | None = None,
    check_cancel=None,
    is_segmented: bool = False,
) -> tuple[ProviderResult, dict, dict]:
    """Execute one logical AI call with routing, health tracking, budget reservation, and up to 3 attempts.

    Returns (provider_result, settled_ledger, candidate_info).
    Raises ProviderError (with extra attributes http_status/error_code) on unrecoverable failure.
    """
    from .ai import (
        _decrypt_secret,
        _get_settings,
        mark_pending_reconcile,
        release_ledger,
        reserve_budget,
        settle_ledger,
        SecretMaterialUnavailableError,
    )
    from fastapi import HTTPException

    excluded: set[int] = set()
    attempts_used = 0
    max_attempts = MAX_ATTEMPTS
    last_from_bid: int | None = None
    last_from_label = ""
    last_err: ProviderError | None = None

    with database(directory) as db:
        feature = feature_for_task(task_type)
        policy = _get_policy_row(db, feature)
        if policy["mode"] == "no_fallback":
            max_attempts = 1
        if job_id is not None and not is_segmented:
            jrow = db.execute("SELECT attempts, max_attempts FROM ai_jobs WHERE id=?", (job_id,)).fetchone()
            if jrow:
                attempts_used = int(jrow["attempts"])
                max_attempts = min(max_attempts, int(jrow["max_attempts"]))

    while attempts_used < max_attempts:
        if check_cancel is not None and check_cancel():
            raise ProviderError("cancelled", "任务已取消", http_status=409, error_code="cancelled")

        ts = int(now())
        candidate = None
        diag = {}
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            settings = _get_settings(db)
            if not settings["enabled"]:
                raise ProviderError("ai_disabled", "AI 功能已关闭，当前保留原文", http_status=409, error_code="ai_disabled")
            candidates, diag = select_candidates(
                db, master_key, task_type, now_ts=ts, exclude_binding_ids=excluded
            )
            for c in candidates:
                if _claim_half_open_if_needed(db, c, ts):
                    candidate = c
                    break
            if candidate is None:
                if diag.get("feature_disabled"):
                    raise ProviderError("feature_disabled", "该功能 AI 调度已关闭", http_status=409, error_code="feature_disabled")
                if diag.get("secret_unavailable"):
                    raise ProviderError("secret_unavailable", "缺少解密材料，无法调用模型，请重新录入密钥", http_status=503, error_code="secret_unavailable")
                if last_err is not None:
                    raise ProviderError(
                        last_err.category,
                        last_err.message,
                        http_status=504 if last_err.error_code == "timeout" else (last_err.http_status or 502),
                        billing_uncertain=last_err.billing_uncertain,
                        error_code=last_err.error_code,
                    ) from last_err
                if diag.get("free_exhausted"):
                    raise ProviderError("free_exhausted", "免费额度已耗尽，请明确开启付费授权或等待恢复", http_status=402, error_code="free_exhausted")
                if diag.get("all_cooling_down"):
                    raise ProviderError("all_cooling_down", "可用模型正在冷却中，请稍后重试", http_status=429, error_code="all_cooling_down")
                raise ProviderError("no_candidate", "当前没有可用的免费或已授权模型配置", http_status=402, error_code="no_candidate")

            # Record failover transition if switching from a previous attempt
            if last_from_bid is not None:
                _record_routing_event(
                    db,
                    job_id=job_id,
                    task_type=task_type,
                    attempt_no=attempts_used + 1,
                    from_binding_id=last_from_bid,
                    from_label=last_from_label,
                    to_binding_id=int(candidate["binding_id"]),
                    to_label=_binding_label(candidate),
                    action="failover",
                    reason_code=last_err.category if last_err else "switch",
                    reason_message=last_err.message if last_err else "",
                    ts=ts,
                )

        bid = int(candidate["binding_id"])
        label = _binding_label(candidate)
        excluded.add(bid)

        try:
            api_key = _decrypt_secret(master_key, candidate)
        except SecretMaterialUnavailableError as exc:
            with database(directory) as db:
                _release_half_open(db, candidate, int(now()))
            raise ProviderError("secret_unavailable", str(exc), http_status=503, error_code="secret_unavailable") from exc

        est_out = min(int(max_tokens), int(candidate["max_output_tokens"]))
        try:
            ledger = reserve_budget(
                directory,
                binding_row=candidate,
                post_id=post_id,
                task_type=task_type,
                est_input_tokens=est_input_tokens,
                est_output_tokens=est_out,
                now=now,
            )
        except HTTPException as exc:
            with database(directory) as db:
                _release_half_open(db, candidate, int(now()))
            # Try next candidate if budget rejected paid model? No, budget is global; stop.
            raise ProviderError(
                "budget_blocked", str(exc.detail), http_status=exc.status_code, error_code="budget_blocked"
            ) from exc

        # Persist attempt count and binding metadata BEFORE outbound HTTP call
        attempts_used += 1
        with database(directory) as db:
            if job_id is not None:
                db.execute(
                    """UPDATE ai_jobs SET attempts=?, last_provider_id=?, last_provider_name=?,
                        last_key_id=?, last_model_id=?, last_binding_id=?, last_ledger_id=?, updated_at=?
                    WHERE id=?""",
                    (
                        attempts_used,
                        int(candidate["provider_id"]),
                        candidate["provider_name"],
                        int(candidate["key_id"]),
                        candidate["model_code"],
                        bid,
                        ledger["id"],
                        int(now()),
                        job_id,
                    ),
                )

        try:
            result = ai_providers.call_provider(
                transport,
                provider_kind=candidate["provider_kind"],
                base_url=candidate["base_url"],
                api_key=api_key,
                model_code=candidate["model_code"],
                messages=messages,
                max_tokens=est_out,
                temperature=temperature,
                disable_thinking=True,
                quota_group=(candidate["quota_group"] or "").strip(),
            )
        except ProviderError as err:
            err_ts = int(now())
            last_err = err
            last_from_bid = bid
            last_from_label = label

            if err.category == "content_filtered":
                release_ledger(directory, ledger["id"], "content_filtered", err.message, now=now)
                with database(directory) as db:
                    _release_half_open(db, candidate, err_ts)
                    _record_routing_event(
                        db,
                        job_id=job_id,
                        task_type=task_type,
                        attempt_no=attempts_used,
                        from_binding_id=bid,
                        from_label=label,
                        to_binding_id=None,
                        to_label="",
                        action="stop_content_filtered",
                        reason_code=err.category,
                        reason_message=err.message,
                        ts=err_ts,
                    )
                raise ProviderError(
                    "content_filtered", err.message, http_status=422, billing_uncertain=False, error_code="content_filtered"
                ) from err

            if err.billing_uncertain:
                mark_pending_reconcile(directory, ledger["id"], err.error_code, err.message, now=now)
                with database(directory) as db:
                    record_failure_health(db, candidate, err, err_ts)
                    _record_routing_event(
                        db,
                        job_id=job_id,
                        task_type=task_type,
                        attempt_no=attempts_used,
                        from_binding_id=bid,
                        from_label=label,
                        to_binding_id=None,
                        to_label="",
                        action="pending_reconcile" if ledger["is_billable"] else "failover_uncertain_free",
                        reason_code=err.error_code,
                        reason_message=err.message,
                        ts=err_ts,
                    )
                if ledger["is_billable"]:
                    # Paid / grant call with unknown billing: NEVER auto-retry or fail over.
                    raise ProviderError(
                        err.category,
                        err.message,
                        http_status=504 if err.error_code == "timeout" else 502,
                        billing_uncertain=True,
                        error_code=err.error_code,
                    ) from err
                # Verified free: may fail over if attempts remain and other candidates exist
                if attempts_used >= max_attempts:
                    raise ProviderError(
                        err.category,
                        err.message,
                        http_status=504 if err.error_code == "timeout" else 502,
                        billing_uncertain=True,
                        error_code=err.error_code,
                    ) from err
                continue

            # Confirmed unbilled error (401, 403, 404, 429, quota exhausted)
            release_ledger(directory, ledger["id"], err.category, err.message, now=now)
            with database(directory) as db:
                record_failure_health(db, candidate, err, err_ts)
                _record_routing_event(
                    db,
                    job_id=job_id,
                    task_type=task_type,
                    attempt_no=attempts_used,
                    from_binding_id=bid,
                    from_label=label,
                    to_binding_id=None,
                    to_label="",
                    action="error",
                    reason_code=err.category,
                    reason_message=err.message,
                    ts=err_ts,
                )
            if attempts_used >= max_attempts:
                raise ProviderError(
                    err.category,
                    err.message,
                    http_status=err.http_status or 502,
                    billing_uncertain=False,
                    error_code=err.category,
                ) from err
            continue

        # Success!
        settled = settle_ledger(
            directory,
            ledger["id"],
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            reasoning_tokens=result.reasoning_tokens,
            now=now,
        )
        with database(directory) as db:
            record_success_health(
                db, candidate, int(now()), job_id=job_id, task_type=task_type, attempt_no=attempts_used
            )
        return result, settled, {
            "provider_id": int(candidate["provider_id"]),
            "provider_name": candidate["provider_name"],
            "key_id": int(candidate["key_id"]),
            "key_name": candidate["key_name"],
            "model_id": candidate["model_code"],
            "binding_id": bid,
            "pricing_tier": settled["pricing_tier"],
        }

    if last_err is not None:
        raise ProviderError(
            last_err.category,
            last_err.message,
            http_status=504 if last_err.error_code == "timeout" else (last_err.http_status or 502),
            billing_uncertain=last_err.billing_uncertain,
            error_code=last_err.error_code,
        ) from last_err
    raise ProviderError("attempts_exhausted", "已达最大尝试次数", http_status=502, error_code="attempts_exhausted")


def make_dedupe_key(post_id: int | None, task_type: str, target_lang: str, input_hash: str) -> str:
    pid = str(post_id) if post_id is not None else "none"
    return f"{pid}:{task_type}:{target_lang}:{input_hash}"


def _job_dict(row) -> dict:
    keys = set(row.keys())
    return {
        "id": int(row["id"]),
        "post_id": row["post_id"],
        "post_title": row["post_title"] if "post_title" in keys else "",
        "task_type": row["task_type"],
        "target_lang": row["target_lang"] if "target_lang" in keys else "zh-Hans",
        "dedupe_key": row["dedupe_key"] if "dedupe_key" in keys else "",
        "input_hash": row["input_hash"] if "input_hash" in keys else "",
        "status": row["status"],
        "priority": int(row["priority"]) if "priority" in keys else 50,
        "is_interactive": bool(row["is_interactive"]) if "is_interactive" in keys else False,
        "attempts": int(row["attempts"]) if "attempts" in keys else 0,
        "max_attempts": int(row["max_attempts"]) if "max_attempts" in keys else 3,
        "total_segments": int(row["total_segments"]) if "total_segments" in keys else 1,
        "completed_segments": int(row["completed_segments"]) if "completed_segments" in keys else 0,
        "last_provider_id": row["last_provider_id"] if "last_provider_id" in keys else None,
        "last_provider_name": row["last_provider_name"] if "last_provider_name" in keys else "",
        "last_key_id": row["last_key_id"] if "last_key_id" in keys else None,
        "last_model_id": row["last_model_id"] if "last_model_id" in keys else "",
        "last_binding_id": row["last_binding_id"] if "last_binding_id" in keys else None,
        "last_ledger_id": row["last_ledger_id"] if "last_ledger_id" in keys else None,
        "error_code": row["error_code"] if "error_code" in keys else "",
        "error_message": row["error_message"] if "error_message" in keys else "",
        "safe_to_retry": bool(row["safe_to_retry"]) if "safe_to_retry" in keys else False,
        "result_id": row["result_id"] if "result_id" in keys else None,
        "started_at": row["started_at"] if "started_at" in keys else None,
        "finished_at": row["finished_at"] if "finished_at" in keys else None,
        "created_at": int(row["created_at"]),
        "updated_at": int(row["updated_at"]),
    }


def jobs_summary(db) -> dict:
    counts = {
        "queued": 0,
        "running": 0,
        "succeeded": 0,
        "failed": 0,
        "cancelled": 0,
        "pending_reconcile": 0,
    }
    for r in db.execute("SELECT status, count(*) AS c FROM ai_jobs GROUP BY status").fetchall():
        st = r["status"]
        counts[st] = int(r["c"])
    counts["total"] = sum(counts.values())
    return counts


def enqueue_job(
    directory,
    *,
    post_id: int | None,
    task_type: str,
    target_lang: str = "zh-Hans",
    text: str | None = None,
    interactive: bool = False,
    priority: int | None = None,
    total_segments: int = 1,
    force: bool = False,
    now=time,
) -> tuple[dict, bool]:
    """Enqueue an AI job with deduplication. Returns (job_dict, deduplicated)."""
    ts = int(now())
    segments = max(1, min(int(total_segments or 1), 20))
    prio = (
        int(priority)
        if priority is not None
        else (DEFAULT_TASK_PRIORITY["interactive"] if interactive else DEFAULT_TASK_PRIORITY.get(task_type, 50))
    )
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        if task_type == "score":
            from . import ai_scoring

            # Store only a fingerprint. The worker reads the current authorized article.
            post = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
            input_hash = ai_scoring._compute_score_hash(post) if post else ""
            source_text = ""
            segments = 1
        else:
            source_text = (text or "").strip()
            if not source_text and post_id is not None:
                prow = db.execute("SELECT title, body FROM posts WHERE id=?", (post_id,)).fetchone()
                if prow:
                    source_text = (prow["title"] or "").strip() if task_type == "title_translate" else (prow["body"] or prow["title"] or "").strip()
            input_hash = hashlib.sha256(source_text.encode("utf-8")).hexdigest()[:16]
        dedupe_key = make_dedupe_key(post_id, task_type, target_lang, input_hash)

        statuses = ("queued", "running", "pending_reconcile") if force else ("queued", "running", "pending_reconcile", "succeeded")
        placeholders = ",".join("?" for _ in statuses)
        existing = db.execute(
            f"""SELECT j.*, coalesce(p.title, '') AS post_title
            FROM ai_jobs j LEFT JOIN posts p ON p.id = j.post_id
            WHERE j.dedupe_key = ? AND j.status IN ({placeholders})
            ORDER BY j.id DESC LIMIT 1""",
            [dedupe_key, *statuses],
        ).fetchone()
        if existing:
            # Promote queued job if newly requested as interactive
            if interactive and existing["status"] == "queued" and not existing["is_interactive"]:
                db.execute(
                    "UPDATE ai_jobs SET is_interactive=1, priority=min(priority, ?), updated_at=? WHERE id=?",
                    (DEFAULT_TASK_PRIORITY["interactive"], ts, existing["id"]),
                )
                existing = db.execute(
                    "SELECT j.*, coalesce(p.title, '') AS post_title FROM ai_jobs j LEFT JOIN posts p ON p.id = j.post_id WHERE j.id=?",
                    (existing["id"],),
                ).fetchone()
            return _job_dict(existing), True

        payload_json = json.dumps({"text": source_text, "force": bool(force)}, ensure_ascii=False)
        cur = db.execute(
            """INSERT INTO ai_jobs(
                post_id, task_type, target_lang, dedupe_key, input_hash, status,
                priority, is_interactive, attempts, max_attempts,
                total_segments, completed_segments, payload_json, created_at, updated_at
            ) VALUES(?,?,?,?,?,'queued',?,?,0,?,?,0,?,?,?)""",
            (
                post_id,
                task_type,
                target_lang,
                dedupe_key,
                input_hash,
                prio,
                int(bool(interactive)),
                MAX_ATTEMPTS,
                segments,
                payload_json,
                ts,
                ts,
            ),
        )
        row = db.execute(
            "SELECT j.*, coalesce(p.title, '') AS post_title FROM ai_jobs j LEFT JOIN posts p ON p.id = j.post_id WHERE j.id=?",
            (cur.lastrowid,),
        ).fetchone()
        return _job_dict(row), False


def _estimate_input_tokens(text: str) -> int:
    return max(16, (len(text.encode("utf-8")) + 2) // 3 + 48)


class AIJobWorker:
    """Single-concurrency background worker executing persistent SQLite AI jobs."""

    def __init__(
        self,
        directory,
        *,
        now=time,
        ai_transport=None,
        secret_key=None,
        secret_key_path=None,
    ):
        self.directory = directory
        self.now = now
        self.ai_transport = ai_transport
        self.secret_key = secret_key
        self.secret_key_path = secret_key_path
        self._lock = threading.Lock()
        self._wake_callback = None

    def set_wake_callback(self, fn) -> None:
        self._wake_callback = fn

    def wake(self) -> None:
        fn = self._wake_callback
        if fn is not None:
            try:
                fn()
            except Exception:
                pass

    def _transport(self):
        from .ai import _default_transport

        return self.ai_transport or _default_transport

    def _master_key(self):
        from .ai import _load_master_key

        return _load_master_key(
            self.directory, secret_key=self.secret_key, secret_key_path=self.secret_key_path
        )

    def recover_on_startup(self) -> dict:
        ts = int(self.now())
        requeued = 0
        pending = 0
        failed = 0
        with database(self.directory) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE ai_health_state SET half_open_in_flight=0, updated_at=? WHERE half_open_in_flight=1",
                (ts,),
            )
            running_rows = db.execute("SELECT * FROM ai_jobs WHERE status='running'").fetchall()
            for j in running_rows:
                ledger_id = j["last_ledger_id"]
                ledger = (
                    db.execute("SELECT * FROM ai_ledger WHERE id=?", (ledger_id,)).fetchone()
                    if ledger_id is not None
                    else None
                )
                if ledger and ledger["status"] in ("reserved", "pending_reconcile"):
                    db.execute(
                        """UPDATE ai_ledger SET status='pending_reconcile',
                            error_code=CASE WHEN error_code='' THEN 'interrupted' ELSE error_code END,
                            note=CASE WHEN note='' THEN '服务重启中断，保留预算预留等待核账' ELSE note END,
                            updated_at=?
                        WHERE id=?""",
                        (ts, ledger["id"]),
                    )
                    if bool(ledger["is_billable"]):
                        db.execute(
                            """UPDATE ai_jobs SET status='pending_reconcile', safe_to_retry=0,
                                error_code='interrupted_billable',
                                error_message='运行中重启，计费不明，已暂停自动重发等待核账',
                                finished_at=?, updated_at=?
                            WHERE id=?""",
                            (ts, ts, j["id"]),
                        )
                        pending += 1
                        continue
                # Free or unbilled / no ledger: safe to requeue if attempts remain
                if int(j["attempts"]) < int(j["max_attempts"]):
                    db.execute(
                        """UPDATE ai_jobs SET status='queued', safe_to_retry=1,
                            error_code='restarted',
                            error_message='服务重启后已安全恢复排队',
                            updated_at=?
                        WHERE id=?""",
                        (ts, j["id"]),
                    )
                    requeued += 1
                else:
                    db.execute(
                        """UPDATE ai_jobs SET status='failed', safe_to_retry=0,
                            error_code='attempts_exhausted',
                            error_message='服务重启时已达最大尝试次数',
                            finished_at=?, updated_at=?
                        WHERE id=?""",
                        (ts, ts, j["id"]),
                    )
                    failed += 1
        return {"requeued": requeued, "pending_reconcile": pending, "failed": failed}

    def step(self) -> dict | None:
        if not self._lock.acquire(blocking=False):
            return None
        try:
            return self._step_locked()
        finally:
            self._lock.release()

    def _step_locked(self) -> dict | None:
        from .ai import _get_settings

        ts = int(self.now())
        with database(self.directory) as db:
            db.execute("BEGIN IMMEDIATE")
            settings = _get_settings(db)
            if not bool(settings["enabled"]):
                return None
            bg_paused = bool(settings["background_paused"]) if "background_paused" in settings.keys() else False
            where = "status='queued' AND is_interactive=1" if bg_paused else "status='queued'"
            job = db.execute(
                f"""SELECT j.*, coalesce(p.title, '') AS post_title
                FROM ai_jobs j LEFT JOIN posts p ON p.id = j.post_id
                WHERE {where}
                ORDER BY j.is_interactive DESC, j.priority ASC, j.id ASC
                LIMIT 1"""
            ).fetchone()
            if not job:
                return None
            if int(job["attempts"]) >= int(job["max_attempts"]):
                db.execute(
                    """UPDATE ai_jobs SET status='failed', safe_to_retry=0,
                        error_code='attempts_exhausted', error_message='已达最大尝试次数',
                        finished_at=?, updated_at=? WHERE id=?""",
                    (ts, ts, job["id"]),
                )
                row = db.execute(
                    "SELECT j.*, coalesce(p.title, '') AS post_title FROM ai_jobs j LEFT JOIN posts p ON p.id = j.post_id WHERE j.id=?",
                    (job["id"],),
                ).fetchone()
                return _job_dict(row)
            db.execute(
                "UPDATE ai_jobs SET status='running', started_at=coalesce(started_at, ?), updated_at=? WHERE id=?",
                (ts, ts, job["id"]),
            )
            job_id = int(job["id"])
            post_id = job["post_id"]
            task_type = job["task_type"]
            target_lang = job["target_lang"]
            input_hash = job["input_hash"]
            total_segments = max(1, int(job["total_segments"]))
            completed_segments = int(job["completed_segments"])
            try:
                payload = json.loads(job["payload_json"] or "{}")
            except ValueError:
                payload = {}
            source_text = str(payload.get("text") or "").strip()
            force_flag = bool(payload.get("force"))

        def is_cancelled() -> bool:
            with database(self.directory) as db:
                row = db.execute("SELECT status FROM ai_jobs WHERE id=?", (job_id,)).fetchone()
                return row is None or row["status"] == "cancelled"

        # Score handles authorization itself so denied sources can still use local rules.
        if post_id is not None and task_type != "score":
            with database(self.directory) as db:
                src_row = db.execute(
                    """SELECT s.allow_ai FROM entries e
                    JOIN sources s ON s.id = e.source_id
                    WHERE e.post = ? ORDER BY s.allow_ai ASC LIMIT 1""",
                    (post_id,),
                ).fetchone()
                if src_row is None:
                    prow = db.execute("SELECT source FROM posts WHERE id=?", (post_id,)).fetchone()
                    if prow and prow["source"]:
                        src_row = db.execute(
                            "SELECT allow_ai FROM sources WHERE name = ? LIMIT 1",
                            (prow["source"],),
                        ).fetchone()
                if src_row is not None and not bool(src_row["allow_ai"]):
                    with database(self.directory) as db2:
                        db2.execute(
                            """UPDATE ai_jobs SET status='failed', safe_to_retry=0,
                                error_code='source_disallowed',
                                error_message='该来源未允许 AI 处理',
                                finished_at=?, updated_at=? WHERE id=?""",
                            (int(self.now()), int(self.now()), job_id),
                        )
                        row = db2.execute(
                            "SELECT j.*, coalesce(p.title, '') AS post_title FROM ai_jobs j LEFT JOIN posts p ON p.id = j.post_id WHERE j.id=?",
                            (job_id,),
                        ).fetchone()
                        return _job_dict(row)

        has_input = post_id is not None if task_type == "score" else bool(source_text)
        if not has_input:
            with database(self.directory) as db:
                db.execute(
                    """UPDATE ai_jobs SET status='failed', safe_to_retry=0,
                        error_code='empty_input', error_message='待处理文本为空',
                        finished_at=?, updated_at=? WHERE id=?""",
                    (int(self.now()), int(self.now()), job_id),
                )
                row = db.execute(
                    "SELECT j.*, coalesce(p.title, '') AS post_title FROM ai_jobs j LEFT JOIN posts p ON p.id = j.post_id WHERE j.id=?",
                    (job_id,),
                ).fetchone()
                return _job_dict(row)

        master_key = self._master_key()
        transport = self._transport()

        # Share caching and local fallback with the synchronous article endpoints.
        if post_id is not None and task_type in ("title_translate", "full_translate", "summary", "score"):
            from fastapi import HTTPException
            from . import ai_reading

            try:
                if task_type == "score":
                    from . import ai_scoring

                    score = ai_scoring.run_post_score(
                        self.directory, int(post_id), force=force_flag, transport=transport,
                        master_key=master_key, now=self.now, job_id=job_id, check_cancel=is_cancelled,
                    )
                    res_dict = {"id": score["result_id"]}
                elif task_type == "title_translate":
                    res_dict = ai_reading.run_title_translate(
                        self.directory,
                        int(post_id),
                        target_lang=target_lang,
                        force=force_flag,
                        transport=transport,
                        master_key=master_key,
                        now=self.now,
                        job_id=job_id,
                        check_cancel=is_cancelled,
                    )
                elif task_type == "full_translate":
                    res_dict = ai_reading.run_full_translate(
                        self.directory,
                        int(post_id),
                        target_lang=target_lang,
                        force=force_flag,
                        transport=transport,
                        master_key=master_key,
                        now=self.now,
                        job_id=job_id,
                        check_cancel=is_cancelled,
                    )
                else:
                    res_dict = ai_reading.run_summary(
                        self.directory,
                        int(post_id),
                        target_lang=target_lang,
                        force=force_flag,
                        transport=transport,
                        master_key=master_key,
                        now=self.now,
                        job_id=job_id,
                        check_cancel=is_cancelled,
                    )
            except HTTPException as exc:
                finish_ts = int(self.now())
                with database(self.directory) as db:
                    if is_cancelled():
                        pass
                    elif exc.status_code == 409 and "已关闭" in str(exc.detail):
                        db.execute(
                            """UPDATE ai_jobs SET status='queued', safe_to_retry=1,
                                error_code='ai_disabled', error_message='AI 已关闭，任务已暂停等待恢复',
                                updated_at=? WHERE id=? AND status='running'""",
                            (finish_ts, job_id),
                        )
                    else:
                        ledger_row = db.execute(
                            "SELECT last_ledger_id FROM ai_jobs WHERE id=?", (job_id,)
                        ).fetchone()
                        is_pending = False
                        if ledger_row and ledger_row["last_ledger_id"] is not None:
                            lrow = db.execute(
                                "SELECT status FROM ai_ledger WHERE id=?",
                                (ledger_row["last_ledger_id"],),
                            ).fetchone()
                            is_pending = bool(lrow and lrow["status"] == "pending_reconcile")
                        if is_pending:
                            db.execute(
                                """UPDATE ai_jobs SET status='pending_reconcile', safe_to_retry=0,
                                    error_code='pending_reconcile', error_message=?,
                                    finished_at=?, updated_at=? WHERE id=?""",
                                (str(exc.detail)[:240], finish_ts, finish_ts, job_id),
                            )
                        else:
                            safe_retry = exc.status_code not in (403, 422)
                            db.execute(
                                """UPDATE ai_jobs SET status='failed', safe_to_retry=?,
                                    error_code=?, error_message=?, finished_at=?, updated_at=?
                                WHERE id=?""",
                                (
                                    int(safe_retry),
                                    f"http_{exc.status_code}",
                                    str(exc.detail)[:240],
                                    finish_ts,
                                    finish_ts,
                                    job_id,
                                ),
                            )
                    row = db.execute(
                        "SELECT j.*, coalesce(p.title, '') AS post_title FROM ai_jobs j LEFT JOIN posts p ON p.id = j.post_id WHERE j.id=?",
                        (job_id,),
                    ).fetchone()
                    return _job_dict(row)

            done_ts = int(self.now())
            with database(self.directory) as db:
                if task_type == "full_translate" and res_dict.get("status") == "partial":
                    db.execute(
                        """UPDATE ai_jobs SET status='failed', safe_to_retry=1,
                            completed_segments=?, total_segments=?, result_id=?,
                            error_code=?, error_message=?, finished_at=?, updated_at=?
                        WHERE id=?""",
                        (
                            int(res_dict.get("completed_segments") or 0),
                            int(res_dict.get("total_segments") or 1),
                            res_dict.get("id"),
                            str(res_dict.get("error_code") or "partial_failed")[:64],
                            str(res_dict.get("error_message") or "部分段落翻译失败，可续译")[:240],
                            done_ts,
                            done_ts,
                            job_id,
                        ),
                    )
                else:
                    db.execute(
                        """UPDATE ai_jobs SET status='succeeded', safe_to_retry=0,
                            completed_segments=total_segments, result_id=?,
                            error_code='', error_message='', finished_at=?, updated_at=?
                        WHERE id=?""",
                        (res_dict.get("id"), done_ts, done_ts, job_id),
                    )
                row = db.execute(
                    "SELECT j.*, coalesce(p.title, '') AS post_title FROM ai_jobs j LEFT JOIN posts p ON p.id = j.post_id WHERE j.id=?",
                    (job_id,),
                ).fetchone()
                return _job_dict(row)

        segments_text = [source_text] if total_segments == 1 else _split_segments(source_text, total_segments)
        actual_total = len(segments_text)
        if actual_total != total_segments:
            with database(self.directory) as db:
                db.execute(
                    "UPDATE ai_jobs SET total_segments=?, updated_at=? WHERE id=?",
                    (actual_total, int(self.now()), job_id),
                )

        outputs = list(payload.get("segment_outputs") or [])
        last_ledger_id = None
        last_meta = {}
        try:
            for idx in range(completed_segments, actual_total):
                if is_cancelled():
                    with database(self.directory) as db:
                        row = db.execute(
                            "SELECT j.*, coalesce(p.title, '') AS post_title FROM ai_jobs j LEFT JOIN posts p ON p.id = j.post_id WHERE j.id=?",
                            (job_id,),
                        ).fetchone()
                        return _job_dict(row)
                seg_text = segments_text[idx]
                messages = [
                    {
                        "role": "system",
                        "content": "Translate the given news text into concise, natural Simplified Chinese. Return only the translated text.",
                    },
                    {"role": "user", "content": seg_text},
                ]
                res, settled, meta = execute_routed_call(
                    self.directory,
                    task_type=task_type,
                    post_id=post_id,
                    messages=messages,
                    max_tokens=256,
                    est_input_tokens=_estimate_input_tokens(seg_text),
                    transport=transport,
                    master_key=master_key,
                    now=self.now,
                    temperature=0.2,
                    job_id=job_id,
                    check_cancel=is_cancelled,
                    is_segmented=actual_total > 1,
                )
                outputs.append(res.text)
                last_ledger_id = settled["id"]
                last_meta = meta
                with database(self.directory) as db:
                    updated_payload = json.dumps(
                        {"text": source_text, "segment_outputs": outputs}, ensure_ascii=False
                    )
                    db.execute(
                        """UPDATE ai_jobs SET completed_segments=?, payload_json=?, updated_at=?
                        WHERE id=?""",
                        (idx + 1, updated_payload, int(self.now()), job_id),
                    )
        except ProviderError as err:
            finish_ts = int(self.now())
            with database(self.directory) as db:
                if err.category == "cancelled":
                    pass
                elif err.billing_uncertain:
                    db.execute(
                        """UPDATE ai_jobs SET status='pending_reconcile', safe_to_retry=0,
                            error_code=?, error_message=?, finished_at=?, updated_at=?
                        WHERE id=?""",
                        (err.error_code[:64], err.message[:240], finish_ts, finish_ts, job_id),
                    )
                elif err.category == "ai_disabled":
                    # Preserve queued status when AI master switch turned off mid-flight
                    db.execute(
                        """UPDATE ai_jobs SET status='queued', safe_to_retry=1,
                            error_code='ai_disabled', error_message='AI 已关闭，任务已暂停等待恢复',
                            updated_at=? WHERE id=? AND status='running'""",
                        (finish_ts, job_id),
                    )
                else:
                    safe_retry = err.category not in ("content_filtered", "secret_unavailable", "feature_disabled")
                    db.execute(
                        """UPDATE ai_jobs SET status='failed', safe_to_retry=?,
                            error_code=?, error_message=?, finished_at=?, updated_at=?
                        WHERE id=?""",
                        (
                            int(safe_retry),
                            err.error_code[:64],
                            err.message[:240],
                            finish_ts,
                            finish_ts,
                            job_id,
                        ),
                    )
                row = db.execute(
                    "SELECT j.*, coalesce(p.title, '') AS post_title FROM ai_jobs j LEFT JOIN posts p ON p.id = j.post_id WHERE j.id=?",
                    (job_id,),
                ).fetchone()
                return _job_dict(row)

        final_text = "\n".join(outputs).strip()
        done_ts = int(self.now())
        with database(self.directory) as db:
            result_id = None
            if post_id is not None:
                cur = db.execute(
                    """INSERT INTO ai_results(
                        post_id, task_type, target_lang, content_hash, source_text,
                        result_text, provider_name, model_id, ledger_id, created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (
                        post_id,
                        task_type,
                        target_lang,
                        input_hash,
                        source_text,
                        final_text,
                        last_meta.get("provider_name", ""),
                        last_meta.get("model_id", ""),
                        last_ledger_id,
                        done_ts,
                    ),
                )
                result_id = cur.lastrowid
            db.execute(
                """UPDATE ai_jobs SET status='succeeded', safe_to_retry=0,
                    completed_segments=total_segments, result_id=?,
                    error_code='', error_message='', finished_at=?, updated_at=?
                WHERE id=?""",
                (result_id, done_ts, done_ts, job_id),
            )
            row = db.execute(
                "SELECT j.*, coalesce(p.title, '') AS post_title FROM ai_jobs j LEFT JOIN posts p ON p.id = j.post_id WHERE j.id=?",
                (job_id,),
            ).fetchone()
            return _job_dict(row)

    def run_until_idle(self, max_steps: int = 50) -> list[dict]:
        results = []
        for _ in range(max_steps):
            item = self.step()
            if item is None:
                break
            results.append(item)
        return results


def _split_segments(text: str, count: int) -> list[str]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) >= count:
        return lines[:count - 1] + ["\n".join(lines[count - 1:])]
    if len(text) <= count * 4:
        return [text]
    size = max(1, (len(text) + count - 1) // count)
    return [text[i : i + size] for i in range(0, len(text), size)]
