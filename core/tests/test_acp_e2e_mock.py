"""Zero-API end to end: ``cap-evolve run`` on toy-calc with the ``acp-mock`` optimizer.

The whole deterministic pipeline (check, baseline, hill-climb, gate, finalize/seal) runs with
the optimizer reached over ACP: cli.py → harness → run-optimizer → the ACP mock agent. Asserts
the plumbing (§7.2), not the search: the loop ran, the candidate was edited, the cost the agent
reported over the protocol was booked, the transcript ends with the result line, and the run
sealed.
"""

from __future__ import annotations

from _toy_project import EXAMPLE, make_toy_project, run_toy, toy_env, transcript_lines


def test_cap_evolve_run_through_acp_mock(tmp_path):
    proj = make_toy_project(tmp_path, algorithm_skill="hill-climb",
                            orchestration_mode="deterministic", optimizer_skill="acp-mock",
                            max_iterations=2, num_trials=1)
    transcript = tmp_path / "optimizer.transcript.jsonl"
    run = run_toy(proj, toy_env(mock_script=EXAMPLE / "mock_script.json",
                                CAPEVOLVE_OPTIMIZER_TRANSCRIPT=transcript), timeout=300)
    assert run.returncode == 0, run.stderr[-3000:]

    kinds = {e.get("kind") for e in run.events()}
    assert "step" in kinds and "finalize" in kinds
    final = run.json("final.json")
    assert final and "test" in final                         # sealed
    assert final["best_id"] != final["baseline_id"]           # the ACP edit was accepted
    assert final["test"]["reward"] == 1.0
    cand = run.run_dir / "candidates" / final["best_id"] / "prompt.txt"
    assert "[CALC]" in cand.read_text(encoding="utf-8")

    spent = run.json("state.json")["spent"]
    assert spent["optimizer_usd"] > 0                         # booked from usage_update

    lines = transcript_lines(transcript)
    assert lines and lines[0].get("dir") in ("in", "out")
    last = lines[-1]
    assert last["type"] == "result" and last["acp"] is True
    assert last["cost_source"] == "acp_usage_update" and last["subtype"]


def test_cap_evolve_run_agent_driver_acp_mock_hosts_and_seals(tmp_path):
    """Zero-API hosted agent mode over ACP: `cap-evolve run --agent-driver acp-mock`.

    The mock agent applies its edit but drives no loop (it books no rounds), so host.py must seal
    the run itself, report the unspent rounds as incomplete, and still exit 0."""
    import json
    proj = make_toy_project(tmp_path, algorithm_skill="agent-optimize", orchestration_mode="agent",
                            optimizer_skill="acp-mock", max_iterations=2, num_trials=1)
    run = run_toy(proj, toy_env(mock_script=EXAMPLE / "mock_script.json"),
                  extra_args=("--agent-driver", "acp-mock"), timeout=600)
    assert run.returncode == 0, run.stderr[-3000:]
    out = json.loads(run.stdout[run.stdout.index("{"):])
    assert out["agent"] == "acp-mock"
    assert out["seal"] == "host" and out["sealed"] is True
    assert "booked 0 of 2 rounds" in str(out.get("incomplete"))
    assert (run.run_dir / "final.json").exists()
    host_ev = [e for e in run.events() if e.get("kind") == "host"]
    assert host_ev and host_ev[-1]["stop_reason"] == "success"
    assert host_ev[-1]["usd"] > 0                                  # the mock's usage_update cost
    lines = transcript_lines(run.run_dir / "host" / "transcript.jsonl")
    assert lines[-1]["type"] == "result" and lines[-1]["acp"] is True
