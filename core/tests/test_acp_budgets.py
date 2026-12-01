"""Per-iteration control and accounting for ACP rows (docs/acp-agent.md D4, D5, D8): the
tool-call / USD / time caps enforced with ``session/cancel``, cancel-ignored kills, model
selection, token pricing, and the harness's cumulative ``max_optimizer_usd`` stop.

All against the shipped offline ACP agent (``acp-mock``) through the real ``run.py``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from _toy_project import make_toy_project, run_toy, toy_env

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "optimizers" / "run-optimizer" / "scripts"
RUN_OPT = SCRIPTS / "run.py"
MOCK = SCRIPTS / "_mock_acp_agent.py"
HOST_DIR = REPO / "skills" / "algorithms" / "agent-optimize" / "scripts"

EDIT = {"file": "prompt.txt", "op": "ensure_contains", "text": " [CALC]"}

CLAUDE_LIKE_OPTIONS = [
    {"id": "model", "category": "model", "type": "select", "currentValue": "default",
     "options": [{"value": "default", "name": "Default (recommended)",
                  "description": "Custom Opus model (aws/claude-opus-5-5[1m])"},
                 {"value": "opus", "name": "Opus 5.5",
                  "description": "Custom Opus model (aws/claude-opus-5-5[1m])"},
                 {"value": "sonnet", "name": "Sonnet 5.5",
                  "description": "Custom Sonnet model (aws/claude-sonnet-5-5)"}]},
    {"id": "mode", "category": "mode", "type": "select", "currentValue": "default",
     "options": [{"value": "default"}, {"value": "bypassPermissions"}]},
]
OPENCODE_LIKE_OPTIONS = [
    {"id": "model", "category": "model", "type": "select", "currentValue": "openai/gpt-5.4",
     "options": [{"value": "openai/gpt-5.4", "name": "OpenAI/GPT-5.4"},
                 {"value": "azure/gpt-5.4", "name": "Azure/GPT-5.4"},
                 {"value": "rits/rits/zai-org/glm-5-3", "name": "rits/glm-5.3"}]},
]


def _env(**extra) -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in ("CAPEVOLVE_MOCK_SCRIPT", "CAPEVOLVE_OPTIMIZER_REGISTRY",
                        "CAPEVOLVE_ACP_CANCEL_GRACE")}
    env.update({k: str(v) for k, v in extra.items()})
    return env


def _registry(tmp_path: Path, **keys) -> Path:
    """One ACP row ``acp-x`` running the shipped mock, plus ``keys`` (JSON values quoted)."""
    lines = ["acp-x:", '  transport: "acp"',
             f'  acp_command: "{sys.executable} {MOCK}"',
             '  env_keys: ""', '  install_url: ""', '  auth_notes: ""', '  offline: "true"']
    for k, v in keys.items():
        lines.append(f"  {k}: '{v}'" if str(v).startswith("{") else f'  {k}: "{v}"')
    p = tmp_path / "registry.yaml"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def _workdir(tmp_path: Path, script: dict) -> Path:
    wd = tmp_path / "wd"
    wd.mkdir()
    (wd / "prompt.txt").write_text("hello", encoding="utf-8")
    (wd / "mock_script.json").write_text(json.dumps(script), encoding="utf-8")
    (wd / "INSTRUCTIONS.md").write_text("edit", encoding="utf-8")
    return wd


def _run(wd: Path, *extra, registry: Path | None = None, name="acp-x", env=None,
         timeout=90):
    env = env or _env()
    if registry is not None:
        env["CAPEVOLVE_OPTIMIZER_REGISTRY"] = str(registry)
    proc = subprocess.run([sys.executable, str(RUN_OPT), "--name", name, "--workdir", str(wd),
                           "--prompt", str(wd / "INSTRUCTIONS.md"), *extra],
                          capture_output=True, text=True, env=env, timeout=timeout)
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(lines) == 1, (proc.stdout, proc.stderr)
    return proc, json.loads(lines[0])


# ---- the turn (tool-call) cap -----------------------------------------------------------

def test_turn_cap_without_native_budget_cancels_after_n_plus_one_tool_calls(tmp_path):
    reg = _registry(tmp_path, acp_turn_factor="1")
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"tool_calls": 40, "call_delay": 0.05}})
    proc, out = _run(wd, "--budget", "3", registry=reg)
    assert proc.returncode == 0 and out["returncode"] == 0      # a cap we imposed is not a failure
    assert out["stop"]["subtype"] == "error_max_turns"
    assert out["stop"]["stop_reason"] == "cancelled" and out["stop"]["is_error"] is False
    assert out["acp"]["tool_call_cap"] == 3 and out["acp"]["tool_call_cap_source"] == "turn_factor"
    assert out["acp"]["cancelled_by"] == "turns"
    assert 4 <= out["acp"]["tool_calls"] <= 6          # cancelled at N+1 (a call or two in flight)
    assert "[CALC]" not in (wd / "prompt.txt").read_text()


def test_turn_cap_default_factor_is_two(tmp_path):
    reg = _registry(tmp_path)
    wd = _workdir(tmp_path, {"edits": [], "acp": {"tool_calls": 40, "call_delay": 0.05}})
    _, out = _run(wd, "--budget", "3", registry=reg)
    assert out["acp"]["tool_call_cap"] == 6 and out["stop"]["subtype"] == "error_max_turns"


def test_native_turn_budget_reaches_the_agent_and_the_backstop_is_five_n(tmp_path):
    reg = _registry(tmp_path, acp_session_meta='{"claudeCode":{"options":{"maxTurns":"{budget}"}}}')
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"tool_calls": 3}})
    proc, out = _run(wd, "--budget", "2", registry=reg)
    assert proc.returncode == 0
    assert 'meta={"claudeCode": {"options": {"maxTurns": 2}}}' in out["stdout_tail"]
    assert out["acp"]["tool_call_cap"] == 10
    assert out["acp"]["tool_call_cap_source"] == "native_backstop"
    assert out["stop"]["subtype"] == "success"          # 4 tool calls < the 5·N backstop


# ---- the USD cap ------------------------------------------------------------------------

def test_usd_cap_cancels_when_the_running_cost_passes_it(tmp_path):
    reg = _registry(tmp_path)
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {
        "tool_calls": 40, "cost_per_call": 0.01, "call_delay": 0.05}})
    proc, out = _run(wd, "--usd-budget", "0.05", registry=reg)
    assert proc.returncode == 0
    assert out["stop"]["subtype"] == "error_max_budget_usd"
    assert out["stop"]["stop_reason"] == "cancelled"
    assert out["acp"]["cancelled_by"] == "usd"
    assert out["cost"]["total_cost_usd"] >= 0.05          # the booked cost is at least the cap
    assert out["cost"]["source"] == "acp_usage_update"


def test_usd_cap_is_inert_without_a_running_cost_and_says_so(tmp_path):
    reg = _registry(tmp_path)
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"no_cost": True, "tool_calls": 3}})
    proc, out = _run(wd, "--usd-budget", "0.0001", registry=reg)
    assert proc.returncode == 0 and out["stop"]["subtype"] == "success"
    assert out["acp"]["usd_cap_inert"] is True
    assert "--usd-budget 0.0001 is inert" in proc.stderr


def test_a_cost_reported_only_at_turn_end_is_flagged(tmp_path):
    """claude-agent-acp's shape: one usage_update with cost, at the end of the turn. The
    client cap had nothing to act on mid-turn, and the payload and stderr say so."""
    reg = _registry(tmp_path)
    wd = _workdir(tmp_path, {"edits": [EDIT], "cost": 0.2})
    proc, out = _run(wd, "--usd-budget", "0.05", registry=reg)
    assert proc.returncode == 0 and out["stop"]["subtype"] == "success"
    assert out["cost"]["total_cost_usd"] == pytest.approx(0.2)
    assert out["acp"]["usd_cap_end_of_turn_only"] is True
    assert "only at the end of the turn" in proc.stderr


def test_a_native_usd_budget_reaches_the_agent(tmp_path):
    reg = _registry(tmp_path, acp_session_meta='{"claudeCode":{"options":{"maxBudgetUsd":"{usd}"}}}')
    wd = _workdir(tmp_path, {"edits": [EDIT],
                             "acp": {"error": "Internal error: Reached maximum budget ($0.05)"}})
    proc, out = _run(wd, "--usd-budget", "0.05", registry=reg)
    assert 'meta={"claudeCode": {"options": {"maxBudgetUsd": 0.05}}}' in out["stdout_tail"]
    assert proc.returncode == 0 and out["stop"]["subtype"] == "error_max_budget_usd"
    assert out["stop"]["is_error"] is False
    assert "only at the end of the turn" not in proc.stderr


# ---- the timeout, and an agent that ignores the cancel -----------------------------------

def test_timeout_cancels_within_timeout_plus_grace(tmp_path):
    reg = _registry(tmp_path)
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"sleep": 60}})
    t0 = time.time()
    proc, out = _run(wd, "--timeout", "1", registry=reg, env=_env(CAPEVOLVE_ACP_CANCEL_GRACE=2))
    assert time.time() - t0 < 1 + 2 + 5
    assert proc.returncode == 0
    assert out["stop"]["subtype"] == "error_timeout" and out["stop"]["is_error"] is False
    assert out["stop"]["terminal_reason"] is None


def test_an_agent_that_ignores_cancel_is_killed_and_not_retried(tmp_path):
    reg = _registry(tmp_path)
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"sleep": 120, "ignore_cancel": True}})
    t0 = time.time()
    proc, out = _run(wd, "--timeout", "1", registry=reg, env=_env(CAPEVOLVE_ACP_CANCEL_GRACE=2))
    assert time.time() - t0 < 1 + 2 + 10
    assert proc.returncode == 0
    stop = out["stop"]
    assert stop["subtype"] == "error_timeout"          # the subtype is WHY we cancelled
    assert stop["is_error"] is False and stop["terminal_reason"] == "cancel_ignored"
    assert out["acp"]["cancel_ignored"] is True
    sys.path.insert(0, str(HOST_DIR))
    import host  # noqa: E402 — host.py's retry allow-list
    assert stop["terminal_reason"] not in host._RETRYABLE_TERMINAL_REASONS


def test_a_cancelled_no_cost_turn_reports_unknown_not_zero(tmp_path):
    reg = _registry(tmp_path)
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"no_cost": True, "sleep": 30}})
    _, out = _run(wd, "--timeout", "0.5", registry=reg, env=_env(CAPEVOLVE_ACP_CANCEL_GRACE=3))
    cost = out["cost"]
    assert cost["total_cost_usd"] is None and cost["tokens"] is None
    assert cost["source"] == "none" and "cancelled before the agent reported usage" in cost["note"]
    # … unless the configured price is a known zero: then the cost is 0.0 whatever was spent.
    wd2 = tmp_path / "again"
    wd2.mkdir()
    for f in ("prompt.txt", "mock_script.json", "INSTRUCTIONS.md"):
        (wd2 / f).write_text((wd / f).read_text())
    _, out = _run(wd2, "--timeout", "0.5", "--price-in", "0", "--price-out", "0", registry=reg,
                  env=_env(CAPEVOLVE_ACP_CANCEL_GRACE=3))
    assert out["cost"]["total_cost_usd"] == 0.0 and out["cost"]["tokens"] is None
    assert out["cost"]["source"] == "priced_tokens"


# ---- model selection (D8) -----------------------------------------------------------------

@pytest.mark.parametrize("options, model, value", [
    (OPENCODE_LIKE_OPTIONS, "rits/rits/zai-org/glm-5-3", "rits/rits/zai-org/glm-5-3"),  # exact
    (OPENCODE_LIKE_OPTIONS, "zai-org/glm-5-3", "rits/rits/zai-org/glm-5-3"),             # /M suffix
    (CLAUDE_LIKE_OPTIONS, "aws/claude-sonnet-5-5", "sonnet"),                           # description
    (CLAUDE_LIKE_OPTIONS, "aws/claude-opus-5-5", "opus"),       # 'default' loses to the alias
])
def test_model_selection_rules(tmp_path, options, model, value):
    reg = _registry(tmp_path)
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"config_options": options}})
    proc, out = _run(wd, "--model", model, registry=reg)
    assert proc.returncode == 0, out
    assert out["acp"]["model"] == value and out["acp"]["model_source"] == "config_option"
    assert f"model={value}" in out["stdout_tail"]               # the agent really got it


def test_a_partial_id_does_not_match_a_longer_one(tmp_path):
    reg = _registry(tmp_path)
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"config_options": CLAUDE_LIKE_OPTIONS}})
    proc, out = _run(wd, "--model", "aws/claude-opus-5", registry=reg)
    assert proc.returncode == 2 and "matches none" in out["error"]


def test_an_ambiguous_suffix_is_an_error(tmp_path):
    reg = _registry(tmp_path)
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"config_options": OPENCODE_LIKE_OPTIONS}})
    proc, out = _run(wd, "--model", "gpt-5.4", registry=reg)
    assert proc.returncode == 2 and "ambiguous" in out["error"]
    assert (wd / "prompt.txt").read_text() == "hello"


def test_no_match_falls_back_to_the_rows_model_env(tmp_path):
    reg = _registry(tmp_path, acp_model_env="MOCK_MODEL_ENV")
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {
        "config_options": OPENCODE_LIKE_OPTIONS, "say": "env=${MOCK_MODEL_ENV}"}})
    proc, out = _run(wd, "--model", "my-private-model", registry=reg)
    assert proc.returncode == 0
    assert out["acp"]["model"] == "my-private-model" and out["acp"]["model_source"] == "env"
    assert "env=my-private-model" in out["stdout_tail"]         # set before the agent spawned


def test_no_match_and_no_env_is_exit_2_listing_the_values(tmp_path):
    reg = _registry(tmp_path)
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"config_options": OPENCODE_LIKE_OPTIONS}})
    proc, out = _run(wd, "--model", "claude-opus-4-8", registry=reg)
    assert proc.returncode == 2
    assert "rits/rits/zai-org/glm-5-3" in out["error"]
    assert out["available"] == ["openai/gpt-5.4", "azure/gpt-5.4", "rits/rits/zai-org/glm-5-3"]
    assert (wd / "prompt.txt").read_text() == "hello"


# ---- pricing (D4 step 2) ------------------------------------------------------------------

USAGE = {"inputTokens": 1_000_000, "outputTokens": 500_000, "cachedReadTokens": 2_000_000,
         "cachedWriteTokens": 400_000, "totalTokens": 3_900_000}


def test_explicit_prices_price_the_reported_tokens(tmp_path):
    reg = _registry(tmp_path)
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"no_cost": True, "usage": USAGE}})
    _, out = _run(wd, "--price-in", "1", "--price-out", "2", registry=reg)
    # 1M·1 + 2M·0.1·1 + 0.4M·1.25·1 + 0.5M·2 = 1 + 0.2 + 0.5 + 1 = 2.7
    assert out["cost"]["total_cost_usd"] == pytest.approx(2.7)
    assert out["cost"]["source"] == "priced_tokens" and "estimate" in out["cost"]["note"]
    assert out["cost"]["tokens"] == 3_900_000


def test_the_flag_price_wins_over_the_rows_price(tmp_path):
    reg = _registry(tmp_path, acp_price_in="100", acp_price_out="100")
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"no_cost": True, "usage": USAGE}})
    _, out = _run(wd, registry=reg)
    assert out["cost"]["total_cost_usd"] == pytest.approx(220.0)     # the row's: 100+20+50+50
    wd2 = tmp_path / "flag"
    wd2.mkdir()
    for f in ("prompt.txt", "mock_script.json", "INSTRUCTIONS.md"):
        (wd2 / f).write_text((wd / f).read_text())
    _, out = _run(wd2, "--price-in", "1", "--price-out", "2", registry=reg)
    assert out["cost"]["total_cost_usd"] == pytest.approx(2.7)       # the flag's


def test_a_zero_price_yields_zero_not_null(tmp_path):
    reg = _registry(tmp_path)
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"no_cost": True, "usage": USAGE}})
    _, out = _run(wd, "--price-in", "0", "--price-out", "0", registry=reg)
    assert out["cost"]["total_cost_usd"] == 0.0 and out["cost"]["source"] == "priced_tokens"


def test_list_price_for_a_known_model_and_null_for_an_unknown_one(tmp_path):
    opts = [{"id": "model", "category": "model", "type": "select", "currentValue": "x",
             "options": [{"value": "x"}, {"value": "anthropic/claude-sonnet-4-6"}]}]
    reg = _registry(tmp_path)
    wd = _workdir(tmp_path, {"edits": [EDIT], "acp": {"no_cost": True, "usage": USAGE,
                                                       "config_options": opts}})
    _, out = _run(wd, "--model", "claude-sonnet-4-6", registry=reg)
    # pricing.py lists claude-sonnet at $3/$15 per MTok: 3 + 0.6 + 1.5 + 7.5 = 12.6
    assert out["cost"]["total_cost_usd"] == pytest.approx(12.6)
    assert out["cost"]["source"] == "priced_tokens" and "list price" in out["cost"]["note"]
    wd2 = tmp_path / "unknown"
    wd2.mkdir()
    (wd2 / "prompt.txt").write_text("hello")
    (wd2 / "INSTRUCTIONS.md").write_text("edit")
    (wd2 / "mock_script.json").write_text(json.dumps({"edits": [], "acp": {
        "no_cost": True, "usage": USAGE}}))
    proc, out = _run(wd2, registry=reg)
    assert out["cost"]["total_cost_usd"] is None and out["cost"]["source"] == "none"
    assert "max_optimizer_usd is inert" in out["cost"]["note"]


# ---- the harness's cumulative cap with a priced ACP row ---------------------------------------

def test_max_optimizer_usd_stops_the_loop_on_priced_acp_cost(tmp_path):
    script = tmp_path / "script.json"
    script.write_text(json.dumps({"edits": [], "acp": {
        "no_cost": True, "usage": {"inputTokens": 1_000_000, "outputTokens": 0}}}))
    proj = make_toy_project(tmp_path, algorithm_skill="hill-climb",
                            orchestration_mode="deterministic", optimizer_skill="acp-mock",
                            max_iterations=6, num_trials=1, stall=20, max_optimizer_usd=1.5,
                            optimizer_price_in=1.0, optimizer_price_out=0.0)
    run = run_toy(proj, toy_env(mock_script=script), timeout=300)
    assert run.returncode == 0, run.stderr[-3000:]
    spent = run.json("state.json")["spent"]
    # $1 per step: step 1 leaves $1.0 < 1.5, step 2 reaches $2.0 and the loop stops there.
    assert spent["optimizer_usd"] == pytest.approx(2.0)
    assert spent["iterations"] < 6


# ---- the spec keys and the callers that pass them ------------------------------------------

def test_optimizer_prices_are_validated_zero_allowed_negative_refused():
    from cap_evolve.specfile import numeric_spec_errors
    assert numeric_spec_errors({"optimizer_price_in": 0, "optimizer_price_out": 0.0}) == []
    bad = {e["key"] for e in numeric_spec_errors({"optimizer_price_in": -1,
                                                   "optimizer_price_out": "free"})}
    assert bad == {"optimizer_price_in", "optimizer_price_out"}


def test_host_passes_the_spec_prices_to_run_optimizer():
    sys.path.insert(0, str(HOST_DIR))
    import host  # noqa: E402
    assert host._price_args({}) == []
    assert host._price_args({"optimizer_price_in": 0, "optimizer_price_out": 1.5}) == [
        "--price-in", "0.0", "--price-out", "1.5"]
