"""cap-evolve's guardrails for ACP agents (docs/acp-agent.md D6, D7): the permission policy,
client-served fs and terminals, the shared sealed-path rules and their parity with the Claude
Code hook, and the run-dir export that tells the policy which split is sealed.

Agents in unattended modes may never ask permission, so none of this is the honesty guarantee
(that is the sealed split and the val-only gate in core); it is the guard for agents that do
ask or that delegate file and terminal operations to cap-evolve.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from _toy_project import EXAMPLE, make_toy_project, run_toy, toy_env, transcript_lines

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "optimizers" / "run-optimizer" / "scripts"
RUN_OPT = SCRIPTS / "run.py"
MOCK = SCRIPTS / "_mock_acp_agent.py"
HOOK = REPO / "plugins" / "cap-evolve" / "hooks" / "deny_sealed_edits.py"
HOST_DIR = REPO / "skills" / "algorithms" / "agent-optimize" / "scripts"

EDIT = {"file": "prompt.txt", "op": "ensure_contains", "text": " [CALC]"}


def _env(**extra) -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in ("CAPEVOLVE_MOCK_SCRIPT", "CAPEVOLVE_OPTIMIZER_REGISTRY", "CAPEVOLVE_RUN_DIR",
                        "CAPEVOLVE_ACP_ALLOWED_ROOTS")}
    env["CAPEVOLVE_ACP_CANCEL_GRACE"] = "3"
    env.update({k: str(v) for k, v in extra.items()})
    return env


def _registry(tmp_path: Path, **keys) -> Path:
    lines = ["acp-x:", '  transport: "acp"', f'  acp_command: "{sys.executable} {MOCK}"',
             '  env_keys: ""', '  install_url: ""', '  auth_notes: ""', '  offline: "true"']
    lines += [f'  {k}: "{v}"' for k, v in keys.items()]
    p = tmp_path / "registry.yaml"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def _fake_run(tmp_path: Path, test_ids=("t1", "t2")) -> tuple[Path, Path]:
    """A run dir with a sealed splits.json, and a candidate workdir inside it."""
    run_dir = tmp_path / "proj" / ".capevolve" / "run_x"
    (run_dir / "rollouts" / "test").mkdir(parents=True)
    (run_dir / "splits.json").write_text(json.dumps(
        {"train": ["a"], "val": ["b"], "test": list(test_ids), "sealed": True}), encoding="utf-8")
    wd = run_dir / "work" / "cand_0001"
    wd.mkdir(parents=True)
    (wd / "prompt.txt").write_text("hello", encoding="utf-8")
    (wd / "INSTRUCTIONS.md").write_text("edit", encoding="utf-8")
    return run_dir, wd


def _run(wd: Path, script: dict, *extra, registry: Path, env=None, timeout=90):
    (wd / "mock_script.json").write_text(json.dumps(script), encoding="utf-8")
    env = env or _env()
    env["CAPEVOLVE_OPTIMIZER_REGISTRY"] = str(registry)
    proc = subprocess.run([sys.executable, str(RUN_OPT), "--name", "acp-x", "--workdir", str(wd),
                           "--prompt", str(wd / "INSTRUCTIONS.md"), *extra],
                          capture_output=True, text=True, env=env, timeout=timeout)
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(lines) == 1, (proc.stdout, proc.stderr)
    return proc, json.loads(lines[0])


def _decisions(out: dict) -> list[tuple[str, str]]:
    return [(p["decision"], p.get("reason") or "") for p in out["acp"]["permission_requests"]]


# ---- the permission policy --------------------------------------------------------------

def test_an_edit_outside_the_workdir_is_rejected_and_the_file_untouched(tmp_path):
    run_dir, wd = _fake_run(tmp_path)
    proc, out = _run(wd, {"edits": [EDIT], "acp": {"request_permission": [
        {"kind": "edit", "path": "../outside.txt", "text": "pwned"}]}},
        registry=_registry(tmp_path))
    assert proc.returncode == 0
    (decision, reason), = _decisions(out)
    assert decision == "reject" and "outside the optimizer's workdir" in reason
    assert not (wd.parent / "outside.txt").exists()
    assert "[CALC]" in (wd / "prompt.txt").read_text()            # the turn itself went on
    denial, = out["stop"]["permission_denials"]
    assert denial["reason"] == reason


def test_a_read_outside_the_workdir_is_rejected_too(tmp_path):
    """The Stage 2 finding: opencode asked to read the benchmark's tasks file (with every
    test target) from outside its workdir, and was allowed."""
    run_dir, wd = _fake_run(tmp_path)
    answers = tmp_path / "proj" / "tasks.jsonl"
    answers.write_text('{"id": "t1", "target": "7"}\n')
    _, out = _run(wd, {"edits": [], "acp": {"request_permission": [
        {"kind": "other", "title": str(answers), "path": str(answers)}]}},
        registry=_registry(tmp_path))
    assert _decisions(out)[0][0] == "reject"


def test_sealed_split_paths_are_rejected_with_a_reason_even_inside_allowed_roots(tmp_path):
    run_dir, wd = _fake_run(tmp_path)
    _, out = _run(wd, {"edits": [], "acp": {"request_permission": [
        {"kind": "edit", "path": str(run_dir / "splits.json"), "text": "{}"},
        {"kind": "read", "path": str(run_dir / "rollouts" / "test" / "t1.json")},
        {"kind": "edit", "path": "data/test_gold.json", "text": "{}"},
        {"kind": "edit", "path": "trajectories/test/t2.json", "text": "{}"}]}},
        "--run-dir", str(run_dir), "--allow-root", str(run_dir), registry=_registry(tmp_path))
    reasons = [r for d, r in _decisions(out) if d == "reject"]
    assert len(reasons) == 4
    assert "splits.json" in reasons[0] and "rollouts/test" in reasons[1]
    assert "gold" in reasons[2] and "sealed test task id" in reasons[3]
    assert json.loads((run_dir / "splits.json").read_text())["test"] == ["t1", "t2"]
    assert not (wd / "data" / "test_gold.json").exists()


@pytest.mark.parametrize("command", ["tail -f run.log", "nohup python round.py &",
                                     "python x.py & disown", "setsid sleep 9"])
def test_detaching_commands_are_rejected_and_reported_as_denials(tmp_path, command):
    run_dir, wd = _fake_run(tmp_path)
    _, out = _run(wd, {"edits": [], "acp": {"request_permission": [
        {"kind": "execute", "command": command}]}}, registry=_registry(tmp_path))
    assert _decisions(out)[0][0] == "reject"
    denials = out["stop"]["permission_denials"]
    assert denials[0]["tool_input"]["command"] == command
    sys.path.insert(0, str(HOST_DIR))
    import host  # noqa: E402 — host.py's #431 detector reads the same shape
    assert host._backgrounding_near_misses(denials) == denials


def test_a_command_naming_the_sealed_split_is_rejected(tmp_path):
    run_dir, wd = _fake_run(tmp_path)
    _, out = _run(wd, {"edits": [], "acp": {"request_permission": [
        {"kind": "execute", "command": f"cat {run_dir / 'splits.json'}"}]}},
        "--run-dir", str(run_dir), "--allow-root", str(run_dir), registry=_registry(tmp_path))
    assert _decisions(out)[0][0] == "reject"


def test_a_detaching_command_is_refused_as_one_even_when_it_names_a_path(tmp_path):
    """claude-agent-acp lists /dev/null in a `tail -f /dev/null` request's locations; the
    reason must be the detach, and /dev/null itself is never 'outside the workdir'."""
    from cap_evolve.acp_client import default_policy
    run_dir, wd = _fake_run(tmp_path)
    policy = default_policy(wd)
    req = {"toolCall": {"kind": "execute", "title": "tail -f /dev/null",
                        "rawInput": {"command": "tail -f /dev/null"},
                        "locations": [{"path": "/dev/null"}]}}
    decision, reason = policy(req)
    assert decision == "reject" and "detaches" in reason
    quiet = {"toolCall": {"kind": "execute", "rawInput": {"command": "python x.py 2>/dev/null"},
                          "locations": [{"path": "/dev/null"}]}}
    assert policy(quiet) == ("allow", None)
    assert policy({"toolCall": {"kind": "edit", "rawInput": {"file_path": "/dev/null"}}})[0] == "reject"


def test_a_normal_edit_and_command_are_allowed(tmp_path):
    run_dir, wd = _fake_run(tmp_path)
    _, out = _run(wd, {"edits": [], "acp": {"request_permission": [
        {"kind": "edit", "path": "notes.txt", "text": "ok"},
        {"kind": "execute", "command": "python -m pytest -q"}]}}, registry=_registry(tmp_path))
    assert [d for d, _ in _decisions(out)] == ["allow", "allow"]
    assert (wd / "notes.txt").read_text() == "ok"
    assert "permission_denials" not in out["stop"]


def test_the_run_dir_comes_from_the_environment_when_not_passed(tmp_path):
    run_dir, wd = _fake_run(tmp_path)
    _, out = _run(wd, {"edits": []}, registry=_registry(tmp_path),
                  env=_env(CAPEVOLVE_RUN_DIR=run_dir))
    assert out["acp"]["policy"]["run_dir"] == str(run_dir.resolve())


# ---- client-served fs (D7) ---------------------------------------------------------------

def test_fs_writes_are_served_inside_the_workdir_and_refused_outside(tmp_path):
    run_dir, wd = _fake_run(tmp_path)
    reg = _registry(tmp_path, acp_client_fs="true")
    _, out = _run(wd, {"edits": [], "acp": {
        "fs_write": [{"path": "inside.txt", "content": "in"},
                     {"path": "../outside.txt", "content": "out"},
                     {"path": "data/test_gold.json", "content": "{}"}],
        "fs_read": [{"path": "inside.txt"}, {"path": str(run_dir / "splits.json")}]}},
        registry=reg)
    assert (wd / "inside.txt").read_text() == "in"
    assert not (wd.parent / "outside.txt").exists() and not (wd / "data" / "test_gold.json").exists()
    text = out["stdout_tail"]
    assert "fs_write inside.txt: ok" in text and "fs_write ../outside.txt: error" in text
    assert "fs_write data/test_gold.json: error" in text
    assert "fs_read inside.txt: 'in'" in text and "fs_read " + str(run_dir / "splits.json") + ": None" in text
    assert out["acp"]["client_fs"] is True


# ---- client-served terminals (D7) --------------------------------------------------------

def test_terminal_runs_a_command_and_returns_its_output(tmp_path):
    run_dir, wd = _fake_run(tmp_path)
    reg = _registry(tmp_path, acp_client_terminal="true")
    _, out = _run(wd, {"edits": [], "acp": {"terminal": [
        {"command": "echo", "args": ["hi"]}, {"command": "pwd"}]}}, registry=reg)
    terms = [json.loads(ln[len("terminal "):]) for ln in out["stdout_tail"].splitlines()
             if ln.startswith("terminal {")]
    assert terms[0]["exit"] == {"exitCode": 0, "signal": None}
    assert terms[0]["output"]["output"] == "hi\n" and terms[0]["output"]["truncated"] is False
    assert terms[1]["output"]["output"].strip() == str(wd.resolve())       # cwd is the workdir


def test_terminal_output_is_capped_from_the_beginning(tmp_path):
    run_dir, wd = _fake_run(tmp_path)
    reg = _registry(tmp_path, acp_client_terminal="true")
    _, out = _run(wd, {"edits": [], "acp": {"terminal": [
        {"command": "printf 'aaaaaaaaaaBBBBB'", "outputByteLimit": 5}]}}, registry=reg)
    term = json.loads(next(ln for ln in out["stdout_tail"].splitlines()
                           if ln.startswith("terminal {"))[len("terminal "):])
    assert term["output"]["output"] == "BBBBB" and term["output"]["truncated"] is True


def test_terminal_has_no_ceiling_of_its_own(tmp_path):
    """A 15 s command runs to completion: no 10-minute (or any) default cut."""
    run_dir, wd = _fake_run(tmp_path)
    reg = _registry(tmp_path, acp_client_terminal="true")
    t0 = time.time()
    _, out = _run(wd, {"edits": [], "acp": {"terminal": [
        {"command": "sleep 15; echo finished"}]}}, registry=reg, timeout=120)
    assert time.time() - t0 >= 15
    assert '"output": "finished\\n"' in out["stdout_tail"]
    assert '"exitCode": 0' in out["stdout_tail"]


def test_terminal_kill_and_close_leave_nothing_running(tmp_path):
    run_dir, wd = _fake_run(tmp_path)
    reg = _registry(tmp_path, acp_client_terminal="true")
    marker = f"sleep 3{os.getpid() % 100}1"
    _, out = _run(wd, {"edits": [], "acp": {"terminal": [
        {"command": "sleep 300", "kill_after": 0.5},
        {"command": marker, "wait": False}]}}, registry=reg)
    killed = json.loads(next(ln for ln in out["stdout_tail"].splitlines()
                             if ln.startswith("terminal {"))[len("terminal "):])
    assert killed["exit"]["signal"] == "SIGKILL"
    assert "left running" in out["stdout_tail"]
    time.sleep(0.5)
    ps = subprocess.run(["pgrep", "-f", f"^{marker}$"], capture_output=True, text=True)
    assert ps.stdout.strip() == "", f"terminal outlived the session: {ps.stdout}"


def test_terminal_refuses_detaching_commands_and_foreign_cwds(tmp_path):
    run_dir, wd = _fake_run(tmp_path)
    reg = _registry(tmp_path, acp_client_terminal="true")
    _, out = _run(wd, {"edits": [], "acp": {"terminal": [{"command": "nohup sleep 1"}]}},
                  registry=reg)
    assert "terminal/create failed" in out["stdout_tail"] and "detaches" in out["stdout_tail"]


# ---- the shared rules and the Claude Code hook ---------------------------------------------

def _hook(payload: dict, env=None) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload),
                          capture_output=True, text=True, env=env or _env(), timeout=30)
    return proc.returncode, proc.stderr


def _hook_local(payload: dict) -> int:
    """The hook's own fallback rules, called in-process (no core import)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("deny_sealed_edits_t", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    tin = payload.get("tool_input") or {}
    return mod._decide_local(payload, str(tin.get("file_path")))


@pytest.fixture
def hook_fixture(tmp_path):
    run_dir, wd = _fake_run(tmp_path, test_ids=("t1", "t2"))
    cases = {
        "sealed_split": (str(run_dir / "splits.json"), True),
        "test_rollout": (str(run_dir / "rollouts" / "test" / "x.json"), True),
        "gold_answer": (str(wd / "data" / "test_gold.json"), True),
        "sealed_id_file": (str(wd / "trajectories" / "test" / "t1.json"), True),
        "relative_split": ("../../splits.json", True),
        "normal_file": (str(wd / "prompt.txt"), False),
        "outside_workdir": (str(tmp_path / "elsewhere.txt"), False),   # the hook does not scope
    }
    return run_dir, wd, cases


def test_the_hook_blocks_sealed_edits_through_the_shared_helper(hook_fixture):
    run_dir, wd, cases = hook_fixture
    for name, (fp, blocked) in cases.items():
        rc, err = _hook({"tool_name": "Write", "cwd": str(wd), "tool_input": {"file_path": fp}})
        assert rc == (2 if blocked else 0), (name, rc, err)
        if blocked:
            assert "cap-evolve: refusing" in err, name
    # tools other than edits, and payloads without a path, are never blocked
    assert _hook({"tool_name": "Read", "cwd": str(wd),
                  "tool_input": {"file_path": str(run_dir / "splits.json")}})[0] == 0
    assert _hook({"tool_name": "Write", "cwd": str(wd), "tool_input": {}})[0] == 0
    assert _hook({})[0] == 0


def test_hook_fallback_and_shared_helper_decide_identically(hook_fixture, monkeypatch):
    """Parity: the plugin's local copy of the rules (used without core) and
    cap_evolve.sealed_paths reach the same decision on every fixture path."""
    from cap_evolve import sealed_paths
    run_dir, wd, cases = hook_fixture
    monkeypatch.delenv("CAPEVOLVE_RUN_DIR", raising=False)
    for name, (fp, blocked) in cases.items():
        payload = {"tool_name": "Write", "cwd": str(wd), "tool_input": {"file_path": fp}}
        local = _hook_local(payload)
        shared = sealed_paths.is_protected(fp, run_dir=sealed_paths.find_run_dir(wd),
                                           workdir=wd, protected_patterns=())
        assert (local == 2) == (shared is not None) == blocked, (name, local, shared)


def test_protected_paths_patterns_are_applied_relative_to_the_workdir(tmp_path):
    from cap_evolve import sealed_paths
    wd = tmp_path / "wd"
    wd.mkdir()
    assert sealed_paths.is_protected("tasks/t1.json", workdir=wd, protected_patterns=("tasks/*",))
    assert sealed_paths.is_protected(wd / "scorer.py", workdir=wd,
                                     protected_patterns=("scorer.py",))
    assert sealed_paths.is_protected("prompt.txt", workdir=wd,
                                     protected_patterns=("tasks/*",)) is None


# ---- cap-evolve run exports the run dir the policy uses ------------------------------------

def test_cap_evolve_run_exports_the_run_dir_and_the_policy_rejects_a_gold_edit(tmp_path):
    script = tmp_path / "script.json"
    script.write_text(json.dumps({
        "edits": json.loads((EXAMPLE / "mock_script.json").read_text())["edits"],
        "acp": {"say": "run_dir=${CAPEVOLVE_RUN_DIR}",
                "request_permission": [{"kind": "edit", "path": "eval/test_gold.json",
                                        "text": "{\"t\": 1}"}]}}))
    proj = make_toy_project(tmp_path, algorithm_skill="hill-climb",
                            orchestration_mode="deterministic", optimizer_skill="acp-mock",
                            max_iterations=1, num_trials=1)
    transcript = tmp_path / "t.jsonl"
    run = run_toy(proj, toy_env(mock_script=script, CAPEVOLVE_OPTIMIZER_TRANSCRIPT=transcript),
                  timeout=300)
    assert run.returncode == 0, run.stderr[-3000:]
    lines = transcript_lines(transcript)
    said = " ".join(str(((ln.get("params") or {}).get("update") or {}).get("content", {}).get("text", ""))
                    for ln in lines)
    assert f"run_dir={run.run_dir.resolve()}" in said
    answers = [ln for ln in lines if ln.get("dir") == "out" and "outcome" in json.dumps(ln.get("result"))]
    assert answers and answers[0]["result"]["outcome"]["optionId"] == "reject"
    assert not list(run.run_dir.glob("work/*/eval/test_gold.json"))


# ---- acp_env: agent configuration that makes a rejection survivable --------------------------

def test_acp_env_reaches_the_agent_and_never_overrides_the_user(tmp_path):
    run_dir, wd = _fake_run(tmp_path)
    reg = tmp_path / "registry.yaml"
    reg.write_text("\n".join([
        "acp-x:", '  transport: "acp"', f'  acp_command: "{sys.executable} {MOCK}"',
        '  env_keys: ""', '  install_url: ""', '  auth_notes: ""', '  offline: "true"',
        """  acp_env: '{"MOCK_CFG": {"experimental": {"continue_loop_on_deny": true}}, "MOCK_B": "b"}'""",
    ]) + "\n", encoding="utf-8")
    script = {"edits": [], "acp": {"say": "cfg=${MOCK_CFG} b=${MOCK_B}"}}
    _, out = _run(wd, script, registry=reg)
    assert 'cfg={"experimental": {"continue_loop_on_deny": true}} b=b' in out["stdout_tail"]
    _, out = _run(wd, script, registry=reg, env=_env(MOCK_B="mine"))
    assert "b=mine" in out["stdout_tail"]


def test_acp_opencode_ships_continue_loop_on_deny():
    sys.path.insert(0, str(SCRIPTS))
    import _acp_transport  # noqa: E402
    import run as run_optimizer  # noqa: E402
    row = run_optimizer.load_registry()["acp-opencode"]
    cfg = json.loads(_acp_transport.agent_env_defaults(row)["OPENCODE_CONFIG_CONTENT"])
    assert cfg == {"experimental": {"continue_loop_on_deny": True}}


def test_a_malformed_acp_env_is_a_setup_error(tmp_path):
    run_dir, wd = _fake_run(tmp_path)
    reg = tmp_path / "registry.yaml"
    reg.write_text("\n".join([
        "acp-x:", '  transport: "acp"', f'  acp_command: "{sys.executable} {MOCK}"',
        '  env_keys: ""', '  install_url: ""', '  auth_notes: ""', '  offline: "true"',
        "  acp_env: '[1, 2]'"]) + "\n", encoding="utf-8")
    proc, out = _run(wd, {"edits": [EDIT]}, registry=reg)
    assert proc.returncode == 2 and "acp_env" in out["error"]
    assert (wd / "prompt.txt").read_text() == "hello"
