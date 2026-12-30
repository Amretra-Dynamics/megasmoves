# Copyright 2026 Amretra Dynamics
# SPDX-License-Identifier: Apache-2.0
"""Reusable, model-independent open-weight inference backend for Megas Moves Physical.

Extends `megas.models.provider.ModelProvider` without duplicating streaming, retry gating,
token accounting, tool-call merging, or compaction. Enforces fail-closed loopback/auth
policies so unauthenticated endpoints and public tunnels (e.g. trycloudflare.com) are
rejected by default.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import ipaddress
import time
from typing import Any
from urllib.parse import urlparse

import openai

from megas.models.provider import (
    ModelBadRequest,
    ModelCutOff,
    ModelOutOfTime,
    ModelProvider,
    StreamCutError,
    assert_no_hosted_tools,
    mark_claude_cache,
)

FORBIDDEN_TUNNEL_SUFFIXES = (
    ".trycloudflare.com",
    ".ngrok.io",
    ".ngrok-free.app",
    ".loca.lt",
    ".serveo.net",
)

FAILURE_CLASSES = ("model", "harness", "simulation", "runtime_backend", "unknown")


class EndpointPolicyError(ValueError):
    """Raised when an open-weight endpoint violates auth or tunnel-safety policy."""


@dataclass(frozen=True)
class OpenWeightModelProfile:
    """Declarative compatibility and resource profile for an open-weight checkpoint."""

    model_id: str
    served_model_name: str
    architecture: str
    model_type: str
    precision: str
    weights_gb: float
    weights_gib: float
    max_position_embeddings: int
    license: str
    tool_call_parser: str
    reasoning_parser: str
    tpu_v5e_8_status: str
    tpu_v5e_8_notes: str
    ple_stage2_eligible: bool = False
    ple_stage1_dev_notes: str = (
        "Not in the 12 Google-sponsored google-cloud/* models; ineligible for PLE Stage 2 judging."
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


KNOWN_OPEN_WEIGHT_PROFILES: dict[str, OpenWeightModelProfile] = {
    "Qwen/Qwen3.8-27B": OpenWeightModelProfile(
        model_id="Qwen/Qwen3.8-27B",
        served_model_name="qwen3.8-27b",
        architecture="Qwen3_5ForConditionalGeneration",
        model_type="qwen3_5",
        precision="bf16",
        weights_gb=55.59,
        weights_gib=51.77,
        max_position_embeddings=262_144,
        license="apache-2.0",
        tool_call_parser="qwen3_coder",
        reasoning_parser="qwen3",
        tpu_v5e_8_status="verified_community_baseline",
        tpu_v5e_8_notes=(
            "Fits comfortably in 128 GiB HBM (~76 GiB headroom across 8x16 GiB chips). "
            "Supported via vllm-tpu (0.28.0+ with GDN rollback patch, or 0.35.0+ native GDNStateSlots)."
        ),
    ),
    "Qwen/Qwen4-35B-A3B": OpenWeightModelProfile(
        model_id="Qwen/Qwen4-35B-A3B",
        served_model_name="qwen4-35b-a3b",
        architecture="Qwen4MoeForConditionalGeneration",
        model_type="qwen4_moe",
        precision="bf16",
        weights_gb=113.68,
        weights_gib=105.87,
        max_position_embeddings=1_048_576,
        license="apache-2.0",
        tool_call_parser="qwen3_coder",
        reasoning_parser="qwen3",
        tpu_v5e_8_status="unverified_hbm_tight_needs_runtime_probe",
        tpu_v5e_8_notes=(
            "105.84 GiB weights leaves only ~22 GiB across 8 chips (~2.7 GiB/chip) for KV/QSA/GDN caches, "
            "vision encoder, and XLA buffers. Must probe runtime registration and HBM before download."
        ),
    ),
    "Qwen/Qwen4-35B-A3B-FP8": OpenWeightModelProfile(
        model_id="Qwen/Qwen4-35B-A3B-FP8",
        served_model_name="qwen4-35b-a3b-fp8",
        architecture="Qwen4MoeForConditionalGeneration",
        model_type="qwen4_moe",
        precision="fp8_block128",
        weights_gb=60.20,
        weights_gib=56.07,
        max_position_embeddings=1_048_576,
        license="apache-2.0",
        tool_call_parser="qwen3_coder",
        reasoning_parser="qwen3",
        tpu_v5e_8_status="incompatible_v5e_no_native_fp8",
        tpu_v5e_8_notes=(
            "TPU v5e lacks native hardware FP8 matmul (native low-precision types: int8, int4, bf16). "
            "Block-128 FP8 either errors or dequantizes to ~106 GiB BF16, hitting the v5e-8 HBM ceiling."
        ),
    ),
    "Qwen/Qwen2.5-7B-Instruct": OpenWeightModelProfile(
        model_id="Qwen/Qwen2.5-7B-Instruct",
        served_model_name="qwen2.5-7b-instruct",
        architecture="Qwen2ForCausalLM",
        model_type="qwen2",
        precision="fp16",
        weights_gb=15.23,
        weights_gib=14.18,
        max_position_embeddings=32_768,
        license="apache-2.0",
        tool_call_parser="hermes",
        reasoning_parser="none",
        tpu_v5e_8_status="t4_dual_gpu_baseline",
        tpu_v5e_8_notes=(
            "Dual Tesla T4 (2x14.9 GiB Turing SM75, FP16 native, no BF16) baseline (~7.6 GB/GPU via "
            "device_map='auto' or TP=2), leaving ~14 GiB VRAM for KV cache and activations."
        ),
    ),
}


def is_loopback_host(host: str) -> bool:
    """Return True strictly for localhost / loopback IP hosts."""
    h = host.strip().lower().strip("[]")
    if h == "localhost":
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def validate_open_weight_endpoint(
    base_url: str,
    api_key: str,
    *,
    allow_remote: bool = False,
) -> None:
    """Enforce authentication and block unapproved public tunnel endpoints."""
    if not isinstance(base_url, str) or not base_url.strip():
        raise EndpointPolicyError("base_url must be a non-empty HTTP(S) URL")
    parsed = urlparse(base_url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise EndpointPolicyError(f"Unsupported base_url scheme or missing host: {base_url!r}")
    host = parsed.hostname.lower()
    if any(host.endswith(sfx) or host == sfx.lstrip(".") for sfx in FORBIDDEN_TUNNEL_SUFFIXES):
        raise EndpointPolicyError(
            f"Public tunnel host {host!r} is forbidden by Amretra endpoint security policy"
        )
    if not allow_remote and not is_loopback_host(host):
        raise EndpointPolicyError(
            f"Non-loopback endpoint {host!r} refused (allow_remote=False); bind inference to 127.0.0.1"
        )
    key = (api_key or "").strip()
    if not key or key.lower() in ("none", "empty", "null", "changeme"):
        raise EndpointPolicyError("A non-empty bearer api_key is required even for loopback servers")
    if allow_remote and not is_loopback_host(host) and parsed.scheme != "https":
        raise EndpointPolicyError("Remote endpoints require HTTPS transport")


@dataclass(frozen=True)
class OpenWeightBackendConfig:
    """Configuration for connecting Megas Moves Physical to an open-weight inference server."""

    model_id: str
    base_url: str
    api_key: str
    served_model_name: str = ""
    backend_kind: str = "vllm_tpu_local"  # vllm_tpu_local | vllm_gpu_local | transformers_local | openai_compatible_local
    accelerator: str = "tpu_v5e_8"  # tpu_v5e_8 | cuda_t4 | cpu
    precision: str = "bf16"
    max_model_len: int = 32_768
    max_output_tokens: int = 4_096
    enable_thinking: bool = False
    reasoning_effort: str | None = None
    allow_remote: bool = False
    extra_body: dict[str, Any] = field(default_factory=dict)

    def resolved_model_name(self) -> str:
        if self.served_model_name:
            return self.served_model_name
        prof = KNOWN_OPEN_WEIGHT_PROFILES.get(self.model_id)
        return prof.served_model_name if prof else self.model_id

    def validate(self) -> None:
        validate_open_weight_endpoint(self.base_url, self.api_key, allow_remote=self.allow_remote)
        if self.max_model_len < 1024 or self.max_output_tokens < 64:
            raise ValueError("Invalid token limits for OpenWeightBackendConfig")


def classify_failure(
    exc: BaseException | None = None,
    *,
    tool_error: str | None = None,
    sim_error: str | None = None,
    invalid_tool_json: bool = False,
    wrong_answer: bool = False,
) -> str:
    """Separate failures cleanly across model, harness, simulation, and runtime_backend."""
    if sim_error:
        return "simulation"
    if tool_error:
        return "harness"
    if invalid_tool_json or wrong_answer:
        return "model"
    if exc is None:
        return "unknown"
    if isinstance(exc, EndpointPolicyError):
        return "harness"
    if isinstance(exc, (ModelBadRequest, ModelOutOfTime, ModelCutOff, StreamCutError)):
        return "runtime_backend"
    if isinstance(exc, (openai.APIConnectionError, openai.APITimeoutError, openai.APIStatusError)):
        return "runtime_backend"
    if isinstance(exc, (KeyError, TypeError, AttributeError)):
        return "harness"
    if isinstance(exc, ValueError):
        return "model"
    return "unknown"


class OpenWeightProvider(ModelProvider):
    """ModelProvider specialization for self-hosted open-weight servers (no tunnels)."""

    def __init__(self, config: OpenWeightBackendConfig, *, client: Any = None):
        config.validate()
        self.config = config
        profile = KNOWN_OPEN_WEIGHT_PROFILES.get(config.model_id)
        super().__init__(
            model_name=config.resolved_model_name(),
            base_url=config.base_url,
            api_key=config.api_key,
            reasoning_effort=config.reasoning_effort,
            max_output_tokens=config.max_output_tokens,
            compact_at_tokens=int(config.max_model_len * 0.7),
            client=client,
        )
        self.context_window = config.max_model_len
        self.profile = profile
        # Local vLLM servers accept max_tokens reliably and avoid reasoning_effort surprises
        self.token_limit_param = "max_tokens"

    def build_request_kwargs(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        tool_choice: str = "auto",
    ) -> dict[str, Any]:
        assert_no_hosted_tools(tools)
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
            kwargs["tool_choice"] = tool_choice
        if self.reasoning_effort:
            kwargs["reasoning_effort"] = self.reasoning_effort
        extra = dict(self.config.extra_body)
        if "chat_template_kwargs" not in extra:
            ctk: dict[str, Any] = {"enable_thinking": self.config.enable_thinking}
            if self.reasoning_effort:
                ctk["reasoning_effort"] = self.reasoning_effort
            extra["chat_template_kwargs"] = ctk
        kwargs["extra_body"] = extra
        return kwargs

    async def health_check(self) -> dict[str, Any]:
        """Verify loopback server availability, Bearer auth, and served model list."""
        t0 = time.perf_counter()
        try:
            resp = await self.client.models.list()
            ids = [getattr(m, "id", "") for m in (getattr(resp, "data", None) or [])]
            return {
                "ok": True,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "models": ids,
                "served_model_match": self.model_name in ids,
                "backend_kind": self.config.backend_kind,
                "accelerator": self.config.accelerator,
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "error": f"{type(exc).__name__}: {str(exc)[:240]}",
                "failure_class": classify_failure(exc),
            }

    def describe(self) -> dict[str, Any]:
        return {
            "model_id": self.config.model_id,
            "served_model_name": self.model_name,
            "backend_kind": self.config.backend_kind,
            "accelerator": self.config.accelerator,
            "precision": self.config.precision,
            "max_model_len": self.context_window,
            "max_output_tokens": self.max_output,
            "enable_thinking": self.config.enable_thinking,
            "loopback_only": not self.config.allow_remote,
            "ple_stage2_eligible": self.profile.ple_stage2_eligible if self.profile else False,
            "accounting": self.accounting.to_dict(),
        }
