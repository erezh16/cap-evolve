# ACP transport (`transport: acp` rows)

**Contents:** [How it runs](#how-it-runs) · [Stop mapping](#stop-mapping) ·
[Cost](#cost) · [Model selection](#model-selection) · [Transcript](#transcript) ·
[Caveats from real agents](#caveats-from-real-agents)

A registry row with `transport: acp` names an agent that speaks the
[Agent Client Protocol](https://agentclientprotocol.com) (JSON-RPC 2.0 over stdio). run-optimizer
launches `acp_command` and drives the agent as an ACP client (`scripts/_acp_transport.py`, on
`cap_evolve.acp_client`) instead of shelling a CLI and scraping stdout. The stdout payload is
the same one object the CLI rows print, plus an `acp` block, so the loop, host.py, the
conductor and the dashboard read it unchanged. Design: `docs/acp-agent.md`.

## How it runs

1. `initialize` → `session/new {cwd: <workdir>}` (with the row's rendered `acp_session_meta`
   as `_meta`).
2. The row's `acp_mode` is set through the `mode` config option (or `session/set_mode`); a
   value the agent does not offer is exit 2.
3. `--model` is selected (below); no match is exit 2.
4. `session/prompt` with the **whole** INSTRUCTIONS.md (no argv limit, so no pointer
   substitution).
5. The turn's stopReason, usage, `usage_update` cost and tool calls map onto `cost`, `stop`
   and `acp`. `--json` is implied: cost is always captured.

Exit codes: **0** for a turn that ended with any stopReason; **1** for a JSON-RPC error on
`session/prompt` or an agent that died mid-turn; **2** for setup errors (binary missing,
`initialize`/`session/new` failed, authentication required, no model or mode match). The agent's
stderr is relayed live to run-optimizer's stderr.

Agent→client requests: `session/request_permission` is answered by cap-evolve (allow once by
default); anything the client did not advertise (`fs/*`, `terminal/*` unless the row enables
them, and unknown extensions such as `_auth/status_update`) gets JSON-RPC `-32601`.

## Stop mapping

| ACP outcome | `stop.subtype` | `stop.stop_reason` | `is_error` | `terminal_reason` |
|---|---|---|---|---|
| `end_turn` | `success` | `end_turn` | false | — |
| `max_turn_requests` | `error_max_turns` | `max_turn_requests` | false | — |
| `max_tokens` | `error_max_tokens` | `max_tokens` | false | — |
| `refusal` | `error_refusal` | `refusal` | false | — |
| JSON-RPC error that looks transient (429/5xx, rate limit, overloaded, timeout, connection reset/refused, DNS) | `error_during_execution` | — | true | `api_error` (host.py retries it) |
| any other JSON-RPC error, or the agent exited mid-turn | `error_during_execution` | — | true | `agent_error` |

`stop.num_turns` is the number of distinct tool calls. Permission requests cap-evolve rejected
appear in `stop.permission_denials` as `{tool_name, tool_input, kind, reason}`.

## Cost

In order of preference (`cost.source`):

1. `acp_usage_update`: the last `usage_update.cost` in USD (cumulative for the session).
2. `none`: `total_cost_usd: null`, a note that `max_optimizer_usd` is inert for this optimizer,
   and one `warning:` line on stderr.

`tokens` is the prompt response's `totalTokens`, else input + output + cachedRead + cachedWrite.
A cancelled turn's response carries zero usage, so its tokens are reported as `null`, never 0.
**Never read `usage_update.used` as tokens**: it is context-window occupancy.

## Model selection

`--model M` is applied twice. Before spawn, the row's `acp_model_env` (if any) is set to M.
After `session/new`, M is matched against the agent's `model` config option: (1) an exact value,
(2) a value ending in `/M` (opencode's `provider/model`), (3) M named as a whole id in an
option's name or description (the claude adapter's aliases: value `sonnet`, description
"Custom Sonnet model (aws/claude-sonnet-5-5)"). A rule with several matches is an error. No
match: the env var is trusted if the row has one (`acp.model_source: env`), otherwise exit 2
listing the values. Without `--model` the agent's default is used (`agent_default`).

## Transcript

`--transcript PATH` writes every JSON-RPC message in both directions as JSONL
(`{"dir": "in"|"out", "t": <epoch>, …}`), redacted and flushed per line, plus a synthesised
`{"type": "system", "subtype": "init", "session_id": …, "acp": true}` line after `session/new`
and a final `{"type": "result", …, "acp": true}` line carrying the stop and cost fields. So the
readers of a Claude Code stream-json transcript (cost/stop parsing, host.py's session id) work
on it unchanged. The agent's stderr goes to `PATH.stderr`.

## Caveats from real agents

Probed 2026-11-30 (claude-agent-acp 0.113.0, opencode 1.19.6):

- **Cost is not universal.** claude-agent-acp streams `usage_update.cost`; opencode does not
  report cost at all, so its cost is unknown unless a price is configured.
- **Agents in their default unattended modes do not ask permission.** The permission policy is
  a guard for agents and modes that do ask; it is not a guarantee. The honesty guarantees
  (sealed test split, val-only gate) live in `cap_evolve` itself.
- **Model ids differ per agent** (aliases vs `provider/model`), hence the matching rules and the
  hard failure.
- opencode advertises `authMethods` even when its provider config needs no login; cap-evolve
  only reports authentication when `session/new` is actually rejected for it.
