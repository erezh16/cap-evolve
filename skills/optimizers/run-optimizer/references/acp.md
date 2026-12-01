# ACP transport (`transport: acp` rows)

**Contents:** [How it runs](#how-it-runs) · [Stop mapping](#stop-mapping) ·
[Cost](#cost) · [Budgets](#budgets-per-iteration) · [Permissions](#permissions-fs-and-terminal) ·
[Model selection](#model-selection) · [Transcript](#transcript) ·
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

Agent→client requests: `session/request_permission` is answered by cap-evolve's policy
(below); anything the client did not advertise (`fs/*`, `terminal/*` unless the row enables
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
| cancelled by our tool-call cap (`--budget`) | `error_max_turns` | `cancelled` | false | — |
| cancelled by our USD cap (`--usd-budget`) | `error_max_budget_usd` | `cancelled` | false | — |
| cancelled by our timeout (`--timeout`) | `error_timeout` | `cancelled` | false | — |

A native limit the row passed to the agent (`acp_session_meta`) that the agent reports as a
JSON-RPC error instead of a stopReason (claude-agent-acp: "Reached maximum budget ($X)",
"Reached maximum number of turns (N)") maps to `error_max_budget_usd` / `error_max_turns` with
`is_error: false` and exit 0, like a cancellation we caused.

If the agent ignores `session/cancel` and is killed after the grace period, the subtype is
still the cause of the cancel, with `is_error: false` and `terminal_reason: "cancel_ignored"`:
a kill cap-evolve caused is not an agent crash and is never retried. Budget cancellations exit
**0**, deliberately unlike the Claude CLI's non-zero exit on `--max-budget-usd`: the loop then
evaluates whatever partial edit the agent made, which is what a per-iteration cap is for.

`stop.num_turns` is the number of distinct tool calls. Permission requests cap-evolve rejected
appear in `stop.permission_denials` as `{tool_name, tool_input, kind, reason}`.

## Cost

In order of preference (`cost.source`):

1. `acp_usage_update`: the last `usage_update.cost` in USD (cumulative for the session).
2. `priced_tokens`: the prompt response's tokens priced, an **estimate** (`cost.note` says so).
   With an explicit price, `--price-in/--price-out` (from the spec's
   `optimizer_price_in/optimizer_price_out`) or else the row's `acp_price_in/acp_price_out`,
   USD per million tokens: `(input·in + cachedRead·0.1·in + cachedWrite·1.25·in + output·out)/1e6`.
   **0 is a valid price** (RITS, self-hosted) and yields `0.0`. Without one,
   `cap_evolve.pricing`'s list price for the model, if it knows the model.
3. `none`: `total_cost_usd: null`, a note that `max_optimizer_usd` is inert for this optimizer,
   and one `warning:` line on stderr.

`tokens` is the prompt response's `totalTokens`, else input + output + cachedRead + cachedWrite.
A cancelled turn's response carries zero usage, so its tokens are reported as `null`, never 0.
**Never read `usage_update.used` as tokens**: it is context-window occupancy.

## Budgets (per iteration)

ACP has no turn counter or budget, so cap-evolve enforces them client-side with
`session/cancel`, then waits `CAPEVOLVE_ACP_CANCEL_GRACE` seconds (default 30) for the turn to
end before killing the agent. The caps are **soft**: a model call already in flight can
overshoot slightly. The Claude CLI row's native `--max-budget-usd` stays available when an exact
cap matters, and the cumulative `max_optimizer_usd` (checked by the harness between iterations)
is the hard stop.

- `--budget N` (from `optimizer_max_turns`): the observable unit is a distinct tool call, and one
  assistant turn can issue several, so a tool-call cap is stricter than a turn cap. A row that
  passes the budget natively (`acp-claude`: `maxTurns` in `acp_session_meta`) has the agent
  enforce N turns exactly, and the client only backstops at `5·N` tool calls; any other row is
  cancelled past `N · acp_turn_factor` tool calls (default 2). The cap used is reported as
  `acp.tool_call_cap` (and `acp.tool_call_cap_source`).
- `--usd-budget X` (from `optimizer_usd_per_iter`): passed natively when the row's
  `acp_session_meta` has `"{usd}"` (`acp-claude`: `maxBudgetUsd`), and in any case cancelled
  once the running `usage_update.cost` reaches X. Only agents that stream cost DURING the turn
  have a running figure. For an agent that reports no cost the cap is **inert** (one `warning:`
  line, `acp.usd_cap_inert: true`); for one that reports cost only at the end of the turn, a
  non-native cap cannot act mid-turn (a warning, `acp.usd_cap_end_of_turn_only: true`).
- `--timeout S`: cancelled after S seconds. Default none: a host-mode turn may run for hours.

## Permissions, fs and terminal

Every `session/request_permission` is decided by `cap_evolve.acp_client.default_policy`:

- a shell command that detaches (`tail -f`, `nohup`, `disown`, `setsid`) or names the run's
  `splits.json` / `rollouts/test` is **rejected**;
- any path the request names outside the **allowed roots** (the workdir, plus `--allow-root` /
  `$CAPEVOLVE_ACP_ALLOWED_ROOTS`) is **rejected, reads included**: everything the optimizer
  needs is staged in its workdir, and the benchmark's own files (answers included) are not;
- a sealed or protected path (gold files, the run's `splits.json`, `rollouts/test/`, files named
  for a sealed test id, the spec's `protected_paths`) is **rejected**, read or write;
- everything else is allowed once.

The run comes from `--run-dir`, else `$CAPEVOLVE_RUN_DIR` (`cap-evolve run` and host.py export
it), else the walk up from the workdir. Agents in unattended modes (`bypassPermissions`,
opencode `build` with default permissions inside the cwd) do not ask, so this is an additional
guard. The honesty guarantees stay in core.

A row with `acp_client_fs: "true"` / `acp_client_terminal: "true"` advertises those client
capabilities. cap-evolve then serves `fs/read_text_file` / `fs/write_text_file` under the same
path rules, and `terminal/*` with cwd inside the workdir, output capped at `outputByteLimit`
(truncated from the beginning) and no time ceiling of its own. Every terminal is killed when
the session closes. No probed agent used either when advertised (2026-12-01), so no shipped row
sets them.

## Hosted agent mode and the conductor

`cap-evolve run --agent-driver <acp row>` (host.py) runs the whole agent-optimize loop as one
ACP session. The host forwards `--timeout` (or `$CAPEVOLVE_HOST_TIMEOUT`) as a graceful cancel,
keeping a process kill 120 s later as a backstop. It exports `CAPEVOLVE_RUN_DIR` and
`CAPEVOLVE_ACP_ALLOWED_ROOTS`: the run and project's common parent is the workdir, plus the
skills, the legacy loop doc, the interpreter's environment and core. It also raises opencode's
120 s shell-command default to the same 4 h ceiling Claude gets. The briefing's
`run_in_background` paragraph appears only for rows with `background_tasks: "true"`. The AO-2
conductor's proposer jobs run on any row. An ACP job's cost is billed from its transcript's
result line.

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

- **Cost is not universal.** claude-agent-acp reports `usage_update.cost`, but only at the end
  of a turn (its mid-turn `usage_update`s carry no cost); opencode does not
  report cost at all, so its cost is unknown unless a price is configured (on RITS, configure
  `optimizer_price_in: 0` / `optimizer_price_out: 0`).
- **A cancelled turn's response carries zero usage.** With a streamed cost, the last value
  before the cancel is the true cost; without one, the cancelled turn's spend is reported as
  unknown (`null`), never as 0, unless the configured price is a known 0.
- **Agents in their default unattended modes do not ask permission.** The permission policy is
  a guard for agents and modes that do ask; it is not a guarantee. The honesty guarantees
  (sealed test split, val-only gate) live in `cap_evolve` itself.
- **Model ids differ per agent** (aliases vs `provider/model`), hence the matching rules and the
  hard failure.
- opencode in `build` mode asks permission for any path outside its cwd (kind `other`) and,
  with `permission: ask`, for edits and bash. It ends its turn on a rejected permission.
- opencode advertises `authMethods` even when its provider config needs no login; cap-evolve
  only reports authentication when `session/new` is actually rejected for it.
