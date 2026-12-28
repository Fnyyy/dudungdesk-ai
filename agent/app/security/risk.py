"""Tool risk classification (contract section 6.1). Fail-closed: unknown means `high`."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

RISKS = ("low", "medium", "high")
_ORDER = {r: i for i, r in enumerate(RISKS)}

# Verbs in a tool name that make it dangerous regardless of server (terminal, delete, system changes).
HARD_HIGH_TOKENS = frozenset({
    "execute", "exec", "run", "shell", "terminal", "powershell", "pwsh", "cmd", "bash", "command",
    "script", "eval", "spawn", "sudo", "delete", "remove", "rm", "rmdir", "unlink", "erase", "wipe",
    "move", "rename", "overwrite", "truncate", "kill", "terminate", "format", "install", "uninstall",
    "registry", "reg", "shutdown", "reboot", "restart", "chmod", "chown", "system", "admin",
    "elevate", "service", "sc", "taskkill", "schtasks",
})
LOW_VERBS = frozenset({
    "read", "list", "get", "search", "find", "view", "stat", "info", "describe", "glob", "grep",
    "show", "check", "count", "query", "peek", "tree", "ls", "cat", "head", "tail", "lookup",
})
MEDIUM_TOKENS = frozenset({
    "write", "create", "edit", "append", "update", "set", "put", "post", "fetch", "http", "download",
    "upload", "mkdir", "copy", "cp", "add", "save", "patch", "insert", "replace", "send", "open",
    "click", "type", "navigate", "browse",
})

DEFAULT_HIGH_PATTERNS = [
    r"(?i)\bremove-item\b",
    r"(?i)\brm\s+-[a-z]*r[a-z]*f?\b",
    r"(?i)\brmdir\b",
    r"(?i)\bdel\s+/[sfq]",
    r"(?i)\bformat(-volume)?\s+[a-z]:",
    r"(?i)\bshutdown(\.exe)?\b",
    r"(?i)\brestart-computer\b",
    r"(?i)\breg(\.exe)?\s+(add|delete|import)\b",
    r"(?i)\bset-executionpolicy\b",
    r"(?i)\bstop-process\b|\btaskkill\b",
    r"(?i)\binvoke-expression\b|\biex\b\s",
    r"(?i)\bnet\s+user\b",
    r"(?i)\bsc(\.exe)?\s+(delete|stop|config)\b",
    r"(?i)\bpowershell(\.exe)?\b.*\s-enc",
]

_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def tokenize(name: str) -> list[str]:
    parts = re.split(r"[^A-Za-z0-9]+", _CAMEL.sub("_", name))
    return [p.lower() for p in parts if p]


@dataclass
class Policy:
    approval_timeout_s: int = 60
    default_risk: str = "high"
    overrides: dict[str, str] = field(default_factory=dict)
    high_patterns: list[str] = field(default_factory=lambda: list(DEFAULT_HIGH_PATTERNS))

    def to_json(self) -> dict[str, Any]:
        return {
            "approval_timeout_s": self.approval_timeout_s,
            "default_risk": self.default_risk,
            "overrides": dict(self.overrides),
            "high_patterns": list(self.high_patterns),
        }


class PolicyStore:
    """Policy + persistence (data/policy.json)."""

    def __init__(self, path: Path, timeout_s: int, allow_downgrade: bool) -> None:
        self.path = path
        self.allow_downgrade = allow_downgrade
        self.policy = Policy(approval_timeout_s=timeout_s)
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        try:
            self.update(data, persist=False)
        except ValueError:
            pass

    def update(self, data: dict[str, Any], persist: bool = True) -> Policy:
        p = self.policy
        new = Policy(p.approval_timeout_s, p.default_risk, dict(p.overrides), list(p.high_patterns))
        if "approval_timeout_s" in data:
            t = data["approval_timeout_s"]
            if isinstance(t, bool) or not isinstance(t, int) or not 1 <= t <= 600:
                raise ValueError("approval_timeout_s harus 1-600")
            new.approval_timeout_s = t
        if "default_risk" in data:
            if data["default_risk"] not in RISKS:
                raise ValueError("default_risk tidak valid")
            if data["default_risk"] != "high" and not self.allow_downgrade:
                raise ValueError("default_risk selain 'high' membutuhkan ALLOW_POLICY_DOWNGRADE=true")
            new.default_risk = data["default_risk"]
        if "overrides" in data:
            ov = data["overrides"]
            if not isinstance(ov, dict) or any(v not in RISKS or not isinstance(k, str) for k, v in ov.items()):
                raise ValueError("overrides harus {nama_tool: low|medium|high}")
            new.overrides = dict(ov)
        if "high_patterns" in data:
            pats = data["high_patterns"]
            if not isinstance(pats, list) or not all(isinstance(x, str) for x in pats):
                raise ValueError("high_patterns harus daftar regex")
            for x in pats:
                try:
                    re.compile(x)
                except re.error as e:
                    raise ValueError(f"regex tidak valid: {x!r} ({e})")
            new.high_patterns = list(pats)
        self.policy = new
        if persist:
            try:
                self.path.write_text(json.dumps(new.to_json(), indent=2), encoding="utf-8")
            except OSError:
                pass
        return new

    def classify(self, server: str, tool: str, arguments: Any = None) -> tuple[str, str]:
        return classify(server, tool, arguments, self.policy, self.allow_downgrade)


def _scan_patterns(text: str, patterns: Iterable[str]) -> str | None:
    for pat in patterns:
        try:
            if re.search(pat, text):
                return pat
        except re.error:
            continue
    return None


def classify(
    server: str, tool: str, arguments: Any, policy: Policy, allow_downgrade: bool = False
) -> tuple[str, str]:
    """Return (risk, reason)."""
    full = f"{server}__{tool}"
    tool_tokens = tokenize(tool)

    hard: str | None = None
    if set(tool_tokens) & HARD_HIGH_TOKENS:
        hard = f"nama tool berisiko ({', '.join(sorted(set(tool_tokens) & HARD_HIGH_TOKENS))})"
    else:
        try:
            blob = json.dumps(arguments, ensure_ascii=False, default=str) if arguments is not None else ""
        except (TypeError, ValueError):
            blob = str(arguments)
        if hit := _scan_patterns(blob, policy.high_patterns):
            hard = f"argumen cocok pola berbahaya ({hit})"
    override = policy.overrides.get(full)

    if hard:
        if override is not None and override != "high" and allow_downgrade:
            return override, f"override kebijakan ({full})"
        return "high", hard
    if override is not None:
        return override, f"override kebijakan ({full})"
    if set(tool_tokens) & MEDIUM_TOKENS:
        return "medium", "tool mengubah data/berinteraksi"
    if tool_tokens and tool_tokens[0] in LOW_VERBS:
        return "low", "tool baca-saja"
    return policy.default_risk, "tool tidak dikenal (fail-closed)"


def risk_at_least(a: str, b: str) -> bool:
    return _ORDER[a] >= _ORDER[b]
