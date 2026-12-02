"""``cap_evolve.acp_client`` — the stdlib ACP client, driven against the offline mock agent.

Everything here runs the shipped ``_mock_acp_agent.py`` as a real subprocess over stdio, so the
framing, threading, correlation and shutdown paths are the ones a real agent exercises. Each
test that could hang on a protocol bug runs under a watchdog, so a regression fails the test
instead of stalling CI.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

from cap_evolve.acp_client import (AcpAgentExited, AcpAuthRequired, AcpError, AcpSession,
                                   TurnResult)

REPO = Path(__file__).resolve().parents[2]
MOCK = REPO / "skills" / "optimizers" / "run-optimizer" / "scripts" / "_mock_acp_agent.py"


def _workdir(tmp_path: Path, script: dict) -> Path:
    wd = tmp_path / "wd"
    wd.mkdir()
    (wd / "prompt.txt").write_text("hello", encoding="utf-8")
    (wd / "mock_script.json").write_text(json.dumps(script), encoding="utf-8")
    return wd


def _env() -> dict:
    env = dict(os.environ)
    env.pop("CAPEVOLVE_MOCK_SCRIPT", None)
    return env


def _session(wd: Path, **kw) -> AcpSession:
    return AcpSession([sys.executable, str(MOCK)], cwd=wd, env=kw.pop("env", _env()), **kw)


def _bounded(fn, seconds: float = 20.0):
    """Run ``fn`` on a thread; fail (not hang) if it does not finish within ``seconds``."""
    box: dict = {}

    def run():
        try:
            box["value"] = fn()
        except BaseException as e:  # noqa: BLE001 — re-raised on the test thread
            box["error"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    assert not t.is_alive(), f"ACP call did not finish within {seconds}s (hang)"
    if "error" in box:
        raise box["error"]
    return box.get("value")


EDIT = {"file": "prompt.txt", "op": "ensure_contains", "text": " [CALC]"}


def test_handshake_returns_agent_info_and_config_options(tmp_path):
    wd = _workdir(tmp_path, {"edits": []})
    with _session(wd) as s:
        init = _bounded(s.start)
        assert init["protocolVersion"] == 1
        assert s.agent_info["name"] == "cap-evolve-acp-mock"
        res = _bounded(s.new_session)
        assert res["sessionId"] and s.session_id == res["sessionId"]
        cats = {o["category"] for o in s.config_options}
        assert {"model", "mode"} <= cats
        _bounded(lambda: s.set_option("mode", "bypassPermissions"))
        assert s.current_value("mode") == "bypassPermissions"
        with pytest.raises(AcpError):
            s.set_option("no-such-option", "x")


def test_edit_turn_applies_the_edit_and_reports_cost(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT], "cost": 0.25})
    with _session(wd) as s:
        s.start()
        s.new_session()
        r = _bounded(lambda: s.prompt("do it"))
    assert isinstance(r, TurnResult)
    assert r.stop_reason == "end_turn" and r.cancelled_by is None and r.error is None
    assert r.tool_calls == 1
    assert r.cost_usd == pytest.approx(0.25)
    assert r.usage["inputTokens"] == 1000
    assert "[CALC]" in (wd / "prompt.txt").read_text()
    assert "mock-acp: prompt_chars=5" in r.text
    assert r.update_kinds.get("tool_call") == 1


def test_no_cost_means_cost_is_none(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"no_cost": True}})
    with _session(wd) as s:
        s.start()
        s.new_session()
        r = _bounded(lambda: s.prompt("x"))
    assert r.stop_reason == "end_turn" and r.cost_usd is None


def test_jsonrpc_error_is_a_result_not_an_exception(tmp_path):
    wd = _workdir(tmp_path, {"edits": [], "acp": {"error": "429 rate limit"}})
    with _session(wd) as s:
        s.start()
        s.new_session()
        r = _bounded(lambda: s.prompt("x"))
    assert r.stop_reason is None
    assert r.error and "429" in r.error["message"]


def test_agent_crash_mid_turn_raises_agent_exited_with_stderr(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT, EDIT], "acp": {"crash_after": 1}})
    s = _session(wd)
    try:
        s.start()
        s.new_session()
        t0 = time.time()
        with pytest.raises(AcpAgentExited) as ei:
            _bounded(lambda: s.prompt("x"))
        assert time.time() - t0 < 20
        assert ei.value.returncode == 3
        assert "crashing after 1 tool call" in ei.value.stderr_tail
    finally:
        s.close()


def test_timeout_cancels_and_keeps_cost_seen_before_the_cancel(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {
        "sleep": 30, "tool_calls": 2, "cost_per_call": 0.01}})
    with _session(wd) as s:
        s.start()
        s.new_session()
        t0 = time.time()
        r = _bounded(lambda: s.prompt("x", timeout=1))
        elapsed = time.time() - t0
    assert r.stop_reason == "cancelled" and r.cancelled_by == "timeout"
    assert elapsed < 10
    assert r.cost_usd == pytest.approx(0.02)          # usage_update total before the cancel
    assert r.usage == {}                              # the cancelled response's zeros are not usage
    assert not r.cancel_ignored
    assert "[CALC]" not in (wd / "prompt.txt").read_text()


def test_unknown_agent_request_is_answered_method_not_found(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"unknown_request": True}})
    with _session(wd) as s:
        s.start()
        s.new_session()
        r = _bounded(lambda: s.prompt("x"))
    assert "unknown request answered with code -32601" in r.text
    assert r.stop_reason == "end_turn"
    assert "[CALC]" in (wd / "prompt.txt").read_text()


def test_banner_and_non_json_stdout_lines_are_tolerated(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"banner": True}})
    with _session(wd) as s:
        _bounded(s.start)
        s.new_session()
        r = _bounded(lambda: s.prompt("x"))
        assert any("not JSON" in d for d in s.diagnostics)
    assert r.stop_reason == "end_turn"


def test_close_is_idempotent_and_leaves_no_child(tmp_path):
    wd = _workdir(tmp_path, {"edits": []})
    s = _session(wd)
    s.start()
    s.new_session()
    s.close()
    s.close()
    assert s.proc is not None and s.proc.poll() is not None


def test_auth_required_is_reported_with_its_methods(tmp_path):
    wd = _workdir(tmp_path, {"edits": [], "acp": {"auth_required": True}})
    with _session(wd) as s:
        s.start()
        with pytest.raises(AcpAuthRequired) as ei:
            _bounded(s.new_session)
    assert [m["id"] for m in ei.value.methods] == ["mock-login"]


def test_transcript_records_both_directions_redacted_with_init_line(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"say": "token=${FAKE_SECRET}"}})
    env = _env()
    env["FAKE_SECRET"] = "sk-very-secret-value-123"
    tpath = tmp_path / "t" / "transcript.jsonl"
    with _session(wd, env=env, transcript=tpath,
                  redact=lambda s: s.replace("sk-very-secret-value-123", "***")) as s:
        s.start()
        s.new_session()
        r = _bounded(lambda: s.prompt("x"))
    assert "sk-very-secret-value-123" in r.text          # the agent really echoed it …
    body = tpath.read_text()
    assert "sk-very-secret-value-123" not in body         # … and the transcript did not keep it
    lines = [json.loads(x) for x in body.splitlines()]
    assert {x.get("dir") for x in lines} >= {"in", "out"}
    init = next(x for x in lines if x.get("subtype") == "init")
    assert init["acp"] is True and init["session_id"] == "mock_1"


def test_permission_requests_go_through_the_policy(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"request_permission": [
        {"kind": "edit", "path": "allowed.txt", "text": "ok"},
        {"kind": "edit", "path": "denied.txt", "text": "no"}]}})
    seen = []

    def policy(req):
        seen.append(req["toolCall"]["rawInput"]["path"])
        return ("reject", "test says no") if "denied" in req["toolCall"]["rawInput"]["path"] \
            else ("allow", None)

    with _session(wd, policy=policy) as s:
        s.start()
        s.new_session()
        r = _bounded(lambda: s.prompt("x"))
    assert seen == ["allowed.txt", "denied.txt"]
    assert (wd / "allowed.txt").exists() and not (wd / "denied.txt").exists()
    decisions = [(p["decision"], p["reason"]) for p in r.permission_requests]
    assert decisions == [("allow", None), ("reject", "test says no")]


def test_a_policy_that_raises_fails_closed(tmp_path):
    wd = _workdir(tmp_path, {"edits": [], "acp": {"request_permission": [
        {"kind": "edit", "path": "x.txt", "text": "x"}]}})

    def policy(req):
        raise RuntimeError("boom")

    with _session(wd, policy=policy) as s:
        s.start()
        s.new_session()
        r = _bounded(lambda: s.prompt("x"))
    assert not (wd / "x.txt").exists()
    assert r.permission_requests[0]["decision"] == "reject"


def test_fs_and_terminal_are_refused_unless_advertised(tmp_path):
    """Without client_fs/client_terminal the mock never even asks (it checks the advertised
    capabilities), and a forced request would get -32601 like any unknown method."""
    wd = _workdir(tmp_path, {"edits": [], "acp": {
        "fs_write": [{"path": "w.txt", "content": "x"}],
        "terminal": [{"command": "echo", "args": ["hi"]}]}})
    with _session(wd) as s:
        s.start()
        s.new_session()
        r = _bounded(lambda: s.prompt("x"))
    assert not (wd / "w.txt").exists()
    assert "terminal" not in r.text


def test_cancel_ignored_agent_is_killed_after_the_grace_period(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"sleep": 60, "ignore_cancel": True}})
    with _session(wd) as s:
        s.start()
        s.new_session()
        t0 = time.time()
        r = _bounded(lambda: s.prompt("x", timeout=0.5, cancel_grace=1.0))
        elapsed = time.time() - t0
        assert s.proc.poll() is not None
    assert r.cancel_ignored and r.cancelled_by == "timeout" and r.stop_reason == "cancelled"
    assert elapsed < 12


def test_tool_call_and_usd_caps_cancel(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"tool_calls": 50, "call_delay": 0.05}})
    with _session(wd) as s:
        s.start()
        s.new_session()
        r = _bounded(lambda: s.prompt("x", max_tool_calls=3))
    assert r.cancelled_by == "turns" and r.stop_reason == "cancelled"
    assert r.tool_calls >= 4

    wd2 = tmp_path / "second"
    wd2.mkdir()
    (wd2 / "mock_script.json").write_text(json.dumps({"edits": [], "acp": {
        "tool_calls": 50, "cost_per_call": 0.01, "call_delay": 0.05}}))
    with _session(wd2) as s:
        s.start()
        s.new_session()
        r = _bounded(lambda: s.prompt("x", max_usd=0.03))
    assert r.cancelled_by == "usd" and r.cost_usd >= 0.03
