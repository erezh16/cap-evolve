"""Contract: run-optimizer resolves the registry, the mock row is offline and
applies a real edit, and command-building drops an empty ``--model`` group.

Reports "CLI present: yes/no" per optimizer (mock is always present because it
runs a shipped python helper, not a network CLI) rather than passing
unconditionally.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import _bootstrap  # noqa: F401

from cap_evolve.skillcheck import Checker, import_run


def main() -> int:
    c = Checker("run-optimizer")
    run = import_run()
    c.require_main(run)

    reg = run.load_registry()
    c.check("mock" in reg, "registry missing the offline `mock` row",
            note=f"registry rows: {sorted(reg)}")
    c.check(str(reg.get("mock", {}).get("offline", "")).lower() == "true",
            "mock row must be offline:true (zero-API)")

    # build_command drops `-m {model}` when no model is set, keeps it when set.
    cc = reg.get("claude-code", {}).get("command_template", "")
    no_model = run.build_command(cc, workdir="/w", prompt="/p", prompt_text="hi",
                                 model=None, self_dir="/s")
    with_model = run.build_command(cc, workdir="/w", prompt="/p", prompt_text="hi",
                                   model="m1", self_dir="/s")
    c.check("--model" not in no_model and "{model}" not in " ".join(no_model),
            f"empty model group not dropped: {no_model}")
    c.check("--model" in with_model and "m1" in with_model,
            f"model not injected when set: {with_model}")

    # mock actually edits a file in place (offline), proving the loop can run with no API.
    mock_apply = __import__("_mock_apply")
    with tempfile.TemporaryDirectory() as d:
        wd = Path(d)
        (wd / "prompt.txt").write_text("hello", encoding="utf-8")
        a1 = mock_apply.apply_edits(wd, [{"file": "prompt.txt", "op": "ensure_contains", "text": " world"}])
        a2 = mock_apply.apply_edits(wd, [{"file": "prompt.txt", "op": "ensure_contains", "text": " world"}])
        c.check((wd / "prompt.txt").read_text() == "hello world", "mock edit wrong result")
        c.check(a1[0]["changed"] and not a2[0]["changed"],
                "mock ensure_contains not idempotent", note="mock offline editor is deterministic")

    # acp-mock: the offline ACP row exists, and a round trip over the protocol edits a temp
    # workdir and books the cost the mock reported through usage_update.
    c.check("acp-mock" in reg, "registry missing the offline `acp-mock` row")
    acp_mock = reg.get("acp-mock", {})
    c.check(str(acp_mock.get("offline", "")).lower() == "true"
            and str(acp_mock.get("transport", "")) == "acp",
            "acp-mock row must be transport: acp and offline: true (zero-API)")
    with tempfile.TemporaryDirectory() as d:
        wd = Path(d) / "wd"
        wd.mkdir()
        (wd / "prompt.txt").write_text("hello", encoding="utf-8")
        (wd / "mock_script.json").write_text(json.dumps({"edits": [
            {"file": "prompt.txt", "op": "ensure_contains", "text": " world"}]}), encoding="utf-8")
        (wd / "INSTRUCTIONS.md").write_text("edit", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k != "CAPEVOLVE_MOCK_SCRIPT"}
        proc = subprocess.run([sys.executable, str(Path(run.__file__).resolve()), "--name",
                               "acp-mock", "--workdir", str(wd), "--prompt",
                               str(wd / "INSTRUCTIONS.md")],
                              capture_output=True, text=True, env=env, timeout=60)
        try:
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            payload = {}
        c.check(proc.returncode == 0 and (wd / "prompt.txt").read_text() == "hello world",
                f"acp-mock round trip did not edit the workdir (rc={proc.returncode}): "
                f"{proc.stdout[-300:]} {proc.stderr[-300:]}")
        c.check((payload.get("cost") or {}).get("source") == "acp_usage_update",
                f"acp-mock cost.source should be acp_usage_update: {payload.get('cost')}",
                note="acp-mock round trip over ACP edits in place and books usage_update cost")

    # CLI-present report (informational, never fails — mock is the offline guarantee).
    # ACP rows are checked by the first token of their expanded acp_command.
    present = {}
    for name, row in reg.items():
        if str(row.get("offline", "")).lower() == "true":
            present[name] = True
            continue
        key = "acp_command" if str(row.get("transport", "")) == "acp" else "command_template"
        tmpl = run.build_command(row.get(key, ""), workdir="/w", prompt="/p",
                                 prompt_text="x", model=None, self_dir="/s")
        present[name] = bool(tmpl) and shutil.which(tmpl[0]) is not None
    c.note("CLI present: " + ", ".join(f"{k}={'yes' if v else 'no'}" for k, v in present.items()))

    return c.emit()


if __name__ == "__main__":
    sys.exit(main())
