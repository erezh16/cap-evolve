"""A stdlib client for the Agent Client Protocol (ACP v1).

cap-evolve uses a coding agent as its optimizer (run-optimizer, the agent-mode host, the AO-2
conductor's proposer jobs). ACP standardises the signals cap-evolve needs from that agent —
cost, stop reason, tool calls, cancellation, permission requests — so one client here
replaces per-CLI stdout scraping. See ``docs/acp-agent.md`` for the design (decisions D1–D9).

Protocol shape (https://agentclientprotocol.com): JSON-RPC 2.0, one JSON object per line on
the agent's stdin/stdout. The client spawns the agent, then::

    initialize → session/new {cwd} → [session/set_config_option] → session/prompt
               ← session/update notifications (tool_call, agent_message_chunk, usage_update, …)
               ← agent→client requests (session/request_permission, fs/*, terminal/*)
               ← the prompt response {stopReason, usage}
    session/cancel (notification) makes the pending prompt return stopReason "cancelled".

Zero third-party dependencies, like the rest of ``cap_evolve``.

Threads: a reader for the agent's stdout, a drainer for its stderr (reading one pipe to
completion before the other risks the classic two-pipe deadlock), and one short-lived thread
per agent→client request, so a blocking handler (``terminal/wait_for_exit``) never stalls the
reader that delivers everything else.

The agent runs in its own process group: real agents (node) spawn helpers that inherit the
stdout pipe, and killing only the leader would leave them holding it open.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

#: ACP protocol version this client speaks.
PROTOCOL_VERSION = 1
#: Per-request timeout for the handshake and option calls (D1). ``session/prompt`` has none
#: by default: a host-mode turn legitimately runs for hours, and only the caller bounds it.
SETUP_TIMEOUT = 60.0
#: How long to wait for a prompt response after ``session/cancel`` before killing the agent
#: (D5). ``CAPEVOLVE_ACP_CANCEL_GRACE`` overrides it.
DEFAULT_CANCEL_GRACE = 30.0
#: Bytes of agent stderr kept for ``stderr_tail``.
STDERR_KEEP = 64 * 1024

#: JSON-RPC error codes.
METHOD_NOT_FOUND = -32601
INTERNAL_ERROR = -32603
#: ACP's "authentication required" error.
AUTH_REQUIRED = -32000


class AcpError(Exception):
    """A JSON-RPC error (``code``, ``message``, ``data``) or a client-side protocol failure."""

    def __init__(self, code: int | None, message: str, data=None):
        super().__init__(f"ACP error {code}: {message}" if code is not None else message)
        self.code = code
        self.message = message
        self.data = data


class AcpAgentExited(AcpError):
    """The agent process died (``returncode``, ``stderr_tail``).

    Raised from ``prompt()`` it also carries ``partial``: a ``TurnResult`` with what the turn
    had produced before the crash (cost, tool calls, text).
    """

    def __init__(self, returncode: int | None, stderr_tail: str, during: str = ""):
        where = f" during {during}" if during else ""
        super().__init__(None, f"ACP agent exited{where} (returncode {returncode})")
        self.returncode = returncode
        self.stderr_tail = stderr_tail
        self.partial: "TurnResult | None" = None


class AcpTimeout(AcpError):
    """A setup request (initialize, session/new, set_config_option) got no answer in time."""


class AcpAuthRequired(AcpError):
    """The agent requires authentication; ``methods`` lists what it offers.

    cap-evolve never attempts an interactive login on the user's behalf: the caller reports
    this as a setup error naming the methods.
    """

    def __init__(self, methods: list, message: str = "agent requires authentication"):
        super().__init__(AUTH_REQUIRED, message)
        self.methods = methods


@dataclass
class TurnResult:
    """Everything one ``session/prompt`` turn produced (D1)."""

    stop_reason: str | None               # ACP stopReason, or None if the turn errored
    cancelled_by: str | None              # None | "turns" | "usd" | "timeout"
    error: dict | None                    # JSON-RPC error object if session/prompt failed
    usage: dict                           # last non-empty prompt-response usage
    cost_usd: float | None                # last usage_update.cost.amount with currency USD
    tool_calls: int                       # distinct toolCallIds seen this turn
    permission_requests: list[dict]       # {tool, kind, decision, reason}
    seconds: float
    #: True when the agent ignored session/cancel and was killed after the grace period.
    cancel_ignored: bool = False
    #: The agent's concatenated agent_message_chunk text for this turn.
    text: str = ""
    #: Every session/update kind seen this turn, with counts (diagnostics).
    update_kinds: dict = field(default_factory=dict)
    #: usage_update notifications that carried a USD cost this turn. 0 or 1 means the agent
    #: had no RUNNING cost a mid-turn $ cap could act on (claude-agent-acp 0.113.0 reports its
    #: cost once, at the end of the turn).
    cost_updates: int = 0


def _allow_all(_request: dict) -> tuple[str, str | None]:
    return "allow", None


def _pick_option(options: list, decision: str) -> str | None:
    """The optionId for an allow/reject decision, preferring the one-shot kind."""
    kinds = ("allow_once", "allow_always") if decision == "allow" else ("reject_once", "reject_always")
    for kind in kinds:
        for opt in options or []:
            if isinstance(opt, dict) and opt.get("kind") == kind and opt.get("optionId"):
                return str(opt["optionId"])
    return None


def _usage_nonzero(usage) -> bool:
    if not isinstance(usage, dict):
        return False
    for v in usage.values():
        if isinstance(v, (int, float)) and v:
            return True
    return False


class AcpSession:
    """One ACP agent subprocess and (at most) one session on it.

    ``policy(request) -> (decision, reason)`` decides every ``session/request_permission``;
    ``decision`` is ``"allow"`` or ``"reject"``. Without one, every request is allowed once.
    ``redact`` is applied to each transcript line before it is written. ``stderr_sink``, if
    given, receives the agent's stderr live, line by line (run-optimizer passes its own stderr
    so a diagnostic is relayed, never swallowed).
    """

    def __init__(self, argv, *, cwd, env, transcript=None, redact=lambda s: s,
                 client_fs=False, client_terminal=False, policy=None, stderr_sink=None):
        self.argv = [str(a) for a in argv]
        self.cwd = str(Path(cwd).resolve())
        self.env = dict(env) if env is not None else dict(os.environ)
        self.redact = redact or (lambda s: s)
        self.client_fs = bool(client_fs)
        self.client_terminal = bool(client_terminal)
        self.policy: Callable[[dict], tuple[str, str | None]] = policy or _allow_all
        self.stderr_sink = stderr_sink

        self.proc: subprocess.Popen | None = None
        self.agent_info: dict = {}
        self.agent_capabilities: dict = {}
        self.auth_methods: list = []
        self.session_id: str | None = None
        self.config_options: list = []
        self.modes: dict | None = None
        #: Non-JSON stdout lines (agent banners), kept for diagnostics.
        self.diagnostics: deque = deque(maxlen=200)

        self._stdin_lock = threading.Lock()         # writes to the agent's stdin
        self._write_lock = threading.Lock()         # writes to the transcript file
        self._state_lock = threading.Lock()
        self._next_id = 0
        self._pending: dict[int, list] = {}          # id -> [Event, message|None]
        self._exited = threading.Event()
        self._stderr = bytearray()
        self._closed = False
        self._killed_by_us = False

        # Per-turn state, reset by prompt().
        self._turn_active = False
        self._tool_ids: set = set()
        self._cost: float | None = None
        self._text: list[str] = []
        self._perms: list[dict] = []
        self._kinds: dict[str, int] = {}
        self._cost_updates = 0
        self._cancel_sent = False
        self.last_activity = time.time()

        self._tfile = None
        if transcript:
            try:
                tp = Path(transcript)
                tp.parent.mkdir(parents=True, exist_ok=True)
                self._tfile = tp.open("w", encoding="utf-8")
            except OSError:
                self._tfile = None              # losing the transcript must not lose the run
        self.transcript_path = str(transcript) if transcript else None

        # Request handlers for agent→client methods (fs/*, terminal/* register here), and
        # cleanups close() runs first (e.g. killing client-served terminals).
        self._handlers: dict[str, Callable[[dict], dict]] = {}
        self._close_hooks: list[Callable[[], None]] = []

    # ---- lifecycle ---------------------------------------------------------------------

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def _spawn(self) -> None:
        self.proc = subprocess.Popen(
            self.argv, cwd=self.cwd, env=self.env, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        threading.Thread(target=self._read_stdout, name="acp-reader", daemon=True).start()
        threading.Thread(target=self._drain_stderr, name="acp-stderr", daemon=True).start()

    def start(self) -> dict:
        """Spawn the agent and run ``initialize``; returns the initialize result."""
        if self.proc is None:
            self._spawn()
        caps = {"fs": {"readTextFile": self.client_fs, "writeTextFile": self.client_fs},
                "terminal": self.client_terminal}
        res = self.request("initialize", {"protocolVersion": PROTOCOL_VERSION,
                                          "clientCapabilities": caps,
                                          "clientInfo": {"name": "cap-evolve", "version": "1"}})
        res = res if isinstance(res, dict) else {}
        self.agent_info = res.get("agentInfo") or {}
        self.agent_capabilities = res.get("agentCapabilities") or {}
        self.auth_methods = res.get("authMethods") or []
        return res

    def new_session(self, *, meta=None) -> dict:
        """``session/new`` in ``cwd``; returns the result (sessionId, configOptions, modes).

        Raises ``AcpAuthRequired`` when the agent rejects it for want of authentication.
        """
        params: dict = {"cwd": self.cwd, "mcpServers": []}
        if meta:
            params["_meta"] = meta
        try:
            res = self.request("session/new", params)
        except AcpAgentExited:
            raise
        except AcpError as e:
            low = (e.message or "").lower()
            if e.code == AUTH_REQUIRED or "auth" in low:
                raise AcpAuthRequired(self.auth_methods, e.message) from e
            raise
        res = res if isinstance(res, dict) else {}
        self.session_id = res.get("sessionId")
        self.config_options = list(res.get("configOptions") or [])
        self.modes = res.get("modes")
        # The synthesised init line meter.py's _session_id scans for (D9).
        self.write_transcript({"type": "system", "subtype": "init",
                               "session_id": self.session_id, "acp": True,
                               "agent": {"name": self.agent_info.get("name"),
                                         "version": self.agent_info.get("version")},
                               "t": time.time()})
        return res

    def find_option(self, category_or_id: str) -> dict | None:
        """The config option whose ``id`` or ``category`` is ``category_or_id``."""
        for opt in self.config_options:
            if isinstance(opt, dict) and opt.get("id") == category_or_id:
                return opt
        for opt in self.config_options:
            if isinstance(opt, dict) and opt.get("category") == category_or_id:
                return opt
        return None

    def set_option(self, category_or_id: str, value):
        """Set a session config option by id or category.

        Falls back to ``session/set_mode`` for category ``mode`` when the agent advertises
        modes but no mode config option. Raises ``AcpError`` when there is nothing to set.
        """
        opt = self.find_option(category_or_id)
        if opt is not None:
            res = self.request("session/set_config_option",
                               {"sessionId": self.session_id, "configId": opt.get("id"),
                                "value": value})
            if isinstance(res, dict) and isinstance(res.get("configOptions"), list):
                self.config_options = list(res["configOptions"])
            else:
                opt["currentValue"] = value
            return res
        if category_or_id == "mode" and self.modes:
            res = self.request("session/set_mode", {"sessionId": self.session_id, "modeId": value})
            if isinstance(self.modes, dict):
                self.modes["currentModeId"] = value
            return res
        raise AcpError(None, f"agent exposes no config option {category_or_id!r}")

    def current_value(self, category_or_id: str):
        opt = self.find_option(category_or_id)
        if opt is not None:
            return opt.get("currentValue")
        if category_or_id == "mode" and isinstance(self.modes, dict):
            return self.modes.get("currentModeId")
        return None

    # ---- the prompt turn ---------------------------------------------------------------

    def prompt(self, text, *, max_tool_calls=None, max_usd=None, timeout=None,
               cancel_grace=None) -> TurnResult:
        """Send one prompt and wait for the turn to end.

        Caps (each optional): cancel when distinct tool calls exceed ``max_tool_calls``, when
        the running ``usage_update`` cost reaches ``max_usd``, or after ``timeout`` seconds.
        After ``session/cancel`` the agent gets ``cancel_grace`` seconds to answer; then it is
        killed and the result says ``cancel_ignored``.

        Returns a ``TurnResult`` for every outcome where the agent answered, JSON-RPC errors
        included. Raises ``AcpAgentExited`` only when the agent died on its own.
        """
        if cancel_grace is None:
            cancel_grace = _env_float("CAPEVOLVE_ACP_CANCEL_GRACE", DEFAULT_CANCEL_GRACE)
        with self._state_lock:
            self._turn_active = True
            self._tool_ids = set()
            self._text = []
            self._perms = []
            self._kinds = {}
            self._cost_updates = 0
            self._cancel_sent = False
        t0 = time.time()
        rid, slot = self._send_request("session/prompt", {
            "sessionId": self.session_id, "prompt": [{"type": "text", "text": str(text)}]})
        cancelled_by: str | None = None
        cancel_at: float | None = None
        cancel_ignored = False
        msg = None
        while True:
            if slot[0].wait(0.1):
                msg = slot[1]
                break
            if self._exited.is_set() and not slot[0].is_set():
                # Give the reader a beat to deliver a response written just before exit.
                if slot[0].wait(0.5):
                    msg = slot[1]
                    break
                self._pending.pop(rid, None)
                if cancelled_by is not None and self._killed_by_us:
                    cancel_ignored = True
                    break
                exc = AcpAgentExited(self.proc.returncode if self.proc else None,
                                     self.stderr_tail(), during="session/prompt")
                # What the turn had produced before the crash (cost, tool calls, text), so
                # the caller can still book real spend.
                exc.partial = self._snapshot(t0, cancelled_by, error={
                    "code": None, "message": "agent exited mid-turn"})
                self._end_turn()
                raise exc
            now = time.time()
            if cancelled_by is None:
                with self._state_lock:
                    n_tools, cost = len(self._tool_ids), self._cost
                if max_tool_calls is not None and n_tools > int(max_tool_calls):
                    cancelled_by = "turns"
                elif max_usd is not None and cost is not None and cost >= float(max_usd):
                    cancelled_by = "usd"
                elif timeout is not None and now - t0 >= float(timeout):
                    cancelled_by = "timeout"
                if cancelled_by is not None:
                    self.cancel()
                    cancel_at = now
            elif cancel_at is not None and now - cancel_at >= float(cancel_grace):
                # The agent ignored session/cancel: kill it, keep what we already know.
                self._killed_by_us = True
                self._kill_process()
                self._exited.wait(5.0)
                self._pending.pop(rid, None)
                cancel_ignored = True
                break
        seconds = time.time() - t0
        with self._state_lock:
            tool_calls = len(self._tool_ids)
            cost = self._cost
            text_out = "".join(self._text)
            perms = list(self._perms)
            kinds = dict(self._kinds)
            cost_updates = self._cost_updates
        self._end_turn()
        stop_reason, error, usage = None, None, {}
        if msg is not None:
            if "error" in msg:
                error = msg.get("error") if isinstance(msg.get("error"), dict) else {
                    "code": None, "message": str(msg.get("error"))}
            else:
                res = msg.get("result") if isinstance(msg.get("result"), dict) else {}
                stop_reason = res.get("stopReason")
                if _usage_nonzero(res.get("usage")):
                    usage = dict(res["usage"])
        elif cancel_ignored:
            stop_reason = "cancelled"
        if cancelled_by is not None and stop_reason is None and error is None:
            stop_reason = "cancelled"
        return TurnResult(stop_reason=stop_reason, cancelled_by=cancelled_by, error=error,
                          usage=usage, cost_usd=cost, tool_calls=tool_calls,
                          permission_requests=perms, seconds=seconds,
                          cancel_ignored=cancel_ignored, text=text_out, update_kinds=kinds,
                          cost_updates=cost_updates)

    def _snapshot(self, t0: float, cancelled_by, *, error=None) -> TurnResult:
        with self._state_lock:
            return TurnResult(stop_reason=None, cancelled_by=cancelled_by, error=error, usage={},
                              cost_usd=self._cost, tool_calls=len(self._tool_ids),
                              permission_requests=list(self._perms),
                              seconds=time.time() - t0, text="".join(self._text),
                              update_kinds=dict(self._kinds), cost_updates=self._cost_updates)

    def cancel(self) -> None:
        """Send ``session/cancel`` (a notification) for the current session."""
        with self._state_lock:
            self._cancel_sent = True
        try:
            self._send({"jsonrpc": "2.0", "method": "session/cancel",
                        "params": {"sessionId": self.session_id}})
        except (OSError, ValueError):
            pass

    def _end_turn(self) -> None:
        with self._state_lock:
            self._turn_active = False

    # ---- shutdown ----------------------------------------------------------------------

    def close(self, grace: float = 5.0) -> None:
        """Close stdin, wait up to ``grace`` s, then terminate and kill. Idempotent."""
        if self._closed:
            return
        self._closed = True
        for cleanup in list(self._close_hooks):
            try:
                cleanup()
            except Exception:  # noqa: BLE001 — cleanup must not mask the real outcome
                pass
        proc = self.proc
        if proc is not None:
            try:
                if proc.stdin and not proc.stdin.closed:
                    proc.stdin.close()
            except OSError:
                pass
            try:
                proc.wait(timeout=max(0.0, float(grace)))
            except subprocess.TimeoutExpired:
                self._kill_process()
            # Helpers the agent spawned may outlive it in its process group.
            self._signal_group(signal.SIGKILL)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        self._exited.wait(2.0)
        if self._tfile is not None:
            try:
                self._tfile.close()
            except OSError:
                pass
            self._tfile = None

    def _signal_group(self, sig) -> None:
        proc = self.proc
        if proc is None:
            return
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError, OSError):
            pass

    def _kill_process(self) -> None:
        """SIGTERM the agent's process group, then SIGKILL it if it lingers."""
        proc = self.proc
        if proc is None:
            return
        self._signal_group(signal.SIGTERM)
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self._signal_group(signal.SIGKILL)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass

    def stderr_tail(self, n: int = STDERR_KEEP) -> str:
        with self._state_lock:
            data = bytes(self._stderr[-n:])
        return data.decode("utf-8", errors="replace")

    # ---- JSON-RPC plumbing -------------------------------------------------------------

    def write_transcript(self, obj: dict) -> None:
        """Append one redacted JSON line to the transcript and flush (meter.py reads it live)."""
        if self._tfile is None:
            return
        try:
            line = self.redact(json.dumps(obj, ensure_ascii=False))
        except (TypeError, ValueError):
            return
        with self._write_lock:
            try:
                self._tfile.write(line + "\n")
                self._tfile.flush()
            except (OSError, ValueError):
                pass

    def _send(self, obj: dict) -> None:
        proc = self.proc
        if proc is None or proc.stdin is None:
            raise OSError("ACP agent not started")
        data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
        self.write_transcript({"dir": "out", "t": time.time(), **obj})
        with self._stdin_lock:
            proc.stdin.write(data)
            proc.stdin.flush()

    def _send_request(self, method: str, params: dict):
        with self._state_lock:
            self._next_id += 1
            rid = self._next_id
            slot = [threading.Event(), None]
            self._pending[rid] = slot
        try:
            self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        except (OSError, ValueError) as e:
            self._pending.pop(rid, None)
            if self._exited.is_set() or (self.proc and self.proc.poll() is not None):
                self._exited.wait(2.0)
                raise AcpAgentExited(self.proc.returncode if self.proc else None,
                                     self.stderr_tail(), during=method) from e
            raise AcpError(None, f"could not send {method}: {e}") from e
        return rid, slot

    def request(self, method: str, params: dict, timeout: float = SETUP_TIMEOUT):
        """Send a request and return its ``result``; raise ``AcpError`` on an error response."""
        rid, slot = self._send_request(method, params)
        deadline = time.time() + float(timeout)
        while not slot[0].wait(0.05):
            if self._exited.is_set():
                if slot[0].wait(0.5):
                    break
                self._pending.pop(rid, None)
                raise AcpAgentExited(self.proc.returncode if self.proc else None,
                                     self.stderr_tail(), during=method)
            if time.time() >= deadline:
                self._pending.pop(rid, None)
                raise AcpTimeout(None, f"{method}: no response within {timeout:g}s")
        msg = slot[1] or {}
        if "error" in msg:
            err = msg["error"] if isinstance(msg["error"], dict) else {"message": str(msg["error"])}
            raise AcpError(err.get("code"), str(err.get("message") or ""), err.get("data"))
        return msg.get("result")

    def _read_stdout(self) -> None:
        proc = self.proc
        assert proc is not None and proc.stdout is not None
        try:
            for raw in proc.stdout:
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:
                    msg = None
                if not isinstance(msg, dict):
                    # Banners and other non-protocol output: keep as diagnostics.
                    self.diagnostics.append(line[:2000])
                    self.write_transcript({"dir": "in", "t": time.time(), "raw": line[:2000]})
                    continue
                self.last_activity = time.time()
                self.write_transcript({"dir": "in", "t": self.last_activity, **msg})
                try:
                    self._dispatch(msg)
                except Exception as e:  # noqa: BLE001 — one bad message must not kill the reader
                    self.diagnostics.append(f"dispatch error: {e!r}")
        except (OSError, ValueError):
            pass
        finally:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
            # Waiters poll this flag and raise AcpAgentExited (after a last look for a
            # response the agent wrote just before it exited).
            self._exited.set()

    def _drain_stderr(self) -> None:
        proc = self.proc
        assert proc is not None and proc.stderr is not None
        try:
            for raw in proc.stderr:
                with self._state_lock:
                    self._stderr.extend(raw)
                    if len(self._stderr) > STDERR_KEEP:
                        del self._stderr[:len(self._stderr) - STDERR_KEEP]
                if self.stderr_sink is not None:
                    try:
                        self.stderr_sink.write(raw.decode("utf-8", errors="replace"))
                        self.stderr_sink.flush()
                    except (OSError, ValueError):
                        pass
        except (OSError, ValueError):
            pass

    def _dispatch(self, msg: dict) -> None:
        method = msg.get("method")
        if method is None:
            if "id" in msg:                                   # a response to one of ours
                with self._state_lock:
                    slot = self._pending.pop(msg.get("id"), None)
                if slot is not None:
                    slot[1] = msg
                    slot[0].set()
            return
        if "id" in msg:                                       # an agent→client request
            threading.Thread(target=self._answer, args=(msg,), name=f"acp-{method}",
                             daemon=True).start()
            return
        if method == "session/update":
            self._on_update((msg.get("params") or {}).get("update") or {})

    def _on_update(self, upd: dict) -> None:
        kind = upd.get("sessionUpdate")
        with self._state_lock:
            if kind:
                self._kinds[kind] = self._kinds.get(kind, 0) + 1
            if kind in ("tool_call", "tool_call_update") and upd.get("toolCallId"):
                self._tool_ids.add(str(upd["toolCallId"]))
            elif kind == "agent_message_chunk":
                content = upd.get("content") or {}
                if isinstance(content, dict) and content.get("type") == "text":
                    self._text.append(str(content.get("text") or ""))
            elif kind == "usage_update":
                cost = upd.get("cost")
                if isinstance(cost, dict) and str(cost.get("currency") or "").upper() == "USD":
                    try:
                        self._cost = float(cost.get("amount"))
                        self._cost_updates += 1
                    except (TypeError, ValueError):
                        pass

    def _answer(self, msg: dict) -> None:
        method, rid = msg.get("method"), msg.get("id")
        params = msg.get("params") or {}
        try:
            if method == "session/request_permission":
                result = self._on_permission(params)
            elif method in self._handlers:
                result = self._handlers[method](params)
            else:
                self._reply_error(rid, METHOD_NOT_FOUND, f"method not supported: {method}")
                return
        except AcpError as e:
            self._reply_error(rid, e.code if e.code is not None else INTERNAL_ERROR, e.message)
            return
        except Exception as e:  # noqa: BLE001 — a handler bug is an error reply, not a hang
            self._reply_error(rid, INTERNAL_ERROR, f"{type(e).__name__}: {e}")
            return
        try:
            self._send({"jsonrpc": "2.0", "id": rid, "result": result})
        except (OSError, ValueError):
            pass

    def _reply_error(self, rid, code: int, message: str) -> None:
        try:
            self._send({"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}})
        except (OSError, ValueError):
            pass

    def _on_permission(self, params: dict) -> dict:
        tool = params.get("toolCall") or {}
        options = params.get("options") or []
        with self._state_lock:
            cancelled = self._cancel_sent
        if cancelled:
            # ACP: once the client cancelled, pending permission requests answer "cancelled".
            decision, reason = "cancelled", "turn cancelled"
        else:
            try:
                decision, reason = self.policy(params)
            except Exception as e:  # noqa: BLE001 — a policy bug must fail closed
                decision, reason = "reject", f"policy error: {type(e).__name__}: {e}"
        record = {"tool": tool.get("title") or tool.get("kind"), "kind": tool.get("kind"),
                  "decision": decision, "reason": reason,
                  "tool_call_id": tool.get("toolCallId"), "raw_input": tool.get("rawInput")}
        with self._state_lock:
            self._perms.append(record)
        if decision == "cancelled":
            return {"outcome": {"outcome": "cancelled"}}
        option_id = _pick_option(options, decision)
        if option_id is None and decision == "reject":
            # No reject option offered: the only safe answer left is "cancelled".
            return {"outcome": {"outcome": "cancelled"}}
        if option_id is None:
            option_id = str((options[0] or {}).get("optionId")) if options else ""
        return {"outcome": {"outcome": "selected", "optionId": option_id}}


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default
