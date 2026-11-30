# ACP agents for cap-evolve: justification, findings, design and implementation plan

| | |
|---|---|
| **Status** | Plan approved for implementation; **nothing below is implemented yet** unless a stage in §8 is marked done |
| **Branch** | `acp-agent` on `origin` (`git@github.com:erezh16/cap-evolve.git`), kept current with `upstream/main` (`git@github.com:skillberry-ai/cap-evolve.git`) |
| **Written against** | `upstream/main` @ `0e42d0fc` (2026-11-30) |
| **Goal** | Every place where cap-evolve itself uses a coding agent can use **any ACP-compliant agent**, with the same observability and safety Claude Code gets today, and Claude Code stops being a requirement. |

**Contents**

- [How to use this document](#how-to-use-this-document) (read first if you are picking this up cold)
- [§1 Why this work is needed](#1-why-this-work-is-needed)
- [§2 Where cap-evolve relies on an agent](#2-where-cap-evolve-relies-on-an-agent)
- [§3 Is Claude Code the default?](#3-is-claude-code-the-default)
- [§4 ACP and how it maps onto cap-evolve](#4-acp-and-how-it-maps-onto-cap-evolve)
- [§5 What real ACP agents actually do (probe results)](#5-what-real-acp-agents-actually-do-probe-results)
- [§6 Design decisions](#6-design-decisions)
- [§7 Test and verification protocol (shared by every stage)](#7-test-and-verification-protocol-shared-by-every-stage)
- [§8 Implementation plan, stage by stage](#8-implementation-plan-stage-by-stage)
- [§9 Risks, open questions, out of scope](#9-risks-open-questions-out-of-scope)
- [Appendix A: ACP messages cap-evolve uses](#appendix-a-acp-messages-cap-evolve-uses)
- [Appendix B: the probe client](#appendix-b-the-probe-client)
- [Appendix C: glossary](#appendix-c-glossary)

---

## How to use this document

This document is written for an agent (or engineer) with **no prior context**. It is meant to
be executed top to bottom.

1. Read §1–§6 once. They explain what exists, what ACP gives us, and the decisions already
   made. **Do not re-litigate §6.** If you discover that a decision is wrong, say so in the
   stage's commit message and amend §6 in the same commit.
2. Do the stages in §8 **in order**. Each stage ends with a commit that is pushed. **Every
   test, old and new, must pass before that commit** (§7 gives the exact commands). If an old
   test breaks, fix the code or the test. Never skip it, never mark it xfail without a written
   reason in the test itself.
3. After each stage, tick its line in the [progress table](#progress) and push. The next session
   then knows where to resume.

### Repository rules you must follow (from `CLAUDE.md`, `CONTRIBUTING.md`, `.claude/skills/open-pr`)

- **DCO**: every commit is made with `git commit -s`. CI fails unsigned commits.
- **Identity**: commit as the configured git user (`git config user.name` / `user.email`).
  **Do not add an AI co-author trailer** (`open-pr` skill, §2). (The first commit on this branch,
  `docs: agent dependence…`, has one; leave it, don't repeat it.)
- **Zero runtime dependencies in `core`** (`core/pyproject.toml` has `dependencies = []`).
  Everything here is stdlib. No `agent-client-protocol` pip dependency.
- **Skills stay host-agnostic**, and every skill `scripts/run.py` prints **exactly one JSON
  object on stdout**. stderr is relayed, never swallowed.
- **Honesty lives only in `core/cap_evolve`** (splits, val-only gate, sealed test). Nothing in
  this plan moves or weakens it. The ACP permission policy (Stage 4) is an *additional* guard.
- **Tests**: any change under `core/cap_evolve/`, `skills/*/*/scripts/` or `dashboard/backend/`
  needs a new or updated test (`.claude/skills/testing`).
- **Secrets**: `.env` (gitignored) holds RITS credentials. Never commit it, never print values,
  never write them into a transcript (run-optimizer's `_redact` must cover them, see Stage 2).
- Keep the branch current: `git fetch upstream && git merge upstream/main` at the start of each
  stage. Resolve conflicts, then re-run the stage gate.

### Environment facts (verified 2026-11-30 on the development machine)

| Thing | Value |
|---|---|
| Python for tests | `.venv/` in the worktree (gitignored). Create: `uv venv --python 3.11 .venv && uv pip install --python .venv/bin/python -e "./core[dev]" -e "./dashboard/backend[dev]" pytest-xdist` |
| Node / npm | v22, npm registry reachable |
| `claude` CLI | installed (`/usr/local/bin/claude`), reaches an Anthropic-compatible LiteLLM gateway through `ANTHROPIC_BASE_URL` / `ANTHROPIC_AUTH_TOKEN` (already in the environment) |
| `codex` CLI | installed |
| ACP agents | install pinned into a scratch dir: `mkdir -p /tmp/acp-tools && cd /tmp/acp-tools && npm init -y && npm i @agentclientprotocol/claude-agent-acp@0.113.0 opencode-ai@1.19.6`. Binaries: `/tmp/acp-tools/node_modules/.bin/{claude-agent-acp,opencode}` |
| Open model | **GLM-5.3 on RITS**: `.env` has `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `OPENAI_MODEL_NAME` (= `rits/zai-org/glm-5-3`), an OpenAI-compatible endpoint. Also `RITS_URL` and `RITS_API_KET` (sic, typo in the variable name). Load with `set -a; . ./.env; set +a` |
| Other gateway models | the Anthropic gateway also serves OpenAI-compatible `/v1/chat/completions`, e.g. `aws/gpt-oss-120b` (Apache-2.0) |
| Baseline test status | `core/tests`: 3311 passed, **1 pre-existing failure** (`test_spreadsheetbench_verify_turns.py::test_a_correction_supersedes_the_earlier_answer`, fixed in Stage 0); `dashboard/backend/tests` 62 passed; `ci/benchmarks/lib` 67 passed; manifest + skill lint clean; `ci/e2e_all_algorithms.sh` OK for all 5 algorithms |

---

## 1. Why this work is needed

cap-evolve's claim is that **its method** (honest splits, a val-only significance gate, a sealed
test, and search algorithms over capability edits) improves agents. Today nearly every result
it produces was obtained with one specific commercial coding agent as the optimizer. That
weakens the claim, limits who can use the tool, and ties its cost and roadmap to one vendor.
The reasons below are in priority order.

### 1.1 Agent choice without a quality penalty (usability)

Users and organisations standardise on different agents: Codex, Gemini CLI, Cline, OpenCode,
Goose, Copilot, Junie, internal agents. Some cannot use Claude Code at all because of
procurement, data policy or licensing. cap-evolve nominally supports 15 agent CLIs, but only the
`claude-code` row gets cost accounting, per-iteration budgets, stop diagnostics, transcripts and
parallel fan-out (§3). For everyone else:

- **`max_optimizer_usd` is silently inert.** No cost is parsed, so the budget that protects the
  user's money never triggers.
- **A stalled or crashed optimizer looks like "proposed nothing".** There is no stop reason and
  no transcript to diagnose it.
- **Iterations are unbounded.** There is no turn or dollar cap per iteration.

The goal is not "it runs with agent X", which is true today. It is the **same level of
usability** with agent X: costs, budgets, diagnostics and safety included. ACP standardises
exactly the signals cap-evolve needs (cost, stop reason, tool calls, cancellation, permissions),
so this becomes one implementation instead of fifteen.

### 1.2 Freedom to use non-Claude models, legally and technically cleanly

Pointing Claude Code at a non-Anthropic model is not a clean option.

- **Technically**, the `claude` CLI speaks only the Anthropic Messages API. The repo already
  needs a per-job Anthropic-Messages proxy just to reach RITS
  (`ci/benchmarks/lib/rits_messages_proxy.sh`), because RITS serves only OpenAI-compatible APIs.
  Every new provider means more translation glue, and features such as caching, reasoning and
  tool-call formats degrade unpredictably across the translation.
- **Legally**, running a vendor's proprietary agent against other vendors' models may conflict
  with its terms of use. It also puts a proprietary component on the critical path of work that
  is meant to be open.

With ACP, cap-evolve can drive an **open-source, permissively licensed agent** (e.g. OpenCode,
MIT-licensed) that talks to any OpenAI-compatible endpoint natively. Changing the model becomes
one configuration line, not a proxy. This was verified on 2026-11-30: OpenCode + GLM-5.3 on
RITS, and OpenCode + gpt-oss-120b (Apache-2.0), both completed an edit-and-shell task over ACP
with no Claude component involved (§5). Check each model's own licence before publishing results.

### 1.3 Proving the value of cap-evolve itself (scientific validity)

If every reported gain was produced by Claude Code as the optimizer, a reviewer can fairly ask
whether the gain comes from cap-evolve's method or from Claude Code's skill. The question gets
sharper in benchmarks where the agent under test is also Claude-based: the same model family
then proposes and is evaluated, and self-preference cannot be ruled out. Being able to swap the
optimizer agent supports three things:

- **Attribution.** The same spec, splits, gate and seal with different optimizer agents. Gains
  that persist across agents belong to the method.
- **Ablation.** Claude Code vs an open agent on the same model isolates the agent harness's
  contribution from the model's.
- **Independence.** A complete optimisation run with no Anthropic component at all is the
  strongest evidence that cap-evolve has standalone value.

### 1.4 Cost

Commercial agents with frontier models are the dominant optimizer cost. A single agent-mode
host session has billed several dollars per round in the runs recorded in `host.py`'s comments,
and benchmark tiers multiply that. An open agent with a model on RITS (no budget charge), on a
self-hosted vLLM endpoint, or a cheaper hosted open model can cut optimizer spend by an order of
magnitude or more. ACP also makes that spend **measurable** for every agent: `usage_update.cost`
when the agent reports it, and token × price otherwise (§6, D4). Cheaper runs then do not
become unmeasured runs.

### 1.5 Additional reasons

- **Lower maintenance and vendor risk.** Today's integration scrapes each CLI's stdout. The
  registry and run-optimizer carry comments documenting breakages tied to specific Claude Code
  versions (stream-json shapes, `task_updated` events, `permission_denials` "verified on Claude
  Code 2.1.241"). One standard, versioned protocol replaces most of that per-CLI parsing. A
  vendor changing a flag stops being able to break cap-evolve's accounting.
- **Honesty guardrails that do not depend on one host.** Today the sealed-split edit guard is a
  Claude Code hook. With ACP the client can see permission requests and can serve the agent's
  file writes and shell commands itself. cap-evolve then enforces its guardrails the same way
  for every agent that delegates those operations (§6, D6).
- **Data residency and security.** An open agent plus a self-hosted model keeps proprietary
  benchmarks, traces and capability code inside the organisation's infrastructure. This is a
  hard requirement for some enterprise users.

---

## 2. Where cap-evolve relies on an agent

The table distinguishes the agent that **drives cap-evolve** (the subject of this document)
from the **agent under test** that a benchmark measures. Some benchmark adapters run Claude Code
as the agent under test (SkillsBench/Harbor via `HARBOR_AGENT=claude-code`,
`SKILLSBENCH_AGENT=claude`; the parsec `claude_t2.sh` arms). Those belong to the benchmark and
are **out of scope**.

| # | Stage | What the agent does | How it is invoked | Key code |
|---|---|---|---|---|
| A1 | **intake** (phase 1) | Interviews the user, mines the benchmark repo (fanning out subagents), fills `capevolve.yaml`, `PROJECT.md` and the adapter stub | the host agent's conversation runs the `SKILL.md` prose; the script only scaffolds | [skills/phases/intake/SKILL.md](../skills/phases/intake/SKILL.md) |
| A2 | **implement-and-check** | **Writes the adapter**: the 3 abstract methods (`run_target`, …), any hooks to override and any abstract methods of selected capabilities, looping until `cap-evolve check` passes | host agent conversation; `check.py` is the deterministic gate | [skills/phases/implement-and-check/SKILL.md](../skills/phases/implement-and-check/SKILL.md), [core/cap_evolve/adapter.py](../core/cap_evolve/adapter.py) |
| A3 | **orchestrate** | Runs the phases in order and enforces the hard gate and the stop rules | host agent conversation (or `scripts/run.py --execute`, which only calls `cap-evolve run`) | [skills/orchestrate/orchestrate/SKILL.md](../skills/orchestrate/orchestrate/SKILL.md) |
| A4 | **Agent-mode loop** (`orchestration_mode: agent`) | **The agent is the optimizer**: edits candidates, runs evals through cap-evolve's primitives, gates on val, seals | `cap-evolve run` does check + baseline and prints a handoff; the **same conversation** continues the loop from `agent-optimize/SKILL.md` | [core/cap_evolve/cli.py:1015-1048](../core/cap_evolve/cli.py#L1015-L1048), [skills/algorithms/agent-optimize/SKILL.md](../skills/algorithms/agent-optimize/SKILL.md) |
| B | **Per-iteration optimizer** (deterministic mode) for `hill-climb`, `gepa`, `skillopt`, `evograph` | Proposes one candidate by editing a candidate copy in place, guided by `INSTRUCTIONS.md`, staged skills, traces and the ledger/journal; may write **code** (composite tools, scripts, MCP tools) | `cli.py` builds `run-optimizer --name <optimizer_skill> --json --workdir {workdir} --prompt {prompt}`; `harness.optimizer_from_command` runs it per iteration; run-optimizer runs the registry row's `command_template` | [core/cap_evolve/cli.py:786-820](../core/cap_evolve/cli.py#L786-L820), [core/cap_evolve/harness.py `optimizer_from_command`](../core/cap_evolve/harness.py), [skills/optimizers/run-optimizer/scripts/run.py](../skills/optimizers/run-optimizer/scripts/run.py), [skills/optimizers/registry.yaml](../skills/optimizers/registry.yaml) |
| C | **Headless agent-mode host** (`cap-evolve run --agent-driver <row>`) | Same as A4, unattended (CI): **one long agent session** runs the whole agent-optimize search, the evals and the gate | `host.py` renders a briefing, calls run-optimizer with the chosen row, keeps a heartbeat, retries transient `api_error`s, classifies the stop, and seals if the agent did not | [host.py](../skills/algorithms/agent-optimize/scripts/host.py), [watchdog.py](../skills/algorithms/agent-optimize/scripts/watchdog.py), [meter.py](../skills/algorithms/agent-optimize/scripts/meter.py) |
| D | **AO-2 conductor** (`ao_engine: conductor`) | Code runs the loop; the agent gets bounded one-shot jobs: *propose* (edit a fresh copy of the parent) and *merge-resolve* | `conductor_backend.py` launches `run-optimizer --name <optimizer>` jobs with `--budget`/`--usd-budget`/`--transcript` | [conductor.py](../skills/algorithms/agent-optimize/scripts/conductor.py), [conductor_backend.py:127](../skills/algorithms/agent-optimize/scripts/conductor_backend.py#L127), [conductor_backend.py:303](../skills/algorithms/agent-optimize/scripts/conductor_backend.py#L303) |
| E | Minor: skill-package trigger eval | A judge decides whether a skill description fires | any shell command via `--judge-cmd` (stdin prompt, stdout answer); not agent-specific | [trigger_eval.py:75](../skills/capabilities/skill-package/scripts/trigger_eval.py#L75) |

**Key structural fact:** B, C and D all go through **one runner**,
`skills/optimizers/run-optimizer/scripts/run.py`, with one output contract (§6, D2). That runner
is where ACP plugs in. A1–A4 are a different problem (§6, D11).

Agent-specific supporting machinery:

- **Read-context staging.** `harness.OptimizerContext.inject()` → `_inject_native_skills` copies
  capability and diagnose skills into the row's native `skills_dir` (`.claude/skills`,
  `.agents/skills`, `.gemini/skills`, `.opencode/skills`, …). It writes a pointer block into the
  row's `instructions_file` (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`) and copies
  `run-optimizer/references/<row>.md` to `./guidance/optimizer/`
  ([harness.py, "NATIVE per-agent skill injection"](../core/cap_evolve/harness.py)).
  `types.py` excludes those dirs from the capability.
- **Parallel fan-out note.** `harness._optimizer_parallel` reads the row's `parallel: "true"`
  (only `claude-code` today) to choose the `{{PARALLEL_NOTE}}` text.
- **Cost metering outside run-optimizer.**
  - `agent-optimize/scripts/meter.py` reads Claude Code's session log
    (`~/.claude/projects/<slug>/<session>.jsonl`) for per-decision tokens.
  - `core/cap_evolve/optimizer_cost.py` harvests the same logs for conversational runs.
    `commit.py` calls both.
- **Honesty hooks** (Claude Code plugin):
  [plugins/cap-evolve/hooks/hooks.json](../plugins/cap-evolve/hooks/hooks.json) registers
  `PreToolUse(Edit|Write|…)` → `deny_sealed_edits.py`, `PostToolUse(Bash)` → `goal_reminder.py`,
  `Stop`/`SubagentStop` → `require_green_check.py`, `SessionStart` → `inject_router.py`. The same
  invariants are also enforced inside `cap_evolve`; the hooks are an early guard the model can see.
- **Subagent definitions**: [plugins/cap-evolve/agents/](../plugins/cap-evolve/agents/).

Not agent-driven (deterministic): splits, baseline, evaluate, gate, finalize/seal, report, store,
lineage. GEPA-style reflection goes through the same `--optimizer` command. `core/cap_evolve`
imports no LLM client for optimisation.

## 3. Is Claude Code the default?

**The design is agent-neutral; the defaults and the depth of support are Claude Code.**

### 3.1 Where Claude Code is the literal default

| Place | Default |
|---|---|
| `host.py --agent` | `default="claude-code"` ([host.py:1104](../skills/algorithms/agent-optimize/scripts/host.py#L1104)) |
| CI benchmark suite, agent-mode host | hard-coded `--agent claude-code` ([run_suite.sh:1251](../ci/benchmarks/lib/run_suite.sh#L1251)) |
| CI generated spec | `optimizer_skill: claude-code` in the heredoc that writes every benchmark's `capevolve.yaml` ([run_suite.sh](../ci/benchmarks/lib/run_suite.sh), `cat > "$PROJ/capevolve.yaml"`) |
| CI optimizer model | `OPTIMIZER_MODEL=claude-opus-4-8` ([run_suite.sh:48](../ci/benchmarks/lib/run_suite.sh#L48)); `benchmarks.yml`'s `optimizer_model` input is described as "the Claude Code optimizer's model" |
| CI provider wiring | exports `ANTHROPIC_BASE_URL`/`ANTHROPIC_AUTH_TOKEN` for the `claude` CLI, plus a per-job Anthropic-Messages proxy for RITS ([run_suite.sh:203-240](../ci/benchmarks/lib/run_suite.sh#L203-L240), [rits_messages_proxy.sh](../ci/benchmarks/lib/rits_messages_proxy.sh)) |
| CI setup | `ci_setup.sh` installs `@anthropic-ai/claude-code` if `claude` is missing and aborts without it |
| Committed example specs | `optimizer_skill: claude-code` in over 20 example and template specs; `mock` in ~5 (zero-API tests, the scaffold template) |
| Interactive pipeline packaging (A1–A4) | a **Claude Code plugin** (`.claude-plugin/marketplace.json`, `plugins/cap-evolve/.claude-plugin/plugin.json`, hooks via `${CLAUDE_PLUGIN_ROOT}`) |

### 3.2 Where it is *not* the default

- `cap-evolve run` (deterministic) has no default: `optimizer_skill` is a required spec key
  ([cli.py:786](../core/cap_evolve/cli.py#L786)).
- The intake scaffold template uses `optimizer_skill: mock`
  ([benchmarks/_scaffold/project/capevolve.yaml](../benchmarks/_scaffold/project/capevolve.yaml)).
- The conductor uses the spec's `optimizer_skill`, else `mock`.
- `--agent-driver` is opt-in. Without it, agent mode hands off to whoever is in the conversation.
- Skills are `SKILL.md` + scripts. No phase or algorithm `SKILL.md` mentions Claude (checked with
  grep). `install.sh --host <name>` already installs them for codex, opencode and others.

### 3.3 Features only the `claude-code` row has

The registry ([registry.yaml](../skills/optimizers/registry.yaml)) has 15 rows: `mock`,
`generic`, `claude-code`, `codex`, `gemini-cli`, `opencode`, `openclaw`, `ibm-bob`, `cursor`,
`droid`, `copilot`, `kimi`, `pi`, `antigravity`. Each row is a shell `command_template` plus
optional flags. Only `claude-code` has all of these:

| Feature | Registry key / code | Other rows |
|---|---|---|
| Per-iteration turn cap | `budget_flag: --max-turns {budget}` | all `""` |
| Per-iteration $ cap enforced by the CLI | `usd_budget_flag: --max-budget-usd {usd}` | all `""` |
| Turn-by-turn transcript | `transcript_flag: --output-format stream-json --verbose` | none |
| Parallel subagent fan-out | `parallel: "true"` | none |
| Tool policy | `--permission-mode acceptEdits --allowedTools Bash --disallowedTools Monitor` | ad hoc ("yolo", `--force`, …) |
| Cost parsing | `parse_cost()` reads `total_cost_usd`, `usage.*`, `cache_*_input_tokens` | only if a CLI's JSON happens to look similar; most rows have `json_flag: ""`, so no cost at all |
| Stop diagnostics | `_STOP_KEYS`: `subtype`, `num_turns`, `is_error`, `stop_reason`, `terminal_reason`, `permission_denials` | none |
| Background-task kill detection (host.py) | parses `type: system, subtype: task_updated/task_notification` | none |
| Per-decision metering | `meter.py` / `optimizer_cost.py` read `~/.claude/projects/…` | none |
| Bash timeout lift | host sets `BASH_DEFAULT_TIMEOUT_MS`/`BASH_MAX_TIMEOUT_MS` to 4 h ([host.py:278](../skills/algorithms/agent-optimize/scripts/host.py#L278)) | Claude Code env vars only |
| Honesty hooks | Claude Code hook contract | none |

---

## 4. ACP and how it maps onto cap-evolve

### 4.1 The protocol in brief (ACP v1, stable; v2 in draft)

ACP is JSON-RPC 2.0. The **client** (cap-evolve) spawns the **agent** as a subprocess and talks
to it over stdio with newline-delimited JSON. Sources: <https://agentclientprotocol.com>
(overview, prompt-turn, session-config-options, agents pages, retrieved 2026-11-30).

```
client → initialize {protocolVersion: 1, clientCapabilities: {fs:{readTextFile,writeTextFile}, terminal}}
       ← {protocolVersion, agentCapabilities{loadSession, promptCapabilities, mcpCapabilities, sessionCapabilities}, authMethods, agentInfo}
client → authenticate (only if the agent requires it)
client → session/new {cwd: <absolute>, mcpServers: []}
       ← {sessionId, configOptions[]: {id, category: model|mode|thought_level|speed|model_config, type, currentValue, options[]}, modes?}
client → session/set_config_option {sessionId, configId, value}      (model / mode selection)
client → session/prompt {sessionId, prompt: [{type: "text", text}]}
       ← session/update notifications, any number:
           agent_message_chunk, agent_thought_chunk, tool_call, tool_call_update, plan,
           usage_update {used, size, cost?: {amount, currency}}, available_commands_update,
           session_info_update, current_mode_update, …
       ← agent→client requests the client must answer:
           session/request_permission {toolCall, options[{optionId, kind: allow_once|allow_always|reject_once|reject_always}]}
           fs/read_text_file, fs/write_text_file          (only if the client advertised fs)
           terminal/create|output|wait_for_exit|kill|release   (only if the client advertised terminal)
       ← response {stopReason: end_turn|max_tokens|max_turn_requests|refusal|cancelled, usage?: {...}}
client → session/cancel {sessionId}   (notification; the pending prompt then returns stopReason "cancelled")
```

Conventions: absolute paths, 1-based lines, camelCase keys, snake_case discriminators. The
extension points are `_meta` objects and `_`-prefixed methods. Unknown methods get JSON-RPC error
`-32601`.

**Agents with ACP support** (agentclientprotocol.com/overview/agents): natively Gemini CLI,
OpenCode, Goose, Kimi CLI, Qwen Code, Cline, Factory Droid, Augment, Junie, Kiro, OpenHands,
Mistral Vibe, OpenClaw, GitHub Copilot (preview), Cursor and more. Through adapters: **Claude**
(`@agentclientprotocol/claude-agent-acp`, on the Claude Agent SDK), **Codex**
(`@zed-industries/codex-acp`), **Pi** (`pi-acp`).

### 4.2 Mapping cap-evolve's needs onto ACP

| cap-evolve needs | Today (CLI scraping) | With ACP |
|---|---|---|
| Launch with a prompt in a workdir | `command_template` with `{prompt_text}`/`{workdir}`; argv capped at 96 KiB | `session/new{cwd}` + `session/prompt`; no argv limit |
| Model selection | `{model}` in argv, a different flag per CLI | the config option with `category: model` (§6, D8) |
| Cost / tokens | `parse_cost()` heuristics, Claude Code only | `usage_update.cost`, else prompt-response `usage` × price (§6, D4) |
| Stop reason | Claude Code's `subtype`/`terminal_reason`/`is_error` | `stopReason` + JSON-RPC errors, normalised into the same keys (§6, D3) |
| Transcript | `stream-json`, Claude Code only | every JSON-RPC message as JSONL (§6, D9) |
| Per-iteration turn / $ budget | `--max-turns` / `--max-budget-usd`, Claude Code only | not in the protocol; cap-evolve counts tool calls and cost and sends `session/cancel` (§6, D5); verified prompt (§5) |
| Wall-clock timeout | kill the process | `session/cancel`, then a grace period, then kill |
| Tool policy | per-CLI flags | `session/request_permission` answered by cap-evolve's policy, plus a mode config option (§6, D6) |
| Long evals inside the agent's shell | `BASH_MAX_TIMEOUT_MS` (Claude Code only) | client-owned `terminal/*` where the agent delegates; otherwise the agent's own limit (§6, D7) |
| Liveness (watchdog) | heartbeat during a blocking subprocess | unchanged; any `session/update` also counts |
| Skill staging | `skills_dir` / `instructions_file` per row | unchanged: ACP does not standardise skill locations |
| Parallel subagents | `parallel: "true"`, Claude Code only | unchanged per-row capability flag |
| Resume after crash | rerun host.py (idempotent commit/seal) | unchanged; `session/load` is optional and not needed |

---

## 5. What real ACP agents actually do (probe results)

A ~70-line stdlib client ([Appendix B](#appendix-b-the-probe-client)) was run on 2026-11-30
against real agents. The task: "append a line to `a.txt` with your edit tool, run `wc -l` in the
shell, report". Results:

| | `claude-agent-acp` 0.113.0 (Claude gateway, Opus 5.5) | `opencode acp` 1.19.6 + **GLM-5.3** (RITS) | `opencode acp` + gpt-oss-120b (gateway) |
|---|---|---|---|
| Task completed, file edited | yes, 7.0 s | yes, 6.7 s | yes, 6.4 s |
| `stopReason` | `end_turn` | `end_turn` | `end_turn` |
| `usage` on the prompt response | `{inputTokens, outputTokens, cachedReadTokens, cachedWriteTokens, totalTokens}` | `{inputTokens, outputTokens, totalTokens, cachedReadTokens}` | `{inputTokens, outputTokens, totalTokens}` |
| `usage_update` with **cost** | **yes**, cumulative USD (`cost: {amount: 0.3119, currency: "USD"}`) | **no** `usage_update` at all | **no** |
| `configOptions` | `model` (aliases `default/opus/sonnet/haiku/fable`; the gateway id is only in `description`, e.g. "Custom Opus model (aws/claude-opus-5-5[1m])"), `effort` (`thought_level`), `fast` (`speed`), `mode` (`default/acceptEdits/plan/auto/bypassPermissions`, current `auto`) | `model` (values are `provider/model`, e.g. `rits/rits/zai-org/glm-5-3`), `mode` (`build`, `plan`) | same as left |
| `session/request_permission` received | none (mode `auto`) | none (mode `build`, default permissions) | none |
| `session/update` kinds seen | `tool_call`, `tool_call_update`, `agent_message_chunk`, `usage_update`, `available_commands_update`, `session_info_update` | `tool_call`, `tool_call_update`, `agent_message_chunk`, `agent_thought_chunk`, `available_commands_update` | same |
| Extra agent→client requests | `_auth/status_update`, `auth/status_update` (must be answered or ignored gracefully) | none | none |
| `session/cancel` honoured | not probed | **yes**: cancelled mid `sleep 60` at exactly 4.0 s, `stopReason: cancelled`; **usage in that response was all zeros** | not probed |
| Agent-specific extension | `_meta.claudeCode.options` on `session/new` is passed to the Claude Agent SDK (`maxTurns`, tools, `env`, …) | none needed | |
| Configuration | uses the environment's `ANTHROPIC_*` variables | `OPENCODE_CONFIG=<file>` with an `@ai-sdk/openai-compatible` provider (§7.3) | same |

**Consequences for the design (folded into §6):**

1. **Cost is not universal.** Use `usage_update.cost` when present, otherwise price the tokens.
   Self-hosted or RITS models need an explicit price (possibly 0) to make `max_optimizer_usd`
   meaningful.
2. **A cancelled turn's response carries no usage.** The client must keep its own running totals
   from `usage_update` and earlier responses.
3. **Agents in their default unattended modes do not ask permission.** The permission policy is a
   guard for agents and modes that do ask. It must not be presented as a guarantee.
4. **Model ids differ per agent** (aliases vs `provider/model`), so model selection needs a
   matching rule and a hard error when nothing matches.
5. **Unknown agent→client requests must be answered** (error `-32601`) or the agent may block.

---

## 6. Design decisions

These are settled. Each stage in §8 implements part of them.

**D1. A stdlib ACP client in core.**
New module `core/cap_evolve/acp_client.py`: JSON-RPC 2.0 over the agent's stdio, a reader thread,
request/response correlation, notification dispatch, and handlers for agent→client requests. No
third-party dependency. It lives in core because run-optimizer, host.py, meter.py and tests all
need it, and skill scripts already import `cap_evolve` through `_bootstrap`. Public surface
(names are binding, so later stages and tests can rely on them):

```python
class AcpError(Exception): ...            # .code, .message, .data (JSON-RPC error)
class AcpAgentExited(AcpError): ...       # agent process died; .returncode, .stderr_tail

@dataclass
class TurnResult:
    stop_reason: str | None               # ACP stopReason, or None if the turn errored
    cancelled_by: str | None              # None | "turns" | "usd" | "timeout"
    error: dict | None                    # JSON-RPC error object if session/prompt failed
    usage: dict                           # last non-empty prompt-response usage
    cost_usd: float | None                # last usage_update.cost.amount with currency USD
    tool_calls: int                       # distinct toolCallIds seen
    permission_requests: list[dict]       # {tool, kind, decision, reason}
    seconds: float

class AcpSession:
    def __init__(self, argv, *, cwd, env, transcript=None, redact=lambda s: s,
                 client_fs=False, client_terminal=False, policy=None): ...
    def start(self) -> dict                         # initialize (+ authenticate if required) → agent info/capabilities
    def new_session(self, *, meta=None) -> dict     # session/new; returns configOptions/modes
    def set_option(self, category_or_id, value)     # session/set_config_option (falls back to session/set_mode for category "mode")
    def prompt(self, text, *, max_tool_calls=None, max_usd=None, timeout=None) -> TurnResult
    def close(self, grace=5.0)                      # close stdin, terminate, then kill
```

**D2. ACP is a transport behind run-optimizer, selected per registry row.**
A row with `transport: acp` is run by the ACP client. Rows without it (the default `cli`) keep
their current behaviour **byte-for-byte**. run-optimizer's stdout contract is unchanged, so
`harness.optimizer_from_command`, `_parse_optimizer_cost`, host.py, the conductor and the
dashboard need no change to consume ACP results:

```json
{"optimizer": "...", "cli_present": true, "returncode": 0, "auth_present": [...],
 "stdout_tail": "...", "stderr_tail": "...",
 "transcript": {"path": "...", "bytes": 0, "lines": 0},
 "cost":  {"total_cost_usd": 0.31, "tokens": 157409, "cache_read_tokens": 99423, "cache_creation_tokens": 52602, "source": "acp_usage_update|priced_tokens|none", "note": "..."},
 "stop":  {"subtype": "success", "stop_reason": "end_turn", "num_turns": 7, "is_error": false, "terminal_reason": null},
 "acp":   {"agent": {"name": "...", "version": "..."}, "stop_reason": "end_turn", "cancelled_by": null,
           "tool_calls": 7, "permission_requests": [], "model": "...", "mode": "..."}}
```

`stdout_tail` holds the agent's concatenated final `agent_message_chunk` text (last 800 chars).
`returncode` is 0 for a turn that ended normally (any `stopReason`, including budget
cancellations, which mirrors `claude --max-turns` exiting 0). It is 1 for a JSON-RPC error on
`session/prompt` or an agent crash. It is 2 for setup errors (agent binary missing, `initialize`
failed, no model match), matching run-optimizer's existing exit-2 cases.

New registry keys (all scalar strings, as the stdlib YAML reader requires):

| Key | Meaning |
|---|---|
| `transport` | `acp` (absent = `cli`) |
| `acp_command` | argv string to launch the agent over stdio; `${VAR}` expanded; `{model}` allowed |
| `acp_mode` | value for the `mode` config option (or `session/set_mode`), e.g. `bypassPermissions`, `build`; empty = leave the agent's default |
| `acp_session_meta` | optional JSON object string passed as `_meta` on `session/new`; `{budget}`/`{usd}` placeholders rendered (used for `claudeCode.options.maxTurns`) |
| `acp_model_env` | optional env var to set to the model instead of / in addition to the config option (e.g. `ANTHROPIC_MODEL`) |
| `acp_client_fs`, `acp_client_terminal` | `"true"` to advertise these client capabilities (Stage 4) |
| `acp_price_in`, `acp_price_out` | optional USD per million tokens for D4 pricing when the agent reports no cost |
| existing `env_keys`, `install_url`, `auth_notes`, `skills_dir`, `instructions_file`, `parallel`, `offline` | same meaning as today |

**D3. Stop normalisation.**
ACP outcomes map into the keys host.py already reads, so its classification (crash, turn-limited,
voluntary, finished, retryable) works unchanged:

| ACP outcome | `stop.subtype` | `stop.stop_reason` | `is_error` | `terminal_reason` |
|---|---|---|---|---|
| `end_turn` | `success` | `end_turn` | false | — |
| `max_turn_requests` (agent's own cap) | `error_max_turns` | `max_turn_requests` | false | — |
| cancelled by our tool-call budget | `error_max_turns` | `cancelled` | false | — |
| cancelled by our USD budget | `error_max_budget_usd` | `cancelled` | false | — |
| cancelled by our timeout | `error_timeout` | `cancelled` | false | — |
| `max_tokens` | `error_max_tokens` | `max_tokens` | false | — |
| `refusal` | `error_refusal` | `refusal` | false | — |
| JSON-RPC error whose message looks transient (HTTP 429/5xx, rate limit, overloaded, timeout, connection reset/refused, DNS) | `error_during_execution` | — | true | `api_error` |
| any other JSON-RPC error, or agent exited mid-turn | `error_during_execution` | — | true | `agent_error` |

`num_turns` = number of distinct tool calls (D5). `api_error` is the value host.py's
`_RETRYABLE_TERMINAL_REASONS` already retries.

**D4. Cost, in order of preference.**
1. The last `usage_update.cost` with `currency == "USD"` (cumulative for the session per the ACP
   spec, including subagents) → `source: acp_usage_update`.
2. Otherwise, tokens from the last non-zero prompt-response `usage`, priced with
   `cap_evolve.pricing.token_cost(model, in, out)`. Price overrides, in precedence order: spec
   keys `optimizer_price_in`/`optimizer_price_out` (passed by `cli.py` as run-optimizer
   `--price-in/--price-out`), then row `acp_price_in/out`, then the pricing table →
   `source: priced_tokens`. Cached-read tokens are charged at 10% of the input price, the same
   weight `meter.py` uses. Document that this is an estimate.
3. Otherwise `total_cost_usd: null` with `source: none` and a **note that `max_optimizer_usd` is
   inert for this optimizer**. Also print a one-line `warning:` to stderr once per run-optimizer
   invocation.
   A zero price (e.g. RITS) is a legitimate configured value and yields `0.0`, not `null`.
`tokens` = `totalTokens` (else input + output + cached). If a turn was cancelled and its
response reported zeros, keep the totals accumulated before the cancel.

**D5. Client-side budgets.**
- `--budget N` (turns) → cancel when the number of distinct `tool_call` ids exceeds N. ACP has no
  "turn" counter. Tool calls are the closest observable unit, and they are what drives cost. For
  rows with `acp_session_meta`, `{budget}` is also passed natively (claude adapter:
  `{"claudeCode":{"options":{"maxTurns":{budget}}}}`).
- `--usd-budget X` → cancel when the D4 running cost (1 or 2) reaches X. When no cost source
  exists, the cap is inert: log a warning, do not pretend.
- `--timeout S` (new run-optimizer flag; host.py already has `--timeout`) → cancel at S seconds.
- After `session/cancel`, wait `ACP_CANCEL_GRACE` (default 30 s) for the prompt response, then
  terminate and kill the process. Budget cancellation is soft: an in-flight model call may
  overshoot slightly. Document this next to the Claude CLI's native `--max-budget-usd`.

**D6. Permission policy (client-side guard).**
Every `session/request_permission` is decided by `cap_evolve.acp_client.default_policy`:
- **Reject** a write or edit whose target is outside the workdir (plus any extra allowed roots),
  or that matches the run's sealed or protected paths (the same patterns
  `plugins/cap-evolve/hooks/deny_sealed_edits.py` uses; factor them into a shared core helper
  rather than copying).
- **Reject** execute-kind requests whose command matches host.py's `_DETACH_COMMAND_PATTERNS`
  (`tail -f`, `nohup`, `disown`, `setsid`).
- **Allow** everything else (`allow_once`).
Every decision is recorded in `TurnResult.permission_requests`, surfaced as `stop.permission_denials`
for denials (host.py already reports those), and logged in the transcript. Because agents in
unattended modes may never ask (§5), the real guarantees stay in core (sealed split, val-only gate).

**D7. Client capabilities (fs, terminal), opt-in per row.**
When `acp_client_fs` is set, cap-evolve serves `fs/read_text_file` and `fs/write_text_file`
inside the workdir, applying the D6 path rules to writes. When `acp_client_terminal` is set,
cap-evolve serves `terminal/*`: it runs the command with cwd inside the workdir, buffers output
up to the requested `outputByteLimit`, and sets **no 10-minute ceiling** (it uses the D5 timeout).
That replaces `BASH_MAX_TIMEOUT_MS` for agents that delegate terminals. Both are off by default
until a real agent is shown to use them (Stage 4 verifies).

**D8. Model selection.**
With `--model M`, after `session/new`, find the config option with `category == "model"` (or
`id == "model"`). Pick the option value, in order:
1. exact `value == M`;
2. `value` ends with `/M` (e.g. opencode's `provider/M`);
3. `M` appears in the option's `name` or `description` (claude adapter: "Custom Opus model
   (aws/claude-opus-5-5…)");
4. if the row has `acp_model_env`, set that env var to M before spawning and accept the agent's
   current value.
If none applies, **fail with exit 2** and list the available values. Silently running another
model would invalidate the run. The selected value is reported in `acp.model`.

**D9. Transcript.**
`--transcript PATH` writes every JSON-RPC message in both directions as JSONL (`{"dir": "in"|"out",
"t": <epoch>, ...message}`), redacted with the same `_redact`, streamed line by line. The final
line is a synthesised result object:

```json
{"type": "result", "subtype": "...", "stop_reason": "...", "is_error": false, "num_turns": 7,
 "total_cost_usd": 0.31, "usage": {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
 "session_id": "...", "acp": true}
```

That keeps existing transcript readers working: `parse_cost` and `_stop_info` read the result
object, host.py finds `session_id`, and `_mass_kill_events` simply finds no Claude task events.
`meter.py` gains an ACP branch that sums `usage_update`/prompt usage per checkpoint (Stage 5).

**D10. Registry rows shipped.**
- `acp-mock`: offline, a shipped ACP agent `_mock_acp_agent.py` that applies `mock_script.json`
  edits through the same `_mock_apply.apply_edits`. It emits tool calls, `usage_update` with cost,
  and optional permission and terminal requests, all driven by its script. It is the zero-API test
  vehicle.
- `acp-generic`: `acp_command: "${CAPEVOLVE_ACP_AGENT_CMD}"`, for any ACP agent.
- `acp-claude`: `npx -y @agentclientprotocol/claude-agent-acp@<pinned>` (or `claude-agent-acp`
  on PATH), `acp_mode: bypassPermissions`, `skills_dir: .claude/skills`,
  `instructions_file: CLAUDE.md`, `parallel: "true"`,
  `acp_session_meta: {"claudeCode":{"options":{"maxTurns":{budget}}}}`.
- `acp-opencode`: `opencode acp`, `acp_mode: build`, `skills_dir: .opencode/skills`,
  `instructions_file: AGENTS.md`, configured with `OPENCODE_CONFIG` (§7.3).
- `acp-codex` (`@zed-industries/codex-acp`), `acp-gemini` (`gemini --experimental-acp`): shipped
  as rows with references docs. They are marked *unverified* in their `auth_notes` until someone
  runs them. Do not claim support that has not been tested.
- Existing CLI rows stay. `claude-code` (CLI) is kept for reproducing historical results.

**D11. The interactive pipeline (A1–A4) is out of the core scope.**
There, cap-evolve is not the ACP client; the user's agent or editor is. This plan only makes the
skills easier to install for non-Claude hosts and documents the limits (Stage 8). A
host-agnostic honesty proxy (an ACP proxy between any editor and any agent) is future work (§9).

**D12. Defaults.**
- `host.py --agent` and `cap-evolve run --agent-driver` default to `$CAPEVOLVE_AGENT`, else spec
  `agent_driver`, else `claude-code` (unchanged until Stage 7).
- CI gains an `optimizer` workflow input (default `claude-code` until Stage 7).
- **Flipping the CI default to an ACP row is a user decision** taken in Stage 7 after the parity
  A/B, because it changes the comparability of published numbers. Ask the user before flipping.

---

## 7. Test and verification protocol (shared by every stage)

### 7.1 The stage gate (run before every commit)

```bash
cd <worktree>; export PATH="$PWD/.venv/bin:$PATH"
python -m pytest core/tests -q -p no:cacheprovider -n 8          # all must pass (CI runs it serially; -n is a local speed-up)
python -m pytest dashboard/backend/tests -q -p no:cacheprovider
python -m pytest ci/benchmarks/lib -q -p no:cacheprovider
python skills/_registry/build_manifest.py skills && git diff --exit-code -- skills/_registry   # manifest must be committed if it changed
python skills/_registry/lint_skills.py skills
python skills/optimizers/run-optimizer/scripts/check.py
python -m compileall -q core skills
PYTHON=$PWD/.venv/bin/python bash ci/e2e_all_algorithms.sh /tmp/e2e-$(date +%s)      # zero-API end to end, all 5 algorithms
```

Plus each stage's own new tests and its listed end-to-end runs. If a stage changes nothing under
`dashboard/frontend/src`, the frontend build is not needed.

### 7.2 Test layers

| Layer | Where | Runs in CI | Cost |
|---|---|---|---|
| Unit | `core/tests/test_acp_*.py`, run against `acp-mock` and in-process fakes | yes | 0 |
| Zero-API end to end | `ci/e2e_all_algorithms.sh` with `CAPEVOLVE_E2E_OPTIMIZER=acp-mock` (added in Stage 2), plus `core/tests/test_acp_e2e_mock.py` driving `cap-evolve run` on toy-calc | yes | 0 |
| Real-agent end to end | `core/tests/test_acp_real_e2e.py`, skipped unless `CAPEVOLVE_REAL_ACP=1` and the agent binary is present; parameterised over `acp-claude` and `acp-opencode` (GLM-5.3) | no (opt-in, run locally each stage that lists it) | cents (Claude gateway); 0 (RITS) |
| CI real runs | `Integration tests` / `Benchmarks` workflows with the new `optimizer` input | dispatch, only with the user's OK (it spends gateway budget and needs repo secrets) | dollars |

Real-agent tests use the **toy-calc** project (`benchmarks/toy/examples/calc`). Its scorer is
offline (a candidate scores 1.0 only if `prompt.txt` contains `[CALC]`), so the only spend is
the optimizer's. Assert the plumbing, **not** that the optimizer finds the fix: the loop ran;
the candidate dir was edited or the step was explicitly empty; the `cost` block has a `source`;
`stop.subtype` is set; the transcript exists and ends with the result line; the run sealed.
Record whether it improved as information only.

Record every real-agent run's outcome (agent, model, seconds, cost, `best_val`, `test_reward`)
in the stage's commit message body.

### 7.3 Running real ACP agents locally

```bash
# once per machine
mkdir -p /tmp/acp-tools && cd /tmp/acp-tools && npm init -y >/dev/null \
  && npm i --no-audit --no-fund @agentclientprotocol/claude-agent-acp@0.113.0 opencode-ai@1.19.6
export PATH="/tmp/acp-tools/node_modules/.bin:$PATH"

# Claude through ACP: uses ANTHROPIC_BASE_URL / ANTHROPIC_AUTH_TOKEN already in the environment
claude-agent-acp            # speaks ACP on stdio

# OpenCode + GLM-5.3 on RITS (no Claude component anywhere)
cd <worktree>; set -a; . ./.env; set +a
mkdir -p /tmp/acp-tools/oc && cat > /tmp/acp-tools/oc/glm.json <<EOF
{"\$schema": "https://opencode.ai/config.json",
 "provider": {"rits": {"npm": "@ai-sdk/openai-compatible", "name": "rits",
   "options": {"baseURL": "$OPENAI_BASE_URL", "apiKey": "{env:GLM_KEY}"},
   "models": {"$OPENAI_MODEL_NAME": {"name": "glm-5.3"}}}},
 "model": "rits/$OPENAI_MODEL_NAME"}
EOF
export GLM_KEY="$OPENAI_API_KEY" OPENCODE_CONFIG=/tmp/acp-tools/oc/glm.json
opencode acp                # speaks ACP on stdio; model value: rits/rits/zai-org/glm-5-3
```

The config file holds the base URL. The key stays in the environment (`{env:GLM_KEY}`), so the
file is safe to keep in `/tmp`, but never commit it. Real-agent tests read `CAPEVOLVE_ACP_GLM_CONFIG`
(path to that file) and `CAPEVOLVE_ACP_GLM_MODEL` (default `rits/rits/zai-org/glm-5-3`).

---

## 8. Implementation plan, stage by stage

### Progress

| Stage | Title | Status |
|---|---|---|
| 0 | Pre-flight: environment, baseline, fix the flaky spreadsheetbench stamp | ☐ |
| 1 | Stdlib ACP client + offline ACP mock agent | ☐ |
| 2 | `transport: acp` in run-optimizer, registry rows, transcripts, cost and stop normalisation | ☐ |
| 3 | Budgets, timeouts, cancellation, model selection, pricing overrides | ☐ |
| 4 | Permission policy and client-served fs/terminal | ☐ |
| 5 | Agent-mode host, conductor and metering on ACP | ☐ |
| 6 | CI and benchmark wiring for ACP optimizers | ☐ |
| 7 | Parity A/B and the default switch (user decision) | ☐ |
| 8 | Interactive pipeline portability (installer, router, docs) | ☐ |
| 9 | Documentation, changelog, PR and review cycles | ☐ |

Every stage follows this sequence:

1. `git fetch upstream && git merge upstream/main` (resolve conflicts).
2. Implement the stage.
3. Run the stage gate (§7.1) and the stage's own tests and end-to-end runs. Everything passes.
4. Tick the stage in the progress table above.
5. `git commit -s` with the stage's message, then `git push`.

### Stage 0: pre-flight

**Goal.** Set up a reproducible environment and a fully green baseline.

**Steps.**
1. Create `.venv` (see "Environment facts"), install agents per §7.3, and run the stage gate.
2. Fix the one pre-existing failure. The test is
   `core/tests/test_spreadsheetbench_verify_turns.py::test_a_correction_supersedes_the_earlier_answer`.
   Root cause: `benchmarks/spreadsheetbench/template/adapter.py::_artifact_stamp` returns
   `(st_mtime_ns, st_size)`. The test writes two **same-size** files back to back, and on hosts
   with coarse kernel timestamps (ext4 here: identical `mtime_ns` within one tick) the second
   write is invisible. This is a real latent adapter bug, not just a test artefact: a
   same-size rewrite within one tick is missed. Fix: include a content digest, e.g.
   `(st.st_mtime_ns, st.st_size, hashlib.sha1(path.read_bytes()).hexdigest())`. The graded file
   is one workbook, so hashing is cheap. Keep the `None`-on-missing behaviour.
3. Add a regression test that writes two same-size different-content files with an identical
   forced mtime (`os.utime(path, ns=(t, t))`) and asserts the stamps differ.

**Done when.** The stage gate is fully green.

**Commit.** `fix(spreadsheetbench): detect a same-size rewrite within one mtime tick`

### Stage 1: stdlib ACP client and an offline ACP mock agent

**Goal.** A tested protocol client and a deterministic ACP agent. Nothing is wired into runs yet.

**Files.**
- `core/cap_evolve/acp_client.py`: D1 surface.
  - **Framing.** One JSON object per line on stdout. Ignore blank or non-JSON lines and keep them
    as diagnostics; some agents print banners. Write with `flush` after each line.
  - **Threads.** A reader thread for stdout and a drainer thread for stderr, keeping the last
    64 KiB for `stderr_tail`. The two-pipe deadlock note in run-optimizer's `_run_and_stream`
    applies.
  - **Correlation.** Integer ids, one `threading.Event` per pending request, and a per-request
    timeout.
  - **Agent→client requests.** `session/request_permission` (policy hook; default
    allow-once, D6 comes in Stage 4). `fs/*` and `terminal/*` (error `-32601` unless enabled;
    Stage 4). Everything else gets error `-32601` (this covers the claude adapter's
    `_auth/status_update`).
  - **Notifications.** Track distinct tool-call ids, the last `usage_update.cost` (USD), and
    message text. Ignore unknown kinds.
  - **`prompt()`.** Returns `TurnResult`, keeping totals across a cancel (§5, consequence 2).
  - **`close()`.** Closes stdin, waits for `grace`, then terminates and kills. It is idempotent
    and runs from `__exit__`.
  - **Failures.** Agent exit at any point raises `AcpAgentExited` with `returncode` and
    `stderr_tail`; never hang.
  - **`authenticate`.** Only if `initialize` returns `authMethods` and the agent then rejects
    `session/new` with an auth error. Report it as setup error 2 with the method names; do not
    attempt interactive login.
- `skills/optimizers/run-optimizer/scripts/_mock_acp_agent.py`: a stdlib ACP **agent**.
  - **Edits.** It reads the same script source as `_mock_apply.py` (`CAPEVOLVE_MOCK_SCRIPT` or
    `mock_script.json` near the cwd) and applies the edits through `_mock_apply.apply_edits`. It
    writes the JOURNAL handover the same way.
  - **Messages.** For each edit it emits `tool_call` (kind `edit`) and `tool_call_update`
    (completed), then one `agent_message_chunk` and one `usage_update` with
    `cost: {amount: <script.cost or 0.0123>, currency: "USD"}`. It returns `stopReason: end_turn`
    with a `usage` block.
  - **Optional script keys for tests:**
    - `"acp": {"request_permission": [...]}` asks the client before an edit and skips the edit
      when rejected;
    - `"acp": {"terminal": [...]}` runs commands via the client's terminal when advertised;
    - `"acp": {"sleep": S}` delays inside the turn (cancellation tests);
    - `"acp": {"no_cost": true}` omits `usage_update`;
    - `"acp": {"crash_after": N}` exits mid-turn;
    - `"acp": {"error": "429 rate limit"}` returns a JSON-RPC error;
    - `"acp": {"config_options": [...]}` overrides the advertised config options.
  - **Cancel.** Honours `session/cancel` by returning `stopReason: cancelled`.

**Tests** (`core/tests/test_acp_client.py`, all against `_mock_acp_agent.py`; use
`sys.executable`):
- handshake returns agent info; `new_session` returns config options;
- an edit-only turn applies the edit and returns `end_turn`, `tool_calls == 1`, `cost_usd ==`
  the scripted value;
- `no_cost` → `cost_usd is None`;
- `error` → `TurnResult.error` set, no exception;
- `crash_after` → `AcpAgentExited` with a stderr tail, within a bounded time (wrap with a 20 s
  watchdog so a hang fails instead of stalling CI);
- cancellation: `sleep: 30` plus `timeout=1` → `stop_reason == "cancelled"`,
  `cancelled_by == "timeout"`, returns in under 10 s, and cost accumulated before the cancel is
  kept;
- an unknown agent→client request is answered with `-32601` and the turn continues;
- banner and non-JSON lines on stdout are tolerated;
- `close()` is idempotent and leaves no child process (check `proc.poll() is not None`).
- `core/tests/test_mock_acp_agent.py`: the mock alone, driven by a minimal inline client, for
  determinism.

**End to end.** None yet. The pieces are exercised through unit tests only.

**Done when.** The stage gate plus the new tests are green, and there are no leaked processes
(`pgrep -f _mock_acp_agent` empty after the run).

**Commit.** `feat(acp): stdlib ACP client and an offline ACP mock agent`

### Stage 2: `transport: acp` in run-optimizer

**Goal.** Any `transport: acp` row works wherever an optimizer is used today (deterministic
algorithms, host.py, the conductor), with cost, stop and transcript, and with the output
contract unchanged.

**Files.**
- `skills/optimizers/run-optimizer/scripts/run.py`:
  - after the row lookup, `if row.get("transport") == "acp": return _run_acp(args, row, ...)`. The
    CLI path is untouched; diff it to make sure.
  - `_run_acp`:
    1. expand `acp_command` (env vars; `{model}` drop rule as in `build_command`);
    2. check the binary with `shutil.which` (exit 2 with `install_url` and `auth_notes`, same JSON
       shape as today);
    3. build env via `_resolve_env_keys`;
    4. start an `AcpSession(cwd=workdir, transcript=args.transcript, redact=...)`;
    5. `new_session(meta=rendered acp_session_meta)`;
    6. set `acp_mode`, then the model per D8 (Stage 2 implements rules 1–3 only; rule 4 and
       hard-fail polish come in Stage 3);
    7. `prompt(prompt_text)`, reading `INSTRUCTIONS.md` in full (no argv limit, so no pointer
       substitution);
    8. map the result per D2/D3/D4 (D4 steps 1 and 3 here, pricing in Stage 3);
    9. print exactly one JSON object;
    10. exit per D2.
  - `--json` is implied for ACP rows: cost is always captured.
  - extend `_SECRET_ENV` with `OPENAI_BASE_URL`, `OPENAI_API_BASE`, `RITS_API_KEY`,
    `RITS_API_KET`, `GLM_KEY`, `MOONSHOT_API_KEY`, `FACTORY_API_KEY`, `CURSOR_API_KEY`. The row's
    `env_keys` are already added.
  - the transcript per D9, including the final synthesised result line.
- `skills/optimizers/registry.yaml`: add `acp-mock` (`offline: "true"`,
  `acp_command: "python3 {self_dir}/_mock_acp_agent.py"`), `acp-generic`, `acp-claude`,
  `acp-opencode`, `acp-codex`, `acp-gemini` (D10). Document the new keys in the header comment.
  Note: `{self_dir}` must be expanded in `acp_command` as it is in `command_template`. Use
  `sys.executable` for the mock rather than `python3`, so the venv is used. Replace the literal
  at runtime when the command starts with `python3 {self_dir}`, the same way the mock row
  effectively runs today; check how `command_template` handles it and mirror it.
- `skills/optimizers/run-optimizer/references/acp.md` (protocol notes, D3/D4 tables, the
  real-agent caveats from §5) and `references/acp-claude.md`, `acp-opencode.md`, `acp-codex.md`,
  `acp-gemini.md`, `acp-generic.md`, `acp-mock.md`. `harness` copies `references/<row>.md` into
  the optimizer's guidance, so each row needs one.
- `skills/optimizers/run-optimizer/scripts/check.py`:
  - `acp-mock` exists and is offline;
  - an `acp-mock` round trip edits a temp workdir and returns `cost.source == "acp_usage_update"`;
  - the CLI-present report covers `acp_command` rows.
- `skills/optimizers/run-optimizer/SKILL.md`: document `transport: acp`.
- `ci/e2e_all_algorithms.sh`: honour `CAPEVOLVE_E2E_OPTIMIZER` (default `mock`) by rewriting
  `optimizer_skill` in the scaffolded spec (the script's `setkey` helper already does flat-key
  rewrites). **No workflow runs this script today** (checked 2026-11-30), so add two steps to
  the `test-python` job in `.github/workflows/ci.yml` after the core pytest step:
  `bash ci/e2e_all_algorithms.sh` and `CAPEVOLVE_E2E_OPTIMIZER=acp-mock bash ci/e2e_all_algorithms.sh`.
  Both are zero-API and take about a minute.

**Tests.**
- `core/tests/test_acp_run_optimizer.py`:
  - the `acp-mock` row edits the workdir;
  - the stdout payload has every D2 key with the right types;
  - `cost.total_cost_usd` equals the scripted cost and `source == "acp_usage_update"`;
  - `no_cost` → `null` cost, a note and a stderr warning;
  - stop mapping for `end_turn`, `error` (`"429 …"` → `terminal_reason: api_error`,
    returncode 1), `crash_after` (`agent_error`), `refusal`;
  - a missing binary → exit 2 with `cli_present: false`;
  - the transcript exists, is redacted (set a fake secret env value, script the mock to echo it
    in a message chunk, assert it is absent), and its last line is the result object;
  - a prompt over 96 KiB is passed in full (the mock records the received length in its message
    chunk).
- `core/tests/test_acp_harness_integration.py`:
  - `harness.optimizer_from_command` with an `acp-mock` command returns
    `{"cost_usd", "tokens"}`;
  - `harness._parse_optimizer_cost` reads the ACP payload;
  - staging (`_inject_native_skills`) works for `acp-claude` and `acp-opencode` rows (skills land
    in `.claude/skills` and `.opencode/skills`, plus the `CLAUDE.md` / `AGENTS.md` pointer).
- Update `core/tests/test_optimizer_transcript.py` and the registry-shape tests if they assume
  every row has a `command_template`. Run
  `grep -rn "command_template" core/tests skills/*/*/scripts core/cap_evolve` and handle ACP rows
  everywhere that reads it (`check.py`'s CLI-present report, `cli.py` doctor's binary check near
  `_doctor_checks`, `host.py._known_agents` is fine).

**End to end.**
1. Zero-API: `CAPEVOLVE_E2E_OPTIMIZER=acp-mock bash ci/e2e_all_algorithms.sh` passes for all 5
   algorithms, and `test_reward` equals the `mock` run's.
2. Real (`core/tests/test_acp_real_e2e.py`, new, opt-in): hill-climb on toy-calc,
   `max_iterations: 2`, `num_trials: 1`, once with `acp-claude` (model: the gateway's Sonnet, to
   keep it cheap) and once with `acp-opencode` + GLM-5.3. Assert §7.2's plumbing list and
   `cost.source` (`acp_usage_update` for Claude; `none` for opencode until Stage 3 adds pricing).

**Done when.** The gate is green, both e2e runs pass, and the results are recorded in the commit
body.

**Commit.** `feat(run-optimizer): ACP transport — any ACP agent as the optimizer, with cost, stop and transcript`

### Stage 3: budgets, timeouts, cancellation, model selection, pricing

**Goal.** Per-iteration control and accounting parity with the Claude CLI row, for every ACP
agent.

**Files.**
- `acp_client.py` / `run.py`:
  - D5 turn, USD and timeout caps with `session/cancel`, then grace, then kill;
  - the new run-optimizer `--timeout` flag (default none);
  - the env override `CAPEVOLVE_ACP_CANCEL_GRACE`.
  - The `{budget}`/`{usd}` placeholders in `acp_session_meta` are rendered only when the flags
    are given; otherwise drop the keys containing them. Implement this by rendering the JSON
    after removing placeholder-valued leaves.
- D8 complete: rule 4 (`acp_model_env`), hard fail with the list of option values (exit 2),
  `acp.model` reported.
- D4 step 2: pricing via `cap_evolve.pricing.token_cost`.
  - Add run-optimizer flags `--price-in/--price-out`. `cli.py` passes the spec
    `optimizer_price_in/out` into `opt_cmd`; host.py and `conductor_backend` pass them too.
  - Add the two spec keys to whatever validates spec keys: grep `KNOWN_SPEC_KEYS` /
    `reserved` in `core/cap_evolve/specfile.py` and `cli.py doctor`, and follow the pattern used
    for `optimizer_usd_per_iter`.
  - `pricing.py` gets `glm` and `gpt-oss` rows only if the numbers come from a cited public price
    list (otherwise leave them unpriced and rely on overrides).
- `cli.py`: pass `--usd-budget`/`--budget` to ACP rows exactly as today. They are now honoured
  via D5 instead of ignored. Update the comment that says "rows without one (e.g. ibm-bob)
  ignore it" to mention ACP.

**Tests** (`core/tests/test_acp_budgets.py`, all `acp-mock`):
- the turn cap cancels after N+1 tool calls → `stop.subtype == "error_max_turns"`;
- the USD cap cancels when the scripted incremental cost passes it →
  `error_max_budget_usd`, and the booked cost is at least the cap;
- the timeout → `error_timeout`, and the run returns within timeout + grace + 5 s;
- an agent that ignores `session/cancel` (script `"ignore_cancel": true`) is killed after the
  grace period and reported as `agent_error` with `cancelled_by` set;
- model selection: an exact match, a `/M` suffix match, a description match (scripted claude-like
  options), an env fallback, and no match → exit 2 listing the values;
- pricing: `no_cost` plus `--price-in 1 --price-out 2` → `source == "priced_tokens"` and the
  expected arithmetic; a zero price yields `0.0`, not `null`; without a price and an unknown
  model → `null` and a note;
- `harness`: a run with `max_optimizer_usd` and an ACP row whose priced cost exceeds it stops the
  loop (reuse the existing budget-exhaustion test pattern in
  `core/tests/test_budget_cost.py`).

**End to end.**
1. Zero-API e2e gate.
2. Real: `acp-opencode` + GLM-5.3 with `optimizer_max_turns: 2` on a prompt that needs more
   tool calls → `error_max_turns` and the loop continues to the next iteration. Then with
   `--price-in 0 --price-out 0` → `cost.source == "priced_tokens"`, `0.0`.
3. Real: `acp-claude` with `optimizer_usd_per_iter: 0.02` → `error_max_budget_usd` (or the
   adapter's own budget stop), with a recorded cost near the cap.

**Commit.** `feat(acp): per-iteration turn/$/time budgets via session/cancel, model selection, token pricing`

### Stage 4: permission policy, client-served fs and terminal

**Goal.** cap-evolve's guardrails apply to ACP agents that ask permission or delegate file and
terminal operations. Long evals are no longer bounded by an agent's internal shell timeout when
it delegates.

**Files.**
- New `core/cap_evolve/sealed_paths.py`: one function, `is_protected(path, *, run_dir=None,
  project=None, workdir=None) -> str | None` (returns a reason). It carries the same rules as
  `plugins/cap-evolve/hooks/deny_sealed_edits.py` (`_is_gold` patterns and `decide`) and
  `_hooklib.py` (`find_run_dir`, `project_dir_for`, `load_sealed_test_ids`). The hook ships
  inside the plugin and must work without `cap_evolve` installed. So: the hook calls
  `cap_evolve.sealed_paths` when `_hooklib.core_importable()` is true and keeps its current
  logic as the fallback. Add a parity test that runs both implementations over the same fixture
  set (sealed test file, gold answer path, normal file, path outside the workdir) and asserts
  identical decisions.
- `acp_client.py`: `default_policy` (D6) and the fs/terminal handlers (D7). Terminal: a
  `subprocess.Popen` per `terminal/create` (`command`, `args`, `env`, `cwd` constrained to the
  workdir, `outputByteLimit`). `terminal/output` returns `{output, truncated, exitStatus?}`;
  `wait_for_exit` blocks until exit; `kill` and `release` clean up. All terminals are killed on
  `close()`.
- `run.py`: advertise the capabilities per `acp_client_fs`/`acp_client_terminal`; pass
  run_dir/project context (env `CAPEVOLVE_RUN_DIR` if set, plus the workdir) to the policy; put
  denials into `stop.permission_denials` with the `{tool_name, tool_input}` shape host.py's
  `_backgrounding_near_misses` reads.
- Registry: set `acp_client_terminal: "true"` / `acp_client_fs: "true"` only on rows where the
  real-agent probe below shows the agent uses them.

**Tests** (`core/tests/test_acp_policy.py`, `acp-mock` scripts):
- a permission request to edit `../outside.txt` → rejected, and the file is untouched;
- a sealed split path → rejected with a reason;
- `tail -f log` / `nohup …` → rejected and appears in `stop.permission_denials`;
- a normal edit is allowed;
- fs write outside the workdir → JSON-RPC error and no file; inside → written;
- terminal: `create` + `wait_for_exit` + `output` for `echo hi`; a command running 15 s is not
  cut at any default ceiling; `kill` works; nothing is left after `close()`;
- `deny_sealed_edits.py` hook tests still pass, now through the shared helper.

**End to end.**
1. Zero-API gate.
2. Real probe: run `acp-claude` in mode `default` (which asks) and `acp-opencode` with an
   `OPENCODE_CONFIG` whose `permission` block is set to `ask` for edit and bash. Instruct each to
   write a file outside its cwd and to run `tail -f /dev/null`. Expected: both denied, the
   workdir is intact, and the denials are reported.
3. Record whether each agent used client fs/terminal when advertised (count `fs/*` and
   `terminal/*` requests in the transcript). Enable the registry flags accordingly.

**Commit.** `feat(acp): client-side permission policy and client-served fs/terminal`

### Stage 5: agent-mode host, conductor and metering on ACP

**Goal.** `cap-evolve run --agent-driver acp-opencode` (and `acp-claude`) drives agent-optimize
unattended with the same diagnostics as the Claude CLI. AO-2 conductor jobs run on ACP rows.

**Files.**
- `host.py`:
  - **Default agent:** `--agent` defaults to `os.environ.get("CAPEVOLVE_AGENT") or
    spec.get("agent_driver") or "claude-code"` (D12). The spec is read before argparse defaults
    resolve, so restructure minimally.
  - **Env:** `_agent_env` keeps `BASH_*_TIMEOUT_MS` (harmless for others, needed for claude
    rows and `acp-claude`) and adds `CAPEVOLVE_RUN_DIR` for the D6 policy.
  - **Briefing:** the `run_in_background` / background-cap paragraph (near the "at most 2
    `run_in_background` Bash calls" text) is Claude Code vocabulary. Render it only for rows
    with `parallel: "true"`; otherwise state the generic rule (finish every command in the
    foreground of the same turn).
  - **Stop handling:** none needed, thanks to D3. Add a test that proves it.
  - **Timeout:** forward `--timeout` to run-optimizer for ACP rows (graceful cancel instead of
    `subprocess.TimeoutExpired`), keeping the outer `subprocess.run(timeout=…)` as a backstop
    of timeout + 120 s.
- `meter.py`: `_session_id` already reads `session_id` from the transcript (D9 provides it). Add
  an ACP branch: if the transcript's lines carry `"dir"`, compute checkpoint usage from the
  `usage_update` cost/`used` and prompt-response usage seen up to the checkpoint time, instead of
  `~/.claude` logs. Keep `attribute_usd` unchanged.
- `core/cap_evolve/optimizer_cost.py`: no change, since it covers conversational Claude Code
  sessions. Add a docstring note that ACP-hosted runs are metered by `meter.py`.
- `conductor_backend.py`: no code change expected (it uses run-optimizer). Verify `--budget` and
  `--usd-budget` semantics with ACP rows and adjust the comment "the CLI's own hard stop".
- `cli.py`: `--agent-driver` help text names ACP rows. `doctor` gains an ACP check: binary
  present plus an `initialize` handshake within 20 s, reporting the agent name and version and
  the advertised config options, with a clear fix line when it fails.

**Tests.**
- `core/tests/test_agent_optimize_host.py` additions, using the existing stub-runner pattern
  plus a real `acp-mock` run:
  - an ACP payload with `subtype: error_max_turns` → "raise the turn budget" advice;
  - `api_error` → retried, honouring `--max-retries`;
  - `end_turn` with rounds left → the voluntary-stop advice;
  - the default agent comes from `CAPEVOLVE_AGENT`;
  - the briefing has no `run_in_background` text for a non-parallel row.
- `core/tests/test_acp_meter.py`: a synthetic ACP transcript with timed `usage_update`s and
  checkpoints → per-checkpoint tokens/USD; Claude logs are not consulted.
- `core/tests/test_ao2_conductor.py`: one proposer job through `acp-mock` (a real subprocess),
  checking that cost is booked and the transcript path is recorded.
- The `cap-evolve doctor` ACP check against `acp-mock` (ok) and a bogus command (fail with fix).

**End to end.**
1. Zero-API gate, plus a new zero-API host run: agent-optimize on toy-calc with
   `--agent-driver acp-mock`. The mock does no loop work, so host.py must seal itself
   (`seal: host`), report incomplete rounds, and exit 0.
2. Real: `cap-evolve run --agent-driver acp-opencode` (GLM-5.3) on toy-calc agent-optimize with
   `max_iterations: 2`, `optimizer_max_turns: 60`, and `--timeout 1800` on host. Assert:
   - the host JSON has `agent: acp-opencode`, a `stop_reason`, `usd` (0.0 with price
     overrides 0), a transcript, and `sealed: true`;
   - `events.jsonl` has a `host` event.
   Repeat with `acp-claude` (Sonnet). Record rounds booked, the seal source, cost and time.

**Commit.** `feat(agent-optimize): ACP agents as the unattended host and conductor proposer`

### Stage 6: CI and benchmark wiring

**Goal.** Benchmarks and integration tests can be dispatched with any optimizer row, ACP rows
included, and need no Claude component when an ACP row with a non-Claude model is chosen.

**Files.**
- `.github/workflows/benchmarks.yml` and `integration-tests.yml`: new input `optimizer`,
  choices `claude-code`, `acp-claude`, `acp-opencode`, `mock`; default `claude-code` (D12).
  Reword `optimizer_model`'s description so it no longer says "Claude Code optimizer". Pass the
  input as `OPTIMIZER_SKILL` to `run_suite.sh`.
- `ci/benchmarks/lib/run_suite.sh`:
  - render `optimizer_skill: ${OPTIMIZER_SKILL:-claude-code}` in the spec heredoc;
  - use `--agent "${OPTIMIZER_SKILL:-claude-code}"` for host.py;
  - **provider wiring per row family:**
    - `claude-code`/`acp-claude` keep the `ANTHROPIC_*` export and the RITS Messages proxy;
    - `acp-opencode` writes an `OPENCODE_CONFIG` from the resolved provider (`resolve_provider.sh`
      gives base URL, key and model; RITS and the LiteLLM gateways are OpenAI-compatible, so **no
      Messages proxy**) and exports the key under a name the config references;
  - set `optimizer_price_in/out` for RITS models to `0` (RITS is "no budget") so cost is booked
    as `0.0`, not unknown.
- `ci/benchmarks/lib/ci_setup.sh`: install only the optimizer the job needs. `claude-code` → the
  existing claude install; `acp-claude` → `npm i -g --prefix $HOME/.local
  @agentclientprotocol/claude-agent-acp@<pin>` (the Claude Agent SDK ships its own CLI, so check
  whether `claude` is still required and document it); `acp-opencode` →
  `npm i -g --prefix $HOME/.local opencode-ai@<pin>`. Keep the npm-cache warming pattern already
  used for claude-code.
- `ci/benchmarks/model_catalog.txt`: GLM-5.3 is **not listed today** (checked 2026-11-30). Add
  it following that file's header rules (read the header first; the catalog also feeds the
  workflow dropdowns via `sync_models.py`, so run that and its test).
- Record which optimizer row served the run in the run record (`ci/benchmarks/lib/record.py`:
  add `optimizer_skill` next to `optimizer_provider`) and in the job summary.

**Tests.**
- `ci/benchmarks/lib/test_*`: a new `test_run_suite_optimizer_row.sh` (or a Python equivalent
  following `test_resolve_provider.sh`) that runs the spec-rendering and provider-wiring parts of
  `run_suite.sh` in dry mode for each row and asserts:
  - the rendered `optimizer_skill`;
  - no `ANTHROPIC_BASE_URL` is required for `acp-opencode`;
  - the `OPENCODE_CONFIG` file is valid JSON and contains no secret value.
  If `run_suite.sh` has no dry mode, factor the rendering into a sourced function first, with no
  behaviour change for the default.
- `core/tests/test_benchmarks_*`: update any test asserting the literal `optimizer_skill:
  claude-code` or `--agent claude-code` to assert the default instead.
- `test_record.py`: the new field.

**End to end.**
1. Local gate plus a local dry run of `run_suite.sh` for the toy or `tau2` smoke if its
   dependencies can be installed.
2. **With the user's explicit OK** (it spends shared budget and needs the repo secrets, which may
   not exist on the fork): dispatch `Integration tests` (`bench=tau2_sierra`, one task) with
   `optimizer=acp-opencode`, `optimizer_model=` a GLM/RITS plain name, and once with
   `optimizer=acp-claude`. If dispatch is not possible, say so in the commit body and leave it
   for Stage 7.

**Commit.** `ci: choose the optimizer row per dispatch, including ACP agents on OpenAI-compatible providers`

### Stage 7: parity A/B and the default switch

**Goal.** Evidence that ACP rows match the Claude CLI row where they should, and a deliberate
decision on defaults.

**Steps.**
1. Same spec, splits and seed: `claude-code` (CLI) vs `acp-claude` (same model) vs
   `acp-opencode` + GLM-5.3. Run on toy-calc hill-climb (local, cheap) and on one real benchmark
   smoke tier through `Benchmarks` (with the user's OK). Collect `best_val`, `test_reward`,
   `test_delta`, optimizer cost, seconds, iterations and stop reasons into a table in
   `docs/acp-agent.md` §8 Stage 7 results.
2. Parity criteria: `acp-claude` vs `claude-code` has no systematic gap beyond run-to-run noise
   (compare against the CLI row's own repeat variance on the same config). Cost is recorded for
   both, and every stop reason is classified.
3. **Ask the user** whether to flip the defaults:
   - CI `optimizer` input → `acp-claude` (closest to history) or `acp-opencode` (no Claude);
   - `host.py`'s fallback agent;
   - the example specs' comments.
   Do not flip without an answer. Keep the `claude-code` CLI row either way.
4. If flipped: update the defaults, the `benchmarks.yml` header comment ("optimizer Claude Code @
   … by default"), `ci/benchmarks/README.md`, and the tests that assert defaults.

**Tests.** The gate. Any test that pins defaults is updated together with the flip.

**Commit.** `feat: ACP optimizer parity evidence; default optimizer is <row>` (or `docs: ACP parity evidence` if not flipped)

### Stage 8: interactive pipeline portability

**Goal.** Users whose own agent is not Claude Code can run the skills-native pipeline (A1–A4)
with clear guidance on what differs.

**Steps.**
1. `install.sh --host <name>`: make sure opencode, codex, gemini, goose, kimi and cline are
   covered (verify each tool's skills dir against current docs; mark unverified ones as such).
   Add `--with-router`, which writes or appends the `using-cap-evolve` router text (what
   `plugins/cap-evolve/hooks/inject_router.py` injects at session start) into the project's
   `AGENTS.md`/`GEMINI.md`, idempotently, between markers.
2. Docs (`docs/AGENT_ORCHESTRATION.md`, `docs/INSTALL.md`): a section "Using cap-evolve from a
   non-Claude agent". It covers what works (all skills and scripts), what does not (Claude Code
   hooks, so the sealed-edit guard is enforced only by core; the two plugin subagents become
   prose to follow), and how to drive the loop unattended via `--agent-driver <acp row>` instead.
3. Optional, only if time allows and the user agrees: an MCP server exposing
   `evaluate`/`gate`/`commit`/`measure`/`finalize`, so any agent can drive agent mode through
   tools rather than shell prose. Write a design note only; implementation is a separate PR.

**Tests.** A shell test for `install.sh --host opencode --with-router` into a temp HOME and
project: the skills land in place, the router block is present once after two runs, and an
existing `AGENTS.md` is preserved. Plus the gate.

**Commit.** `feat(install): skills and router for non-Claude hosts; docs for driving cap-evolve from any agent`

### Stage 9: documentation, changelog, PR, review

**Steps.**
1. Update `README.md` (the supported-agents line), `docs/GETTING_STARTED.md` (choosing an
   optimizer, with ACP rows first if defaults were flipped), `CHANGELOG.md`, and
   `skills/optimizers/run-optimizer/SKILL.md`. Mark every completed stage in this document's
   progress table.
2. Run the stage gate once more on a fresh merge of `upstream/main`.
3. Open the PR against `skillberry-ai/cap-evolve:main` from `erezh16:acp-agent`, using the
   `open-pr` skill's template:
   - **What & why**: from §1;
   - **Evidence**: Stage 2/3/5 real-run results and Stage 7's table;
   - **Checklist**: every box filled with what was actually run.
   **Ask the user before opening it**: it is outward-facing.
4. Run `review-cycles` (3 rounds of two independent reviewers), fix the findings, and push.

**Commit(s).** `docs: ACP optimizer support — README, getting started, changelog`, then the review
fix commits.

---

## 9. Risks, open questions, out of scope

| Risk | Mitigation |
|---|---|
| ACP features are optional and uneven (cost, modes, permission prompts, fs/terminal delegation) | D4 fallbacks with explicit `source`; the agent's capabilities are recorded in `acp.agent`; never claim a guarantee a given agent does not provide (§5) |
| Budget caps are soft (cancel latency) | Documented; the cumulative `max_optimizer_usd` remains the hard stop between iterations; the Claude CLI row's native cap stays available |
| Adapters (`claude-agent-acp`, `codex-acp`) differ from the CLIs (settings, hooks, cost fields) | Stage 7 A/B; pin adapter versions in registry rows and CI; record `agentInfo.version` in every run |
| Agents may prompt for interactive auth | `authenticate` only for non-interactive methods; otherwise exit 2 with the method list (D1) |
| Model ids differ per agent | D8 matching rules plus a hard fail |
| Secrets in transcripts | `_redact` covers the new keys (Stage 2); a test asserts it |
| ACP v2 changes | Target v1; the client is small and isolated in one module |
| Self-hosted or RITS models have no price | Explicit `optimizer_price_in/out` (0 allowed); without it, cost is reported as unknown, not zero |
| Toy-calc real e2e may not "succeed" (find `[CALC]`) | Tests assert plumbing only; improvement is recorded as information |

**Open questions** (decide when the stage that needs them is reached, and record the answer here):
- Q1 (Stage 6): does `claude-agent-acp` need the `claude` CLI binary at runtime, or is the
  Claude Agent SDK self-contained? It determines CI install steps.
- Q2 (Stage 4): which real agents actually use client `fs`/`terminal` when advertised?
- Q3 (Stage 7): which ACP row becomes the default? (A user decision.)

**Out of scope for this PR:**
- the agent under test inside benchmarks (Harbor/SkillsBench `claude-code`, parsec arms);
- an ACP honesty *proxy* for interactive editors;
- an MCP server for loop primitives (design note only, Stage 8);
- the Streamable HTTP / WebSocket ACP transports.

---

## Appendix A: ACP messages cap-evolve uses

Observed shapes from §5 (abridged):

```json
// initialize response (claude-agent-acp)
{"protocolVersion": 1, "agentCapabilities": {"loadSession": true, "promptCapabilities": {"image": true, "embeddedContext": true},
  "mcpCapabilities": {"http": true, "sse": true}, "sessionCapabilities": {"close": {}, "fork": {}, "list": {}, "resume": {}}},
 "authMethods": [], "agentInfo": {"name": "@agentclientprotocol/claude-agent-acp", "title": "Claude Agent", "version": "0.113.0"}}

// session/new response (opencode, abridged)
{"sessionId": "ses_…", "configOptions": [
  {"id": "model", "category": "model", "type": "select", "currentValue": "rits/rits/zai-org/glm-5-3", "options": [{"value": "rits/rits/zai-org/glm-5-3", "name": "rits/glm-5.3"}]},
  {"id": "mode", "category": "mode", "type": "select", "currentValue": "build", "options": [{"value": "build"}, {"value": "plan"}]}]}

// session/update: tool call
{"sessionUpdate": "tool_call", "toolCallId": "toolu_…", "title": "Read File", "kind": "read", "status": "pending", "rawInput": {}}
{"sessionUpdate": "tool_call_update", "toolCallId": "toolu_…", "rawInput": {"file_path": "/abs/a.txt"}, "locations": [{"path": "/abs/a.txt", "line": 1}]}

// session/update: usage with cost (claude-agent-acp only, cumulative)
{"sessionUpdate": "usage_update", "used": 52637, "size": 1000000, "cost": {"amount": 0.3119, "currency": "USD"}}

// session/prompt response
{"stopReason": "end_turn", "usage": {"inputTokens": 5056, "outputTokens": 328, "cachedReadTokens": 99423, "cachedWriteTokens": 52602, "totalTokens": 157409}}
{"stopReason": "cancelled", "usage": {"inputTokens": 0, "outputTokens": 0, "totalTokens": 0}}      // after session/cancel: zeros

// permission request (spec shape) and the client's answer
{"method": "session/request_permission", "id": 7, "params": {"sessionId": "…", "toolCall": {"toolCallId": "…", "kind": "edit", "title": "…", "rawInput": {}},
  "options": [{"optionId": "a1", "kind": "allow_once", "name": "Allow"}, {"optionId": "r1", "kind": "reject_once", "name": "Reject"}]}}
{"id": 7, "result": {"outcome": {"outcome": "selected", "optionId": "r1"}}}
```

## Appendix B: the probe client

This is the client used for §5. It is a reference for message flow, not production code
(Stage 1 replaces it). Run it as `python3 -I probe.py <agent argv…> <abs cwd> "<prompt>"`.

```python
import json, subprocess, sys, threading, time
cmd, cwd, prompt = sys.argv[1:-2], sys.argv[-2], sys.argv[-1]
p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=open("stderr.log", "w"), text=True, bufsize=1, cwd=cwd)
log, nid, pending = open("msgs.jsonl", "w"), [0], {}
def send(o):
    log.write(json.dumps({"dir": "out", **o}) + "\n"); p.stdin.write(json.dumps(o) + "\n"); p.stdin.flush()
def request(method, params):
    nid[0] += 1; ev = threading.Event(); pending[nid[0]] = [ev, None]
    send({"jsonrpc": "2.0", "id": nid[0], "method": method, "params": params}); ev.wait(600)
    return pending.pop(nid[0])[1]
def reader():
    for line in p.stdout:
        try: m = json.loads(line)
        except Exception: continue
        log.write(json.dumps({"dir": "in", **m}) + "\n"); log.flush()
        if "id" in m and "method" not in m: pending[m["id"]][1] = m; pending[m["id"]][0].set()
        elif m.get("method") == "session/request_permission":
            opts = m["params"]["options"]; pick = next((o for o in opts if o["kind"] == "allow_once"), opts[0])
            send({"jsonrpc": "2.0", "id": m["id"], "result": {"outcome": {"outcome": "selected", "optionId": pick["optionId"]}}})
        elif "id" in m:
            send({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "not supported"}})
threading.Thread(target=reader, daemon=True).start()
print(request("initialize", {"protocolVersion": 1, "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}}))
sid = request("session/new", {"cwd": cwd, "mcpServers": []})["result"]["sessionId"]
t = time.time(); print(request("session/prompt", {"sessionId": sid, "prompt": [{"type": "text", "text": prompt}]}), time.time() - t)
p.stdin.close(); p.terminate()
```

## Appendix C: glossary

| Term | Meaning |
|---|---|
| ACP | Agent Client Protocol: JSON-RPC between a client (editor or orchestrator) and a coding agent subprocess |
| optimizer / edit proposer | the coding agent cap-evolve asks to edit a candidate capability |
| row | an entry in `skills/optimizers/registry.yaml` naming one optimizer and how to launch it |
| run-optimizer | `skills/optimizers/run-optimizer/scripts/run.py`, the single runner every algorithm uses to invoke an optimizer |
| agent mode / host | `orchestration_mode: agent`: the agent runs the whole loop; `host.py` runs it unattended |
| AO-2 conductor | code-driven agent-optimize engine (`ao_engine: conductor`) that gives the agent one-shot jobs |
| gate / seal | the val-only significance test that accepts or rejects a candidate / the single final evaluation on the sealed test split |
| toy-calc | `benchmarks/toy/examples/calc`, an offline benchmark that scores without any model call |
| RITS | IBM's model-serving service (OpenAI-compatible, no budget charge); GLM-5.3 is served there |
