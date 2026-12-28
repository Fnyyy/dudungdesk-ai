from __future__ import annotations

import pytest

from app.security.risk import Policy, PolicyStore, classify, tokenize
from tests.conftest import auth, login


def c(server, tool, args=None, policy=None, downgrade=False):
    return classify(server, tool, args, policy or Policy(), downgrade)[0]


def test_tokenize_handles_snake_camel_and_dashes():
    assert tokenize("read_file") == ["read", "file"]
    assert tokenize("runPowerShell") == ["run", "power", "shell"]
    assert tokenize("execute-command") == ["execute", "command"]


@pytest.mark.parametrize("tool", ["read_file", "list_directory", "get_info", "search_files", "readFile", "grep"])
def test_read_only_tools_are_low(tool):
    assert c("filesystem", tool) == "low"


@pytest.mark.parametrize("tool", ["write_file", "create_directory", "edit_file", "fetch_url", "append_note"])
def test_mutating_tools_are_medium(tool):
    assert c("filesystem", tool) == "medium"


@pytest.mark.parametrize("tool", [
    "run_powershell", "execute_command", "shell", "run_terminal_cmd", "delete_file", "remove_directory",
    "move_file", "rename_file", "kill_process", "install_package", "set_registry_value", "shutdown",
    "overwrite_file", "runCommand",
])
def test_terminal_delete_and_system_tools_are_high(tool):
    assert c("anything", tool) == "high"


def test_unknown_tool_fails_closed():
    assert c("x", "frobnicate") == "high"
    assert c("x", "") == "high"


def test_mixed_names_take_the_most_dangerous_reading():
    assert c("fs", "read_and_delete") == "high"
    assert c("fs", "get_or_create") == "medium"


@pytest.mark.parametrize("args", [
    {"path": "C:/x", "note": "Remove-Item -Recurse C:/x"},
    {"cmd": "rm -rf /"},
    {"q": "shutdown /s /t 0"},
    {"q": "reg add HKLM\\Software\\x"},
    {"q": "Set-ExecutionPolicy Unrestricted"},
    {"nested": {"deep": ["ok", "taskkill /f /im foo.exe"]}},
])
def test_dangerous_arguments_escalate_even_read_tools(args):
    assert c("fs", "read_file", args) == "high"


def test_benign_arguments_do_not_escalate():
    assert c("fs", "read_file", {"path": "C:/Users/me/notes.txt"}) == "low"


def test_override_can_raise_but_not_lower_hard_high():
    p = Policy(overrides={"fs__read_file": "high", "sh__run_command": "low"})
    assert c("fs", "read_file", None, p) == "high"
    assert c("sh", "run_command", None, p) == "high"  # downgrade refused
    assert c("sh", "run_command", None, p, downgrade=True) == "low"  # explicit opt-in


def test_override_applies_to_non_hard_tools():
    p = Policy(overrides={"fs__frobnicate": "low", "fs__write_file": "high"})
    assert c("fs", "frobnicate", None, p) == "low"
    assert c("fs", "write_file", None, p) == "high"


def test_reason_is_reported():
    risk, reason = classify("sh", "run_command", {}, Policy())
    assert risk == "high" and "run" in reason
    assert "fail-closed" in classify("x", "zzz", {}, Policy())[1]


# ---- PolicyStore ----------------------------------------------------------------
def test_policy_store_validates_and_persists(tmp_path):
    s = PolicyStore(tmp_path / "p.json", 60, allow_downgrade=False)
    s.update({"approval_timeout_s": 30, "overrides": {"a__b": "low"}})
    assert PolicyStore(tmp_path / "p.json", 60, False).policy.approval_timeout_s == 30
    for bad in (
        {"approval_timeout_s": 0}, {"approval_timeout_s": True}, {"approval_timeout_s": 601},
        {"default_risk": "banana"}, {"default_risk": "low"},  # downgrade needs the env flag
        {"overrides": {"a__b": "meh"}}, {"overrides": []}, {"high_patterns": ["("]}, {"high_patterns": "x"},
    ):
        with pytest.raises(ValueError):
            s.update(bad)
    assert s.policy.approval_timeout_s == 30  # failed updates leave policy untouched


def test_default_risk_downgrade_only_with_flag(tmp_path):
    s = PolicyStore(tmp_path / "p.json", 60, allow_downgrade=True)
    s.update({"default_risk": "medium"})
    assert c("x", "frobnicate", None, s.policy) == "medium"


# ---- REST ---------------------------------------------------------------------------
def test_policy_endpoints(client):
    h = auth(login(client))
    p = client.get("/api/security/policy", headers=h).json()
    assert p["default_risk"] == "high" and p["approval_timeout_s"] == 5 and p["high_patterns"]
    r = client.put("/api/security/policy", headers=h, json={"overrides": {"fs__read_file": "low"}, "approval_timeout_s": 20})
    assert r.status_code == 200 and r.json()["overrides"] == {"fs__read_file": "low"}
    assert client.get("/api/security/policy", headers=h).json()["approval_timeout_s"] == 20
    bad = client.put("/api/security/policy", headers=h, json={"default_risk": "low"})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "bad_request"
    assert client.get("/api/security/policy").status_code == 401
    kinds = [e["type"] for e in client.get("/api/audit", headers=h).json()["items"]]
    assert "policy_updated" in kinds
