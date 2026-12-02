"""The benchmark CI's optimizer row (docs/acp-agent.md Stage 6), driven through the real
``run_suite.sh`` in dry mode (the appworld leg's stub: every ``cap_evolve.cli`` call is recorded,
nothing reaches a model).

The default row (claude-code) is pinned byte-for-byte by test_benchmarks_appworld_leg.py's spec
test. These cases cover the ACP rows: the rendered spec, the provider wiring (no Anthropic
Messages proxy, an OPENCODE_CONFIG with no secret in it for acp-opencode), and the RITS zero price.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_benchmarks_appworld_leg import _run_suite, _work_folder_lock  # noqa: E402


def _spec(work: Path) -> str:
    return (work / ".capevolve/project/capevolve.yaml").read_text()


def test_acp_opencode_on_rits_needs_no_claude_component(tmp_path):
    with _work_folder_lock():
        proc, work = _run_suite(tmp_path, OPTIMIZER_SKILL="acp-opencode", OPTIMIZER_MODEL="glm-5-3")
        spec = _spec(work)
        calls = (tmp_path / "calls").read_text().splitlines()
    assert [c.split()[2] for c in calls] == ["check", "run"], proc.stderr[-2000:]
    assert "optimizer_skill:    acp-opencode" in spec
    assert "optimizer_model:    capevolve/rits/zai-org/glm-5-3" in spec
    assert "optimizer_price_in:     0" in spec and "optimizer_price_out:    0" in spec
    assert "rits-messages-proxy" not in proc.stderr and "start_rits_messages_proxy" not in proc.stderr
    cfg_path = tmp_path / "out" / "optimizer" / "opencode.json"
    cfg = json.loads(cfg_path.read_text())
    provider = cfg["provider"]["capevolve"]
    assert provider["options"]["baseURL"] == "http://lite-rits.invalid:4000"
    assert provider["options"]["apiKey"] == "{env:CAPEVOLVE_OPENCODE_KEY}"
    assert cfg["model"] == "capevolve/rits/zai-org/glm-5-3"
    assert "rits-secret-key" not in cfg_path.read_text()
    assert "rits-secret-key" not in spec
    assert ">>> optimizer row: acp-opencode (opencode family" in proc.stderr


def test_acp_claude_on_a_gateway_renders_its_row_and_no_price(tmp_path):
    with _work_folder_lock():
        proc, work = _run_suite(tmp_path, OPTIMIZER_SKILL="acp-claude")
        spec = _spec(work)
    assert "optimizer_skill:    acp-claude" in spec
    assert "optimizer_model:    claude-opus-4-8" in spec           # the ibm-ete wire id
    assert "optimizer_price_in" not in spec                         # it reports real cost
    assert ">>> optimizer row: acp-claude (claude family" in proc.stderr
