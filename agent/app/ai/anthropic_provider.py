"""Optional Anthropic provider. Never raises at import/startup when the key is missing."""
from __future__ import annotations

from typing import Any

from app.ai.base import (
    Provider, ProviderError, ProviderUnavailable, ToolCall, ToolSpec, TurnInput, TurnOutput,
)

MODELS = ["claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]


class AnthropicProvider(Provider):
    id = "anthropic"
    models = MODELS
    default_model = "claude-sonnet-5-5"

    def __init__(self, api_key: str, model: str, client: Any = None) -> None:
        self.api_key = api_key
        self.default_model = model or MODELS[2]
        self._client = client

    @property
    def configured(self) -> bool:
        return bool(self.api_key) or self._client is not None

    def _get_client(self) -> Any:
        if self._client is None:
            if not self.api_key:
                raise ProviderUnavailable("ANTHROPIC_API_KEY belum diisi.")
            from anthropic import AsyncAnthropic

            self._client = AsyncAnthropic(api_key=self.api_key)
        return self._client

    @staticmethod
    def user_message(inp: TurnInput) -> dict[str, Any]:
        content: list[dict[str, Any]] = []
        for r in inp.tool_results:  # tool_result blocks must come first in the user turn
            content.append({
                "type": "tool_result", "tool_use_id": r.call_id, "is_error": r.is_error,
                "content": r.as_text(),
            })
        for im in inp.images:
            content.append({"type": "image", "source": {"type": "base64", "media_type": im.mime, "data": im.data_b64}})
        if inp.text:
            content.append({"type": "text", "text": inp.text})
        return {"role": "user", "content": content}

    async def generate(
        self, ctx: dict[str, Any], inp: TurnInput, tools: list[ToolSpec], model: str, system: str
    ) -> TurnOutput:
        client = self._get_client()
        msgs: list[dict[str, Any]] = ctx.setdefault("messages", [])
        msgs.append(self.user_message(inp))
        kwargs: dict[str, Any] = {
            "model": model or self.default_model, "max_tokens": 4096, "system": system, "messages": msgs,
        }
        if tools:
            kwargs["tools"] = [{"name": t.name, "description": t.description, "input_schema": t.schema} for t in tools]
        try:
            resp = await client.messages.create(**kwargs)
        except Exception as e:
            msgs.pop()
            raise ProviderError(f"Anthropic: {type(e).__name__}: {e}"[:400]) from e
        out = TurnOutput()
        assistant: list[dict[str, Any]] = []
        for b in resp.content:
            if b.type == "text":
                out.text += b.text
                assistant.append({"type": "text", "text": b.text})
            elif b.type == "tool_use":
                out.tool_calls.append(ToolCall(b.id, b.name, dict(b.input or {})))
                assistant.append({"type": "tool_use", "id": b.id, "name": b.name, "input": dict(b.input or {})})
        if assistant:
            msgs.append({"role": "assistant", "content": assistant})
        usage = getattr(resp, "usage", None)
        if usage is not None:
            out.input_tokens, out.output_tokens = usage.input_tokens, usage.output_tokens
        return out


def strip_images(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop base64 screenshots before persisting provider memory."""
    clean = []
    for m in messages:
        c = m["content"]
        if isinstance(c, list):
            c = [
                {"type": "text", "text": "[screenshot]"} if isinstance(b, dict) and b.get("type") == "image" else b
                for b in c
            ]
        clean.append({**m, "content": c})
    return clean
