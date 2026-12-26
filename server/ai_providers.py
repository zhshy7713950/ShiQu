"""M7 unified provider adapter and error/usage mapping for the four initial AI platforms."""

from __future__ import annotations

import email.utils
import json
from dataclasses import dataclass
from datetime import datetime, timezone

from .net import FetchError, FetchResponse

PROVIDER_SPECS: dict[str, dict] = {
    "volcengine": {
        "kind": "volcengine",
        "label": "火山引擎方舟",
        "default_base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "docs_url": "https://www.volcengine.com/docs/82379",
        "supports_balance_query": False,
        "supports_endpoint_id": True,
        "supported_roles": ["system", "user", "assistant", "tool"],
        "notes": "同一 API Key 可关联多个 Model ID 或 ep- 推理接入点；仅使用 system/user 角色，不支持 developer 角色；余额查询未开放。",
    },
    "zhipu": {
        "kind": "zhipu",
        "label": "智谱 GLM",
        "default_base_url": "https://open.bigmodel.cn/api/paas/v4",
        "docs_url": "https://open.bigmodel.cn/dev/api",
        "supports_balance_query": False,
        "supports_endpoint_id": False,
        "supported_roles": ["system", "user", "assistant", "tool"],
        "notes": "OpenAI 兼容 PaaS v4；常见错误码：1001-1004 鉴权失效、1113 余额不足、1211/1261 模型/权限、1301 内容安全、1302/1303/1305 限流；余额查询未开放。",
    },
    "sensetime": {
        "kind": "sensetime",
        "label": "商汤日日新",
        "default_base_url": "https://token.sensenova.cn/v1",
        "alt_base_urls": ["https://api.sensenova.cn/compatible-mode/v1"],
        "docs_url": "https://platform.sensenova.cn/doc",
        "supports_balance_query": False,
        "supports_endpoint_id": False,
        "supported_roles": ["system", "user", "assistant", "tool"],
        "notes": "兼容 OpenAI Chat Completions；常见错误码：code=16 鉴权缺失或无效；余额查询未开放。",
    },
    "openai_compat": {
        "kind": "openai_compat",
        "label": "自定义 OpenAI 兼容",
        "default_base_url": "https://api.example.com/v1",
        "docs_url": "",
        "supports_balance_query": False,
        "supports_endpoint_id": False,
        "supported_roles": ["system", "user", "assistant", "tool"],
        "notes": "标准 OpenAI Chat Completions 兼容协议；不支持余额查询时显示未知。",
    },
}


@dataclass(frozen=True)
class ProviderResult:
    text: str
    input_tokens: int
    output_tokens: int
    reasoning_tokens: int
    finish_reason: str = ""
    raw_model: str = ""


class ProviderError(Exception):
    def __init__(
        self,
        category: str,
        message: str,
        *,
        http_status: int | None = None,
        upstream_code: str = "",
        retry_after_sec: int | None = None,
        billing_uncertain: bool = False,
        error_code: str = "",
    ):
        super().__init__(message)
        self.category = category
        self.message = message
        self.http_status = http_status
        self.upstream_code = upstream_code
        self.retry_after_sec = retry_after_sec
        self.billing_uncertain = billing_uncertain
        self.error_code = error_code or category


def chat_endpoint(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if clean.endswith("/chat/completions"):
        return clean
    return f"{clean}/chat/completions"


def _parse_retry_after(headers: dict[str, str], payload: dict | None) -> int | None:
    raw = None
    for k, v in (headers or {}).items():
        if k.lower() == "retry-after":
            raw = str(v).strip()
            break
    if not raw and isinstance(payload, dict):
        err = payload.get("error") if isinstance(payload.get("error"), dict) else {}
        val = err.get("retry_after") or payload.get("retry_after")
        if val is not None:
            raw = str(val).strip()
    if not raw:
        return None
    try:
        sec = int(float(raw))
        return max(1, min(sec, 3600))
    except ValueError:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = int((dt - datetime.now(timezone.utc)).total_seconds())
        return max(1, min(delta, 3600))
    except (TypeError, ValueError):
        return None


def _parse_error_envelope(body: bytes) -> tuple[str, str, str, dict]:
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return "", "", body.decode("utf-8", errors="ignore")[:300], {}
    if not isinstance(data, dict):
        return "", "", "", {}
    err = data.get("error")
    if isinstance(err, dict):
        code = str(err.get("code") if err.get("code") is not None else data.get("code") or "")
        etype = str(err.get("type") or "")
        msg = str(err.get("message") or data.get("message") or "")
        return code.strip(), etype.strip(), msg.strip(), data
    code = str(data.get("code") if data.get("code") is not None else "")
    etype = str(data.get("type") or "")
    msg = str(data.get("message") or (err if isinstance(err, str) else ""))
    return code.strip(), etype.strip(), msg.strip(), data


def _map_http_error(
    provider_kind: str,
    status: int,
    headers: dict[str, str],
    body: bytes,
    *,
    quota_group: str = "",
) -> ProviderError:
    code, etype, msg, data = _parse_error_envelope(body)
    code_l = code.lower()
    etype_l = etype.lower()
    msg_l = msg.lower()
    joined = f"{code_l} {etype_l} {msg_l}"
    retry_after = _parse_retry_after(headers, data)
    detail = msg[:160] if msg else f"HTTP {status}"

    # 1. Content safety / moderation rejection: never forward or retry
    if (
        code == "1301"
        or "sensitivecontentdetected" in joined
        or "content_filter" in joined
        or "content_policy" in joined
        or "content policy" in joined
        or "moderation" in joined
        or "safety" in joined
        or "敏感" in msg
    ):
        return ProviderError(
            "content_filtered",
            f"内容安全拒绝：{detail}",
            http_status=status,
            upstream_code=code,
            billing_uncertain=False,
        )

    # 2. Invalid / revoked API key
    if (
        status == 401
        or (provider_kind == "zhipu" and code in {"1001", "1002", "1003", "1004"})
        or (provider_kind == "sensetime" and code == "16")
        or "invalid_api_key" in joined
        or "authentication_error" in joined
        or "unauthorized" in joined
        or "authorization not found" in joined
    ):
        return ProviderError(
            "key_invalid",
            f"密钥无效或已失效：{detail}",
            http_status=status,
            upstream_code=code,
            billing_uncertain=False,
        )

    # 3. Single-model independent quota exhausted
    if "model_quota_exhausted" in joined or (
        "model" in joined and ("quota" in joined or "limit" in joined) and "shared" not in joined and "account" not in joined and "balance" not in joined and status in (402, 429)
    ):
        return ProviderError(
            "model_quota_exhausted",
            f"单模型额度已耗尽：{detail}",
            http_status=status,
            upstream_code=code,
            retry_after_sec=retry_after,
            billing_uncertain=False,
        )

    # 4. Shared quota / account balance exhausted
    if (
        "shared_quota_exhausted" in joined
        or "insufficient_quota" in joined
        or "quota_exceeded" in joined
        or "balance_insufficient" in joined
        or (provider_kind == "zhipu" and code == "1113")
        or status == 402
    ):
        cat = "shared_quota_exhausted" if quota_group else "model_quota_exhausted"
        return ProviderError(
            cat,
            f"额度或余额不足：{detail}",
            http_status=status,
            upstream_code=code,
            retry_after_sec=retry_after,
            billing_uncertain=False,
        )

    # 5. Rate limiting
    if (
        status == 429
        or (provider_kind == "zhipu" and code in {"1302", "1303", "1305"})
        or "rate_limit" in joined
        or "rate limit" in joined
        or "too many requests" in joined
    ):
        return ProviderError(
            "rate_limit",
            f"触发限流：{detail}",
            http_status=status,
            upstream_code=code,
            retry_after_sec=retry_after or 30,
            billing_uncertain=False,
        )

    # 6. Model / endpoint permission denied or missing
    if (
        status in (403, 404)
        or (provider_kind == "zhipu" and code in {"1211", "1261"})
        or "permission_denied" in joined
        or "access_denied" in joined
        or "model_not_found" in joined
        or "model not found" in joined
    ):
        return ProviderError(
            "permission_denied",
            f"模型或接入点无权限：{detail}",
            http_status=status,
            upstream_code=code,
            billing_uncertain=False,
        )

    # 7. Provider 5xx failures: billing may be uncertain
    if status >= 500:
        return ProviderError(
            "provider_error",
            f"平台服务异常（HTTP {status}）：{detail}",
            http_status=status,
            upstream_code=code,
            retry_after_sec=retry_after,
            billing_uncertain=True,
            error_code=f"http_{status}",
        )

    return ProviderError(
        "bad_response",
        f"平台返回异常状态（HTTP {status}）：{detail}",
        http_status=status,
        upstream_code=code,
        billing_uncertain=True,
        error_code=f"http_{status}",
    )


def _extract_completion(resp_body: bytes) -> ProviderResult:
    try:
        data = json.loads(resp_body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ProviderError(
            "bad_response", "响应不是有效 JSON", billing_uncertain=True, error_code="bad_response"
        ) from exc
    choices = data.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        raise ProviderError(
            "bad_response", "响应缺少 choices 字段", billing_uncertain=True, error_code="bad_response"
        )
    choice = choices[0]
    finish_reason = str(choice.get("finish_reason") or "").strip().lower()
    if finish_reason == "content_filter":
        raise ProviderError(
            "content_filtered",
            "模型触发内容安全过滤，已终止请求",
            billing_uncertain=False,
            error_code="content_filtered",
        )
    msg = choice.get("message") or {}
    content = str(msg.get("content") or "").strip()
    if not content:
        if msg.get("reasoning") or msg.get("reasoning_content"):
            raise ProviderError(
                "bad_response",
                "模型仅返回思考内容，正文为空（可能未支持关闭思考或输出上限不足）",
                billing_uncertain=True,
                error_code="bad_response",
            )
        raise ProviderError(
            "bad_response",
            "模型返回内容为空",
            billing_uncertain=True,
            error_code="bad_response",
        )
    usage = data.get("usage") or {}
    in_tok = max(0, int(usage.get("prompt_tokens") or 0))
    out_tok = max(0, int(usage.get("completion_tokens") or 0))
    details = usage.get("completion_tokens_details") or {}
    reason_tok = max(
        0,
        int(details.get("reasoning_tokens") or usage.get("reasoning_tokens") or 0),
    )
    return ProviderResult(
        text=content,
        input_tokens=in_tok,
        output_tokens=out_tok,
        reasoning_tokens=reason_tok,
        finish_reason=finish_reason,
        raw_model=str(data.get("model") or ""),
    )


def _send_with_thinking_fallback(
    transport, url: str, payload: dict, headers: dict[str, str], *, disable_thinking: bool
) -> FetchResponse:
    if not disable_thinking:
        return transport(url, payload, headers)
    resp = transport(url, {**payload, "thinking": {"type": "disabled"}}, headers)
    if resp.status in (400, 422):
        body_lower = resp.body.decode("utf-8", errors="ignore").lower()
        if any(tok in body_lower for tok in ("thinking", "extra_forbidden", "unrecognized", "unknown")):
            resp = transport(url, payload, headers)
    return resp


def call_provider(
    transport,
    *,
    provider_kind: str,
    base_url: str,
    api_key: str,
    model_code: str,
    messages: list[dict[str, str]],
    max_tokens: int,
    temperature: float = 0.2,
    disable_thinking: bool = True,
    quota_group: str = "",
) -> ProviderResult:
    """Invoke an OpenAI-compatible chat completion endpoint with normalized errors and usage."""
    # Ensure no provider receives the unsupported 'developer' role.
    normalized_messages = [
        {"role": "system" if m.get("role") == "developer" else m["role"], "content": m["content"]}
        for m in messages
    ]
    payload = {
        "model": model_code,
        "messages": normalized_messages,
        "max_tokens": int(max_tokens),
        "temperature": temperature,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    url = chat_endpoint(base_url)
    try:
        resp = _send_with_thinking_fallback(
            transport, url, payload, headers, disable_thinking=disable_thinking
        )
    except TimeoutError as exc:
        raise ProviderError(
            "provider_error",
            "请求超时，保留预算预留等待核账",
            billing_uncertain=True,
            error_code="timeout",
        ) from exc
    except (OSError, FetchError) as exc:
        raise ProviderError(
            "provider_error",
            f"无法连接平台：{exc}",
            billing_uncertain=True,
            error_code="network_error",
        ) from exc

    if resp.status != 200:
        raise _map_http_error(
            provider_kind,
            resp.status,
            resp.headers or {},
            resp.body or b"",
            quota_group=quota_group,
        )
    return _extract_completion(resp.body or b"")
