"""The harness consumes ACP optimizer results unchanged (D2): cost parsing, the OptimizerFn,
native skill staging for the ACP rows, and ``cap-evolve doctor``'s binary check."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CORE = REPO / "core"
EXAMPLE = REPO / "benchmarks" / "toy" / "examples" / "calc"
RUN_OPT = REPO / "skills" / "optimizers" / "run-optimizer" / "scripts" / "run.py"
sys.path.insert(0, str(CORE))


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("CAPEVOLVE_CORE", str(CORE))
    monkeypatch.setenv("CAPEVOLVE_TOY_DATA", str(EXAMPLE))
    monkeypatch.setenv("CAPEVOLVE_MOCK_SCRIPT", str(EXAMPLE / "mock_script.json"))
    monkeypatch.delenv("CAPEVOLVE_OPTIMIZER_REGISTRY", raising=False)


def _acp_cmd() -> list[str]:
    return [sys.executable, str(RUN_OPT), "--name", "acp-mock", "--json",
            "--workdir", "{workdir}", "--prompt", "{prompt}"]


def test_optimizer_from_command_books_acp_cost(tmp_path):
    from cap_evolve import harness
    wd = tmp_path / "wd"
    shutil.copytree(EXAMPLE / "capability", wd)
    fn = harness.optimizer_from_command(_acp_cmd())
    report = fn(wd, "Add the marker.")
    assert report["cost_usd"] == pytest.approx(0.0123)
    assert report["tokens"] == 1200
    assert "[CALC]" in (wd / "prompt.txt").read_text()


def test_parse_optimizer_cost_reads_the_acp_payload():
    from cap_evolve import harness
    payload = {"optimizer": "acp-x", "cli_present": True, "returncode": 0,
               "cost": {"total_cost_usd": 0.31, "tokens": 157409, "cache_read_tokens": 99423,
                        "cache_creation_tokens": 52602, "source": "acp_usage_update"},
               "stop": {"subtype": "success"}, "acp": {"tool_calls": 7}}
    assert harness._parse_optimizer_cost(json.dumps(payload)) == {
        "cost_usd": 0.31, "tokens": 157409}
    unknown = dict(payload, cost={"total_cost_usd": None, "tokens": None, "source": "none"})
    assert harness._parse_optimizer_cost(json.dumps(unknown)) is None


def test_a_failed_acp_step_still_carries_its_cost(tmp_path, monkeypatch):
    """returncode 1 (agent crash) raises in the harness, with the spend attached."""
    from cap_evolve import harness
    wd = tmp_path / "wd"
    wd.mkdir()
    (wd / "prompt.txt").write_text("x", encoding="utf-8")
    script = tmp_path / "script.json"
    script.write_text(json.dumps({"edits": [], "acp": {
        "tool_calls": 2, "cost_per_call": 0.2, "crash_after": 2}}))
    monkeypatch.setenv("CAPEVOLVE_MOCK_SCRIPT", str(script))
    fn = harness.optimizer_from_command(_acp_cmd())
    with pytest.raises(RuntimeError) as ei:
        fn(wd, "x")
    assert ei.value.cost == {"cost_usd": pytest.approx(0.2), "tokens": 0}


def _toy_adapter():
    import importlib.util
    spec = importlib.util.spec_from_file_location("toy_calc_adapter_acp", EXAMPLE / "adapter.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.Adapter()


@pytest.mark.parametrize("row, skills_dir, instructions", [
    ("acp-claude", ".claude/skills", "CLAUDE.md"),
    ("acp-opencode", ".opencode/skills", "AGENTS.md"),
])
def test_native_staging_for_acp_rows(tmp_path, row, skills_dir, instructions):
    """Skill staging keys off the row name's skills_dir/instructions_file, ACP or not."""
    if shutil.which("git") is None:
        pytest.skip("git not available")
    from cap_evolve import Budget, RunDir, harness
    adapter = _toy_adapter()
    seed = tmp_path / "seed"
    shutil.copytree(EXAMPLE / "capability", seed)
    run_dir = RunDir.create(tmp_path / ".capevolve", ts="acp",
                            budget=Budget(max_iterations=1, stall=3))
    harness.ensure_splits(adapter, run_dir, seed=0)
    base = harness.baseline(adapter, seed, run_dir=run_dir)
    harness.hill_climb_loop(
        adapter, run_dir=run_dir, optimizer=harness.optimizer_from_command(_acp_cmd()),
        current_val=base, focus="all", max_iterations=1,
        gate_kwargs={"mode": "significant", "k_se": 1.0}, algorithm="hill-climb",
        capabilities=["system-prompt"], optimizer_name=row)
    workdir = run_dir.root / "work" / "cand_0001"
    assert (workdir / skills_dir / "system-prompt" / "SKILL.md").exists()
    assert (workdir / skills_dir / "diagnose" / "SKILL.md").exists()
    text = (workdir / instructions).read_text(encoding="utf-8")
    assert "INSTRUCTIONS.md" in text and skills_dir in text
    assert (workdir / "guidance" / "optimizer" / f"{row}.md").exists()
    snap = run_dir.candidate_dir("cand_0001")
    assert not (snap / skills_dir.split("/")[0]).exists() and not (snap / instructions).exists()
    spent = json.loads((run_dir.root / "state.json").read_text())["spent"]
    assert spent["optimizer_usd"] == pytest.approx(0.0123)


def _doctor_project(tmp_path: Path, optimizer: str) -> Path:
    proj = tmp_path / ".capevolve" / "project"
    proj.mkdir(parents=True)
    (proj / "capevolve.yaml").write_text(
        "algorithm_skill: hill-climb\norchestration_mode: deterministic\n"
        f"optimizer_skill: {optimizer}\ncapability_path: seed_capability\n", encoding="utf-8")
    return proj


def test_doctor_fails_an_acp_row_whose_agent_binary_is_missing(tmp_path, monkeypatch):
    from cap_evolve.cli import _doctor_checks
    monkeypatch.setenv("CAPEVOLVE_SKILLS_DIR", str(REPO / "skills"))
    empty = tmp_path / "bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    rows = {r["name"]: r for r in _doctor_checks(_doctor_project(tmp_path, "acp-claude"))}
    opt = rows["optimizer"]
    assert opt["status"] == "fail" and "claude-agent-acp" in opt["detail"]
    assert "@agentclientprotocol/claude-agent-acp@0.113.0" in opt["fix"]


def test_doctor_accepts_the_offline_acp_mock(tmp_path, monkeypatch):
    from cap_evolve.cli import _doctor_checks
    monkeypatch.setenv("CAPEVOLVE_SKILLS_DIR", str(REPO / "skills"))
    rows = {r["name"]: r for r in _doctor_checks(_doctor_project(tmp_path, "acp-mock"))}
    assert rows["optimizer"]["status"] == "ok"


def test_doctor_handshakes_with_an_acp_agent(tmp_path, monkeypatch):
    from cap_evolve.cli import _doctor_checks
    monkeypatch.setenv("CAPEVOLVE_SKILLS_DIR", str(REPO / "skills"))
    rows = {r["name"]: r for r in _doctor_checks(_doctor_project(tmp_path, "acp-mock"))}
    hs = rows["acp-handshake"]
    assert hs["status"] == "ok"
    assert "cap-evolve-acp-mock 1.0.0" in hs["detail"] and "model=mock-model" in hs["detail"]


def test_doctor_fails_a_command_that_does_not_speak_acp(tmp_path, monkeypatch):
    """A binary that exists but never answers initialize: a fail row with a fix, in bounded time."""
    import time

    from cap_evolve.cli import _doctor_acp_handshake
    t0 = time.time()
    name, status, detail, fix = _doctor_acp_handshake(
        "acp-bogus", {"acp_command": "sleep 60"}, REPO / "skills", timeout=2.0)
    assert time.time() - t0 < 15
    assert (name, status) == ("acp-handshake", "fail")
    assert "no ACP handshake within 2s" in detail and "sleep 60" in fix
    name, status, detail, fix = _doctor_acp_handshake(
        "acp-bogus", {"acp_command": "false"}, REPO / "skills", timeout=2.0)
    assert status == "fail"
