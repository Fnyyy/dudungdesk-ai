"""Gemini via google-genai Interactions API (client.interactions.create).

State lives server-side: each turn passes `previous_interaction_id`. Tool results go back as
`function_result` steps carrying `name` + `call_id` + `result`.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.ai.base import (
    Provider, ProviderError, ProviderUnavailable, ToolCall, ToolSpec, TurnInput, TurnOutput,
)

log = logging.getLogger("dudung.gemini")

MODELS = ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-helium"]


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


class GeminiProvider(Provider):
    id = "gemini"
    models = MODELS
    default_model = "gemini-3.1-flash-lite"

    def __init__(self, api_key: str, model: str, thinking_level: str = "low", client: Any = None) -> None:
        self.api_key = api_key
        self.default_model = model or MODELS[0]
        self.thinking_level = thinking_level
        self._client = client  # injectable for tests

    @property
    def configured(self) -> bool:
        return bool(self.api_key) or self._client is not None

    def _get_client(self) -> Any:
        if self._client is None:
            if not self.api_key:
                raise ProviderUnavailable("GEMINI_API_KEY belum diisi.")
            from google import genai

            self._client = genai.Client(api_key=self.api_key)
        return self._client

    # ---- request building (pure, unit-testable) ---------------------------------
    @staticmethod
    def build_input(inp: TurnInput) -> list[dict[str, Any]]:
        steps: list[dict[str, Any]] = []
        for r in inp.tool_results:
            steps.append({
                "type": "function_result", "name": r.name, "call_id": r.call_id,
                "result": r.as_text(), "is_error": r.is_error,
            })
        if inp.text is not None or inp.images:
            content: list[dict[str, Any]] = []
            for im in inp.images:
                content.append({"type": "image", "data": im.data_b64, "mime_type": im.mime})
            if inp.text:
                content.append({"type": "text", "text": inp.text})
            steps.append({"type": "user_input", "content": content})
        return steps

    @staticmethod
    def _clean(schema: Any) -> Any:
        """Gemini accepts a JSON-Schema subset: drop keys it rejects."""
        if isinstance(schema, dict):
            return {k: GeminiProvider._clean(v) for k, v in schema.items() if k not in ("$schema", "additionalProperties")}
        if isinstance(schema, list):
            return [GeminiProvider._clean(v) for v in schema]
        return schema

    @staticmethod
    def build_tools(tools: list[ToolSpec]) -> list[dict[str, Any]]:
        return [
            {"type": "function", "name": t.name, "description": t.description[:1000],
             "parameters": GeminiProvider._clean(t.schema)}
            for t in tools
        ]

    @staticmethod
    def parse_output(interaction: Any) -> TurnOutput:
        out = TurnOutput()
        texts: list[str] = []
        steps = _get(interaction, "steps") or []
        for s in steps:
            t = _get(s, "type")
            if t == "model_output":
                for c in _get(s, "content") or []:
                    if _get(c, "type") == "text" and _get(c, "text"):
                        texts.append(_get(c, "text"))
            elif t == "function_call":
                out.tool_calls.append(ToolCall(
                    id=_get(s, "id"), name=_get(s, "name"), arguments=dict(_get(s, "arguments") or {}),
                ))
        if not texts and not steps:
            fallback = _get(interaction, "output_text")
            if fallback:
                texts.append(fallback)
        out.text = "".join(texts)
        usage = _get(interaction, "usage")
        if usage is not None:
            out.input_tokens = _get(usage, "total_input_tokens", _get(usage, "input_tokens"))
            out.output_tokens = _get(usage, "total_output_tokens", _get(usage, "output_tokens"))
        return out

    async def generate(
        self, ctx: dict[str, Any], inp: TurnInput, tools: list[ToolSpec], model: str, system: str
    ) -> TurnOutput:
        client = self._get_client()
        target_model = model or self.default_model
        effective_thinking = "minimal" if "flash-lite" in target_model else self.thinking_level
        kwargs: dict[str, Any] = {
            "model": target_model,
            "input": self.build_input(inp),
            "system_instruction": system,
            "generation_config": {"thinking_level": effective_thinking},
        }
        if tools:
            kwargs["tools"] = self.build_tools(tools)
        if prev := ctx.get("interaction_id"):
            kwargs["previous_interaction_id"] = prev
        try:
            interaction = await asyncio.wait_for(
                asyncio.to_thread(lambda: client.interactions.create(**kwargs)),
                timeout=90.0,
            )
        except TimeoutError as e:
            raise ProviderError("Gemini timeout (>90 detik). Coba gunakan model flash-lite atau kirim ulang.") from e
        except ProviderUnavailable:
            raise
        except Exception as e:
            raise ProviderError(f"Gemini: {type(e).__name__}: {e}"[:400]) from e
        status = _get(interaction, "status")
        if status in ("failed", "cancelled"):
            raise ProviderError(f"Gemini: interaksi {status}")
        if iid := _get(interaction, "id"):
            ctx["interaction_id"] = iid
        return self.parse_output(interaction)
