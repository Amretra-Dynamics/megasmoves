# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Model provider abstraction for all 12 PLE Google-sponsored models.

Provenance & design alignment:
- Model specs, reasoning effort defaults, Claude cache breakpoints, Gemini 4/Helium
  thinking-level rules, and provider-hosted tool prohibition aligned with
  `google-research/ple` (`docs/models.md`, `kit/models.py`,
  `kit/model_proxy/effort_default.py`, `sample_submissions/custom-openai/serve.py`,
  commit `40357c967e22240509792623c54ffd4a61e044d3`).
- Backoff circuit breaker reuses `megas.recovery.retry_gate.RetryGate`.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import json
import os
import re
from typing import Any, Callable

import openai

from megas.recovery.retry_gate import RetryGate

# Only the local preparation adapter selects this exact provider/model pair.
# Its bridge accepts 64 solver claims. Retain four slots for requests outside
# the runtime's control, such as gateway readiness checks and proxy retries.
LOCAL_BRIDGE_API = "openai-compatible/amretra-agent"
LOCAL_BRIDGE_REQUEST_LIMIT = 64 - 4

APPROVED_GOOGLE_CLOUD_MODELS: dict[str, dict[str, Any]] = {
    "gemini-4-argon": {"family": "gemini", "default_effort": "high", "efforts": ("low", "medium", "high"), "context": 1_048_576, "max_output": 65_536},
    "gemini-4-carbon": {"family": "gemini", "default_effort": "high", "efforts": ("low", "medium", "high"), "context": 1_048_576, "max_output": 65_536},
    "gemini-4-neon": {"family": "gemini", "default_effort": "xhigh", "efforts": ("low", "medium", "high", "xhigh"), "context": 1_048_576, "max_output": 65_536},
    "gemini-4-hydrogen": {"family": "gemini", "default_effort": "xhigh", "efforts": ("low", "medium", "high", "xhigh"), "context": 1_048_576, "max_output": 65_536},
    "gemini-helium": {"family": "gemini", "default_effort": "xhigh", "efforts": ("minimal", "low", "medium", "high", "xhigh"), "context": 1_048_576, "max_output": 65_536},
    "gemini-3.8-flash": {"family": "gemini", "default_effort": "high", "efforts": ("low", "medium", "high"), "context": 1_048_576, "max_output": 65_536},
    "gemini-3.1-pro-preview": {"family": "gemini", "default_effort": "high", "efforts": ("low", "high"), "context": 1_048_576, "max_output": 65_536},
    "claude-opus-5-5": {"family": "anthropic", "default_effort": "max", "efforts": ("low", "medium", "high", "max"), "context": 200_000, "max_output": 32_000},
    "gpt-oss-120b": {"family": "openai", "default_effort": "high", "efforts": ("low", "medium", "high"), "context": 131_072, "max_output": 32_000},
    "glm-5.2": {"family": "openai", "default_effort": "max", "efforts": ("low", "medium", "high", "max"), "context": 200_000, "max_output": 32_000},
    "gemma-4-26b": {"family": "openai", "default_effort": None, "efforts": (), "context": 131_072, "max_output": 16_384},
    "llama-4-maverick": {"family": "openai", "default_effort": None, "efforts": (), "context": 131_072, "max_output": 16_384},
}

FORBIDDEN_TOOL_TYPES = (
    "web_search",
    "web_fetch",
    "code_execution",
    "code_interpreter",
    "file_search",
    "computer_use",
    "google_search",
    "url_context",
    "enterprise_web_search",
    "mcp",
)
FORBIDDEN_TOOL_KEYS = frozenset({
    "googleSearch", "google_search", "googleSearchRetrieval", "google_search_retrieval",
    "enterpriseWebSearch", "urlContext", "url_context", "codeExecution", "code_execution",
    "googleMaps", "computerUse", "fileSearch", "retrieval",
})

CONTEXT_FULL_RE = re.compile(
    r"context.?(length|window|size|limit)|maximum context|too many tokens"
    r"|prompt is too long|maximum prompt length|exceed[^.]{0,40}(token|context)",
    re.I,
)
UNSUPPORTED_RE = re.compile(
    r"unsupported|unrecogni[sz]ed|unknown|not supported|does not support|not (allowed|permitted)|extra (inputs|fields)",
    re.I,
)
CALL_FIELDS = {"index", "id", "type", "function"}
FUNCTION_FIELDS = {"name", "arguments"}
DELTA_FIELDS = {"role", "content", "tool_calls", "function_call", "refusal", "audio", "annotations", "reasoning_content", "reasoning"}


class ModelBadRequest(RuntimeError):
    """Non-retryable model request error (e.g., forbidden hosted tool or schema error)."""


class ModelOutOfTime(RuntimeError):
    """Raised when remaining task time cannot fit another retry backoff."""


class ModelCutOff(asyncio.TimeoutError):
    """Raised when a streaming completion exceeds its per-call reserve deadline."""


class StreamCutError(RuntimeError):
    """Raised when a stream terminates without a finish reason."""


@dataclass
class TokenAccounting:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    calls: int = 0

    def add(self, inp: int, out: int, cached: int = 0) -> None:
        self.input_tokens += max(0, int(inp))
        self.output_tokens += max(0, int(out))
        self.cache_read_tokens += max(0, int(cached))
        self.calls += 1

    def to_dict(self) -> dict[str, int]:
        return {
            "calls": self.calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read_tokens,
        }


@dataclass
class ModelReply:
    text: str = ""
    reasoning: str = ""
    calls: dict[int, dict[str, Any]] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)
    finish: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    _by_index: dict[Any, int] = field(default_factory=dict, repr=False)
    _by_id: dict[str, int] = field(default_factory=dict, repr=False)
    _last: int | None = field(default=None, repr=False)

    def add_call_delta(self, part: Any) -> None:
        index = getattr(part, "index", None)
        call_id = getattr(part, "id", None) or ""
        fn = getattr(part, "function", None)
        name = (getattr(fn, "name", None) or "") if fn else ""
        key = self._by_index.get(index) if index is not None else None
        if key is not None and call_id and self.calls[key]["id"] not in ("", call_id):
            key = None
        if key is None and call_id:
            key = self._by_id.get(call_id)
        if key is None and index is None and not call_id and self._last is not None:
            if not (name and self.calls[self._last]["name"] and name != self.calls[self._last]["name"]):
                key = self._last
        if key is None:
            key = len(self.calls)
            self.calls[key] = {"id": "", "name": "", "arguments": "", "extra": {}, "function_extra": {}}
        if index is not None:
            self._by_index[index] = key
        if call_id:
            self._by_id[call_id] = key
        c = self.calls[key]
        c["id"] = c["id"] or call_id
        c["name"] = c["name"] or name
        c["arguments"] += (getattr(fn, "arguments", None) or "") if fn else ""
        c["extra"] = _merge_extra(c["extra"], _extra_fields(part, CALL_FIELDS))
        if fn:
            c["function_extra"] = _merge_extra(c["function_extra"], _extra_fields(fn, FUNCTION_FIELDS))
        self._last = key

    def to_message(self) -> dict[str, Any]:
        msg: dict[str, Any] = {**self.extra, "role": "assistant", "content": self.text or None}
        if self.calls:
            msg["tool_calls"] = [
                {
                    **c["extra"],
                    "id": c["id"],
                    "type": "function",
                    "function": {
                        **c["function_extra"],
                        "name": c["name"],
                        "arguments": c["arguments"],
                    },
                }
                for c in self.calls.values()
            ]
        if self.reasoning:
            msg["reasoning_content"] = self.reasoning
        return _drop_unsigned_thinking(msg)


def _coerce_block_text(item: Any) -> tuple[str, str]:
    """Extract (text, reasoning) strings from a streaming content/reasoning chunk item."""
    if item is None:
        return "", ""
    if isinstance(item, str):
        return item, ""
    if isinstance(item, (list, tuple)):
        t_parts: list[str] = []
        r_parts: list[str] = []
        for sub in item:
            t, r = _coerce_block_text(sub)
            if t:
                t_parts.append(t)
            if r:
                r_parts.append(r)
        return "".join(t_parts), "".join(r_parts)
    if not isinstance(item, dict):
        if hasattr(item, "model_dump"):
            item = item.model_dump()
        else:
            return "", ""
    btype = str(item.get("type") or "").strip().lower()
    if btype in ("reasoning", "thinking", "thought"):
        parts: list[str] = []
        for key in ("thinking", "reasoning", "text"):
            v = item.get(key)
            if isinstance(v, str) and v:
                parts.append(v)
        summary = item.get("summary")
        if isinstance(summary, (list, tuple)):
            for s in summary:
                st, sr = _coerce_block_text(s)
                if st:
                    parts.append(st)
                if sr:
                    parts.append(sr)
        return "", "".join(parts)
    for key in ("text", "output_text", "content"):
        v = item.get(key)
        if isinstance(v, str) and v:
            return v, ""
        if isinstance(v, (list, tuple)):
            t, r = _coerce_block_text(v)
            if t or r:
                return t, r
    return "", ""


def _split_delta_content(content: Any, reasoning_val: Any) -> tuple[str, str]:
    """Safely normalize string or typed-block-list delta fields (e.g. Databricks Qwen3.5)."""
    c_text, c_reason = _coerce_block_text(content)
    r_text, r_reason = _coerce_block_text(reasoning_val)
    return c_text, c_reason + r_text + r_reason


def _extra_fields(obj: Any, known: set[str]) -> dict[str, Any]:
    fields = getattr(obj, "model_extra", None) or {}
    return {k: v for k, v in fields.items() if k not in known and v is not None}


def _merge_extra(old: Any, new: Any, key: str = "") -> Any:
    if key == "thinking_blocks" and isinstance(new, list):
        out = [dict(b) for b in (old if isinstance(old, list) else [])]
        for b in new:
            if not isinstance(b, dict):
                continue
            last = out[-1] if out else None
            if last is None or last.get("signature") or last.get("data") or b.get("data") or last.get("type") != b.get("type"):
                out.append(dict(b))
            else:
                last["thinking"] = (last.get("thinking") or "") + (b.get("thinking") or "")
                if b.get("signature"):
                    last["signature"] = b["signature"]
        return out
    if isinstance(old, dict) and isinstance(new, dict):
        return {**old, **{k: _merge_extra(old.get(k), v, k) for k, v in new.items()}}
    if isinstance(old, list) and isinstance(new, list):
        return old + new
    return new


def _drop_unsigned_thinking(msg: dict[str, Any]) -> dict[str, Any]:
    def _signed(b: Any) -> bool:
        return isinstance(b, dict) and bool(b.get("signature") or b.get("data"))

    if isinstance(msg.get("thinking_blocks"), list):
        msg["thinking_blocks"] = [b for b in msg["thinking_blocks"] if _signed(b)]
    psf = msg.get("provider_specific_fields")
    if isinstance(psf, dict) and isinstance(psf.get("thinking_blocks"), list):
        msg["provider_specific_fields"] = {**psf, "thinking_blocks": [b for b in psf["thinking_blocks"] if _signed(b)]}
    return msg


def assert_no_hosted_tools(tools: list[dict[str, Any]]) -> None:
    """Reject provider-hosted tools prohibited by PLE rules."""
    for t in tools:
        if not isinstance(t, dict):
            continue
        kind = t.get("type")
        if isinstance(kind, str) and kind != "function" and kind.startswith(FORBIDDEN_TOOL_TYPES):
            raise ModelBadRequest(f"Forbidden provider-hosted tool type: {kind!r}")
        bad_keys = FORBIDDEN_TOOL_KEYS.intersection(t.keys())
        if bad_keys:
            raise ModelBadRequest(f"Forbidden provider-hosted tool key(s): {sorted(bad_keys)}")
        fn = t.get("function") or {}
        if isinstance(fn, dict) and fn.get("name") == "web_search":
            raise ModelBadRequest("Tool named 'web_search' is forbidden (mapped to hosted search on some providers)")


def mark_claude_cache(messages: list[dict[str, Any]], model_name: str) -> list[dict[str, Any]]:
    """Apply explicit ephemeral cache breakpoints for Claude models only."""
    if "claude" not in model_name.lower() or not messages:
        return messages
    out = list(messages)
    for idx in {0, len(out) - 1}:
        m = out[idx]
        content = m.get("content")
        if isinstance(content, str) and content:
            out[idx] = {**m, "content": [{"type": "text", "text": content, "cache_control": {"type": "ephemeral"}}]}
        else:
            out[idx] = {**m, "cache_control": {"type": "ephemeral"}}
    return out


def normalize_effort(model_name: str, requested: str | None) -> str | None:
    """Map requested reasoning effort cleanly per official PLE model rules."""
    spec = APPROVED_GOOGLE_CLOUD_MODELS.get(model_name)
    if spec is None:
        return requested
    allowed = spec["efforts"]
    if not allowed:
        return None
    if not requested:
        return spec["default_effort"]
    eff = requested.strip().lower()
    if eff in allowed:
        return eff
    if eff in ("max", "xhigh"):
        return "xhigh" if "xhigh" in allowed else ("max" if "max" in allowed else "high")
    return spec["default_effort"]


def parse_tool_arguments(call: dict[str, Any]) -> dict[str, Any] | str:
    def _reject(const: str) -> None:
        raise ValueError(f"{const} is not valid JSON")

    try:
        args = json.loads(call.get("arguments") or "{}", parse_constant=_reject)
        if not isinstance(args, dict):
            raise ValueError("arguments must be a JSON object")
        call["arguments"] = json.dumps(args, ensure_ascii=False).encode("utf-8", "replace").decode("utf-8")
        return args
    except ValueError as exc:
        call["arguments"] = "{}"
        return f"error: invalid JSON tool arguments ({exc}); retry with a valid JSON object"


def _retry_after_seconds(exc: openai.APIStatusError) -> float:
    """Parse a numeric Retry-After header from 429/503 responses, clamped to 120s."""
    resp = getattr(exc, "response", None)
    headers = getattr(resp, "headers", None)
    if not headers:
        return 0.0
    raw = str(headers.get("retry-after") or headers.get("Retry-After") or "").strip()
    if not raw:
        return 0.0
    try:
        return min(120.0, max(0.0, float(raw)))
    except ValueError:
        return 0.0


def estimate_tokens(messages: list[dict[str, Any]]) -> int:
    return sum(len(json.dumps(m, default=str)) for m in messages) // 4


class ModelProvider:
    """OpenAI-compatible streaming client supporting all 12 PLE Google-sponsored models."""

    def __init__(
        self,
        *,
        model_name: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        reasoning_effort: str | None = None,
        max_output_tokens: int | None = None,
        compact_at_tokens: int | None = None,
        client: Any = None,
    ):
        self.model_api = os.environ.get("MODEL_API", "")
        self.model_name = model_name or os.environ.get("MODEL_NAME", "")
        self.local_bridge = self.model_api == LOCAL_BRIDGE_API and self.model_name == "amretra-agent"
        self.base_url = base_url if base_url is not None else os.environ.get("MODEL_BASE_URL") or os.environ.get("OPENAI_BASE_URL")
        self.api_key = api_key if api_key is not None else (os.environ.get("MODEL_API_KEY") or os.environ.get("OPENAI_API_KEY") or "none")
        spec = APPROVED_GOOGLE_CLOUD_MODELS.get(self.model_name, {})
        self.context_window: int = int(spec.get("context", 131_072))
        self.max_output: int = int(max_output_tokens or os.environ.get("MAX_OUTPUT_TOKENS") or spec.get("max_output", 32_000))
        if spec.get("max_output"):
            self.max_output = min(self.max_output, int(spec["max_output"]))
        self.compact_at_tokens: int = int(compact_at_tokens or os.environ.get("COMPACT_AT_TOKENS") or min(180_000, int(self.context_window * 0.7)))
        req_effort = reasoning_effort if reasoning_effort is not None else os.environ.get("REASONING_EFFORT")
        self.reasoning_effort = normalize_effort(self.model_name, req_effort)
        self.token_limit_param = "max_completion_tokens"
        self.send_stream_options = True
        self.retry_gate = RetryGate(minimum=2.0, maximum=90.0, max_retries=8)
        self.accounting = TokenAccounting()
        self.client = client or openai.AsyncOpenAI(
            base_url=self.base_url,
            api_key=self.api_key,
            max_retries=0,
            timeout=900.0,
        )

    def build_request_kwargs(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        tool_choice: str = "auto",
    ) -> dict[str, Any]:
        """Construct strictly model-compliant request parameters (no forbidden knobs)."""
        assert_no_hosted_tools(tools)
        is_claude = "claude" in self.model_name.lower()
        # Claude Opus 5.5 forbids forced tool choice ("required" / named fn)
        safe_choice = "auto" if (is_claude and tool_choice not in ("auto", "none")) else tool_choice
        kwargs: dict[str, Any] = {
            "model": self.model_name,
            "messages": mark_claude_cache(messages, self.model_name),
            "stream": True,
            self.token_limit_param: self.max_output,
        }
        if self.send_stream_options:
            kwargs["stream_options"] = {"include_usage": True}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = safe_choice
        if self.reasoning_effort:
            kwargs["reasoning_effort"] = self.reasoning_effort
        # Explicitly NEVER send temperature, top_p, top_k, or thinkingBudget.
        return kwargs

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        tool_choice: str = "auto",
        time_left_fn: Any = None,
        reserve_sec: float = 120.0,
        on_log: Any = None,
        on_usage: Any = None,
        charge_request: Callable[[], bool] | None = None,
    ) -> ModelReply:
        """Stream one completion with backoff retries, 400 parameter adaptation, and compaction."""
        self.retry_gate.success()
        while True:
            left = time_left_fn() if time_left_fn else None
            call_timeout = None if left is None else max(5.0, left - reserve_sec)
            # Charge each outbound attempt, including adaptation and backoff
            # retries. A False return means this is the last available attempt.
            may_retry = charge_request() if charge_request else True
            retry_after = 0.0
            try:
                reply = await self._stream_once(messages, tools, tool_choice=tool_choice, timeout=call_timeout)
                if reply.finish is None:
                    raise StreamCutError("stream ended without finish_reason")
                self.accounting.add(reply.prompt_tokens, reply.completion_tokens, reply.cached_tokens)
                if on_usage:
                    await on_usage(self.model_name, reply.prompt_tokens, reply.completion_tokens, reply.cached_tokens)
                self.retry_gate.success()
                return reply
            except asyncio.TimeoutError:
                raise ModelCutOff("model call hit call deadline") from None
            except ModelBadRequest:
                raise
            except openai.APIStatusError as exc:
                msg = str(exc)
                if exc.status_code == 400:
                    if self._remedy_400(msg, messages):
                        if not may_retry:
                            raise ModelOutOfTime("No bridge requests left in this step") from None
                        if on_log:
                            await on_log(f"model 400 adapted: {msg[:180]}")
                        continue
                    raise ModelBadRequest(msg[:400]) from exc
                if not (exc.status_code in (408, 409, 429) or exc.status_code >= 500):
                    raise ModelBadRequest(f"HTTP {exc.status_code}: {msg[:300]}") from exc
                if exc.status_code == 429 and ("GenerateRequestsPerDay" in msg or "PerDay" in msg or "insufficient_quota" in msg):
                    raise ModelBadRequest(f"Daily quota exhausted (non-retryable): {msg[:240]}") from exc
                if exc.status_code in (429, 503):
                    retry_after = _retry_after_seconds(exc)
                category = "rate_limit" if exc.status_code == 429 else "server_error"
                err_text = f"HTTP {exc.status_code}: {msg[:200]}"
            except (openai.APIConnectionError, openai.APITimeoutError) as exc:
                category = "timeout" if isinstance(exc, openai.APITimeoutError) else "connection_error"
                err_text = f"{type(exc).__name__}: {str(exc)[:200]}"
            except StreamCutError as exc:
                category = "stream_cut"
                err_text = str(exc)

            if not may_retry:
                raise ModelOutOfTime("No bridge requests left in this step")
            if self.retry_gate.exhausted():
                raise RuntimeError(f"Model retries exhausted ({category}): {err_text}")
            delay = max(self.retry_gate.fail(category), retry_after)
            left = time_left_fn() if time_left_fn else None
            if left is not None and left - delay < reserve_sec:
                raise ModelOutOfTime(f"No time left for retry backoff ({delay:.0f}s): {err_text}")
            if on_log:
                await on_log(f"model call failed ({err_text}); retry in {delay:.1f}s")
            await asyncio.sleep(delay)

    async def _stream_once(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        tool_choice: str,
        timeout: float | None,
    ) -> ModelReply:
        kwargs = self.build_request_kwargs(messages, tools, tool_choice=tool_choice)
        reply = ModelReply()

        async def _consume() -> None:
            stream = await self.client.chat.completions.create(**kwargs)
            async for chunk in stream:
                usage = getattr(chunk, "usage", None)
                if usage is not None:
                    reply.prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
                    reply.completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
                    details = getattr(usage, "prompt_tokens_details", None)
                    reply.cached_tokens = int(getattr(details, "cached_tokens", 0) or 0) if details else 0
                choices = getattr(chunk, "choices", None) or []
                if not choices:
                    continue
                delta = choices[0].delta
                reply.finish = choices[0].finish_reason or reply.finish
                d_text, d_reason = _split_delta_content(
                    getattr(delta, "content", None),
                    getattr(delta, "reasoning_content", None) or getattr(delta, "reasoning", None),
                )
                reply.text += d_text
                reply.reasoning += d_reason
                reply.extra = _merge_extra(reply.extra, _extra_fields(delta, DELTA_FIELDS))
                for part in getattr(delta, "tool_calls", None) or []:
                    reply.add_call_delta(part)

        await asyncio.wait_for(_consume(), timeout)
        for idx, c in reply.calls.items():
            c["id"] = c["id"] or f"call_{idx}_{len(messages)}"
            c["name"] = c["name"].split("<|")[0].strip()
        return reply

    def _remedy_400(self, error: str, messages: list[dict[str, Any]]) -> bool:
        if CONTEXT_FULL_RE.search(error):
            return self.compact_messages(messages, force=True)
        if self.token_limit_param == "max_completion_tokens" and "max_completion_tokens" in error and UNSUPPORTED_RE.search(error):
            self.token_limit_param = "max_tokens"
            return True
        if self.send_stream_options and "stream_options" in error and UNSUPPORTED_RE.search(error):
            self.send_stream_options = False
            return True
        if self.reasoning_effort and re.search(r"reasoning[._]effort", error):
            self.reasoning_effort = None
            return True
        if re.search(r"max_?(completion_)?tokens|maxOutputTokens|output tokens", error, re.I) and self.max_output > 2048:
            self.max_output = max(1024, self.max_output // 2)
            return True
        return False

    def compact_messages(self, messages: list[dict[str, Any]], *, force: bool = False, keep_recent: int = 8) -> bool:
        """Trim older large tool results without dropping Claude signatures or unread results."""
        if not force and estimate_tokens(messages) <= self.compact_at_tokens:
            return False
        tool_indices = [i for i, m in enumerate(messages) if m.get("role") == "tool" and len(str(m.get("content", ""))) > 1200]
        candidates = tool_indices if force else tool_indices[:-keep_recent]
        if not candidates:
            return False
        cut_count = max(1, len(candidates) // 2) if force else len(candidates)
        changed = False
        for idx in candidates[:cut_count]:
            text = str(messages[idx]["content"])
            if len(text) > 1000:
                messages[idx]["content"] = text[:600] + "\n[... compacted to fit context; use context_query for targeted excerpts or inspect via bash ...]"
                changed = True
        return changed
