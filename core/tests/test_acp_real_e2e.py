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


def _case(row: str) -> dict:
    if row == "acp-claude":
        return {"binary": "claude-agent-acp", "model": "aws/claude-sonnet-5-5",
                "env": {}, "source": "acp_usage_update", "keys": {}}
    cfg = os.environ.get("CAPEVOLVE_ACP_GLM_CONFIG", "")
    return {"binary": "opencode",
            "model": os.environ.get("CAPEVOLVE_ACP_GLM_MODEL", "rits/rits/zai-org/glm-5-3"),
            "env": {"OPENCODE_CONFIG": cfg}, "source": "none", "keys": {}, "config": cfg}


@pytest.mark.parametrize("row", ["acp-claude", "acp-opencode"])
def test_real_acp_agent_drives_hill_climb_on_toy_calc(tmp_path, row):
    case = _case(row)
    if shutil.which(case["binary"]) is None:
        pytest.skip(f"{case['binary']} not on PATH")
    if row == "acp-opencode" and not (case.get("config") and os.path.exists(case["config"])
                                      and os.environ.get("GLM_KEY")):
        pytest.skip("set CAPEVOLVE_ACP_GLM_CONFIG (an OPENCODE_CONFIG file) and GLM_KEY")
    proj = make_toy_project(tmp_path, algorithm_skill="hill-climb",
                            orchestration_mode="deterministic", optimizer_skill=row,
                            optimizer_model=case["model"], max_iterations=2, num_trials=1,
                            **case["keys"])
    transcript = tmp_path / "optimizer.transcript.jsonl"
    env = toy_env(CAPEVOLVE_OPTIMIZER_TRANSCRIPT=transcript, **case["env"])
    for k in _SESSION_VARS:
        env.pop(k, None)
    t0 = time.time()
    run = run_toy(proj, env, timeout=1800)
    seconds = round(time.time() - t0, 1)
    keep = os.environ.get("CAPEVOLVE_REAL_ACP_ARTIFACTS")
    if keep:                                   # keep the evidence past pytest's tmp cleanup
        dest = os.path.join(keep, f"{row}-{int(t0)}")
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
    assert last["cost_source"] == case["source"], last
    spent = run.json("state.json")["spent"]
    improved = final["best_id"] != final["baseline_id"]
    print("\nREAL-ACP " + json.dumps({
        "row": row, "agent": init.get("agent"), "model": case["model"], "seconds": seconds,
        "optimizer_usd": spent.get("optimizer_usd"), "optimizer_tokens": spent.get("optimizer_tokens"),
        "iterations": spent.get("iterations"), "best_val": spent.get("best_val"),
        "test_reward": final["test"].get("reward"), "improved": improved,
        "last_stop": {k: last.get(k) for k in ("subtype", "stop_reason", "num_turns",
                                               "terminal_reason")},
        "cost_source": last["cost_source"]}))
