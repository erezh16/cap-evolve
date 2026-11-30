# Agent dependence in cap-evolve, and generalizing it to ACP

Status: findings and proposal, not implemented. Written against `main` @ `3083326a` (2026-11-30).

This note answers three questions:

1. Which cap-evolve stages or algorithms rely on an agent to orchestrate, optimize, or write
   code the run needs (adapters and so on)?
2. Do those stages use Claude Code by default?
3. Can they be generalized to any agent that speaks
   [ACP (Agent Client Protocol)](https://agentclientprotocol.com)?

**Short answers**

1. Yes, in four places. (a) The **interactive pipeline**: intake, implement-and-check (the agent
   writes the adapter), orchestrate, and the agent-mode loop. These run inside a host coding
   agent's conversation. (b) The **per-iteration optimizer** that every deterministic algorithm
   calls to propose edits: hill-climb, gepa, skillopt, evograph. (c) The **headless agent-mode
   host** (`agent-optimize/host.py`), where one long agent session runs the whole search. (d) The
   **AO-2 conductor**, which calls an agent for bounded one-shot proposer and merge-resolve jobs.
2. In practice yes. Some of it is a code default and some is convention. The design itself is
   already CLI-agnostic: a 15-row agent registry. But Claude Code is the only row with full
   support (budget caps, cost parsing, stop diagnostics, transcripts, parallel subagents, the
   session meter, the honesty hooks). Claude Code is also the code default for the headless host,
   the value CI hard-codes, and the optimizer in almost every committed example spec.
3. Yes, and it fits well. ACP can replace the "shell out to a CLI and scrape its stdout" layer
   with one typed protocol. Several Claude-Code-only features then become available from any ACP
   agent: cost via `usage_update`, stop reasons via `stopReason`, per-tool-call transcripts, model
   selection via `session/set_config_option`, cancellation via `session/cancel`, and permission
   policy via `session/request_permission`. A permission policy enforced by the client also
   becomes a host-agnostic replacement for the Claude Code hooks. Some gaps remain (no per-turn or
   per-dollar budget in the protocol, uneven agent support for optional features, adapter quality
   for Claude Code and Codex). These are manageable if ACP is added as a new registry row type
   rather than a rewrite.

---

## 1. Where cap-evolve relies on an agent

The table distinguishes the agent that **drives cap-evolve** (the subject of this note) from the
**agent under test**, which is what the benchmark measures. Some benchmark adapters run Claude
Code as the agent under test: SkillsBench/Harbor (`HARBOR_AGENT=claude-code`, `SKILLSBENCH_AGENT=claude`)
and the parsec `claude_t2.sh` arms. Those choices belong to the benchmark and are out of scope here.

| # | Stage | What the agent does | How it is invoked | Key code |
|---|---|---|---|---|
| A1 | **intake** (phase 1) | Interviews the user, mines the benchmark repo (fanning out subagents), and fills in `capevolve.yaml`, `PROJECT.md` and the adapter stub | A host agent's conversation runs the `SKILL.md` prose. The script only scaffolds. | [skills/phases/intake/SKILL.md](../skills/phases/intake/SKILL.md) |
| A2 | **implement-and-check** | **Writes the adapter.** It implements the 3 abstract methods (`run_target`, …) plus any hooks to override and any abstract methods a selected capability declares, then loops on `cap-evolve check` until it passes | Host agent conversation. `check.py` is the deterministic gate. | [skills/phases/implement-and-check/SKILL.md](../skills/phases/implement-and-check/SKILL.md), [core/cap_evolve/adapter.py](../core/cap_evolve/adapter.py) |
| A3 | **orchestrate** | Runs the phases in order end to end and enforces the hard gate and the stop rules | Host agent conversation (or `scripts/run.py --execute`, which only calls `cap-evolve run`) | [skills/orchestrate/orchestrate/SKILL.md](../skills/orchestrate/orchestrate/SKILL.md) |
| A4 | **Agent-mode loop** (`orchestration_mode: agent`) | **The agent is the optimizer.** It edits candidates, runs evals through the cap-evolve primitives, gates on val and seals | `cap-evolve run` runs check and baseline, then prints a handoff. The **same conversation** continues the loop by reading `agent-optimize/SKILL.md`. | [core/cap_evolve/cli.py:940-982](../core/cap_evolve/cli.py#L940-L982), [skills/algorithms/agent-optimize/SKILL.md](../skills/algorithms/agent-optimize/SKILL.md) |
| B | **Per-iteration optimizer** (deterministic mode) for `hill-climb`, `gepa`, `skillopt`, `evograph` | Proposes one candidate. It edits the files of a candidate copy in place, guided by `INSTRUCTIONS.md`, staged skills, traces and the ledger/journal. Edits can include new **code**: composite tools, scripts, MCP tools. | `cli.py` builds `run-optimizer --name <optimizer_skill> --json --workdir {workdir} --prompt {prompt}`, the algorithm calls it once per iteration, and `run-optimizer` runs the registry row's `command_template` as a subprocess | [core/cap_evolve/cli.py:716-750](../core/cap_evolve/cli.py#L716-L750), [skills/optimizers/run-optimizer/scripts/run.py](../skills/optimizers/run-optimizer/scripts/run.py), [skills/optimizers/registry.yaml](../skills/optimizers/registry.yaml) |
| C | **Headless agent-mode host** (`cap-evolve run --agent-driver <row>`) | Same job as A4, but unattended (CI). **One long agent session** runs the whole agent-optimize search, the evaluations and the gate. | `host.py` writes a briefing, calls `run-optimizer` with the chosen row, monitors a heartbeat, retries transient `api_error`s, reads stop diagnostics and seals the run itself if the agent did not | [skills/algorithms/agent-optimize/scripts/host.py](../skills/algorithms/agent-optimize/scripts/host.py), [watchdog.py](../skills/algorithms/agent-optimize/scripts/watchdog.py), [meter.py](../skills/algorithms/agent-optimize/scripts/meter.py) |
| D | **AO-2 conductor** (`ao_engine: conductor`) | Code runs the loop. The agent only gets **bounded one-shot jobs**: *propose* (edit a fresh copy of the parent) and *merge-resolve* (fix the conflicts that `merge_n` could not merge) | `conductor_backend.py` launches `run-optimizer --name <optimizer>` jobs | [conductor.py](../skills/algorithms/agent-optimize/scripts/conductor.py), [conductor_backend.py:127](../skills/algorithms/agent-optimize/scripts/conductor_backend.py#L127), [conductor_backend.py:303](../skills/algorithms/agent-optimize/scripts/conductor_backend.py#L303), [proposer.py](../skills/algorithms/agent-optimize/scripts/proposer.py) |
| E | Minor: skill-package trigger eval | A judge decides whether a skill description fires | Any shell command given as `--judge-cmd` (stdin prompt, stdout answer) | [skills/capabilities/skill-package/scripts/trigger_eval.py:75](../skills/capabilities/skill-package/scripts/trigger_eval.py#L75) |

Supporting machinery that is specific to agents:

- **Read-context staging**: `harness.OptimizerContext.inject()`. For the chosen registry row it
  copies the capability and diagnose skills into the agent's native skills directory
  (`skills_dir`: `.claude/skills`, `.agents/skills`, `.gemini/skills`, …). It also writes a
  pointer block into the agent's always-read instructions file (`instructions_file`: `CLAUDE.md`,
  `AGENTS.md`, `GEMINI.md`). See [core/cap_evolve/harness.py](../core/cap_evolve/harness.py)
  (around line 3588). [core/cap_evolve/types.py:48](../core/cap_evolve/types.py#L48) lists those
  per-agent directories as excluded from the capability.
- **Honesty hooks** (Claude Code plugin):
  [plugins/cap-evolve/hooks/hooks.json](../plugins/cap-evolve/hooks/hooks.json) registers
  `PreToolUse(Edit|Write|…)` → `deny_sealed_edits.py`, `PostToolUse(Bash)` → `goal_reminder.py`,
  `Stop`/`SubagentStop` → `require_green_check.py`, and `SessionStart` → `inject_router.py`. The
  same invariants are also enforced inside `cap_evolve`, so the hooks are an early guardrail that
  the model can see, not the only defense ([_hooklib.py](../plugins/cap-evolve/hooks/_hooklib.py)).
- **Subagent definitions**: [plugins/cap-evolve/agents/](../plugins/cap-evolve/agents/)
  (`cap-evolve-diagnoser`, `cap-evolve-proposer`) and
  [SUBAGENT_PATTERNS.md](../plugins/cap-evolve/docs/SUBAGENT_PATTERNS.md).

Deterministic and not agent-driven: splits, baseline, evaluate, gate, finalize/seal, report,
store and lineage. GEPA-style reflection in this repo goes through the same `--optimizer`
command, not a separate LLM client. No `anthropic`/`openai`/`litellm` client is imported in
`core/cap_evolve` for optimization.

## 2. Is Claude Code the default?

**The design is agent-neutral. The defaults and the depth of support are Claude Code.**

### Where Claude Code is the literal default

| Place | Default |
|---|---|
| `host.py --agent` | `default="claude-code"` ([host.py:1101](../skills/algorithms/agent-optimize/scripts/host.py#L1101)) |
| CI benchmark suite, agent-mode host | hard-coded `--agent claude-code` ([ci/benchmarks/lib/run_suite.sh:1231](../ci/benchmarks/lib/run_suite.sh#L1231)) |
| CI optimizer model | `OPTIMIZER_MODEL=claude-opus-4-8` ([run_suite.sh:48](../ci/benchmarks/lib/run_suite.sh#L48)); in `benchmarks.yml` the `optimizer_model` input is described as "the Claude Code optimizer's model" |
| CI provider wiring | exports `ANTHROPIC_BASE_URL`/`ANTHROPIC_AUTH_TOKEN` for the `claude` CLI, plus a per-job Anthropic Messages proxy for RITS ([run_suite.sh:203-240](../ci/benchmarks/lib/run_suite.sh#L203-L240), [rits_messages_proxy.sh](../ci/benchmarks/lib/rits_messages_proxy.sh)) |
| Committed example specs | `optimizer_skill: claude-code` in over 20 example and template specs. `mock` appears in about 5 (zero-API tests and the scaffold template). |
| Packaging of the interactive pipeline (A1–A4) | a **Claude Code plugin** (`.claude-plugin/marketplace.json`, `plugins/cap-evolve/.claude-plugin/plugin.json`, hooks via `${CLAUDE_PLUGIN_ROOT}`) |

### Where it is *not* the default

- `cap-evolve run` (deterministic) has no default optimizer: `optimizer_skill` is a required
  spec key ([cli.py:716](../core/cap_evolve/cli.py#L716)).
- The intake scaffold template defaults to `optimizer_skill: mock`
  ([benchmarks/_scaffold/project/capevolve.yaml](../benchmarks/_scaffold/project/capevolve.yaml)).
- The conductor defaults to the spec's `optimizer_skill`, or `mock` if that is unset
  ([conductor_backend.py:127](../skills/algorithms/agent-optimize/scripts/conductor_backend.py#L127)).
- `--agent-driver` is opt-in. Without it agent mode hands off to whichever agent is in the conversation.
- The skills follow the `SKILL.md` format, which most agent CLIs read natively. The plugin
  description says "host-agnostic".

### Features only the `claude-code` row has

The registry ([registry.yaml](../skills/optimizers/registry.yaml)) has 15 rows: `mock`,
`generic`, `claude-code`, `codex`, `gemini-cli`, `opencode`, `openclaw`, `ibm-bob`, `cursor`,
`droid`, `copilot`, `kimi`, `pi`, `antigravity`. Each row is a shell `command_template` plus
optional flags. Only `claude-code` sets all of the following:

| Feature | Registry key / code | Other rows |
|---|---|---|
| Per-iteration turn cap | `budget_flag: --max-turns {budget}` | all `""` |
| Per-iteration $ cap enforced by the CLI | `usd_budget_flag: --max-budget-usd {usd}` | all `""` |
| Turn-by-turn transcript | `transcript_flag: --output-format stream-json --verbose` | none |
| Parallel subagent fan-out | `parallel: "true"` (drives `{{PARALLEL_NOTE}}`) | none |
| Tool allow/deny policy | `--permission-mode acceptEdits --allowedTools Bash --disallowedTools Monitor` | ad hoc ("yolo", `--force`, `--dangerously-skip-permissions`) |
| Cost parsing | `parse_cost()` reads `total_cost_usd`, `usage.*`, `cache_*_input_tokens` ([run.py:106](../skills/optimizers/run-optimizer/scripts/run.py#L106)) | works only if the CLI's JSON happens to look similar. Most rows have `json_flag: ""`, so they report no cost. |
| Stop diagnostics | `_STOP_KEYS`: `subtype`, `num_turns`, `is_error`, `stop_reason`, `terminal_reason`, `permission_denials` ("verified on Claude Code 2.1.241", [run.py:232](../skills/optimizers/run-optimizer/scripts/run.py#L232)) | none |
| Background-task kill detection in host.py | parses `type: system, subtype: task_updated/task_notification` stream-json events | none |
| Per-decision cost metering | `meter.py` reads `~/.claude/projects/<slug>/<session>.jsonl` (`CLAUDE_CONFIG_DIR`) | none |
| Bash timeout lift | host sets `BASH_DEFAULT_TIMEOUT_MS`/`BASH_MAX_TIMEOUT_MS` to 4h ([host.py:278](../skills/algorithms/agent-optimize/scripts/host.py#L278)) | Claude Code env vars only. Other CLIs keep their own tool timeouts, so multi-hour evals may be killed. |
| Honesty hooks | Claude Code hook contract | none |

The other rows run, but cap-evolve sees less of what they did: no cost (so `max_optimizer_usd`
cannot be enforced), no stop reason, no transcript, and a weaker budget. This is the gap ACP
can close.

## 3. Generalizing to ACP

### 3.1 What ACP provides (spec as of Nov 2026)

ACP is JSON-RPC 2.0. The **client** (here, cap-evolve) launches the **agent** as a subprocess
and talks to it over stdio. Streamable HTTP/WebSocket transports are in RFD. The flow:

```
initialize            → protocolVersion, clientCapabilities {fs, terminal}, agentCapabilities
authenticate          (if the agent requires it)
session/new {cwd, mcpServers}   → sessionId, configOptions[] (model, mode, thought_level, …)
session/set_config_option {configId:"model", value}     (model selection, stabilized)
session/prompt {prompt: ContentBlock[]}  → {stopReason}
   ← session/update  (agent_message_chunk, agent_thought_chunk, tool_call, tool_call_update,
                      plan, usage_update {used, size, cost{amount,currency}}, compaction, subagent sessions, …)
   ← session/request_permission  (client chooses allow/reject per tool call)
   ← fs/read_text_file, fs/write_text_file, terminal/create|output|wait_for_exit|kill|release
session/cancel        (notification; turn ends with stopReason "cancelled")
session/load          (optional capability: resume a session)
```

`stopReason` is one of `end_turn`, `max_tokens`, `max_turn_requests`, `refusal`, `cancelled`.
Usage and cost come through `usage_update` (stabilized), which the agent MAY send. A parent
session's cost includes its subagents' costs. An "end-turn token usage" RFD is in progress.
There is an official Python SDK (`pip install agent-client-protocol`).

Agents that support ACP include **Gemini CLI, OpenCode, Goose, Kimi CLI, Qwen Code, Cline,
Factory Droid, Augment, Junie, Kiro, OpenHands, Mistral Vibe, OpenClaw, GitHub Copilot
(preview), Cursor**. Some need an adapter: **Claude** (`claude-agent-acp`, Zed's adapter on the
Claude Agent SDK), **Codex** (`codex-acp`) and **Pi** (`pi-acp`). This covers most of
cap-evolve's current registry and more. (Source: agentclientprotocol.com/overview/agents.)

### 3.2 Mapping cap-evolve's needs onto ACP

| cap-evolve needs | Today (CLI scraping) | With ACP |
|---|---|---|
| Launch an agent with a prompt in a workdir | `command_template` with `{prompt_text}`/`{workdir}`, argv capped at 96 KiB | `session/new{cwd: workdir}` + `session/prompt`. No argv limit and no prompt-to-file fallback. |
| Model selection | `{model}` token in argv, with a different flag per CLI | `session/set_config_option` with the option whose `category == "model"`, after checking the value is in `options`. One code path. |
| Cost / tokens (`max_optimizer_usd`, dashboard) | `parse_cost()` heuristics. Claude Code only. | `usage_update.cost` (+ `used`). Works for any agent that emits it. Keep the fallback for agents that do not. |
| Stop reason and "did it finish honestly" | Claude Code's `subtype`/`terminal_reason`/`is_error` | `stopReason` + JSON-RPC error on `session/prompt`. `max_turn_requests` ≈ `error_max_turns`. |
| Transcript | `--output-format stream-json`, Claude Code only | Log every `session/update` as JSONL. Same redaction as `_redact()`. |
| Per-iteration budget | `--max-turns` / `--max-budget-usd`, Claude Code only | **Not in the protocol.** Enforce on the client side: count `tool_call`s / watch `usage_update.cost` and send `session/cancel` when a cap is hit. This works for every agent, but enforcement is soft (only as fast as updates arrive). |
| Wall-clock timeout | `--timeout` kills the process | `session/cancel`, then kill the process after a grace period. The cancellation is clean, so a partial result is still recorded. |
| Tool policy (`acceptEdits`, allow Bash, deny `Monitor`) | per-CLI flags | `session/request_permission` is answered by cap-evolve's own policy: allow edits inside the workdir, allow terminal commands, **reject edits to sealed paths**, reject detach-style commands. Also `session/set_mode` / mode config option where available. |
| Honesty hooks (`deny_sealed_edits`, `goal_reminder`, `require_green_check`) | Claude Code hook contract | Partly reproducible **in the client**. Permission requests can deny sealed edits. If cap-evolve offers `fs/write_text_file`, every write it serves can be checked. A stop check can re-prompt when the agent ends a turn while `check` is red. This only covers agents that ask permission or use client fs. Agents that write directly to disk in "yolo" mode bypass it, as they do today. The core invariants in `cap_evolve` remain the real defense. |
| Long-running evals inside the agent's tool call | `BASH_MAX_TIMEOUT_MS`, Claude Code only | If cap-evolve advertises the **`terminal` capability**, the agent's shell commands run in cap-evolve's process (`terminal/create`, `wait_for_exit`), so cap-evolve sets the timeout, not the agent CLI. Agents that use their own built-in shell keep their limits. |
| Background-task kill / foreground contract (host.py #431) | parses Claude Code `task_updated` events | `tool_call_update` status plus terminal lifecycle. With client-owned terminals, cap-evolve sees every command directly. |
| Heartbeat / liveness (watchdog) | heartbeat file during a blocking `Popen` | Any `session/update` counts as liveness. The heartbeat file is unchanged. |
| Read-context staging (skills dir, `CLAUDE.md`/`AGENTS.md`) | `skills_dir` / `instructions_file` per row | Still needed, because ACP does not standardize where skills live. Keep the two keys on ACP rows. The "Agent Skills" and "Client-Provided System Prompt" RFDs may later allow sending these through the protocol. |
| MCP tools for the optimizer (e.g. a cap-evolve eval/gate MCP server) | not used | `session/new{mcpServers:[…]}` is a standard way to give *any* agent cap-evolve primitives as tools (`evaluate`, `gate`, `commit`, `measure`). This could make agent mode (A4/C) more robust than prose plus shell commands. |
| Parallel subagents (`parallel: true`) | Claude Code only | ACP has a "subagent sessions" update. Whether an agent can fan out is still agent-specific, so keep `parallel` as a per-row capability. cap-evolve can also run several ACP sessions itself (it already does in HC-2 and the conductor). |
| Resume after crash | rerun host.py; idempotent commit/seal | `session/load` where advertised (`loadSession`). Optional. Without it the current restart-from-files approach still works. |
| Interactive pipeline (A1–A4) | runs as a Claude Code plugin inside the user's agent | Separate issue, see §3.4 |

### 3.3 Proposed design: an `acp` row type, not a rewrite

The registry is already the single extension point: `cli.py`, every deterministic algorithm,
`host.py` and the conductor all go through `run-optimizer`. So ACP support can live behind it,
and nothing above it needs to change.

**Registry rows.** Add a `transport` key (default `cli`, unchanged behavior) and ACP-specific keys:

```yaml
acp-gemini:
  transport: acp
  acp_command: "gemini --experimental-acp"      # how to launch the ACP agent over stdio
  env_keys: "GEMINI_API_KEY"
  skills_dir: ".gemini/skills"
  instructions_file: "GEMINI.md"
  acp_mode: ""                 # optional: session mode / mode config value to select (e.g. an auto-edit mode)
  acp_client_terminal: "true"  # advertise the terminal capability so cap-evolve owns shell timeouts
  acp_client_fs: "false"       # advertise fs capability (enables write-time sealed-path checks)
  parallel: ""                 # unchanged meaning

acp-claude:
  transport: acp
  acp_command: "claude-agent-acp"   # Zed's adapter on the Claude Agent SDK
  env_keys: "ANTHROPIC_API_KEY"
  skills_dir: ".claude/skills"
  instructions_file: "CLAUDE.md"
  parallel: "true"

acp-generic:
  transport: acp
  acp_command: "${CAPEVOLVE_ACP_AGENT_CMD}"     # any ACP agent
```

**Runner.** `run-optimizer/scripts/run.py` branches on `transport`. A new `_acp_client.py`
(stdlib JSON-RPC over stdio is about 300 lines; or use the `agent-client-protocol` SDK as an
optional dependency so the core stays stdlib-only) would:

1. spawn `acp_command` with `cwd=workdir` and the env built by `_resolve_env_keys`
2. `initialize`, advertising the fs/terminal capabilities the row enables
3. `session/new{cwd: abs(workdir), mcpServers: [...]}`, then set model/mode through config options
4. `session/prompt` with the contents of `INSTRUCTIONS.md` as a text block
5. while the turn runs: stream every `session/update` to `--transcript`; add up
   `usage_update.cost`; count tool calls; answer `request_permission` from the policy; serve
   `fs/*`/`terminal/*`; send `session/cancel` when `--budget`/`--usd-budget`/`--timeout` is hit
6. return **the same JSON report** run-optimizer returns today (`rc`, `cost{usd,tokens,…}`,
   `stop{…}`, `transcript`), with `stop` mapped from `stopReason`. Every caller (algorithms,
   host.py, conductor, dashboard) is unchanged.

**host.py.** Its Claude-Code-specific parts need a branch on transport:
`task_updated` parsing becomes `tool_call_update`/terminal events. `meter.py`'s
`~/.claude` session-log reader becomes summing `usage_update`. `BASH_MAX_TIMEOUT_MS` is
replaced by client-owned terminals. Stop classification reads `stopReason`.
`_RETRYABLE_TERMINAL_REASONS` maps to a JSON-RPC error on `session/prompt` (or a crash), since
ACP has no `api_error` stop reason.

**Defaults.** Make the default host agent configurable (spec key or `CAPEVOLVE_AGENT` env)
instead of the literal `claude-code` in `host.py` and `run_suite.sh`. Add an `agent` workflow
input to `benchmarks.yml`. Rename `optimizer_model`'s description so it no longer says
"Claude Code optimizer".

**Interactive pipeline.** See §3.4.

### 3.4 The interactive pipeline (A1–A4) is a different problem

In A1–A4 cap-evolve is not the client. The user's agent is in charge, and cap-evolve is a set
of skills, scripts and hooks loaded into it. ACP does not make cap-evolve control that agent.
In ACP the *editor* is the client. Options:

- **Already mostly portable.** The phases are `SKILL.md` and Python scripts, which most
  ACP-capable agents (Gemini CLI, OpenCode, Goose, Codex, Kimi…) can load as skills or follow as
  instructions. What does not carry over is the Claude Code **plugin packaging**
  (`.claude-plugin`, `/cap-evolve:<skill>` commands, `${CLAUDE_PLUGIN_ROOT}` hooks, the two
  subagent definitions). Fix: an install step that copies `skills/` into the target agent's
  native skills directory and writes an `AGENTS.md`/`GEMINI.md` router equivalent to
  `inject_router.py`.
- **Honesty hooks without Claude Code.** Hooks are a Claude Code feature. The host-agnostic
  replacement is an **ACP proxy**
  ([RFD: Agent Extensions via ACP Proxies](https://agentclientprotocol.com/rfds/proxy-chains.md)):
  a small `cap-evolve-acp-proxy` sitting between any ACP editor (Zed, JetBrains, …) and any ACP
  agent. It would do the same work as the hooks: deny `fs/write_text_file` and permission
  requests that touch sealed paths, add the goal reminder after terminal commands, and refuse a
  turn end while `check` is red. That gives the hooks' guarantees to any editor and agent pair.
  Larger piece of work; optional.
- **cap-evolve primitives as MCP.** Exposing `evaluate`/`gate`/`commit`/`measure`/`finalize` as
  an MCP server works for every agent, ACP or not. It also reduces the agent-mode loop's reliance
  on long shell commands in prose (the root cause of #430/#431-style failures).

### 3.5 Risks and gaps

- **Optional features vary by agent.** `usage_update`, `session/load`, config options, modes,
  and fs/terminal delegation are all optional or new. An ACP row must degrade the way today's
  CLI rows do: no cost means `max_optimizer_usd` cannot be enforced, and the runner must say so
  loudly. Record `agentCapabilities` in the run dir so the dashboard can show what was measured.
- **No budget in the protocol.** Turn and $ caps become client-side cancellation. That is soft:
  one expensive model call can overshoot. Claude Code's native `--max-budget-usd` is stricter,
  so keep the `cli` `claude-code` row as the reference until the ACP row is shown to match.
- **Adapters for Claude and Codex.** `claude-agent-acp`/`codex-acp` sit on the vendors' SDKs and
  may differ from the CLIs: settings, hooks, `--disallowedTools`, cost fields, skill discovery.
  Every result recorded so far used the `claude` CLI, so any switch needs an A/B on the same
  spec before a claim like "ACP = parity" can be made.
- **Permission bypass.** Many agents' unattended mode skips `request_permission`. Then
  client-side policy (sealed-path denial, detach denial) never runs. Prefer modes that ask, plus
  client fs where the agent supports it. Never rely on the protocol alone for honesty. The core
  invariants (sealed split, val-only gate) stay in `cap_evolve`.
- **Dependency policy.** `core/cap_evolve` is stdlib-only. Either keep a small stdlib JSON-RPC
  client in `run-optimizer`, or make the SDK an optional extra (`cap-evolve[acp]`).
- **Model routing and CI providers.** The RITS/ETE-INT/ETE gateway wiring is currently
  Anthropic-Messages-shaped for the `claude` CLI. Each ACP agent configures its endpoint
  differently. The "Configurable LLM Providers" RFD may standardize this. Until then the env
  wiring stays per row.
- **ACP v2** is in draft. Target v1 (stable) and keep the client small so v2 changes stay local.

### 3.6 Suggested incremental plan

1. **ACP transport in `run-optimizer`** (`transport: acp`, `_acp_client.py`), one row
   (`acp-generic`), plus a mock ACP agent for the zero-API unit tier (like `_mock_apply.py`).
   Output contract unchanged, so the algorithms, host.py and conductor are untouched.
2. Rows for agents with native ACP that are already in the registry (`gemini-cli`, `opencode`,
   `kimi`, `droid`, `openclaw`, `copilot`) and the adapters (`claude-agent-acp`, `codex-acp`).
   Cost, stop reason and transcript then work for all of them.
3. Client-side budgets (turns/$/wall via `session/cancel`), the permission policy, and
   client-owned terminals (replacing `BASH_MAX_TIMEOUT_MS`).
4. Generalize host.py's Claude-Code-specific checks (`task_updated`, `meter.py`, stop
   classification). Make the default host agent configurable in host.py, `run_suite.sh` and
   `benchmarks.yml`.
5. A/B on the same benchmark: `claude-code` (cli) vs `acp-claude` to show parity. Then one
   non-Anthropic ACP agent through the same spec.
6. Optional: a cap-evolve MCP server for the loop primitives, and a `cap-evolve-acp-proxy` that
   brings the honesty hooks to any ACP editor and agent.

**Conclusion.** cap-evolve already routes every non-interactive agent call through a single
registry-backed runner. Adding ACP as a transport behind that runner is the smallest change
that turns "Claude Code is the only fully supported optimizer" into "any ACP agent is". Most of
the protocol features cap-evolve needs (cost, stop reason, transcript, model choice,
cancellation, permissions) are standard in ACP v1. What ACP lacks (hard budgets, uniform
support of optional features) can be handled on the client side, as long as each run records
what it could and could not enforce.
