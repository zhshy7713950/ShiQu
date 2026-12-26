"""M6 AI management: profiles, encrypted secrets, budget ledger, and controlled title translation."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from time import time
from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import BaseModel, Field, SecretStr

from .net import FetchError, FetchResponse, safe_post_json
from .storage import database

TZ_CN = timezone(timedelta(hours=8))
MICRO_PER_YUAN = 1_000_000

VALID_PROVIDER_KINDS = {"volcengine", "zhipu", "sensetime", "openai_compat"}
VALID_PRICING_TIERS = {"free_verified", "paid", "grant", "unknown"}
VALID_CAPABILITIES = {"title_translate"}

DEFAULT_MONTHLY_BUDGET_MICRO_YUAN = 10_000_000  # ¥10.00
DEFAULT_ALERT_THRESHOLD_PCT = 80
DEFAULT_TITLE_MAX_OUTPUT_TOKENS = 256


class SecretMaterialUnavailableError(Exception):
    """Raised when the master decryption key is missing or does not match ciphertext."""


def _period_keys(now_ts: float) -> tuple[str, str]:
    dt = datetime.fromtimestamp(int(now_ts), tz=TZ_CN)
    return dt.strftime("%Y-%m-%d"), dt.strftime("%Y-%m")


def _micro_to_yuan_str(micro: int | None) -> str | None:
    if micro is None:
        return None
    val = Decimal(int(micro)) / Decimal(MICRO_PER_YUAN)
    return f"{val:.6f}".rstrip("0").rstrip(".") or "0"


def _yuan_to_micro(raw: str | int | float | Decimal) -> int:
    try:
        dec = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError) as exc:
        raise HTTPException(400, "金额格式无效") from exc
    if not dec.is_finite() or dec < 0:
        raise HTTPException(400, "金额不能为负数")
    return int((dec * Decimal(MICRO_PER_YUAN)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _validate_base_url(raw_url: str) -> str:
    url = (raw_url or "").strip().rstrip("/")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise HTTPException(400, "接口地址须为有效的 HTTP 或 HTTPS 地址")
    if parts.username is not None or parts.password is not None:
        raise HTTPException(400, "接口地址不能包含账号或密码")
    return url


def _normalize_capabilities(raw: list[str] | None) -> list[str]:
    items = [str(x).strip() for x in (raw or ["title_translate"]) if str(x).strip()]
    if not items:
        return ["title_translate"]
    return sorted(set(items))


def _parse_capabilities(raw: str | None) -> list[str]:
    if not raw:
        return ["title_translate"]
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(x) for x in parsed if str(x).strip()]
    except ValueError:
        pass
    return ["title_translate"]


def _decode_master_key_bytes(raw: str | bytes) -> bytes:
    if isinstance(raw, bytes):
        if len(raw) == 32:
            return raw
        text = raw.decode("utf-8").strip()
    else:
        text = raw.strip()
    if len(text) == 64:
        try:
            b = bytes.fromhex(text)
            if len(b) == 32:
                return b
        except ValueError:
            pass
    try:
        b = base64.b64decode(text, validate=True)
        if len(b) == 32:
            return b
    except ValueError:
        pass
    raise ValueError("主密钥须为 32 字节（64 位十六进制或 Base64）")


def _master_key_id(master_key: bytes) -> str:
    return hashlib.sha256(master_key).hexdigest()[:16]


def _resolve_key_path(directory, secret_key_path: str | Path | None) -> Path:
    if secret_key_path is not None:
        return Path(secret_key_path)
    env_path = os.getenv("SHIQU_SECRET_KEY_FILE")
    if env_path:
        return Path(env_path)
    return Path(directory) / "ai_secret.key"


def _load_master_key(directory, secret_key=None, secret_key_path=None) -> bytes | None:
    if secret_key is not None:
        return _decode_master_key_bytes(secret_key)
    env_key = os.getenv("SHIQU_SECRET_KEY")
    if env_key:
        return _decode_master_key_bytes(env_key)
    path = _resolve_key_path(directory, secret_key_path)
    if not path.is_file():
        return None
    try:
        return _decode_master_key_bytes(path.read_bytes())
    except (OSError, ValueError):
        return None


def _ensure_master_key(directory, secret_key=None, secret_key_path=None) -> bytes:
    existing = _load_master_key(directory, secret_key=secret_key, secret_key_path=secret_key_path)
    if existing is not None:
        return existing
    if secret_key is not None or os.getenv("SHIQU_SECRET_KEY"):
        raise SecretMaterialUnavailableError("环境变量主密钥无效")
    path = _resolve_key_path(directory, secret_key_path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    new_key = secrets.token_bytes(32)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(new_key.hex(), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return new_key


def _xor_keystream(enc_key: bytes, nonce: bytes, data: bytes) -> bytes:
    out = bytearray(len(data))
    offset = 0
    counter = 0
    while offset < len(data):
        block = hmac.new(enc_key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest()
        chunk = data[offset : offset + 32]
        for i, b in enumerate(chunk):
            out[offset + i] = b ^ block[i]
        offset += 32
        counter += 1
    return bytes(out)


def _secret_aad(provider_id: int, key_id: int, key_version: int) -> bytes:
    return f"p:{provider_id}|k:{key_id}|v:{key_version}".encode("utf-8")


def _encrypt_secret(
    master_key: bytes, plaintext: str, provider_id: int, key_id: int, key_version: int
) -> tuple[bytes, bytes, bytes, str, str]:
    enc_key = hmac.new(master_key, b"shiqu-ai-enc-v1", hashlib.sha256).digest()
    mac_key = hmac.new(master_key, b"shiqu-ai-mac-v1", hashlib.sha256).digest()
    nonce = secrets.token_bytes(16)
    raw = plaintext.encode("utf-8")
    ciphertext = _xor_keystream(enc_key, nonce, raw)
    aad = _secret_aad(provider_id, key_id, key_version)
    tag = hmac.new(mac_key, b"v1|" + aad + b"|" + nonce + ciphertext, hashlib.sha256).digest()
    fingerprint = hashlib.sha256(raw).hexdigest()[:8]
    return ciphertext, nonce, tag, _master_key_id(master_key), fingerprint


def _decrypt_secret(master_key: bytes | None, row) -> str:
    if master_key is None:
        raise SecretMaterialUnavailableError("缺少解密材料，无法读取平台密钥")
    ct = row["secret_ciphertext"]
    nonce = row["secret_nonce"]
    tag = row["secret_tag"]
    if not ct or not nonce or not tag:
        raise SecretMaterialUnavailableError("密钥尚未配置")
    if row["secret_key_id"] and row["secret_key_id"] != _master_key_id(master_key):
        raise SecretMaterialUnavailableError("解密材料与已存密钥不匹配")
    enc_key = hmac.new(master_key, b"shiqu-ai-enc-v1", hashlib.sha256).digest()
    mac_key = hmac.new(master_key, b"shiqu-ai-mac-v1", hashlib.sha256).digest()
    kid = row["key_id"] if "key_id" in row.keys() else row["id"]
    aad = _secret_aad(int(row["provider_id"]), int(kid), int(row["key_version"]))
    expected = hmac.new(mac_key, b"v1|" + aad + b"|" + bytes(nonce) + bytes(ct), hashlib.sha256).digest()
    if not hmac.compare_digest(expected, bytes(tag)):
        raise SecretMaterialUnavailableError("解密校验失败，请重新录入密钥")
    return _xor_keystream(enc_key, bytes(nonce), bytes(ct)).decode("utf-8")


def _secret_state(master_key: bytes | None, row) -> str:
    if not row["secret_ciphertext"] or not row["secret_nonce"] or not row["secret_tag"]:
        return "missing"
    if master_key is None:
        return "unreadable"
    try:
        _decrypt_secret(master_key, row)
        return "ready"
    except (SecretMaterialUnavailableError, UnicodeDecodeError):
        return "unreadable"


def _settings_dict(row) -> dict:
    return {
        "enabled": bool(row["enabled"]),
        "paid_enabled": bool(row["paid_enabled"]),
        "monthly_budget_micro_yuan": int(row["monthly_budget_micro_yuan"]),
        "monthly_budget_yuan": _micro_to_yuan_str(row["monthly_budget_micro_yuan"]),
        "daily_request_limit": row["daily_request_limit"],
        "daily_token_limit": row["daily_token_limit"],
        "alert_threshold_pct": int(row["alert_threshold_pct"]),
        "updated_at": int(row["updated_at"]),
    }


def _provider_dict(row, keys: list[dict], models: list[dict], bindings: list[dict]) -> dict:
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "kind": row["kind"],
        "base_url": row["base_url"],
        "enabled": bool(row["enabled"]),
        "priority": int(row["priority"]),
        "created_at": int(row["created_at"]),
        "updated_at": int(row["updated_at"]),
        "keys": keys,
        "models": models,
        "bindings": bindings,
    }


def _key_dict(row, master_key: bytes | None) -> dict:
    return {
        "id": int(row["id"]),
        "provider_id": int(row["provider_id"]),
        "name": row["name"],
        "quota_group": row["quota_group"],
        "enabled": bool(row["enabled"]),
        "priority": int(row["priority"]),
        "has_secret": bool(row["secret_ciphertext"]),
        "secret_fingerprint": row["secret_fingerprint"],
        "secret_status": _secret_state(master_key, row),
        "key_version": int(row["key_version"]),
        "created_at": int(row["created_at"]),
        "updated_at": int(row["updated_at"]),
    }


def _model_dict(row) -> dict:
    return {
        "id": int(row["id"]),
        "provider_id": int(row["provider_id"]),
        "model_id": row["model_id"],
        "display_name": row["display_name"] or row["model_id"],
        "is_endpoint": bool(row["is_endpoint"]),
        "capabilities": _parse_capabilities(row["capabilities"]),
        "pricing_tier": row["pricing_tier"],
        "input_price_micro_per_1k": row["input_price_micro_per_1k"],
        "output_price_micro_per_1k": row["output_price_micro_per_1k"],
        "reasoning_price_micro_per_1k": row["reasoning_price_micro_per_1k"],
        "max_context_tokens": int(row["max_context_tokens"]),
        "max_output_tokens": int(row["max_output_tokens"]),
        "thinking_supported": bool(row["thinking_supported"]),
        "enabled": bool(row["enabled"]),
        "priority": int(row["priority"]),
        "created_at": int(row["created_at"]),
        "updated_at": int(row["updated_at"]),
    }


def _binding_dict(row) -> dict:
    return {
        "id": int(row["id"]),
        "key_id": int(row["key_id"]),
        "model_row_id": int(row["model_id"]),
        "key_name": row["key_name"] if "key_name" in row.keys() else "",
        "model_code": row["model_code"] if "model_code" in row.keys() else "",
        "pricing_tier": row["pricing_tier"] if "pricing_tier" in row.keys() else "unknown",
        "is_endpoint": bool(row["is_endpoint"]) if "is_endpoint" in row.keys() else False,
        "enabled": bool(row["enabled"]),
        "priority": int(row["priority"]),
        "created_at": int(row["created_at"]),
        "updated_at": int(row["updated_at"]),
    }


def _load_providers_tree(db, master_key: bytes | None) -> list[dict]:
    provs = db.execute("SELECT * FROM ai_providers ORDER BY priority ASC, id ASC").fetchall()
    keys_rows = db.execute("SELECT * FROM ai_keys ORDER BY priority ASC, id ASC").fetchall()
    model_rows = db.execute("SELECT * FROM ai_models ORDER BY priority ASC, id ASC").fetchall()
    binding_rows = db.execute(
        """SELECT b.id, b.key_id, b.model_id, b.enabled, b.priority, b.created_at, b.updated_at,
            k.name AS key_name, k.provider_id AS provider_id,
            m.model_id AS model_code, m.pricing_tier AS pricing_tier, m.is_endpoint AS is_endpoint
        FROM ai_key_models b
        JOIN ai_keys k ON k.id = b.key_id
        JOIN ai_models m ON m.id = b.model_id
        ORDER BY b.priority ASC, b.id ASC"""
    ).fetchall()

    keys_by_p: dict[int, list[dict]] = {}
    for r in keys_rows:
        keys_by_p.setdefault(int(r["provider_id"]), []).append(_key_dict(r, master_key))

    models_by_p: dict[int, list[dict]] = {}
    for r in model_rows:
        models_by_p.setdefault(int(r["provider_id"]), []).append(_model_dict(r))

    bindings_by_p: dict[int, list[dict]] = {}
    for r in binding_rows:
        bindings_by_p.setdefault(int(r["provider_id"]), []).append(_binding_dict(r))

    return [
        _provider_dict(
            p,
            keys_by_p.get(int(p["id"]), []),
            models_by_p.get(int(p["id"]), []),
            bindings_by_p.get(int(p["id"]), []),
        )
        for p in provs
    ]


def _get_settings(db) -> sqlite3.Row:
    row = db.execute("SELECT * FROM ai_settings WHERE id=1").fetchone()
    if row:
        return row
    db.execute(
        """INSERT OR IGNORE INTO ai_settings(
            id, enabled, paid_enabled, monthly_budget_micro_yuan,
            daily_request_limit, daily_token_limit, alert_threshold_pct, updated_at
        ) VALUES(1, 0, 0, ?, NULL, NULL, ?, 0)""",
        (DEFAULT_MONTHLY_BUDGET_MICRO_YUAN, DEFAULT_ALERT_THRESHOLD_PCT),
    )
    return db.execute("SELECT * FROM ai_settings WHERE id=1").fetchone()


def _select_next_candidate(db, master_key: bytes | None, task_type: str = "title_translate"):
    """Select the highest-priority eligible (provider, key, model, binding) candidate."""
    settings = _get_settings(db)
    paid_allowed = bool(settings["paid_enabled"])
    rows = db.execute(
        """SELECT
            b.id AS binding_id, b.priority AS binding_priority,
            p.id AS provider_id, p.name AS provider_name, p.kind AS provider_kind,
            p.base_url AS base_url, p.priority AS provider_priority,
            k.id AS key_id, k.name AS key_name, k.provider_id AS k_provider_id,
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

    for r in rows:
        caps = _parse_capabilities(r["capabilities"])
        if task_type not in caps:
            continue
        tier = r["pricing_tier"]
        if tier != "free_verified" and not paid_allowed:
            continue
        if tier == "unknown":
            continue
        if _secret_state(master_key, r) != "ready":
            continue
        return r
    return None


def _month_usage(db, month_key: str) -> dict:
    row = db.execute(
        """SELECT
            coalesce(sum(CASE WHEN status IN ('settled','reconciled') THEN coalesce(actual_micro_yuan, 0) ELSE 0 END), 0) AS settled_micro,
            coalesce(sum(CASE WHEN status = 'reserved' THEN reserved_micro_yuan ELSE 0 END), 0) AS reserved_micro,
            coalesce(sum(CASE WHEN status = 'pending_reconcile' THEN reserved_micro_yuan ELSE 0 END), 0) AS pending_micro,
            coalesce(sum(CASE WHEN status = 'pending_reconcile' THEN 1 ELSE 0 END), 0) AS pending_count,
            coalesce(sum(CASE WHEN status IN ('settled','reconciled') THEN input_tokens + output_tokens + reasoning_tokens ELSE 0 END), 0) AS tokens
        FROM ai_ledger WHERE month_key = ?""",
        (month_key,),
    ).fetchone()
    settled = int(row["settled_micro"])
    reserved = int(row["reserved_micro"])
    pending = int(row["pending_micro"])
    return {
        "month_key": month_key,
        "settled_micro_yuan": settled,
        "reserved_micro_yuan": reserved,
        "pending_micro_yuan": pending,
        "committed_micro_yuan": settled + reserved + pending,
        "pending_count": int(row["pending_count"]),
        "total_tokens": int(row["tokens"]),
    }


def _day_usage(db, day_key: str) -> dict:
    row = db.execute(
        """SELECT
            count(*) AS requests,
            coalesce(sum(CASE WHEN status IN ('settled','reconciled')
                THEN input_tokens + output_tokens + reasoning_tokens
                ELSE reserved_tokens END), 0) AS tokens
        FROM ai_ledger
        WHERE day_key = ? AND status IN ('reserved','pending_reconcile','settled','reconciled')""",
        (day_key,),
    ).fetchone()
    return {
        "day_key": day_key,
        "requests": int(row["requests"]),
        "tokens": int(row["tokens"]),
    }


def _maybe_record_budget_alert(db, month_key: str, budget_micro: int, threshold_pct: int, ts: int):
    if budget_micro <= 0:
        return
    usage = _month_usage(db, month_key)
    committed = usage["committed_micro_yuan"]
    if committed * 100 >= budget_micro * threshold_pct:
        msg = (
            f"{month_key} 本月 AI 预算（含预留与待核账）已达 "
            f"{(committed * 100) // budget_micro}%（¥{_micro_to_yuan_str(committed)} / ¥{_micro_to_yuan_str(budget_micro)}）"
        )
        db.execute(
            """INSERT OR IGNORE INTO ai_alerts(month_key, alert_type, message, created_at)
            VALUES(?, 'budget_80pct', ?, ?)""",
            (month_key, msg, ts),
        )


def _alert_dict(row) -> dict:
    return {
        "id": int(row["id"]),
        "month_key": row["month_key"],
        "alert_type": row["alert_type"],
        "message": row["message"],
        "created_at": int(row["created_at"]),
        "acknowledged_at": row["acknowledged_at"],
    }


def _ledger_dict(row) -> dict:
    return {
        "id": int(row["id"]),
        "request_id": row["request_id"],
        "post_id": row["post_id"],
        "task_type": row["task_type"],
        "provider_id": row["provider_id"],
        "key_id": row["key_id"],
        "model_row_id": row["model_row_id"],
        "model_id": row["model_id"],
        "binding_id": row["binding_id"],
        "pricing_tier": row["pricing_tier"],
        "is_billable": bool(row["is_billable"]),
        "status": row["status"],
        "day_key": row["day_key"],
        "month_key": row["month_key"],
        "reserved_micro_yuan": int(row["reserved_micro_yuan"]),
        "actual_micro_yuan": row["actual_micro_yuan"],
        "reserved_tokens": int(row["reserved_tokens"]),
        "input_tokens": int(row["input_tokens"]),
        "output_tokens": int(row["output_tokens"]),
        "reasoning_tokens": int(row["reasoning_tokens"]),
        "settlement_id": row["settlement_id"],
        "error_code": row["error_code"],
        "note": row["note"],
        "created_at": int(row["created_at"]),
        "updated_at": int(row["updated_at"]),
    }


def _calc_cost_micro(
    input_tokens: int,
    output_tokens: int,
    reasoning_tokens: int,
    in_price: int | None,
    out_price: int | None,
    reason_price: int | None,
    *,
    is_billable: bool,
) -> int:
    if not is_billable:
        return 0
    ip = int(in_price or 0)
    op = int(out_price or 0)
    rp = int(reason_price if reason_price is not None else op)
    numerator = input_tokens * ip + output_tokens * op + reasoning_tokens * rp
    if numerator <= 0:
        return 0
    return (numerator + 999) // 1000


def _estimate_input_tokens(text: str) -> int:
    return max(16, (len(text.encode("utf-8")) + 2) // 3 + 48)


def latest_title_result(directory, post_id: int) -> dict | None:
    with database(directory) as db:
        row = db.execute(
            """SELECT r.source_text, r.result_text, r.provider_name, r.model_id, r.created_at,
                l.input_tokens, l.output_tokens, l.actual_micro_yuan, l.pricing_tier
            FROM ai_results r
            LEFT JOIN ai_ledger l ON l.id = r.ledger_id
            WHERE r.post_id = ? AND r.task_type = 'title_translate'
            ORDER BY r.id DESC LIMIT 1""",
            (post_id,),
        ).fetchone()
    if not row:
        return None
    return {
        "original_title": row["source_text"],
        "translated_title": row["result_text"],
        "provider_name": row["provider_name"],
        "model_id": row["model_id"],
        "input_tokens": int(row["input_tokens"] or 0),
        "output_tokens": int(row["output_tokens"] or 0),
        "actual_micro_yuan": row["actual_micro_yuan"],
        "pricing_tier": row["pricing_tier"] or "unknown",
        "created_at": int(row["created_at"]),
    }


def _secret_material_summary(db, master_key: bytes | None) -> dict:
    rows = db.execute(
        "SELECT id, provider_id, secret_ciphertext, secret_nonce, secret_tag, secret_key_id, key_version FROM ai_keys"
    ).fetchall()
    unreadable = 0
    ready = 0
    missing = 0
    for r in rows:
        st = _secret_state(master_key, r)
        if st == "unreadable":
            unreadable += 1
        elif st == "ready":
            ready += 1
        else:
            missing += 1
    return {
        "available": master_key is not None,
        "ready_keys": ready,
        "unreadable_keys": unreadable,
        "missing_keys": missing,
    }


def reserve_budget(
    directory,
    *,
    binding_row,
    post_id: int | None,
    task_type: str,
    est_input_tokens: int,
    est_output_tokens: int,
    est_reasoning_tokens: int = 0,
    now=time,
    request_id: str | None = None,
) -> dict:
    ts = int(now())
    day_key, month_key = _period_keys(ts)
    tier = binding_row["pricing_tier"]
    is_billable = tier != "free_verified"
    reserved_tokens = max(0, int(est_input_tokens)) + max(0, int(est_output_tokens)) + max(0, int(est_reasoning_tokens))

    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        settings = _get_settings(db)
        if not settings["enabled"]:
            raise HTTPException(409, "AI 功能已关闭")
        if is_billable:
            if not settings["paid_enabled"]:
                raise HTTPException(402, "免费额度外或未知计费模型需先开启付费授权")
            if tier == "unknown":
                raise HTTPException(402, "模型价格未知，已拒绝调用")
            if binding_row["input_price_micro_per_1k"] is None or binding_row["output_price_micro_per_1k"] is None:
                raise HTTPException(402, "模型缺少输入或输出价格，无法预留预算")
            reserved_micro = _calc_cost_micro(
                int(est_input_tokens),
                int(est_output_tokens),
                int(est_reasoning_tokens),
                binding_row["input_price_micro_per_1k"],
                binding_row["output_price_micro_per_1k"],
                binding_row["reasoning_price_micro_per_1k"],
                is_billable=True,
            )
        else:
            reserved_micro = 0

        day = _day_usage(db, day_key)
        d_req_limit = settings["daily_request_limit"]
        if d_req_limit is not None and day["requests"] + 1 > int(d_req_limit):
            raise HTTPException(402, "已达到今日请求上限")
        d_tok_limit = settings["daily_token_limit"]
        if d_tok_limit is not None and day["tokens"] + reserved_tokens > int(d_tok_limit):
            raise HTTPException(402, "已达到今日 Token 上限")

        month = _month_usage(db, month_key)
        budget = int(settings["monthly_budget_micro_yuan"])
        if is_billable and month["committed_micro_yuan"] + reserved_micro > budget:
            raise HTTPException(402, "本月预算不足，已停止付费调用")

        req_id = request_id or uuid.uuid4().hex
        cur = db.execute(
            """INSERT INTO ai_ledger(
                request_id, post_id, task_type, provider_id, key_id, model_row_id,
                model_id, binding_id, pricing_tier, is_billable, status, day_key, month_key,
                reserved_micro_yuan, actual_micro_yuan, reserved_tokens,
                input_tokens, output_tokens, reasoning_tokens, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,'reserved',?,?,?,NULL,?,0,0,0,?,?)""",
            (
                req_id,
                post_id,
                task_type,
                int(binding_row["provider_id"]),
                int(binding_row["key_id"]),
                int(binding_row["model_row_id"]),
                binding_row["model_code"],
                int(binding_row["binding_id"]),
                tier,
                int(is_billable),
                day_key,
                month_key,
                reserved_micro,
                reserved_tokens,
                ts,
                ts,
            ),
        )
        ledger_id = cur.lastrowid
        if is_billable:
            _maybe_record_budget_alert(
                db, month_key, budget, int(settings["alert_threshold_pct"]), ts
            )
        row = db.execute("SELECT * FROM ai_ledger WHERE id=?", (ledger_id,)).fetchone()
        return _ledger_dict(row)


def settle_ledger(
    directory,
    ledger_id: int,
    *,
    input_tokens: int,
    output_tokens: int,
    reasoning_tokens: int = 0,
    actual_micro_yuan: int | None = None,
    settlement_id: str | None = None,
    now=time,
) -> dict:
    ts = int(now())
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM ai_ledger WHERE id=?", (ledger_id,)).fetchone()
        if not row:
            raise HTTPException(404, "找不到账本记录")
        if row["status"] in ("settled", "reconciled"):
            return _ledger_dict(row)
        model = db.execute(
            "SELECT input_price_micro_per_1k, output_price_micro_per_1k, reasoning_price_micro_per_1k FROM ai_models WHERE id=?",
            (row["model_row_id"],),
        ).fetchone()
        if actual_micro_yuan is None:
            actual = _calc_cost_micro(
                max(0, int(input_tokens)),
                max(0, int(output_tokens)),
                max(0, int(reasoning_tokens)),
                model["input_price_micro_per_1k"] if model else 0,
                model["output_price_micro_per_1k"] if model else 0,
                model["reasoning_price_micro_per_1k"] if model else None,
                is_billable=bool(row["is_billable"]),
            )
        else:
            actual = max(0, int(actual_micro_yuan))
        db.execute(
            """UPDATE ai_ledger SET status='settled', actual_micro_yuan=?,
                input_tokens=?, output_tokens=?, reasoning_tokens=?,
                settlement_id=coalesce(?, settlement_id), updated_at=?
            WHERE id=?""",
            (
                actual,
                max(0, int(input_tokens)),
                max(0, int(output_tokens)),
                max(0, int(reasoning_tokens)),
                settlement_id,
                ts,
                ledger_id,
            ),
        )
        if bool(row["is_billable"]):
            settings = _get_settings(db)
            _maybe_record_budget_alert(
                db,
                row["month_key"],
                int(settings["monthly_budget_micro_yuan"]),
                int(settings["alert_threshold_pct"]),
                ts,
            )
        updated = db.execute("SELECT * FROM ai_ledger WHERE id=?", (ledger_id,)).fetchone()
        return _ledger_dict(updated)


def mark_pending_reconcile(directory, ledger_id: int, error_code: str, note: str, now=time) -> dict:
    ts = int(now())
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM ai_ledger WHERE id=?", (ledger_id,)).fetchone()
        if not row:
            raise HTTPException(404, "找不到账本记录")
        if row["status"] in ("settled", "reconciled"):
            return _ledger_dict(row)
        db.execute(
            """UPDATE ai_ledger SET status='pending_reconcile', error_code=?, note=?, updated_at=?
            WHERE id=?""",
            (error_code[:64], note[:200], ts, ledger_id),
        )
        updated = db.execute("SELECT * FROM ai_ledger WHERE id=?", (ledger_id,)).fetchone()
        return _ledger_dict(updated)


def release_ledger(directory, ledger_id: int, error_code: str, note: str, now=time) -> dict:
    ts = int(now())
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM ai_ledger WHERE id=?", (ledger_id,)).fetchone()
        if not row:
            raise HTTPException(404, "找不到账本记录")
        if row["status"] in ("settled", "reconciled"):
            return _ledger_dict(row)
        db.execute(
            """UPDATE ai_ledger SET status='released', actual_micro_yuan=0,
                error_code=?, note=?, updated_at=?
            WHERE id=?""",
            (error_code[:64], note[:200], ts, ledger_id),
        )
        updated = db.execute("SELECT * FROM ai_ledger WHERE id=?", (ledger_id,)).fetchone()
        return _ledger_dict(updated)


class SettingsUpdate(BaseModel):
    enabled: bool | None = None
    paid_enabled: bool | None = None
    monthly_budget_micro_yuan: int | None = Field(default=None, ge=0)
    monthly_budget_yuan: str | float | int | None = None
    daily_request_limit: int | None = Field(default=None, ge=0)
    clear_daily_request_limit: bool = False
    daily_token_limit: int | None = Field(default=None, ge=0)
    clear_daily_token_limit: bool = False
    alert_threshold_pct: int | None = Field(default=None, ge=1, le=100)


class ProviderCreate(BaseModel):
    name: str = Field(max_length=64)
    kind: str = Field(max_length=32)
    base_url: str = Field(max_length=512)
    enabled: bool = True
    priority: int = Field(default=100, ge=0, le=10000)


class ProviderUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    kind: str | None = Field(default=None, max_length=32)
    base_url: str | None = Field(default=None, max_length=512)
    enabled: bool | None = None
    priority: int | None = Field(default=None, ge=0, le=10000)


class KeyCreate(BaseModel):
    name: str = Field(max_length=64)
    api_key: SecretStr = Field(max_length=512)
    quota_group: str = Field(default="", max_length=64)
    enabled: bool = True
    priority: int = Field(default=100, ge=0, le=10000)


class KeyUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    api_key: SecretStr | None = Field(default=None, max_length=512)
    quota_group: str | None = Field(default=None, max_length=64)
    enabled: bool | None = None
    priority: int | None = Field(default=None, ge=0, le=10000)


class ModelCreate(BaseModel):
    model_id: str = Field(max_length=128)
    display_name: str = Field(default="", max_length=64)
    is_endpoint: bool = False
    capabilities: list[str] | None = None
    pricing_tier: str = Field(default="unknown", max_length=32)
    input_price_micro_per_1k: int | None = Field(default=None, ge=0)
    output_price_micro_per_1k: int | None = Field(default=None, ge=0)
    reasoning_price_micro_per_1k: int | None = Field(default=None, ge=0)
    max_context_tokens: int = Field(default=8192, ge=128, le=1_000_000)
    max_output_tokens: int = Field(default=1024, ge=16, le=65536)
    thinking_supported: bool = False
    enabled: bool = True
    priority: int = Field(default=100, ge=0, le=10000)


class ModelUpdate(BaseModel):
    model_id: str | None = Field(default=None, max_length=128)
    display_name: str | None = Field(default=None, max_length=64)
    is_endpoint: bool | None = None
    capabilities: list[str] | None = None
    pricing_tier: str | None = Field(default=None, max_length=32)
    input_price_micro_per_1k: int | None = Field(default=None, ge=0)
    output_price_micro_per_1k: int | None = Field(default=None, ge=0)
    reasoning_price_micro_per_1k: int | None = Field(default=None, ge=0)
    max_context_tokens: int | None = Field(default=None, ge=128, le=1_000_000)
    max_output_tokens: int | None = Field(default=None, ge=16, le=65536)
    thinking_supported: bool | None = None
    enabled: bool | None = None
    priority: int | None = Field(default=None, ge=0, le=10000)


class BindingCreate(BaseModel):
    key_id: int
    model_row_id: int
    enabled: bool = True
    priority: int = Field(default=100, ge=0, le=10000)


class BindingUpdate(BaseModel):
    enabled: bool | None = None
    priority: int | None = Field(default=None, ge=0, le=10000)


class ReconcilePayload(BaseModel):
    actual_micro_yuan: int | None = Field(default=None, ge=0)
    actual_yuan: str | float | int | None = None
    release: bool = False
    note: str = Field(default="", max_length=200)


def _extract_chat_completion(resp_body: bytes) -> tuple[str, int, int, int]:
    try:
        data = json.loads(resp_body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("响应不是有效 JSON") from exc
    choices = data.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        raise ValueError("响应缺少 choices 字段")
    msg = choices[0].get("message") or {}
    content = str(msg.get("content") or "").strip()
    if not content:
        if msg.get("reasoning") or msg.get("reasoning_content"):
            raise ValueError("模型仅返回思考内容，正文为空（可能未支持关闭思考或输出上限不足）")
        raise ValueError("模型返回内容为空")
    usage = data.get("usage") or {}
    in_tok = max(0, int(usage.get("prompt_tokens") or 0))
    out_tok = max(0, int(usage.get("completion_tokens") or 0))
    details = usage.get("completion_tokens_details") or {}
    reason_tok = max(0, int(details.get("reasoning_tokens") or 0))
    return content, in_tok, out_tok, reason_tok


def _default_transport(url: str, payload: dict, headers: dict[str, str]) -> FetchResponse:
    return safe_post_json(url, payload, headers=headers, timeout=15.0, max_bytes=1_000_000)


def _chat_endpoint(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if clean.endswith("/chat/completions"):
        return clean
    return f"{clean}/chat/completions"


def _call_chat_no_thinking(
    transport, url: str, payload: dict, headers: dict[str, str]
) -> FetchResponse:
    # Default thinking off for short headline translation & probes; retry once if upstream rejects the field.
    resp = transport(url, {**payload, "thinking": {"type": "disabled"}}, headers)
    if resp.status in (400, 422):
        body_lower = resp.body.decode("utf-8", errors="ignore").lower()
        if any(tok in body_lower for tok in ("thinking", "extra_forbidden", "unrecognized", "unknown")):
            resp = transport(url, payload, headers)
    return resp


def _load_binding_full(db, binding_id: int):
    return db.execute(
        """SELECT
            b.id AS binding_id, b.priority AS binding_priority, b.enabled AS binding_enabled,
            p.id AS provider_id, p.name AS provider_name, p.kind AS provider_kind,
            p.base_url AS base_url, p.enabled AS provider_enabled,
            k.id AS key_id, k.name AS key_name, k.enabled AS key_enabled,
            k.secret_ciphertext, k.secret_nonce, k.secret_tag, k.secret_key_id,
            k.key_version,
            m.id AS model_row_id, m.model_id AS model_code, m.display_name,
            m.is_endpoint, m.capabilities, m.pricing_tier, m.enabled AS model_enabled,
            m.input_price_micro_per_1k, m.output_price_micro_per_1k,
            m.reasoning_price_micro_per_1k, m.max_context_tokens,
            m.max_output_tokens, m.thinking_supported
        FROM ai_key_models b
        JOIN ai_keys k ON k.id = b.key_id
        JOIN ai_models m ON m.id = b.model_id
        JOIN ai_providers p ON p.id = k.provider_id AND p.id = m.provider_id
        WHERE b.id = ?""",
        (binding_id,),
    ).fetchone()


def register(
    routes,
    directory,
    *,
    now=time,
    ai_transport=None,
    secret_key=None,
    secret_key_path=None,
):
    transport = ai_transport or _default_transport

    def _current_master_key() -> bytes | None:
        return _load_master_key(directory, secret_key=secret_key, secret_key_path=secret_key_path)

    def _require_master_key_for_write() -> bytes:
        try:
            return _ensure_master_key(
                directory, secret_key=secret_key, secret_key_path=secret_key_path
            )
        except (SecretMaterialUnavailableError, OSError, ValueError) as exc:
            raise HTTPException(503, "无法初始化或读取主加密密钥") from exc

    @routes.get("/v1/ai/overview")
    def overview():
        ts = int(now())
        day_key, month_key = _period_keys(ts)
        master_key = _current_master_key()
        with database(directory) as db:
            settings = _settings_dict(_get_settings(db))
            month = _month_usage(db, month_key)
            day = _day_usage(db, day_key)
            secret_mat = _secret_material_summary(db, master_key)
            candidate = _select_next_candidate(db, master_key, "title_translate")
            alerts = [
                _alert_dict(r)
                for r in db.execute(
                    "SELECT * FROM ai_alerts WHERE month_key=? ORDER BY id DESC",
                    (month_key,),
                ).fetchall()
            ]
            providers = _load_providers_tree(db, master_key)
        next_model = None
        if settings["enabled"] and candidate is not None:
            next_model = {
                "binding_id": int(candidate["binding_id"]),
                "provider_name": candidate["provider_name"],
                "key_name": candidate["key_name"],
                "model_id": candidate["model_code"],
                "pricing_tier": candidate["pricing_tier"],
            }
        return {
            "settings": settings,
            "month": month,
            "day": day,
            "secret_material": secret_mat,
            "next_model": next_model,
            "alerts": alerts,
            "providers": providers,
        }

    @routes.put("/v1/ai/settings")
    def update_settings(payload: SettingsUpdate):
        ts = int(now())
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            row = _get_settings(db)
            enabled = int(payload.enabled) if payload.enabled is not None else int(row["enabled"])
            paid_enabled = int(payload.paid_enabled) if payload.paid_enabled is not None else int(row["paid_enabled"])
            if payload.monthly_budget_yuan is not None:
                budget = _yuan_to_micro(payload.monthly_budget_yuan)
            elif payload.monthly_budget_micro_yuan is not None:
                budget = int(payload.monthly_budget_micro_yuan)
            else:
                budget = int(row["monthly_budget_micro_yuan"])
            if payload.clear_daily_request_limit:
                daily_req = None
            elif payload.daily_request_limit is not None:
                daily_req = int(payload.daily_request_limit)
            else:
                daily_req = row["daily_request_limit"]
            if payload.clear_daily_token_limit:
                daily_tok = None
            elif payload.daily_token_limit is not None:
                daily_tok = int(payload.daily_token_limit)
            else:
                daily_tok = row["daily_token_limit"]
            threshold = int(payload.alert_threshold_pct) if payload.alert_threshold_pct is not None else int(row["alert_threshold_pct"])
            db.execute(
                """UPDATE ai_settings SET enabled=?, paid_enabled=?, monthly_budget_micro_yuan=?,
                    daily_request_limit=?, daily_token_limit=?, alert_threshold_pct=?, updated_at=?
                WHERE id=1""",
                (enabled, paid_enabled, budget, daily_req, daily_tok, threshold, ts),
            )
            updated = db.execute("SELECT * FROM ai_settings WHERE id=1").fetchone()
        return _settings_dict(updated)

    @routes.get("/v1/ai/providers")
    def list_providers():
        master_key = _current_master_key()
        with database(directory) as db:
            return _load_providers_tree(db, master_key)

    @routes.post("/v1/ai/providers")
    def create_provider(payload: ProviderCreate):
        name = payload.name.strip()
        if not name:
            raise HTTPException(400, "请输入平台名称")
        kind = payload.kind.strip()
        if kind not in VALID_PROVIDER_KINDS:
            raise HTTPException(400, "不支持的平台类型")
        base_url = _validate_base_url(payload.base_url)
        ts = int(now())
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute(
                "SELECT 1 FROM ai_providers WHERE lower(name)=lower(?)", (name,)
            ).fetchone():
                raise HTTPException(409, "平台名称已存在")
            cur = db.execute(
                """INSERT INTO ai_providers(name, kind, base_url, enabled, priority, created_at, updated_at)
                VALUES(?,?,?,?,?,?,?)""",
                (name, kind, base_url, int(payload.enabled), int(payload.priority), ts, ts),
            )
            row = db.execute("SELECT * FROM ai_providers WHERE id=?", (cur.lastrowid,)).fetchone()
        return _provider_dict(row, [], [], [])

    @routes.patch("/v1/ai/providers/{provider_id}")
    def update_provider(provider_id: int, payload: ProviderUpdate):
        ts = int(now())
        master_key = _current_master_key()
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM ai_providers WHERE id=?", (provider_id,)).fetchone()
            if not row:
                raise HTTPException(404, "找不到平台")
            name = payload.name.strip() if payload.name is not None else row["name"]
            if not name:
                raise HTTPException(400, "请输入平台名称")
            if db.execute(
                "SELECT 1 FROM ai_providers WHERE lower(name)=lower(?) AND id!=?",
                (name, provider_id),
            ).fetchone():
                raise HTTPException(409, "平台名称已存在")
            kind = payload.kind.strip() if payload.kind is not None else row["kind"]
            if kind not in VALID_PROVIDER_KINDS:
                raise HTTPException(400, "不支持的平台类型")
            base_url = _validate_base_url(payload.base_url) if payload.base_url is not None else row["base_url"]
            enabled = int(payload.enabled) if payload.enabled is not None else int(row["enabled"])
            priority = int(payload.priority) if payload.priority is not None else int(row["priority"])
            db.execute(
                """UPDATE ai_providers SET name=?, kind=?, base_url=?, enabled=?, priority=?, updated_at=?
                WHERE id=?""",
                (name, kind, base_url, enabled, priority, ts, provider_id),
            )
            tree = _load_providers_tree(db, master_key)
        return next(p for p in tree if p["id"] == provider_id)

    @routes.delete("/v1/ai/providers/{provider_id}")
    def delete_provider(provider_id: int):
        with database(directory) as db:
            cur = db.execute("DELETE FROM ai_providers WHERE id=?", (provider_id,))
            if cur.rowcount == 0:
                raise HTTPException(404, "找不到平台")
        return {"ok": True}

    @routes.post("/v1/ai/providers/{provider_id}/keys")
    def create_key(provider_id: int, payload: KeyCreate):
        name = payload.name.strip()
        if not name:
            raise HTTPException(400, "请输入密钥名称")
        raw_secret = payload.api_key.get_secret_value().strip()
        if not raw_secret:
            raise HTTPException(400, "请输入密钥内容")
        master_key = _require_master_key_for_write()
        ts = int(now())
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM ai_providers WHERE id=?", (provider_id,)).fetchone():
                raise HTTPException(404, "找不到平台")
            if db.execute(
                "SELECT 1 FROM ai_keys WHERE provider_id=? AND lower(name)=lower(?)",
                (provider_id, name),
            ).fetchone():
                raise HTTPException(409, "该平台下密钥名称已存在")
            cur = db.execute(
                """INSERT INTO ai_keys(
                    provider_id, name, quota_group, enabled, priority, key_version, created_at, updated_at
                ) VALUES(?,?,?,?,?,1,?,?)""",
                (provider_id, name, payload.quota_group.strip(), int(payload.enabled), int(payload.priority), ts, ts),
            )
            key_id = int(cur.lastrowid)
            ct, nonce, tag, mk_id, fp = _encrypt_secret(master_key, raw_secret, provider_id, key_id, 1)
            db.execute(
                """UPDATE ai_keys SET secret_ciphertext=?, secret_nonce=?, secret_tag=?,
                    secret_key_id=?, secret_fingerprint=? WHERE id=?""",
                (ct, nonce, tag, mk_id, fp, key_id),
            )
            row = db.execute("SELECT * FROM ai_keys WHERE id=?", (key_id,)).fetchone()
        return _key_dict(row, master_key)

    @routes.patch("/v1/ai/keys/{key_id}")
    def update_key(key_id: int, payload: KeyUpdate):
        ts = int(now())
        raw_secret: str | None = None
        if payload.api_key is not None:
            raw_secret = payload.api_key.get_secret_value().strip()
            if not raw_secret:
                raise HTTPException(400, "请输入密钥内容")
        master_key = _require_master_key_for_write() if raw_secret is not None else _current_master_key()
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM ai_keys WHERE id=?", (key_id,)).fetchone()
            if not row:
                raise HTTPException(404, "找不到密钥")
            name = payload.name.strip() if payload.name is not None else row["name"]
            if not name:
                raise HTTPException(400, "请输入密钥名称")
            if db.execute(
                "SELECT 1 FROM ai_keys WHERE provider_id=? AND lower(name)=lower(?) AND id!=?",
                (row["provider_id"], name, key_id),
            ).fetchone():
                raise HTTPException(409, "该平台下密钥名称已存在")
            quota_group = payload.quota_group.strip() if payload.quota_group is not None else row["quota_group"]
            enabled = int(payload.enabled) if payload.enabled is not None else int(row["enabled"])
            priority = int(payload.priority) if payload.priority is not None else int(row["priority"])
            key_version = int(row["key_version"])
            ct, nonce, tag = row["secret_ciphertext"], row["secret_nonce"], row["secret_tag"]
            mk_id, fp = row["secret_key_id"], row["secret_fingerprint"]
            if raw_secret is not None:
                key_version += 1
                assert master_key is not None
                ct, nonce, tag, mk_id, fp = _encrypt_secret(
                    master_key, raw_secret, int(row["provider_id"]), key_id, key_version
                )
            db.execute(
                """UPDATE ai_keys SET name=?, quota_group=?, enabled=?, priority=?,
                    key_version=?, secret_ciphertext=?, secret_nonce=?, secret_tag=?,
                    secret_key_id=?, secret_fingerprint=?, updated_at=?
                WHERE id=?""",
                (name, quota_group, enabled, priority, key_version, ct, nonce, tag, mk_id, fp, ts, key_id),
            )
            updated = db.execute("SELECT * FROM ai_keys WHERE id=?", (key_id,)).fetchone()
        return _key_dict(updated, master_key)

    @routes.delete("/v1/ai/keys/{key_id}")
    def delete_key(key_id: int):
        with database(directory) as db:
            cur = db.execute("DELETE FROM ai_keys WHERE id=?", (key_id,))
            if cur.rowcount == 0:
                raise HTTPException(404, "找不到密钥")
        return {"ok": True}

    @routes.post("/v1/ai/providers/{provider_id}/models")
    def create_model(provider_id: int, payload: ModelCreate):
        model_id = payload.model_id.strip()
        if not model_id:
            raise HTTPException(400, "请输入 Model ID 或 Endpoint ID")
        tier = payload.pricing_tier.strip()
        if tier not in VALID_PRICING_TIERS:
            raise HTTPException(400, "计费类型无效")
        caps = _normalize_capabilities(payload.capabilities)
        ts = int(now())
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM ai_providers WHERE id=?", (provider_id,)).fetchone():
                raise HTTPException(404, "找不到平台")
            if db.execute(
                "SELECT 1 FROM ai_models WHERE provider_id=? AND lower(model_id)=lower(?)",
                (provider_id, model_id),
            ).fetchone():
                raise HTTPException(409, "该平台下 Model ID 已存在")
            cur = db.execute(
                """INSERT INTO ai_models(
                    provider_id, model_id, display_name, is_endpoint, capabilities,
                    pricing_tier, input_price_micro_per_1k, output_price_micro_per_1k,
                    reasoning_price_micro_per_1k, max_context_tokens, max_output_tokens,
                    thinking_supported, enabled, priority, created_at, updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    provider_id,
                    model_id,
                    payload.display_name.strip() or model_id,
                    int(payload.is_endpoint),
                    json.dumps(caps),
                    tier,
                    payload.input_price_micro_per_1k,
                    payload.output_price_micro_per_1k,
                    payload.reasoning_price_micro_per_1k,
                    int(payload.max_context_tokens),
                    int(payload.max_output_tokens),
                    int(payload.thinking_supported),
                    int(payload.enabled),
                    int(payload.priority),
                    ts,
                    ts,
                ),
            )
            row = db.execute("SELECT * FROM ai_models WHERE id=?", (cur.lastrowid,)).fetchone()
        return _model_dict(row)

    @routes.patch("/v1/ai/models/{model_row_id}")
    def update_model(model_row_id: int, payload: ModelUpdate):
        ts = int(now())
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM ai_models WHERE id=?", (model_row_id,)).fetchone()
            if not row:
                raise HTTPException(404, "找不到模型")
            model_id = payload.model_id.strip() if payload.model_id is not None else row["model_id"]
            if not model_id:
                raise HTTPException(400, "请输入 Model ID 或 Endpoint ID")
            if db.execute(
                "SELECT 1 FROM ai_models WHERE provider_id=? AND lower(model_id)=lower(?) AND id!=?",
                (row["provider_id"], model_id, model_row_id),
            ).fetchone():
                raise HTTPException(409, "该平台下 Model ID 已存在")
            tier = payload.pricing_tier.strip() if payload.pricing_tier is not None else row["pricing_tier"]
            if tier not in VALID_PRICING_TIERS:
                raise HTTPException(400, "计费类型无效")
            caps = (
                json.dumps(_normalize_capabilities(payload.capabilities))
                if payload.capabilities is not None
                else row["capabilities"]
            )
            db.execute(
                """UPDATE ai_models SET model_id=?, display_name=?, is_endpoint=?, capabilities=?,
                    pricing_tier=?, input_price_micro_per_1k=?, output_price_micro_per_1k=?,
                    reasoning_price_micro_per_1k=?, max_context_tokens=?, max_output_tokens=?,
                    thinking_supported=?, enabled=?, priority=?, updated_at=?
                WHERE id=?""",
                (
                    model_id,
                    payload.display_name.strip() if payload.display_name is not None else row["display_name"],
                    int(payload.is_endpoint) if payload.is_endpoint is not None else int(row["is_endpoint"]),
                    caps,
                    tier,
                    payload.input_price_micro_per_1k if payload.input_price_micro_per_1k is not None else row["input_price_micro_per_1k"],
                    payload.output_price_micro_per_1k if payload.output_price_micro_per_1k is not None else row["output_price_micro_per_1k"],
                    payload.reasoning_price_micro_per_1k if payload.reasoning_price_micro_per_1k is not None else row["reasoning_price_micro_per_1k"],
                    int(payload.max_context_tokens) if payload.max_context_tokens is not None else int(row["max_context_tokens"]),
                    int(payload.max_output_tokens) if payload.max_output_tokens is not None else int(row["max_output_tokens"]),
                    int(payload.thinking_supported) if payload.thinking_supported is not None else int(row["thinking_supported"]),
                    int(payload.enabled) if payload.enabled is not None else int(row["enabled"]),
                    int(payload.priority) if payload.priority is not None else int(row["priority"]),
                    ts,
                    model_row_id,
                ),
            )
            updated = db.execute("SELECT * FROM ai_models WHERE id=?", (model_row_id,)).fetchone()
        return _model_dict(updated)

    @routes.delete("/v1/ai/models/{model_row_id}")
    def delete_model(model_row_id: int):
        with database(directory) as db:
            cur = db.execute("DELETE FROM ai_models WHERE id=?", (model_row_id,))
            if cur.rowcount == 0:
                raise HTTPException(404, "找不到模型")
        return {"ok": True}

    @routes.post("/v1/ai/bindings")
    def create_binding(payload: BindingCreate):
        ts = int(now())
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            krow = db.execute("SELECT id, provider_id FROM ai_keys WHERE id=?", (payload.key_id,)).fetchone()
            mrow = db.execute("SELECT id, provider_id FROM ai_models WHERE id=?", (payload.model_row_id,)).fetchone()
            if not krow or not mrow:
                raise HTTPException(404, "找不到密钥或模型")
            if int(krow["provider_id"]) != int(mrow["provider_id"]):
                raise HTTPException(400, "不能跨平台关联密钥与模型")
            if db.execute(
                "SELECT 1 FROM ai_key_models WHERE key_id=? AND model_id=?",
                (payload.key_id, payload.model_row_id),
            ).fetchone():
                raise HTTPException(409, "该密钥与模型已关联")
            cur = db.execute(
                """INSERT INTO ai_key_models(key_id, model_id, enabled, priority, created_at, updated_at)
                VALUES(?,?,?,?,?,?)""",
                (payload.key_id, payload.model_row_id, int(payload.enabled), int(payload.priority), ts, ts),
            )
            row = db.execute(
                """SELECT b.id, b.key_id, b.model_id, b.enabled, b.priority, b.created_at, b.updated_at,
                    k.name AS key_name, m.model_id AS model_code, m.pricing_tier, m.is_endpoint
                FROM ai_key_models b
                JOIN ai_keys k ON k.id=b.key_id
                JOIN ai_models m ON m.id=b.model_id
                WHERE b.id=?""",
                (cur.lastrowid,),
            ).fetchone()
        return _binding_dict(row)

    @routes.patch("/v1/ai/bindings/{binding_id}")
    def update_binding(binding_id: int, payload: BindingUpdate):
        ts = int(now())
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM ai_key_models WHERE id=?", (binding_id,)).fetchone()
            if not row:
                raise HTTPException(404, "找不到关联")
            enabled = int(payload.enabled) if payload.enabled is not None else int(row["enabled"])
            priority = int(payload.priority) if payload.priority is not None else int(row["priority"])
            db.execute(
                "UPDATE ai_key_models SET enabled=?, priority=?, updated_at=? WHERE id=?",
                (enabled, priority, ts, binding_id),
            )
            updated = db.execute(
                """SELECT b.id, b.key_id, b.model_id, b.enabled, b.priority, b.created_at, b.updated_at,
                    k.name AS key_name, m.model_id AS model_code, m.pricing_tier, m.is_endpoint
                FROM ai_key_models b
                JOIN ai_keys k ON k.id=b.key_id
                JOIN ai_models m ON m.id=b.model_id
                WHERE b.id=?""",
                (binding_id,),
            ).fetchone()
        return _binding_dict(updated)

    @routes.delete("/v1/ai/bindings/{binding_id}")
    def delete_binding(binding_id: int):
        with database(directory) as db:
            cur = db.execute("DELETE FROM ai_key_models WHERE id=?", (binding_id,))
            if cur.rowcount == 0:
                raise HTTPException(404, "找不到关联")
        return {"ok": True}

    @routes.get("/v1/ai/ledger")
    def list_ledger(month_key: str | None = None, status: str | None = None):
        ts = int(now())
        day_key, cur_month = _period_keys(ts)
        target_month = month_key or cur_month
        with database(directory) as db:
            clauses = ["month_key = ?"]
            params: list = [target_month]
            if status:
                clauses.append("status = ?")
                params.append(status)
            rows = db.execute(
                f"SELECT * FROM ai_ledger WHERE {' AND '.join(clauses)} ORDER BY id DESC LIMIT 200",
                params,
            ).fetchall()
            month = _month_usage(db, target_month)
            day = _day_usage(db, day_key)
        return {
            "items": [_ledger_dict(r) for r in rows],
            "month": month,
            "day": day,
        }

    @routes.post("/v1/ai/ledger/{ledger_id}/reconcile")
    def reconcile_ledger_route(ledger_id: int, payload: ReconcilePayload):
        ts = int(now())
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM ai_ledger WHERE id=?", (ledger_id,)).fetchone()
            if not row:
                raise HTTPException(404, "找不到账本记录")
            if payload.release:
                actual = 0
                new_status = "released"
            else:
                if payload.actual_yuan is not None:
                    actual = _yuan_to_micro(payload.actual_yuan)
                elif payload.actual_micro_yuan is not None:
                    actual = int(payload.actual_micro_yuan)
                else:
                    raise HTTPException(400, "请填写实际核账金额或选择释放预留")
                new_status = "reconciled"
            db.execute(
                """UPDATE ai_ledger SET status=?, actual_micro_yuan=?, note=?, updated_at=?
                WHERE id=?""",
                (new_status, actual, payload.note.strip()[:200], ts, ledger_id),
            )
            if new_status == "reconciled" and bool(row["is_billable"]):
                settings = _get_settings(db)
                _maybe_record_budget_alert(
                    db,
                    row["month_key"],
                    int(settings["monthly_budget_micro_yuan"]),
                    int(settings["alert_threshold_pct"]),
                    ts,
                )
            updated = db.execute("SELECT * FROM ai_ledger WHERE id=?", (ledger_id,)).fetchone()
        return _ledger_dict(updated)

    @routes.post("/v1/ai/alerts/{alert_id}/ack")
    def ack_alert(alert_id: int):
        ts = int(now())
        with database(directory) as db:
            cur = db.execute(
                "UPDATE ai_alerts SET acknowledged_at=? WHERE id=? AND acknowledged_at IS NULL",
                (ts, alert_id),
            )
            if cur.rowcount == 0 and not db.execute(
                "SELECT 1 FROM ai_alerts WHERE id=?", (alert_id,)
            ).fetchone():
                raise HTTPException(404, "找不到提醒")
        return {"ok": True}

    @routes.post("/v1/ai/bindings/{binding_id}/probe")
    def probe_binding(binding_id: int):
        master_key = _current_master_key()
        with database(directory) as db:
            settings = _get_settings(db)
            if not settings["enabled"]:
                raise HTTPException(409, "AI 功能已关闭")
            row = _load_binding_full(db, binding_id)
            if not row:
                raise HTTPException(404, "找不到关联")
            if not (row["binding_enabled"] and row["provider_enabled"] and row["key_enabled"] and row["model_enabled"]):
                raise HTTPException(409, "当前关联或其上级已停用")
            if row["pricing_tier"] != "free_verified":
                raise HTTPException(403, "连接探测仅允许已核实的免费配置")
        try:
            api_key = _decrypt_secret(master_key, row)
        except SecretMaterialUnavailableError as exc:
            raise HTTPException(503, str(exc)) from exc

        ledger = reserve_budget(
            directory,
            binding_row=row,
            post_id=None,
            task_type="probe",
            est_input_tokens=24,
            est_output_tokens=32,
            now=now,
        )
        req_payload = {
            "model": row["model_code"],
            "messages": [{"role": "user", "content": "Reply with OK."}],
            "max_tokens": 32,
            "temperature": 0,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        try:
            resp = _call_chat_no_thinking(transport, _chat_endpoint(row["base_url"]), req_payload, headers)
        except (TimeoutError, OSError, FetchError):
            mark_pending_reconcile(directory, ledger["id"], "timeout", "探测超时，保留预留", now=now)
            raise HTTPException(504, "探测超时，请稍后核账")
        if resp.status != 200:
            mark_pending_reconcile(directory, ledger["id"], f"http_{resp.status}", "探测返回异常状态", now=now)
            raise HTTPException(502, f"平台返回异常状态（HTTP {resp.status}）")
        try:
            reply, in_tok, out_tok, reason_tok = _extract_chat_completion(resp.body)
        except ValueError as exc:
            mark_pending_reconcile(directory, ledger["id"], "bad_response", str(exc), now=now)
            raise HTTPException(502, str(exc)) from exc
        settled = settle_ledger(
            directory,
            ledger["id"],
            input_tokens=in_tok,
            output_tokens=out_tok,
            reasoning_tokens=reason_tok,
            now=now,
        )
        return {
            "ok": True,
            "reply": reply,
            "provider_name": row["provider_name"],
            "model_id": row["model_code"],
            "ledger_id": settled["id"],
            "usage": {
                "input_tokens": settled["input_tokens"],
                "output_tokens": settled["output_tokens"],
                "reasoning_tokens": settled["reasoning_tokens"],
                "actual_micro_yuan": settled["actual_micro_yuan"],
            },
        }

    @routes.post("/v1/posts/{post_id}/ai/title-translate")
    def translate_title(post_id: int):
        master_key = _current_master_key()
        with database(directory) as db:
            settings = _get_settings(db)
            if not settings["enabled"]:
                raise HTTPException(409, "AI 功能已关闭，当前保留原文")
            post = db.execute(
                "SELECT id, title, source FROM posts WHERE id=?", (post_id,)
            ).fetchone()
            if not post:
                raise HTTPException(404, "找不到文章")
            title_text = (post["title"] or "").strip()
            if not title_text:
                raise HTTPException(400, "文章标题为空")
            # Check source AI permission (both via entries.source_id and sources.name fallback)
            src_row = db.execute(
                """SELECT s.allow_ai FROM entries e
                JOIN sources s ON s.id = e.source_id
                WHERE e.post = ? ORDER BY s.allow_ai ASC LIMIT 1""",
                (post_id,),
            ).fetchone()
            if src_row is None and post["source"]:
                src_row = db.execute(
                    "SELECT allow_ai FROM sources WHERE name = ? LIMIT 1",
                    (post["source"],),
                ).fetchone()
            if src_row is not None and not bool(src_row["allow_ai"]):
                raise HTTPException(403, "该来源未允许 AI 处理，当前保留原文")

            # Check secret material state before selecting candidate to give clear 503
            sec_summary = _secret_material_summary(db, master_key)
            candidate = _select_next_candidate(db, master_key, "title_translate")
            if candidate is None:
                if sec_summary["unreadable_keys"] > 0 and sec_summary["ready_keys"] == 0:
                    raise HTTPException(503, "缺少解密材料，无法调用模型，请重新录入密钥")
                raise HTTPException(402, "当前没有可用的免费或已授权模型配置")

        try:
            api_key = _decrypt_secret(master_key, candidate)
        except SecretMaterialUnavailableError as exc:
            raise HTTPException(503, str(exc)) from exc

        est_in = _estimate_input_tokens(title_text)
        est_out = min(DEFAULT_TITLE_MAX_OUTPUT_TOKENS, int(candidate["max_output_tokens"]))
        ledger = reserve_budget(
            directory,
            binding_row=candidate,
            post_id=post_id,
            task_type="title_translate",
            est_input_tokens=est_in,
            est_output_tokens=est_out,
            now=now,
        )

        # Strict minimal outbound payload: ONLY the public title text, zero user/NAS/account fields.
        req_payload = {
            "model": candidate["model_code"],
            "messages": [
                {
                    "role": "system",
                    "content": "Translate the given news headline into concise, natural Simplified Chinese. Return only the translated headline.",
                },
                {"role": "user", "content": title_text},
            ],
            "max_tokens": est_out,
            "temperature": 0.2,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        try:
            resp = _call_chat_no_thinking(
                transport, _chat_endpoint(candidate["base_url"]), req_payload, headers
            )
        except (TimeoutError, OSError, FetchError):
            mark_pending_reconcile(
                directory,
                ledger["id"],
                "timeout",
                "标题翻译超时，保留预算预留等待核账",
                now=now,
            )
            raise HTTPException(504, "翻译请求超时，已保留原文与预算预留")

        if resp.status != 200:
            mark_pending_reconcile(
                directory,
                ledger["id"],
                f"http_{resp.status}",
                "平台返回异常状态，保留预留等待核账",
                now=now,
            )
            raise HTTPException(502, f"翻译服务异常（HTTP {resp.status}），已保留原文")

        try:
            translated, in_tok, out_tok, reason_tok = _extract_chat_completion(resp.body)
        except ValueError as exc:
            mark_pending_reconcile(
                directory, ledger["id"], "bad_response", str(exc), now=now
            )
            raise HTTPException(502, f"翻译响应无效：{exc}") from exc

        settled = settle_ledger(
            directory,
            ledger["id"],
            input_tokens=in_tok,
            output_tokens=out_tok,
            reasoning_tokens=reason_tok,
            now=now,
        )
        content_hash = hashlib.sha256(title_text.encode("utf-8")).hexdigest()[:16]
        ts = int(now())
        with database(directory) as db:
            db.execute(
                """INSERT INTO ai_results(
                    post_id, task_type, target_lang, content_hash, source_text,
                    result_text, provider_name, model_id, ledger_id, created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (
                    post_id,
                    "title_translate",
                    "zh-Hans",
                    content_hash,
                    title_text,
                    translated,
                    candidate["provider_name"],
                    candidate["model_code"],
                    settled["id"],
                    ts,
                ),
            )
        return {
            "post_id": post_id,
            "original_title": title_text,
            "translated_title": translated,
            "provider_name": candidate["provider_name"],
            "model_id": candidate["model_code"],
            "pricing_tier": settled["pricing_tier"],
            "ledger_id": settled["id"],
            "created_at": ts,
            "usage": {
                "input_tokens": settled["input_tokens"],
                "output_tokens": settled["output_tokens"],
                "reasoning_tokens": settled["reasoning_tokens"],
                "actual_micro_yuan": settled["actual_micro_yuan"],
            },
        }
