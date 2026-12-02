"""The offline ``acp-mock`` optimizer: a deterministic, zero-API ACP *agent*.

``run-optimizer --name acp-mock`` launches this over stdio, exactly as it would launch a real
ACP agent (``claude-agent-acp``, ``opencode acp``). It speaks ACP v1 (JSON-RPC 2.0, one JSON
object per line), and on ``session/prompt`` applies the same JSON edit script the ``mock`` row
uses (``CAPEVOLVE_MOCK_SCRIPT`` or ``mock_script.json`` near the session cwd) through
``_mock_apply.apply_edits``, writing the same JOURNAL handover. It is the zero-API test vehicle
for the ACP transport.

Per edit it emits ``tool_call`` (kind ``edit``) and ``tool_call_update`` (completed); then one
``agent_message_chunk``, one ``usage_update`` with ``cost: {amount, currency: "USD"}`` (the
script's ``cost``, default 0.0123), and returns ``stopReason: end_turn`` with a ``usage`` block.

Optional ``"acp": {...}`` script keys drive the protocol paths tests need:

  request_permission : list of ``{kind, title?, path?, text?, command?}``; each is asked via
                       ``session/request_permission`` before the edits. An allowed entry with a
                       ``path`` writes ``text`` there (relative to cwd); a rejected one does not.
                       An entry with ``"edit": <index>`` gates that script edit instead.
  terminal           : list of ``{command, args?, wait?: bool, kill_after?: s}`` run through the
                       client's ``terminal/*`` when the client advertised it (``wait: false``
                       leaves the command running past the turn).
  fs_write / fs_read : lists of ``{path, content?}`` sent as ``fs/write_text_file`` /
                       ``fs/read_text_file`` when the client advertised fs.
  tool_calls         : extra ``read``-kind tool calls to emit before the edits (budget tests).
  call_delay         : seconds between those extra tool calls (default 0.05).
  cost_per_call      : incremental cost added (and reported via ``usage_update``) per extra
                       tool call; the final cost is the running total plus ``cost``.
  sleep              : seconds to wait inside the turn (cancellation tests); honours cancel.
  no_cost            : true → never emit ``usage_update``.
  crash_after        : exit the process after N tool calls (mid-turn crash).
  error              : return this JSON-RPC error message instead of a stop reason.
  stop_reason        : the stopReason to return (default ``end_turn``).
  usage              : the prompt-response ``usage`` block.
  config_options     : override the advertised ``configOptions``.
  ignore_cancel      : true → keep going after ``session/cancel`` (the client must kill us).
  say                : text (``${VAR}`` expanded from the environment) for a message chunk.
  unknown_request    : true → send the client a method it cannot know, before working.
  banner             : true → print non-JSON lines on stdout at startup.
  auth_required      : true → advertise an auth method and reject ``session/new``.

The first message chunk is always ``mock-acp: prompt_chars=<n> meta=<json> model=<v>
mode=<v>``, so tests can assert what reached the agent.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _mock_apply import _append_mock_journal, _find_script, apply_edits  # noqa: E402

_DEFAULT_OPTIONS = [
    {"id": "model", "name": "Model", "category": "model", "type": "select",
     "currentValue": "mock-model",
     "options": [{"value": "mock-model", "name": "Mock model"},
                 {"value": "mockprov/mock-large", "name": "Mock large",
                  "description": "Custom large model (gw/mock-large-1)"}]},
    {"id": "mode", "name": "Mode", "category": "mode", "type": "select",
     "currentValue": "default",
     "options": [{"value": "default"}, {"value": "bypassPermissions"}, {"value": "build"}]},
]

_out_lock = threading.Lock()


def _send(obj: dict) -> None:
    with _out_lock:
        sys.stdout.write(json.dumps(obj) + "\n")
        sys.stdout.flush()


class Agent:
    def __init__(self) -> None:
        self.next_id = 1000
        self.pending: dict = {}            # id -> [Event, msg]
        self.sessions: dict = {}           # sessionId -> {cwd, meta, options}
        self.client_caps: dict = {}
        self.cancelled: set = set()
        self.script: dict = {}
        self.lock = threading.Lock()

    # ---- client requests from the agent side ----
    def call(self, method: str, params: dict, timeout: float = 120.0) -> dict:
        with self.lock:
            self.next_id += 1
            rid = self.next_id
            slot = [threading.Event(), None]
            self.pending[rid] = slot
        _send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        slot[0].wait(timeout)
        return slot[1] or {"error": {"code": -1, "message": "no response"}}

    def update(self, sid: str, upd: dict) -> None:
        _send({"jsonrpc": "2.0", "method": "session/update",
               "params": {"sessionId": sid, "update": upd}})

    # ---- dispatch ----
    def handle(self, msg: dict) -> None:
        method = msg.get("method")
        if method is None:
            slot = self.pending.pop(msg.get("id"), None)
            if slot is not None:
                slot[1] = msg
                slot[0].set()
            return
        params = msg.get("params") or {}
        rid = msg.get("id")
        if method == "session/cancel":
            self.cancelled.add(params.get("sessionId"))
            return
        if rid is None:
            return
        if method == "initialize":
            self.client_caps = params.get("clientCapabilities") or {}
            auth = [{"id": "mock-login", "name": "Mock login"}] if self.acp().get("auth_required") else []
            _send({"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": 1,
                "agentCapabilities": {"loadSession": False,
                                      "promptCapabilities": {"image": False, "embeddedContext": False}},
                "authMethods": auth,
                "agentInfo": {"name": "cap-evolve-acp-mock", "title": "cap-evolve ACP mock",
                              "version": "1.0.0"}}})
        elif method == "session/new":
            cwd = params.get("cwd") or os.getcwd()
            self.load_script(Path(cwd))
            if self.acp().get("auth_required"):
                _send({"jsonrpc": "2.0", "id": rid,
                       "error": {"code": -32000, "message": "Authentication required"}})
                return
            sid = f"mock_{len(self.sessions) + 1}"
            options = json.loads(json.dumps(self.acp().get("config_options") or _DEFAULT_OPTIONS))
            self.sessions[sid] = {"cwd": cwd, "meta": params.get("_meta"), "options": options}
            _send({"jsonrpc": "2.0", "id": rid,
                   "result": {"sessionId": sid, "configOptions": options}})
        elif method == "session/set_config_option":
            sess = self.sessions.get(params.get("sessionId")) or {}
            for opt in sess.get("options", []):
                if opt.get("id") == params.get("configId"):
                    values = [o.get("value") for o in opt.get("options", [])]
                    if values and params.get("value") not in values:
                        _send({"jsonrpc": "2.0", "id": rid, "error": {
                            "code": -32602, "message": f"invalid value {params.get('value')!r}"}})
                        return
                    opt["currentValue"] = params.get("value")
                    _send({"jsonrpc": "2.0", "id": rid,
                           "result": {"configOptions": sess["options"]}})
                    return
            _send({"jsonrpc": "2.0", "id": rid,
                   "error": {"code": -32602, "message": "unknown config option"}})
        elif method == "session/prompt":
            threading.Thread(target=self.prompt, args=(rid, params), daemon=True).start()
        else:
            _send({"jsonrpc": "2.0", "id": rid,
                   "error": {"code": -32601, "message": f"method not found: {method}"}})

    def load_script(self, cwd: Path) -> None:
        path = _find_script(cwd)
        if path is not None:
            try:
                self.script = json.loads(path.read_text(encoding="utf-8"))
                self.script_path = str(path)
            except (OSError, ValueError) as e:
                print(f"mock-acp: unreadable script {path}: {e}", file=sys.stderr, flush=True)
                self.script = {}

    def acp(self) -> dict:
        a = self.script.get("acp") if isinstance(self.script, dict) else None
        return a if isinstance(a, dict) else {}

    # ---- the turn ----
    def prompt(self, rid, params: dict) -> None:
        sid = params.get("sessionId")
        sess = self.sessions.get(sid) or {}
        cwd = Path(sess.get("cwd") or os.getcwd())
        acp = self.acp()
        ignore_cancel = bool(acp.get("ignore_cancel"))
        self.cancelled.discard(sid)
        text = "".join(str(b.get("text") or "") for b in params.get("prompt") or []
                       if isinstance(b, dict))
        state = {"calls": 0, "spent": 0.0, "n": 0}

        def cancelled() -> bool:
            return sid in self.cancelled and not ignore_cancel

        def finish_cancelled() -> None:
            _send({"jsonrpc": "2.0", "id": rid, "result": {
                "stopReason": "cancelled",
                "usage": {"inputTokens": 0, "outputTokens": 0, "totalTokens": 0}}})

        def tool(kind: str, title: str, raw: dict) -> str:
            state["n"] += 1
            tid = f"call_{state['n']}"
            self.update(sid, {"sessionUpdate": "tool_call", "toolCallId": tid, "title": title,
                              "kind": kind, "status": "pending", "rawInput": raw})
            state["calls"] += 1
            crash = acp.get("crash_after")
            if crash is not None and state["calls"] >= int(crash):
                print(f"mock-acp: crashing after {state['calls']} tool call(s) as scripted",
                      file=sys.stderr, flush=True)
                os._exit(3)
            return tid

        def done(tid: str) -> None:
            self.update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": tid,
                              "status": "completed"})

        opts = {o.get("id"): o.get("currentValue") for o in sess.get("options", [])}
        self.update(sid, {"sessionUpdate": "agent_message_chunk", "content": {
            "type": "text",
            "text": (f"mock-acp: prompt_chars={len(text)} meta={json.dumps(sess.get('meta'))} "
                     f"model={opts.get('model')} mode={opts.get('mode')}\n")}})
        if acp.get("say"):
            self.update(sid, {"sessionUpdate": "agent_message_chunk", "content": {
                "type": "text", "text": os.path.expandvars(str(acp["say"])) + "\n"}})

        if acp.get("unknown_request"):
            resp = self.call("_mock/unknown_thing", {"sessionId": sid})
            code = (resp.get("error") or {}).get("code")
            self.update(sid, {"sessionUpdate": "agent_message_chunk", "content": {
                "type": "text", "text": f"unknown request answered with code {code}\n"}})

        # Extra read tool calls (budget tests), each optionally adding cost.
        per_call = float(acp.get("cost_per_call") or 0.0)
        for i in range(int(acp.get("tool_calls") or 0)):
            if cancelled():
                return finish_cancelled()
            tid = tool("read", f"Read file {i}", {"path": str(cwd / f"f{i}")})
            done(tid)
            if per_call and not acp.get("no_cost"):
                state["spent"] += per_call
                self.update(sid, {"sessionUpdate": "usage_update", "used": 1000 * (i + 1),
                                  "size": 200000,
                                  "cost": {"amount": round(state["spent"], 6), "currency": "USD"}})
            time.sleep(float(acp.get("call_delay", 0.05)))

        # Permission requests.
        rejected_edits: set = set()
        for req in acp.get("request_permission") or []:
            if cancelled():
                return finish_cancelled()
            kind = req.get("kind", "edit")
            raw = {k: req[k] for k in ("path", "command") if k in req}
            if "path" in req:
                raw["file_path"] = str((cwd / req["path"]))
            tid = tool(kind, req.get("title") or f"{kind} {req.get('path') or req.get('command')}", raw)
            resp = self.call("session/request_permission", {
                "sessionId": sid,
                "toolCall": {"toolCallId": tid, "kind": kind, "title": req.get("title") or kind,
                             "rawInput": raw},
                "options": [{"optionId": "allow", "kind": "allow_once", "name": "Allow"},
                            {"optionId": "reject", "kind": "reject_once", "name": "Reject"}]})
            outcome = ((resp.get("result") or {}).get("outcome") or {})
            allowed = outcome.get("outcome") == "selected" and outcome.get("optionId") == "allow"
            self.update(sid, {"sessionUpdate": "agent_message_chunk", "content": {
                "type": "text", "text": f"permission {kind} {raw}: {'allowed' if allowed else 'rejected'}\n"}})
            if not allowed and "edit" in req:
                rejected_edits.add(int(req["edit"]))
            if allowed and "path" in req and "edit" not in req:
                target = cwd / req["path"]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(str(req.get("text", "")), encoding="utf-8")
            done(tid)

        # Client-served fs.
        fs = self.client_caps.get("fs") or {}
        for w in acp.get("fs_write") or []:
            if fs.get("writeTextFile"):
                resp = self.call("fs/write_text_file", {"sessionId": sid,
                                                        "path": str((cwd / w["path"]).resolve()
                                                                    if not os.path.isabs(w["path"]) else w["path"]),
                                                        "content": str(w.get("content", ""))})
                self.update(sid, {"sessionUpdate": "agent_message_chunk", "content": {
                    "type": "text", "text": f"fs_write {w['path']}: {'error' if 'error' in resp else 'ok'}\n"}})
        for r in acp.get("fs_read") or []:
            if fs.get("readTextFile"):
                resp = self.call("fs/read_text_file", {"sessionId": sid,
                                                       "path": str((cwd / r["path"]).resolve()
                                                                   if not os.path.isabs(r["path"]) else r["path"])})
                content = (resp.get("result") or {}).get("content")
                self.update(sid, {"sessionUpdate": "agent_message_chunk", "content": {
                    "type": "text", "text": f"fs_read {r['path']}: {content!r}\n"}})

        # Client-served terminals.
        if self.client_caps.get("terminal"):
            for t in acp.get("terminal") or []:
                tid = tool("execute", f"Run {t['command']}", {"command": t["command"]})
                resp = self.call("terminal/create", {"sessionId": sid, "command": t["command"],
                                                     "args": t.get("args") or [],
                                                     "cwd": str(cwd),
                                                     "outputByteLimit": t.get("outputByteLimit", 100000)})
                term = (resp.get("result") or {}).get("terminalId")
                if not term:
                    self.update(sid, {"sessionUpdate": "agent_message_chunk", "content": {
                        "type": "text", "text": f"terminal/create failed: {resp.get('error')}\n"}})
                    done(tid)
                    continue
                if t.get("wait") is False:
                    # Leave it running: the client must kill it when the session closes.
                    self.update(sid, {"sessionUpdate": "agent_message_chunk", "content": {
                        "type": "text", "text": f"terminal {term} left running\n"}})
                    done(tid)
                    continue
                if t.get("kill_after") is not None:
                    time.sleep(float(t["kill_after"]))
                    self.call("terminal/kill", {"sessionId": sid, "terminalId": term})
                exit_resp = self.call("terminal/wait_for_exit", {"sessionId": sid, "terminalId": term},
                                      timeout=3600)
                out = self.call("terminal/output", {"sessionId": sid, "terminalId": term})
                self.call("terminal/release", {"sessionId": sid, "terminalId": term})
                self.update(sid, {"sessionUpdate": "agent_message_chunk", "content": {
                    "type": "text",
                    "text": ("terminal " + json.dumps({"exit": exit_resp.get("result"),
                                                       "output": (out.get("result") or {})}) + "\n")}})
                done(tid)

        # Scripted wait (cancellation tests), in slices so a cancel is seen promptly.
        deadline = time.time() + float(acp.get("sleep") or 0)
        while time.time() < deadline:
            if cancelled():
                return finish_cancelled()
            time.sleep(0.05)
        if cancelled():
            return finish_cancelled()

        edits = self.script.get("edits", []) if isinstance(self.script, dict) else []
        for i, e in enumerate(edits):
            if i in rejected_edits:
                continue
            tid = tool("edit", f"Edit {e.get('file')}", {"file_path": str(cwd / str(e.get("file")))})
            apply_edits(cwd, [e])
            done(tid)
        if edits:
            _append_mock_journal(cwd)

        if acp.get("error"):
            _send({"jsonrpc": "2.0", "id": rid,
                   "error": {"code": -32603, "message": str(acp["error"])}})
            return
        if not acp.get("no_cost"):
            base = float(self.script.get("cost", 0.0123)) if isinstance(self.script, dict) else 0.0123
            self.update(sid, {"sessionUpdate": "usage_update", "used": 5000, "size": 200000,
                              "cost": {"amount": round(state["spent"] + base, 6), "currency": "USD"}})
        self.update(sid, {"sessionUpdate": "agent_message_chunk", "content": {
            "type": "text", "text": f"applied {len(edits) - len(rejected_edits)} edit(s)\n"}})
        usage = acp.get("usage") or {"inputTokens": 1000, "outputTokens": 200,
                                     "cachedReadTokens": 0, "totalTokens": 1200}
        _send({"jsonrpc": "2.0", "id": rid,
               "result": {"stopReason": acp.get("stop_reason") or "end_turn", "usage": usage}})


def main() -> int:
    agent = Agent()
    # The banner is decided by the script found from the process cwd (session/new may come later).
    agent.load_script(Path.cwd())
    if agent.acp().get("banner"):
        print("Welcome to the cap-evolve ACP mock (this line is not JSON)", flush=True)
        print("", flush=True)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if isinstance(msg, dict):
            agent.handle(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
