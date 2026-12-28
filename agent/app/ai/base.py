"""Provider-neutral types. The orchestrator only talks to `Provider`."""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class ProviderUnavailable(Exception):
    """Provider has no key / cannot be used."""


class ProviderError(Exception):
    """Upstream API failure (network, quota, bad request)."""


@dataclass
class ToolSpec:
    name: str  # provider-safe name
    description: str
    schema: dict[str, Any]


@dataclass
class ToolCall:
    id: str
    name: str  # provider-safe name
    arguments: dict[str, Any]


@dataclass
class ToolResult:
    call_id: str
    name: str
    blocks: list[dict[str, Any]]  # contract content blocks
    is_error: bool = False

    def as_text(self) -> str:
        parts = [b["text"] for b in self.blocks if b.get("type") == "text"]
        n_img = sum(1 for b in self.blocks if b.get("type") == "image")
        if n_img:
            parts.append(f"[{n_img} gambar dilampirkan, tidak ditampilkan]")
        return "\n".join(parts) or ("(kosong)" if not self.is_error else "error")


@dataclass
class Image:
    mime: str
    data_b64: str


@dataclass
class TurnInput:
    text: str | None = None
    images: list[Image] = field(default_factory=list)
    tool_results: list[ToolResult] = field(default_factory=list)


@dataclass
class TurnOutput:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int | None = None
    output_tokens: int | None = None


class Provider(ABC):
    id: str = ""
    models: list[str] = []
    default_model: str = ""

    @property
    @abstractmethod
    def configured(self) -> bool: ...

    def info(self) -> dict[str, Any]:
        return {
            "id": self.id, "configured": self.configured,
            "default_model": self.default_model, "models": list(self.models) if self.configured else list(self.models),
        }

    @abstractmethod
    async def generate(
        self, ctx: dict[str, Any], inp: TurnInput, tools: list[ToolSpec], model: str, system: str
    ) -> TurnOutput:
        """Run one model call. `ctx` is this provider's per-conversation memory (mutated in place:
        Gemini keeps `interaction_id`, Anthropic keeps `messages`)."""


_SAFE = re.compile(r"[^A-Za-z0-9_]")


def safe_tool_name(full_name: str) -> str:
    """Gemini/Anthropic function names: letters, digits, underscore; <= 64 chars."""
    s = _SAFE.sub("_", full_name)
    return s[:64]
