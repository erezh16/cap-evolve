"""meter.py on an ACP host session (docs/acp-agent.md D9): per-checkpoint tokens and USD come
from the host's own ACP transcript (usage_update cost deltas, prompt-response usage), never
from ``usage_update.used`` and never from Claude Code's ``~/.claude`` session logs."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "skills" / "algorithms" / "agent-optimize" / "scripts"))
import meter  # noqa: E402

SID = "acp-session-1"


def _upd(t, update):
    return {"dir": "in", "t": t, "jsonrpc": "2.0", "method": "session/update",
            "params": {"sessionId": SID, "update": update}}


def _write(run_dir: Path, lines: list[dict]) -> None:
    (run_dir / "host").mkdir(parents=True, exist_ok=True)
    (run_dir / "host" / "transcript.jsonl").write_text(
        "\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")


def _event(run_dir: Path, **ev) -> None:
    with (run_dir / "events.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(ev) + "\n")


def test_acp_checkpoints_meter_cost_deltas_and_never_read_claude_logs(tmp_path, monkeypatch):
    run_dir = tmp_path / "run"
    # A decoy Claude Code session log under the same session id: must NOT be read.
    claude = tmp_path / "claude"
    (claude / "projects" / "x").mkdir(parents=True)
    (claude / "projects" / "x" / f"{SID}.jsonl").write_text(json.dumps(
        {"type": "assistant", "timestamp": "2026-01-01T00:00:00Z",
         "message": {"id": "m", "usage": {"input_tokens": 999_999, "output_tokens": 1}}}) + "\n")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude))
    lines = [{"dir": "out", "t": 99.0, "jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
             {"type": "system", "subtype": "init", "session_id": SID, "acp": True,
              "agent": {"name": "a", "version": "1"}, "t": 100.0},
             _upd(110, {"sessionUpdate": "usage_update", "used": 50_000, "size": 200_000,
                        "cost": {"amount": 0.40, "currency": "USD"}})]
    _write(run_dir, lines)

    c1 = meter.checkpoint(run_dir, 120.0)
    assert c1["meter"]["session"] == SID
    assert c1["meter"]["units"] == pytest.approx(0.40)       # cumulative USD, not 'used'
    assert c1["tokens"] == 0                                 # no turn has ended yet
    assert c1["seconds"] == pytest.approx(20.0)              # since the init line
    _event(run_dir, kind="accept", candidate="c1", opt_meter=c1["meter"])

    lines += [_upd(130, {"sessionUpdate": "usage_update", "used": 90_000, "size": 200_000,
                         "cost": {"amount": 1.00, "currency": "USD"}}),
              {"dir": "in", "t": 140, "jsonrpc": "2.0", "id": 3,
               "result": {"stopReason": "end_turn",
                          "usage": {"inputTokens": 10, "outputTokens": 5, "totalTokens": 1500}}}]
    _write(run_dir, lines)
    c2 = meter.checkpoint(run_dir, 150.0)
    assert c2["tokens"] == 1500                              # prompt-response usage only
    assert c2["meter"]["units"] == pytest.approx(1.00)
    _event(run_dir, kind="reject", candidate="c2", opt_meter=c2["meter"])

    split = meter.attribute_usd(run_dir, 1.20)
    assert split["by_candidate"] == {"c1": pytest.approx(0.48), "c2": pytest.approx(0.72)}
    assert split["residual_usd"] == pytest.approx(0.0)


def test_an_acp_session_without_running_cost_leaves_the_total_as_residual(tmp_path):
    """opencode reports no cost; claude-agent-acp reports it only when the turn ends. Either
    way no checkpoint saw a USD figure, so nothing is attributed and nothing is invented."""
    run_dir = tmp_path / "run"
    _write(run_dir, [{"type": "system", "subtype": "init", "session_id": SID, "acp": True, "t": 1.0},
                     _upd(5, {"sessionUpdate": "usage_update", "used": 7, "size": 9})])
    c = meter.checkpoint(run_dir, 10.0)
    assert c["meter"]["units"] == 0.0 and c["tokens"] == 0
    _event(run_dir, kind="accept", candidate="c1", opt_meter=c["meter"])
    assert meter.attribute_usd(run_dir, 2.0) is None


def test_a_claude_code_transcript_still_uses_the_session_log_path(tmp_path, monkeypatch):
    run_dir = tmp_path / "run"
    (run_dir / "host").mkdir(parents=True)
    (run_dir / "host" / "transcript.jsonl").write_text(json.dumps(
        {"type": "system", "subtype": "init", "session_id": "cc-1"}) + "\n")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "nothing"))
    assert meter.usage(run_dir) is None       # no ~/.claude log for it: unmetered, as before
