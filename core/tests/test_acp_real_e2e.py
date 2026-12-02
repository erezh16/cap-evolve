"""OPT-IN real-agent end to end: ``cap-evolve run`` on toy-calc with a real ACP agent.

Skipped unless ``CAPEVOLVE_REAL_ACP=1`` and the agent binary is on PATH (it spends real model
budget, so it never runs in CI by default). Parameterised over:

  * ``acp-claude`` — claude-agent-acp via the environment's ANTHROPIC_* gateway, with
    ``optimizer_model: aws/claude-sonnet-5-5`` (D8 rule 3 selects the adapter's ``sonnet``);
  * ``acp-opencode`` — OpenCode + GLM-5.3 on RITS, configured by ``CAPEVOLVE_ACP_GLM_CONFIG``
    (an OPENCODE_CONFIG file; its key stays in the env as GLM_KEY) and
    ``CAPEVOLVE_ACP_GLM_MODEL`` (default ``rits/rits/zai-org/glm-5-3``). No Claude component.

Asserts plumbing only (§7.2): the loop ran, the run sealed, the step's transcript ends with the
result line, and the cost source is what that agent can report. Whether the optimizer found the
``[CALC]`` fix is printed as information (run with ``-s`` to see the summary line).

Run locally:  CAPEVOLVE_REAL_ACP=1 PATH=/tmp/acp-tools/node_modules/.bin:$PATH \\
              python -m pytest core/tests/test_acp_real_e2e.py -s
Set ``CAPEVOLVE_REAL_ACP_ARTIFACTS=<dir>`` to keep each run's project, run dir and transcript.
"""

from __future__ import annotations

import json
import os
import shutil
import time

import pytest

from _toy_project import make_toy_project, run_toy, toy_env, transcript_lines

pytestmark = pytest.mark.skipif(os.environ.get("CAPEVOLVE_REAL_ACP") != "1",
                                reason="real-agent e2e is opt-in: set CAPEVOLVE_REAL_ACP=1")

#: This developer session's own Claude Code identity; a child agent must not inherit it.
_SESSION_VARS = ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_CHILD_SESSION",
                 "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_PID", "CLAUDE_CODE_SESSION_ATTENDED",
                 "CLAUDE_CODE_CHILD_NOTES_DIR", "CLAUDE_CODE_EXECPATH")


#: case id -> (row, extra spec keys, expected cost source, expected last-step stop subtype or None)
CASES = {
    # Stage 2: plain runs.
    "acp-claude": ("acp-claude", {}, "acp_usage_update", None),
    "acp-opencode": ("acp-opencode", {}, "none", None),
    # Stage 3: a turn cap on opencode (cancelled -> error_max_turns, loop continues) with a zero
    # price (RITS bills nothing) -> priced 0.0; a per-iteration $ cap on claude.
    "acp-opencode-turncap": ("acp-opencode", {"optimizer_max_turns": 2, "optimizer_price_in": 0,
                                              "optimizer_price_out": 0},
                             "priced_tokens", "error_max_turns"),
    "acp-claude-usdcap": ("acp-claude", {"optimizer_usd_per_iter": 0.05}, "acp_usage_update",
                          "error_max_budget_usd"),
}


def _agent(row: str) -> dict:
    if row == "acp-claude":
        return {"binary": "claude-agent-acp", "model": "aws/claude-sonnet-5-5", "env": {}}
    cfg = os.environ.get("CAPEVOLVE_ACP_GLM_CONFIG", "")
    return {"binary": "opencode",
            "model": os.environ.get("CAPEVOLVE_ACP_GLM_MODEL", "rits/rits/zai-org/glm-5-3"),
            "env": {"OPENCODE_CONFIG": cfg}, "config": cfg}


@pytest.mark.parametrize("case_id", list(CASES))
def test_real_acp_agent_drives_hill_climb_on_toy_calc(tmp_path, case_id):
    row, keys, want_source, want_subtype = CASES[case_id]
    case = _agent(row)
    if shutil.which(case["binary"]) is None:
        pytest.skip(f"{case['binary']} not on PATH")
    if row == "acp-opencode" and not (case.get("config") and os.path.exists(case["config"])
                                      and os.environ.get("GLM_KEY")):
        pytest.skip("set CAPEVOLVE_ACP_GLM_CONFIG (an OPENCODE_CONFIG file) and GLM_KEY")
    proj = make_toy_project(tmp_path, algorithm_skill="hill-climb",
                            orchestration_mode="deterministic", optimizer_skill=row,
                            optimizer_model=case["model"], max_iterations=2, num_trials=1,
                            stall=5, **keys)
    transcript = tmp_path / "optimizer.transcript.jsonl"
    env = toy_env(CAPEVOLVE_OPTIMIZER_TRANSCRIPT=transcript, **case["env"])
    for k in _SESSION_VARS:
        env.pop(k, None)
    t0 = time.time()
    run = run_toy(proj, env, timeout=1800)
    seconds = round(time.time() - t0, 1)
    keep = os.environ.get("CAPEVOLVE_REAL_ACP_ARTIFACTS")
    if keep:                                   # keep the evidence past pytest's tmp cleanup
        dest = os.path.join(keep, f"{case_id}-{int(t0)}")
        shutil.copytree(tmp_path, dest, symlinks=True, dirs_exist_ok=True)
        with open(os.path.join(dest, "run.stderr"), "w", encoding="utf-8") as f:
            f.write(run.stderr)
    assert run.returncode == 0, run.stderr[-4000:]

    kinds = {e.get("kind") for e in run.events()}
    assert "step" in kinds or "optimizer_error" in kinds, sorted(kinds)
    final = run.json("final.json")
    assert final and "test" in final, "the run did not seal"
    lines = transcript_lines(transcript)
    assert lines, "no optimizer transcript"
    init = next((x for x in lines if x.get("subtype") == "init"), None)
    assert init and init["acp"] is True
    last = lines[-1]
    assert last["type"] == "result" and last["acp"] is True and last["subtype"]
    assert last["cost_source"] == want_source, last
    if want_subtype:
        assert last["subtype"] == want_subtype, last
        assert last["is_error"] is False
    spent = run.json("state.json")["spent"]
    steps = [e for e in run.events() if e.get("kind") in ("step", "optimizer_error")]
    assert len(steps) == 2, f"the loop did not run both iterations: {steps}"
    if want_source == "priced_tokens":
        assert spent["optimizer_usd"] == 0.0
    improved = final["best_id"] != final["baseline_id"]
    print("\nREAL-ACP " + json.dumps({
        "case": case_id, "row": row, "agent": init.get("agent"), "model": case["model"], "seconds": seconds,
        "optimizer_usd": spent.get("optimizer_usd"), "optimizer_tokens": spent.get("optimizer_tokens"),
        "iterations": spent.get("iterations"), "best_val": spent.get("best_val"),
        "test_reward": final["test"].get("reward"), "improved": improved,
        "last_stop": {k: last.get(k) for k in ("subtype", "stop_reason", "num_turns",
                                               "terminal_reason")},
        "cost_source": last["cost_source"], "last_cost_usd": last.get("total_cost_usd")}))


#: Stage 5: the unattended agent-mode host over ACP, `cap-evolve run --agent-driver <row>`.
HOST_CASES = {
    "host-acp-opencode": ("acp-opencode", {"optimizer_price_in": 0, "optimizer_price_out": 0}),
    "host-acp-claude": ("acp-claude", {}),
}


@pytest.mark.parametrize("case_id", list(HOST_CASES))
def test_real_acp_agent_hosts_agent_optimize_on_toy_calc(tmp_path, case_id):
    row, keys = HOST_CASES[case_id]
    case = _agent(row)
    if shutil.which(case["binary"]) is None:
        pytest.skip(f"{case['binary']} not on PATH")
    if row == "acp-opencode" and not (case.get("config") and os.path.exists(case["config"])
                                      and os.environ.get("GLM_KEY")):
        pytest.skip("set CAPEVOLVE_ACP_GLM_CONFIG (an OPENCODE_CONFIG file) and GLM_KEY")
    proj = make_toy_project(tmp_path, algorithm_skill="agent-optimize", orchestration_mode="agent",
                            optimizer_skill=row, optimizer_model=case["model"], max_iterations=2,
                            num_trials=1, optimizer_max_turns=60, **keys)
    env = toy_env(CAPEVOLVE_HOST_TIMEOUT=1800, **case["env"])
    for k in _SESSION_VARS:
        env.pop(k, None)
    t0 = time.time()
    run = run_toy(proj, env, extra_args=("--agent-driver", row), timeout=2400)
    seconds = round(time.time() - t0, 1)
    keep = os.environ.get("CAPEVOLVE_REAL_ACP_ARTIFACTS")
    if keep:
        dest = os.path.join(keep, f"{case_id}-{int(t0)}")
        shutil.copytree(tmp_path, dest, symlinks=True, dirs_exist_ok=True)
        with open(os.path.join(dest, "run.stdout"), "w", encoding="utf-8") as f:
            f.write(run.stdout)
        with open(os.path.join(dest, "run.stderr"), "w", encoding="utf-8") as f:
            f.write(run.stderr)
    assert run.returncode == 0, run.stderr[-4000:]
    out = json.loads(run.stdout[run.stdout.index("{"):])
    assert out["agent"] == row and out.get("stop_reason")
    assert out["sealed"] is True, out
    if keys.get("optimizer_price_in") == 0:
        assert out["usd"] == 0.0
    transcript = run.run_dir / "host" / "transcript.jsonl"
    lines = transcript_lines(transcript)
    assert lines and lines[-1]["type"] == "result" and lines[-1]["acp"] is True
    host_ev = [e for e in run.events() if e.get("kind") == "host"]
    assert host_ev, "no host event"
    tools = [((ln.get("params") or {}).get("update") or {}) for ln in lines]
    titles = [str(u.get("title")) for u in tools if u.get("sessionUpdate") == "tool_call"]
    spent = run.json("state.json")["spent"]
    final = run.json("final.json") or {}
    print("\nREAL-ACP-HOST " + json.dumps({
        "case": case_id, "row": row, "model": case["model"], "seconds": seconds,
        "stop_reason": out.get("stop_reason"), "num_turns": out.get("num_turns"),
        "usd": out.get("usd"), "seal": out.get("seal"), "rounds_booked": spent.get("iterations"),
        "incomplete": (out.get("incomplete") or "")[:160],
        "test_reward": (final.get("test") or {}).get("reward"),
        "subagent_tools": sorted({t for t in titles if t.lower().startswith(("task", "agent"))}),
        "permission_denials": len(host_ev[-1].get("permission_denials") or [])}))
