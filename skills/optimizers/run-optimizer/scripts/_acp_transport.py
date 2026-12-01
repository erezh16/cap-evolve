"""run-optimizer's ACP transport: run a ``transport: acp`` registry row as an ACP client.

A registry row with ``transport: acp`` names an agent that speaks the Agent Client Protocol
over stdio (``acp_command``). Instead of shelling a CLI and scraping its stdout, run-optimizer
drives the agent through ``cap_evolve.acp_client``: it opens a session in the candidate
workdir, sends INSTRUCTIONS.md as one prompt (in full, with no argv limit), and maps what the
agent reports (stopReason, usage, usage_update cost, tool calls, permission requests) onto the
SAME stdout payload the CLI path prints. So the harness, host.py, the conductor and the
dashboard consume ACP results unchanged. Design: docs/acp-agent.md, D2–D4 and D8–D9.

Exit codes (D2): 0 for a turn that ended with any stopReason; 1 for a JSON-RPC error on
``session/prompt`` or an agent crash; 2 for setup errors (binary missing, ``initialize`` or
``session/new`` failed, authentication required, no model or mode match).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

from cap_evolve.acp_client import (AcpAgentExited, AcpAuthRequired, AcpError, AcpSession,
                                   TurnResult)

#: A JSON-RPC error message that names a TRANSIENT infra failure. Those map to
#: ``terminal_reason: api_error``, the one value host.py retries (D3).
_TRANSIENT = re.compile(
    r"\b(429|5\d\d)\b|rate[ _-]?limit|too many requests|overload|timed?[ _-]?out|"
    r"connection (reset|refused|closed|error)|econnreset|econnrefused|etimedout|enotfound|"
    r"eai_again|getaddrinfo|\bdns\b|temporarily unavailable|service unavailable|"
    r"bad gateway|gateway timeout|socket hang up|network error", re.I)

#: D3: an ACP stopReason → the ``stop.subtype`` host.py's classification already reads.
_SUBTYPE = {"end_turn": "success", "max_turn_requests": "error_max_turns",
            "max_tokens": "error_max_tokens", "refusal": "error_refusal",
            "cancelled": "error_cancelled"}
#: D3: why WE cancelled → subtype (overrides the plain "cancelled" mapping).
_CANCEL_SUBTYPE = {"turns": "error_max_turns", "usd": "error_max_budget_usd",
                   "timeout": "error_timeout"}


class SetupError(Exception):
    """A configuration/launch problem: exit 2 with this message."""

    def __init__(self, message: str, **extra):
        super().__init__(message)
        self.extra = extra


def is_acp_row(row: dict) -> bool:
    return str(row.get("transport") or "").strip().lower() == "acp"


def _truthy(v) -> bool:
    return str(v or "").strip().lower() == "true"


# ---- acp_session_meta rendering (D2) ---------------------------------------------------

def render_session_meta(raw, *, budget=None, usd=None):
    """Render a row's ``acp_session_meta`` JSON string into the ``_meta`` object.

    A leaf exactly equal to ``"{budget}"`` becomes ``int(budget)`` and ``"{usd}"`` becomes
    ``float(usd)``. When the matching flag was not given, that key is deleted, then any parent
    object left empty. Returns ``None`` when nothing is left. Raises ``SetupError`` for a value
    that is not a JSON object string (the stdlib YAML reader turns an UNQUOTED ``{…}`` into a
    nested map, so the row must single-quote it).
    """
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    if not isinstance(raw, str):
        raise SetupError("acp_session_meta must be a single-quoted JSON string in registry.yaml, "
                         f"got {type(raw).__name__} {raw!r}")
    try:
        obj = json.loads(raw)
    except ValueError as e:
        raise SetupError(f"acp_session_meta is not valid JSON: {e}") from e
    if not isinstance(obj, dict):
        raise SetupError("acp_session_meta must be a JSON object")
    drop = object()

    def walk(node):
        if isinstance(node, dict):
            out = {}
            for k, v in node.items():
                r = walk(v)
                if r is drop:
                    continue
                if isinstance(r, dict) and not r and isinstance(v, dict) and v:
                    continue                      # a parent emptied by dropped placeholders
                out[k] = r
            return out
        if isinstance(node, list):
            return [x for x in (walk(v) for v in node) if x is not drop]
        if node == "{budget}":
            return int(budget) if budget is not None else drop
        if node == "{usd}":
            return float(usd) if usd is not None else drop
        return node

    rendered = walk(obj)
    return rendered or None


def meta_has_placeholder(raw, placeholder: str) -> bool:
    """Whether the row's ``acp_session_meta`` passes ``placeholder`` to the agent natively."""
    return isinstance(raw, str) and f'"{placeholder}"' in raw


# ---- model selection (D8) --------------------------------------------------------------

def _flat_options(opt: dict) -> list[dict]:
    """A select option's values, flattening ACP's grouped form ``{group, options: [...]}``."""
    out: list[dict] = []
    for o in (opt or {}).get("options") or []:
        if not isinstance(o, dict):
            continue
        if isinstance(o.get("options"), list) and "value" not in o:
            out.extend(x for x in o["options"] if isinstance(x, dict))
        else:
            out.append(o)
    return out


def _mentions(haystack: str, model: str) -> bool:
    """``model`` appears in ``haystack`` as a whole id: not glued to more id characters on
    either side, so ``claude-opus-5`` does not match ``claude-opus-5-5``. A ``/`` may
    precede it (``aws/claude-sonnet-5-5`` contains ``claude-sonnet-5-5``)."""
    pat = r"(?<![\w.\-])" + re.escape(model) + r"(?![\w.\-])"
    return re.search(pat, haystack or "") is not None


def match_model(opt: dict | None, model: str) -> tuple[str | None, list[str]]:
    """The config value D8's rules pick for ``model``, plus every available value.

    Rules, in order: (1) exact ``value``; (2) ``value`` ends with ``/model``; (3) ``model``
    appears as a whole id in the option's ``name`` or ``description``. A rule with several
    matches is ambiguous and raises ``SetupError`` (silently running a different model would
    invalidate the run); for rule 3 an alias literally named ``default`` loses to a specific
    one, since the claude adapter describes ``default`` with the same model as its alias.
    """
    values = _flat_options(opt or {})
    names = [str(o.get("value")) for o in values if o.get("value") is not None]
    exact = [n for n in names if n == model]
    if exact:
        return exact[0], names
    suffix = [n for n in names if n.endswith("/" + model)]
    if len(suffix) > 1:
        raise SetupError(f"--model {model!r} is ambiguous: it is the suffix of {suffix}. "
                         "Pass the full value.", available=names)
    if suffix:
        return suffix[0], names
    described = []
    for o in values:
        v = o.get("value")
        if v is None:
            continue
        if _mentions(str(o.get("name") or ""), model) or _mentions(str(o.get("description") or ""), model):
            described.append(str(v))
    if len(described) > 1:
        specific = [v for v in described if v != "default"]
        if len(specific) == 1:
            return specific[0], names
        raise SetupError(f"--model {model!r} is ambiguous: it is named by {described}. "
                         "Pass one of those values.", available=names)
    if described:
        return described[0], names
    return None, names


# ---- stop and cost normalisation (D3, D4) ----------------------------------------------

def map_stop(turn: TurnResult | None, *, exited: bool = False) -> dict:
    """The ``stop`` block host.py reads, from a turn (or an agent crash)."""
    if turn is None or exited:
        tool_calls = turn.tool_calls if turn is not None else 0
        return {"subtype": "error_during_execution", "stop_reason": None,
                "num_turns": tool_calls, "is_error": True, "terminal_reason": "agent_error"}
    stop: dict = {"num_turns": turn.tool_calls, "duration_ms": int(turn.seconds * 1000)}
    if turn.cancelled_by is not None:
        stop.update(subtype=_CANCEL_SUBTYPE.get(turn.cancelled_by, "error_cancelled"),
                    stop_reason="cancelled", is_error=False,
                    terminal_reason="cancel_ignored" if turn.cancel_ignored else None)
    elif turn.error is not None:
        message = str(turn.error.get("message") or "")
        data = turn.error.get("data")
        blob = message + " " + (json.dumps(data) if data is not None else "")
        stop.update(subtype="error_during_execution", stop_reason=None, is_error=True,
                    terminal_reason="api_error" if _TRANSIENT.search(blob) else "agent_error",
                    error=message[:500])
    else:
        reason = turn.stop_reason
        stop.update(subtype=_SUBTYPE.get(str(reason), "error_during_execution"),
                    stop_reason=reason, is_error=reason not in _SUBTYPE,
                    terminal_reason=None if reason in _SUBTYPE else "agent_error")
    denials = [{"tool_name": p.get("tool"), "tool_input": p.get("raw_input"),
                "kind": p.get("kind"), "reason": p.get("reason")}
               for p in turn.permission_requests if p.get("decision") == "reject"]
    if denials:
        stop["permission_denials"] = denials
    return stop


def _int(v):
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def usage_tokens(usage: dict) -> dict:
    """ACP prompt-response usage → the token fields of the cost block (None when absent)."""
    if not usage:
        return {"tokens": None, "input": None, "output": None,
                "cache_read_tokens": None, "cache_creation_tokens": None}
    inp, out = _int(usage.get("inputTokens")), _int(usage.get("outputTokens"))
    cr, cw = _int(usage.get("cachedReadTokens")), _int(usage.get("cachedWriteTokens"))
    total = _int(usage.get("totalTokens"))
    if not total:
        parts = [x for x in (inp, out, cr, cw) if x is not None]
        total = sum(parts) if parts else None
    return {"tokens": total, "input": inp, "output": out,
            "cache_read_tokens": cr, "cache_creation_tokens": cw}


def cost_block(turn: TurnResult | None) -> dict:
    """D4: the agent's own running cost, else unknown (pricing comes with the flags that
    configure it). ``tokens`` is never 0 for tokens that were spent but not reported."""
    usage = turn.usage if turn is not None else {}
    tok = usage_tokens(usage)
    block = {"total_cost_usd": None, "tokens": tok["tokens"],
             "cache_read_tokens": tok["cache_read_tokens"],
             "cache_creation_tokens": tok["cache_creation_tokens"]}
    if turn is not None and turn.cost_usd is not None:
        block.update(total_cost_usd=round(float(turn.cost_usd), 6), source="acp_usage_update")
        return block
    block["source"] = "none"
    if turn is not None and turn.cancelled_by is not None and not usage:
        block["note"] = ("turn cancelled before the agent reported usage; its spend is unknown "
                         "(max_optimizer_usd is inert for this optimizer)")
    else:
        block["note"] = ("the agent reported no cost (no usage_update.cost) and no price is "
                         "configured; max_optimizer_usd is inert for this optimizer")
    return block


# ---- the run ---------------------------------------------------------------------------

def _transcript_info(path: str | None, stderr_text: str, redact) -> dict | None:
    if not path:
        return None
    p = Path(path)
    try:
        body = p.read_text(encoding="utf-8")
    except OSError as e:
        return {"error": f"could not read transcript {path}: {e}"}
    info = {"path": str(p), "bytes": len(body.encode("utf-8")), "lines": body.count("\n")}
    if stderr_text.strip():
        try:
            err = p.with_suffix(p.suffix + ".stderr")
            err.write_text(redact(stderr_text), encoding="utf-8")
            info["stderr_path"] = str(err)
        except OSError:
            pass
    return info


def _emit(result: dict) -> None:
    print(json.dumps(result))


def run_acp(args, row: dict, *, name: str, workdir: str, prompt_path: Path, prompt_text: str,
            build_command, redact, resolve_env_keys, self_dir: str) -> int:
    """Run one optimizer step over ACP and print run-optimizer's single JSON payload."""
    offline = _truthy(row.get("offline"))
    template = str(row.get("acp_command") or "")
    argv = build_command(template, workdir=workdir, prompt=str(prompt_path), prompt_text="",
                         model=args.model, self_dir=self_dir)
    base = {"optimizer": name, "transport": "acp"}
    if not argv:
        _emit({**base, "cli_present": False, "error":
               "empty acp_command — for acp-generic set CAPEVOLVE_ACP_AGENT_CMD to the "
               "agent's ACP launch command"})
        return 2
    exe = argv[0]
    # On the ACP path `offline` means ONLY "skip the binary check" (D10): every budget,
    # price and policy still applies to acp-mock, or its tests would prove nothing.
    if not offline and shutil.which(exe) is None:
        _emit({**base, "cli_present": False, "error":
               f"`{exe}` not on PATH. Install: {row.get('install_url') or 'see references'}. "
               f"Auth: {row.get('auth_notes')}"})
        return 2

    auth = resolve_env_keys(row)
    env = dict(os.environ)
    env.update(auth["env"])
    model_env = str(row.get("acp_model_env") or "").strip()
    if args.model and model_env:
        env[model_env] = args.model                       # D8, before spawn

    transcript = args.transcript
    session = AcpSession(argv, cwd=workdir, env=env, transcript=transcript, redact=redact,
                         client_fs=_truthy(row.get("acp_client_fs")),
                         client_terminal=_truthy(row.get("acp_client_terminal")),
                         stderr_sink=sys.stderr)
    acp_info: dict = {"agent": None, "stop_reason": None, "cancelled_by": None,
                      "tool_calls": 0, "permission_requests": [], "model": None,
                      "model_source": None, "mode": None}
    result: dict = {**base, "cli_present": True, "auth_present": auth["present"]}
    turn: TurnResult | None = None
    exited = False
    returncode = 0
    try:
        try:
            session.start()
            acp_info["agent"] = {"name": session.agent_info.get("name"),
                                 "version": session.agent_info.get("version")}
            meta = render_session_meta(row.get("acp_session_meta"), budget=args.budget,
                                       usd=args.usd_budget)
            session.new_session(meta=meta)
            mode = str(row.get("acp_mode") or "").strip()
            if mode:
                _set_mode(session, mode)
            acp_info["mode"] = session.current_value("mode")
            _select_model(session, args.model, model_env, acp_info)
        except SetupError as e:
            return _setup_fail(session, result, acp_info, str(e), e.extra, transcript, redact)
        except AcpAuthRequired as e:
            methods = [m.get("id") or m.get("name") for m in e.methods if isinstance(m, dict)]
            return _setup_fail(session, result, acp_info,
                               f"agent requires authentication ({e.message}); methods offered: "
                               f"{methods or 'none'}. cap-evolve never logs in interactively — "
                               f"authenticate the agent first. {row.get('auth_notes') or ''}".strip(),
                               {"auth_methods": methods}, transcript, redact)
        except AcpAgentExited as e:
            return _setup_fail(session, result, acp_info,
                               f"agent exited during setup (returncode {e.returncode}): "
                               f"{e.stderr_tail[-400:].strip()}", {}, transcript, redact)
        except AcpError as e:
            return _setup_fail(session, result, acp_info, f"ACP setup failed: {e}", {},
                               transcript, redact)

        try:
            turn = session.prompt(prompt_text)
        except AcpAgentExited as e:
            exited = True
            turn = getattr(e, "partial", None)
            result["error"] = f"agent exited mid-turn (returncode {e.returncode})"
        if exited or (turn is not None and turn.error is not None):
            returncode = 1

        stop = map_stop(turn, exited=exited)
        cost = cost_block(turn)
        if cost["source"] == "none":
            print(f"warning: run-optimizer: {name}: {cost['note']}", file=sys.stderr, flush=True)
        if turn is not None:
            acp_info.update(stop_reason=turn.stop_reason, cancelled_by=turn.cancelled_by,
                            tool_calls=turn.tool_calls,
                            permission_requests=turn.permission_requests,
                            update_kinds=turn.update_kinds, seconds=round(turn.seconds, 3))
            if turn.cancel_ignored:
                acp_info["cancel_ignored"] = True
        text = turn.text if turn is not None else ""
        usage = turn.usage if turn is not None else {}
        session.write_transcript({
            "type": "result", "subtype": stop.get("subtype"), "stop_reason": stop.get("stop_reason"),
            "is_error": stop.get("is_error"), "num_turns": stop.get("num_turns"),
            "terminal_reason": stop.get("terminal_reason"),
            "total_cost_usd": cost.get("total_cost_usd"), "cost_source": cost.get("source"),
            "usage": {"input_tokens": _int(usage.get("inputTokens")) or 0,
                      "output_tokens": _int(usage.get("outputTokens")) or 0,
                      "cache_read_input_tokens": _int(usage.get("cachedReadTokens")) or 0,
                      "cache_creation_input_tokens": _int(usage.get("cachedWriteTokens")) or 0},
            "session_id": session.session_id, "acp": True, "t": time.time()})
        # Redacted, unlike the CLI path's raw tail: the agent's message text can quote an env
        # value it printed, and this payload is persisted by the caller.
        result.update(returncode=returncode, stdout_tail=redact(text[-800:]))
        result["cost"] = cost
        result["stop"] = stop
        result["acp"] = acp_info
    finally:
        session.close()
    stderr_text = session.stderr_tail()
    result["stderr_tail"] = redact(stderr_text[-800:])
    info = _transcript_info(transcript, stderr_text, redact)
    if info is not None:
        result["transcript"] = info
    _emit(result)
    return returncode


def _set_mode(session: AcpSession, mode: str) -> None:
    opt = session.find_option("mode")
    if opt is None and not session.modes:
        raise SetupError(f"acp_mode {mode!r} is set but the agent exposes no mode")
    if session.current_value("mode") == mode:
        return
    if opt is not None:
        values = [str(o.get("value")) for o in _flat_options(opt)]
    else:
        values = [str(m.get("id")) for m in (session.modes or {}).get("availableModes") or []]
    if values and mode not in values:
        raise SetupError(f"acp_mode {mode!r} is not offered by the agent; available: {values}",
                         available_modes=values)
    try:
        session.set_option("mode", mode)
    except AcpError as e:
        raise SetupError(f"could not set mode {mode!r}: {e}", available_modes=values) from e


def _select_model(session: AcpSession, model: str | None, model_env: str, info: dict) -> None:
    """D8 after ``session/new``: pick and set the model's config value, or fail with the list."""
    opt = session.find_option("model")
    if not model:
        info["model"] = session.current_value("model")
        info["model_source"] = "agent_default"
        return
    value, available = match_model(opt, model) if opt is not None else (None, [])
    if value is not None:
        if session.current_value("model") != value:
            try:
                session.set_option("model", value)
            except AcpError as e:
                raise SetupError(f"could not select model {value!r}: {e}", available=available) from e
        info["model"], info["model_source"] = value, "config_option"
        return
    if model_env:
        info["model"], info["model_source"] = model, "env"
        return
    raise SetupError(f"--model {model!r} matches none of the agent's model values "
                     f"({available or 'the agent exposes no model option'}) and the row has no "
                     "acp_model_env. Use one of the listed values.", available=available)


def _setup_fail(session: AcpSession, result: dict, acp_info: dict, message: str, extra: dict,
                transcript, redact) -> int:
    session.close()
    stderr_text = session.stderr_tail()
    result.update(returncode=2, error=message, stderr_tail=redact(stderr_text[-800:]), acp=acp_info)
    result.update(extra or {})
    info = _transcript_info(transcript, stderr_text, redact)
    if info is not None:
        result["transcript"] = info
    _emit(result)
    return 2
