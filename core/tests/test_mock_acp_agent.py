"""The offline ACP mock agent on its own, driven by a minimal inline client.

Independent of ``cap_evolve.acp_client`` on purpose: if the client and the mock shared a bug
(say, both mis-framed a message), the client tests alone would still pass. Here a tiny,
synchronous client speaks raw JSON lines and checks the mock is deterministic: the same script
produces the same message sequence and the same edit, every time.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MOCK = REPO / "skills" / "optimizers" / "run-optimizer" / "scripts" / "_mock_acp_agent.py"


def _run_turn(wd: Path) -> tuple[list[dict], dict]:
    p = subprocess.Popen([sys.executable, str(MOCK)], cwd=wd, stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    msgs: list[dict] = []

    def send(o):
        p.stdin.write(json.dumps(o) + "\n")
        p.stdin.flush()

    def until_response(rid):
        for line in p.stdout:
            m = json.loads(line)
            msgs.append(m)
            if m.get("id") == rid and "method" not in m:
                return m
        raise AssertionError("mock exited before responding")

    try:
        send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": 1, "clientCapabilities": {}}})
        until_response(1)
        send({"jsonrpc": "2.0", "id": 2, "method": "session/new",
              "params": {"cwd": str(wd), "mcpServers": []}})
        sid = until_response(2)["result"]["sessionId"]
        send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
              "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "go"}]}})
        final = until_response(3)
    finally:
        p.stdin.close()
        p.wait(timeout=10)
    return msgs, final


def _shape(msgs: list[dict]) -> list:
    out = []
    for m in msgs:
        upd = (m.get("params") or {}).get("update") or {}
        out.append((m.get("method"), upd.get("sessionUpdate"), upd.get("toolCallId"),
                    upd.get("kind"), json.dumps(upd.get("cost"))))
    return out


def test_the_mock_is_deterministic_and_speaks_acp(tmp_path):
    shapes, finals = [], []
    for i in range(2):
        wd = tmp_path / f"wd{i}"
        wd.mkdir()
        (wd / "prompt.txt").write_text("hello", encoding="utf-8")
        (wd / "JOURNAL.md").write_text("<!-- cap-evolve:journal-append-below -->\n", encoding="utf-8")
        (wd / "mock_script.json").write_text(json.dumps({
            "cost": 0.5,
            "edits": [{"file": "prompt.txt", "op": "ensure_contains", "text": " [CALC]"}]}))
        msgs, final = _run_turn(wd)
        assert (wd / "prompt.txt").read_text() == "hello [CALC]"
        assert "Iteration (mock)" in (wd / "JOURNAL.md").read_text()
        shapes.append(_shape(msgs))
        finals.append(final)
    assert shapes[0] == shapes[1]
    assert finals[0] == finals[1]
    assert finals[0]["result"]["stopReason"] == "end_turn"
    kinds = [s[1] for s in shapes[0] if s[0] == "session/update"]
    assert kinds.count("tool_call") == 1 and kinds.count("tool_call_update") == 1
    assert "usage_update" in kinds and "agent_message_chunk" in kinds
    cost = next(s[4] for s in shapes[0] if s[1] == "usage_update")
    assert json.loads(cost) == {"amount": 0.5, "currency": "USD"}


def test_the_mock_without_a_script_edits_nothing(tmp_path):
    wd = tmp_path / "wd"
    wd.mkdir()
    (wd / "prompt.txt").write_text("hello", encoding="utf-8")
    _, final = _run_turn(wd)
    assert final["result"]["stopReason"] == "end_turn"
    assert (wd / "prompt.txt").read_text() == "hello"
