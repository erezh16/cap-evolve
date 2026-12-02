"""run-optimizer's ACP transport (``transport: acp`` rows), end to end against ``acp-mock``.

Every test runs the real ``run.py`` as a subprocess with the shipped offline ACP agent, so the
payload checked here is byte-for-byte what the harness, host.py and the conductor parse. The
CLI path is pinned elsewhere (test_optimizer_transcript.py, test_optimizer_large_prompt.py);
these tests are the ACP path's contract: the D2 payload keys, the D3 stop mapping, the D4 cost
sources, the D9 transcript, and the exit codes.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "optimizers" / "run-optimizer" / "scripts"
RUN_OPT = SCRIPTS / "run.py"

EDIT = {"file": "prompt.txt", "op": "ensure_contains", "text": " [CALC]"}


def _env(**extra) -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in ("CAPEVOLVE_MOCK_SCRIPT", "CAPEVOLVE_OPTIMIZER_REGISTRY")}
    env["CAPEVOLVE_ACP_CANCEL_GRACE"] = "3"
    env.update(extra)
    return env


def _workdir(tmp_path: Path, script: dict, prompt: str = "edit the prompt") -> Path:
    wd = tmp_path / "wd"
    wd.mkdir()
    (wd / "prompt.txt").write_text("hello", encoding="utf-8")
    (wd / "mock_script.json").write_text(json.dumps(script), encoding="utf-8")
    (wd / "INSTRUCTIONS.md").write_text(prompt, encoding="utf-8")
    return wd


def _run(wd: Path, *extra, name="acp-mock", env=None, timeout=60):
    proc = subprocess.run(
        [sys.executable, str(RUN_OPT), "--name", name, "--workdir", str(wd),
         "--prompt", str(wd / "INSTRUCTIONS.md"), *extra],
        capture_output=True, text=True, env=env or _env(), timeout=timeout)
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(lines) == 1, f"stdout must be exactly one JSON object, got: {proc.stdout!r}"
    return proc, json.loads(lines[0])


def test_acp_mock_edits_the_workdir_and_prints_the_full_payload(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT], "cost": 0.25})
    proc, out = _run(wd, "--transcript", str(tmp_path / "t.jsonl"))
    assert proc.returncode == 0, proc.stderr
    assert "[CALC]" in (wd / "prompt.txt").read_text()
    # every D2 key, with the right types
    assert out["optimizer"] == "acp-mock" and out["cli_present"] is True
    assert out["returncode"] == 0 and isinstance(out["auth_present"], list)
    assert isinstance(out["stdout_tail"], str) and isinstance(out["stderr_tail"], str)
    assert set(out["transcript"]) >= {"path", "bytes", "lines"}
    cost = out["cost"]
    assert set(cost) >= {"total_cost_usd", "tokens", "cache_read_tokens",
                         "cache_creation_tokens", "source"}
    assert cost["total_cost_usd"] == pytest.approx(0.25)
    assert cost["source"] == "acp_usage_update" and cost["tokens"] == 1200
    stop = out["stop"]
    assert stop["subtype"] == "success" and stop["stop_reason"] == "end_turn"
    assert stop["num_turns"] == 1 and stop["is_error"] is False
    assert stop["terminal_reason"] is None
    acp = out["acp"]
    assert acp["agent"] == {"name": "cap-evolve-acp-mock", "version": "1.0.0"}
    assert acp["stop_reason"] == "end_turn" and acp["cancelled_by"] is None
    assert acp["tool_calls"] == 1 and acp["permission_requests"] == []
    assert acp["model"] == "mock-model" and acp["model_source"] == "agent_default"
    assert acp["mode"] == "default"


def test_no_cost_reports_null_with_a_note_and_a_stderr_warning(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"no_cost": True}})
    proc, out = _run(wd)
    assert proc.returncode == 0
    assert out["cost"]["total_cost_usd"] is None and out["cost"]["source"] == "none"
    assert "max_optimizer_usd is inert" in out["cost"]["note"]
    assert out["cost"]["tokens"] == 1200                     # tokens still reported
    warnings = [ln for ln in proc.stderr.splitlines() if ln.startswith("warning:")]
    assert len(warnings) == 1 and "max_optimizer_usd is inert" in warnings[0]


@pytest.mark.parametrize("script, rc, subtype, stop_reason, is_error, terminal", [
    ({"acp": {"error": "upstream returned 429 rate limit"}}, 1,
     "error_during_execution", None, True, "api_error"),
    ({"acp": {"error": "Connection reset by peer"}}, 1,
     "error_during_execution", None, True, "api_error"),
    ({"acp": {"error": "invalid tool schema"}}, 1,
     "error_during_execution", None, True, "agent_error"),
    ({"acp": {"crash_after": 1}}, 1, "error_during_execution", None, True, "agent_error"),
    ({"acp": {"stop_reason": "refusal"}}, 0, "error_refusal", "refusal", False, None),
    ({"acp": {"stop_reason": "max_turn_requests"}}, 0, "error_max_turns",
     "max_turn_requests", False, None),
    ({"acp": {"stop_reason": "max_tokens"}}, 0, "error_max_tokens", "max_tokens", False, None),
    # claude-agent-acp reports a NATIVE limit we passed it (maxBudgetUsd / maxTurns) as a
    # JSON-RPC error; it is a cap we imposed, so it exits 0 and is not an error.
    ({"acp": {"error": "Internal error: Reached maximum budget ($0.05)"}}, 0,
     "error_max_budget_usd", "max_budget_usd", False, None),
    ({"acp": {"error": "Internal error: Reached maximum number of turns (3)"}}, 0,
     "error_max_turns", "max_turn_requests", False, None),
])
def test_stop_mapping(tmp_path, script, rc, subtype, stop_reason, is_error, terminal):
    wd = _workdir(tmp_path, {"edits": [EDIT], **script})
    proc, out = _run(wd)
    assert proc.returncode == rc and out["returncode"] == rc
    stop = out["stop"]
    assert stop["subtype"] == subtype
    assert stop["stop_reason"] == stop_reason
    assert stop["is_error"] is is_error
    assert stop["terminal_reason"] == terminal


def test_a_crash_keeps_the_cost_seen_before_it(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {
        "tool_calls": 2, "cost_per_call": 0.05, "crash_after": 3}})
    proc, out = _run(wd)
    assert proc.returncode == 1
    assert out["cost"]["total_cost_usd"] == pytest.approx(0.10)
    assert "crashing after 3 tool call" in out["stderr_tail"]
    assert "crashing after 3 tool call" in proc.stderr          # relayed, never swallowed


def test_a_missing_agent_binary_is_a_setup_error(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT]})
    proc, out = _run(wd, name="acp-generic",
                     env=_env(CAPEVOLVE_ACP_AGENT_CMD="no-such-acp-agent-binary --acp"))
    assert proc.returncode == 2
    assert out["cli_present"] is False and "no-such-acp-agent-binary" in out["error"]
    assert "hello" == (wd / "prompt.txt").read_text()


def test_an_unset_generic_command_is_a_setup_error(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT]})
    env = _env()
    env.pop("CAPEVOLVE_ACP_AGENT_CMD", None)
    proc, out = _run(wd, name="acp-generic", env=env)
    assert proc.returncode == 2 and "CAPEVOLVE_ACP_AGENT_CMD" in out["error"]


def test_auth_required_is_a_setup_error_naming_the_methods(tmp_path):
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"auth_required": True}})
    proc, out = _run(wd)
    assert proc.returncode == 2
    assert "authentication" in out["error"] and "mock-login" in out["error"]
    assert out["auth_methods"] == ["mock-login"]


def test_transcript_is_redacted_and_ends_with_the_result_line(tmp_path):
    secret = "glm-secret-value-1234567890"
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"say": "key is ${GLM_KEY}"}})
    t = tmp_path / "host" / "transcript.jsonl"
    proc, out = _run(wd, "--transcript", str(t), env=_env(GLM_KEY=secret))
    assert proc.returncode == 0
    body = t.read_text()
    assert secret not in body and "***GLM_KEY***" in body
    assert secret not in json.dumps(out)                     # nor in the stdout payload
    lines = [json.loads(x) for x in body.splitlines()]
    init = next(x for x in lines if x.get("subtype") == "init")
    assert init["type"] == "system" and init["acp"] is True and init["session_id"]
    last = lines[-1]
    assert last["type"] == "result" and last["acp"] is True
    assert last["subtype"] == "success" and last["num_turns"] == 1
    assert last["total_cost_usd"] == pytest.approx(0.0123)
    assert last["session_id"] == init["session_id"]
    assert set(last["usage"]) == {"input_tokens", "output_tokens", "cache_read_input_tokens",
                                  "cache_creation_input_tokens"}
    assert out["transcript"]["lines"] == len(lines)


def test_the_transcript_result_line_is_what_existing_readers_parse(tmp_path):
    """parse_cost / _stop_info (the CLI path's readers) recover cost and stop from it."""
    sys.path.insert(0, str(SCRIPTS))
    import run as run_optimizer  # noqa: E402
    wd = _workdir(tmp_path, {"edits": [EDIT], "cost": 0.5})
    t = tmp_path / "t.jsonl"
    _run(wd, "--transcript", str(t))
    parsed = run_optimizer.parse_cost(t.read_text())
    assert parsed["usd"] == pytest.approx(0.5)
    assert run_optimizer._stop_info(parsed["raw"])["subtype"] == "success"


def test_a_prompt_over_the_argv_limit_is_passed_in_full(tmp_path):
    big = "x" * (130 * 1024)
    wd = _workdir(tmp_path, {"edits": [EDIT]}, prompt=big)
    proc, out = _run(wd)
    assert proc.returncode == 0
    assert f"prompt_chars={len(big)}" in out["stdout_tail"]
    assert "argv limit" not in proc.stderr                     # no pointer substitution


def test_a_mode_the_agent_does_not_offer_is_a_setup_error(tmp_path):
    reg = _registry_with(tmp_path, {"acp_mode": "noSuchMode"})
    wd = _workdir(tmp_path, {"edits": [EDIT]})
    proc, out = _run(wd, name="acp-x", env=_env(CAPEVOLVE_OPTIMIZER_REGISTRY=str(reg)))
    assert proc.returncode == 2 and "noSuchMode" in out["error"]
    assert "bypassPermissions" in json.dumps(out.get("available_modes"))
    assert (wd / "prompt.txt").read_text() == "hello"


def test_the_row_mode_is_set(tmp_path):
    reg = _registry_with(tmp_path, {"acp_mode": "bypassPermissions"})
    wd = _workdir(tmp_path, {"edits": [EDIT]})
    proc, out = _run(wd, name="acp-x", env=_env(CAPEVOLVE_OPTIMIZER_REGISTRY=str(reg)))
    assert proc.returncode == 0
    assert out["acp"]["mode"] == "bypassPermissions"
    assert "mode=bypassPermissions" in out["stdout_tail"]


def _registry_with(tmp_path: Path, keys: dict) -> Path:
    """A registry with one ACP row (acp-x) that runs the shipped mock, plus ``keys``."""
    lines = ["acp-x:", '  transport: "acp"',
             f'  acp_command: "{sys.executable} {SCRIPTS / "_mock_acp_agent.py"}"',
             '  env_keys: ""', '  install_url: ""', '  auth_notes: ""', '  offline: "true"']
    for k, v in keys.items():
        lines.append(f"  {k}: '{v}'" if str(v).startswith("{") else f'  {k}: "{v}"')
    p = tmp_path / "registry.yaml"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


# ---- the shipped registry -------------------------------------------------------------

def _registry() -> dict:
    sys.path.insert(0, str(SCRIPTS))
    import run as run_optimizer  # noqa: E402
    return run_optimizer.load_registry()


def test_every_acp_row_has_a_command_and_a_parseable_session_meta():
    sys.path.insert(0, str(SCRIPTS))
    import _acp_transport  # noqa: E402
    reg = _registry()
    acp_rows = {n: r for n, r in reg.items() if r.get("transport") == "acp"}
    assert {"acp-mock", "acp-generic", "acp-claude", "acp-opencode", "acp-codex",
            "acp-gemini"} <= set(acp_rows)
    for name, row in acp_rows.items():
        assert str(row.get("acp_command") or "").strip(), f"{name}: no acp_command"
        assert "command_template" not in row, f"{name}: an ACP row has no command_template"
        meta = row.get("acp_session_meta")
        if meta is None:
            continue
        assert isinstance(meta, str), (f"{name}: acp_session_meta must be single-quoted so "
                                       f"the stdlib reader keeps it a string, got {meta!r}")
        json.loads(meta)
        for budget, usd in ((None, None), (7, None), (7, 1.5)):
            rendered = _acp_transport.render_session_meta(meta, budget=budget, usd=usd)
            assert rendered is None or isinstance(rendered, dict)
            assert "{budget}" not in json.dumps(rendered) and "{usd}" not in json.dumps(rendered)


def test_acp_claude_passes_the_turn_budget_natively():
    sys.path.insert(0, str(SCRIPTS))
    import _acp_transport  # noqa: E402
    meta = _registry()["acp-claude"]["acp_session_meta"]
    assert _acp_transport.render_session_meta(meta, budget=12) == {
        "claudeCode": {"options": {"maxTurns": 12, "disallowedTools": ["Monitor"]}}}
    assert _acp_transport.render_session_meta(meta, budget=12, usd=0.5) == {
        "claudeCode": {"options": {"maxTurns": 12, "maxBudgetUsd": 0.5,
                                   "disallowedTools": ["Monitor"]}}}
    assert _acp_transport.render_session_meta(meta) == {
        "claudeCode": {"options": {"disallowedTools": ["Monitor"]}}}


def test_session_meta_rendering_drops_emptied_parents():
    sys.path.insert(0, str(SCRIPTS))
    import _acp_transport  # noqa: E402
    raw = '{"a":{"b":{"maxTurns":"{budget}"}},"usd":"{usd}","keep":1}'
    assert _acp_transport.render_session_meta(raw) == {"keep": 1}
    assert _acp_transport.render_session_meta(raw, budget=3, usd=0.5) == {
        "a": {"b": {"maxTurns": 3}}, "usd": 0.5, "keep": 1}
    assert _acp_transport.render_session_meta('{"x":"{budget}"}') is None
    with pytest.raises(_acp_transport.SetupError):
        _acp_transport.render_session_meta({"maxTurns": {"budget": None}})   # unquoted YAML map


def test_the_cli_path_is_unchanged_for_cli_rows(tmp_path):
    """The ``mock`` CLI row still runs _mock_apply.py and prints its old payload shape."""
    wd = _workdir(tmp_path, {"edits": [EDIT]})
    proc, out = _run(wd, name="mock")
    assert proc.returncode == 0
    assert "transport" not in out and "acp" not in out and "cost" not in out
    assert '"optimizer": "mock"' in out["stdout_tail"]
