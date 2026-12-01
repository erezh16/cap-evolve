# Skillberry × Cortex × Moca — joint business use-cases for 2027

*Research report, 2026-11-29. Scope: skillberry assets (cap-evolve, skillberry-store,
skillberry-proxy-agent, rubrica, simulation-harness) combined with cortex and/or moca.*

*Version 3, 2026-12-01. Earlier versions are in git history ([§13](#13-version-history)).*

---

## Overview (one page)

**Evidence policy.** Value, demand and differentiation claims rest only on **external**
sources. Skillberry's documentation and internal results are not used as evidence. Code
inspection feeds only feasibility.

**Bottom line.** External sources point to one opening: **vetted capabilities served
through the agents' own skill channels, plus one cross-agent point that measures whether
they help and enforces policy.**

- Coding-agent controls are fragmented: "four policies that drift"
  ([Harden](https://harden.run/guides/govern-coding-agents-in-the-enterprise)).
- Skill registries approve and sign but never measure lift
  ([Skills Gateway](https://skillsgateway.dev/dev/concepts/related-work)), and about 12% of
  marketplace skills are malicious ([THN](https://thehackernews.com/2026/02/researchers-find-341-malicious-clawhub.html)).
- Skills are designed to be **chosen by the agent**: only name and description load up
  front, and the body loads on demand
  ([Agent Skills docs](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)).
  So delivery must go through the agent's skill directory or MCP, not the model input.
- Optimizing a fixed agent's capability layer works:
  - +5-10% on SWE-bench Lite ([Arize](https://arize.com/blog/claude-md-best-practices-learned-from-optimizing-claude-code-with-prompt-learning)).
  - +10.6% ([ACE](https://arxiv.org/abs/2510.04618)).
  - +36.8% relative ([Letta](https://www.letta.com/blog/skill-learning)).
- Coding agents are a $34B category, and spend ran at 4.7× against 1.9× planned
  ([Menlo](https://menlovc.com/perspective/2026-the-state-of-enterprise-ai)).

How the pieces divide the work:

- **skillberry-store** delivers capabilities through its exports.
- **cortex** measures, enforces and routes.
- **moca** isolates execution where that must be enforced.
- **cap-evolve and rubrica** gate every version on held-out evidence.

| Rank | Use-case | Assets | Score |
|---|---|---|---|
| **1** | [**UC1 Measured Skills platform**](#uc1--measured-skills-platform-store-delivered-eval-gated-capabilities-for-coding-agent-fleets): store-delivered, eval-gated capabilities for coding-agent fleets, with migration and audit modules | store, cap-evolve, rubrica + **cortex** | **3.95** |
| **2** | [**UC2 Proven token-cost reduction**](#uc2--proven-token-cost-reduction-for-coding-agents) with no quality loss | cap-evolve, store + **cortex** | **3.85** |
| **3** | [**UC3 Trace-to-benchmark flywheel**](#uc3--trace-to-benchmark-improvement-flywheel) | rubrica, sim-harness, cap-evolve, store + **cortex + moca** | **3.75** |
| 4 | [UC4 Verified skills and MCP servers, with admission control](#uc4--verified-skills-and-mcp-servers-with-admission-control) | rubrica, sim-harness, cap-evolve, store + **moca + cortex** | 3.55 |
| 5 | [UC5 Sandboxed optimization of general-tool agents](#uc5--sandboxed-optimization-of-general-tool-agents-against-simulated-systems) | sim-harness, rubrica, cap-evolve + **moca** | 3.53 |
| 6 | [UC6 Optimize where you run: moca-hosted agents](#uc6--optimize-where-you-run-capabilities-for-moca-hosted-agents) | store, cap-evolve, sim-harness + **moca + cortex** | 3.53 |
| — | [Black-box agent enhancement](#8-black-box-deep-dive) (assessed proposal) | agent-lib, store, cap-evolve + **cortex** | 3.50 |

*Weighting is explained in [§6](#6-scoring-method).*

**How they relate.**

- **Cortex line (UC1, UC2).** Serve through store export, measure through cortex, gate on
  held-out data, promote through the store. UC1 is the externally justified lead. UC2 is
  the same engine sold to FinOps.
- **Moca line (UC4, UC5, UC6).** Moca is used where isolation must be *enforced*: untrusted
  skills and MCP servers, agents with general tools, and agents hosted on moca.
- **Moat (UC3).** It joins both lines and ranks #1 when differentiation is weighted up
  ([§6.3](#63-sensitivity)).

**Black-box verdict (3.50, below the six).**

- **Highly differentiated.** No external product we found optimizes injected capabilities
  for closed agents on closed models through a transparent hop.
- **Narrow distinct segment.** Agents without a skill mechanism, plus tools that must stay
  hidden. The coding agents cortex supports all have skill mechanisms
  ([Bob](https://bob.ibm.com/docs/ide/features/skills), [Codex](https://learn.chatgpt.com/docs/build-skills),
  [Claude Code](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)).
  For them, store export (UC1) is the better path.
- **Delivery.** A cortex plugin on `skillberry_agent_lib`, store tools over MCP, and an
  optional hidden mode ([§8.4](#84-architecture-options)).
- **Main safety risk.** Hidden tools bypass the agent's own prohibitions
  ([§8.7](#87-safety-invariants-and-risks-of-the-layered-agent)).

Pitch deck: [docs/black-box.pptx](black-box.pptx). Summary deck:
[docs/joint-use-cases.pptx](joint-use-cases.pptx).

**Next 90 days.**

1. Build the store export profiles, the cortex measurement plugin and the promote gate.
2. Pilot UC1 and UC2 internally.
3. Prototype UC4 as the first moca-line case; it needs only test templates plus a cortex
   admission policy.
4. Produce a public, held-out result for a capability delivered through store export and
   measured by cortex ([§10](#10-recommended-roadmap)).

---

## Table of contents

1. [Overview](#overview-one-page)
2. [Scope, method and evidence legend](#2-scope-method-and-evidence-legend)
3. [The assets: how each works and what it is worth to a business](#3-the-assets-how-each-works-and-what-it-is-worth-to-a-business)
   - 3.1 [cap-evolve](#31-cap-evolve) · 3.2 [skillberry-store](#32-skillberry-store) · 3.3 [skillberry-proxy-agent](#33-skillberry-proxy-agent-spa) · 3.4 [rubrica](#34-rubrica) · 3.5 [simulation-harness](#35-simulation-harness) · 3.6 [cortex](#36-cortex) · 3.7 [moca](#37-moca)
   - 3.8 [Integration surface map](#38-integration-surface-map)
4. [Market context](#4-market-context)
5. [Competitive landscape](#5-competitive-landscape)
6. [Scoring method](#6-scoring-method)
7. [The use-cases](#7-the-use-cases)
   - [UC1 Measured Skills platform](#uc1--measured-skills-platform-store-delivered-eval-gated-capabilities-for-coding-agent-fleets) · [UC2 Cost](#uc2--proven-token-cost-reduction-for-coding-agents) · [UC3 Flywheel](#uc3--trace-to-benchmark-improvement-flywheel) · [UC4 Verified skills & MCP](#uc4--verified-skills-and-mcp-servers-with-admission-control) · [UC5 Sandboxed optimization](#uc5--sandboxed-optimization-of-general-tool-agents-against-simulated-systems) · [UC6 Optimize where you run](#uc6--optimize-where-you-run-capabilities-for-moca-hosted-agents)
8. [Black-box deep dive](#8-black-box-deep-dive)
9. [Ranking summary and charts](#9-ranking-summary-and-charts)
10. [Recommended roadmap](#10-recommended-roadmap)
11. [Risks, open questions and things to verify](#11-risks-open-questions-and-things-to-verify)
12. [Sources](#12-sources)
13. [Version history](#13-version-history)

---

## 2. Scope, method and evidence legend

**Method.**

1. **Read the code.** We cloned and read all seven code bases: cap-evolve at `20a9eb77`, and
   the HEADs of skillberry-store, skillberry-agent, rubrica, simulation-harness, cortex and
   moca as of 2026-11-29. Claims about skillberry assets come from **source code**
   (behaviour, interfaces, gaps), not from their documentation. Cortex and moca facts come
   from their code and technical docs, and are used only for integration feasibility.
   Nothing was run; this is a static analysis.
2. **Web research.** Market and analyst sources, competitor products (commercial and open
   source), and the research literature. Most of it is from 2025-2026.
3. **Score.** We drafted use-cases from the overlap of asset capabilities and externally
   documented pain points, then scored them on a weighted rubric ([§6](#6-scoring-method)).

**Evidence policy.**

- Business value, demand, differentiation and effectiveness are justified **only by
  external evidence**: analysts, vendors, competitors, and research papers.
- Skillberry documentation, READMEs, roadmaps and internal benchmark results are **not**
  used as evidence. Neither are the self-descriptions in the cortex and moca repos.
- Internal results are treated as *unproven* until the team reproduces them under the
  held-out protocol described in [§10](#10-recommended-roadmap).

**Evidence legend** used in [§4](#4-market-context)-[§5](#5-competitive-landscape):

| Tag | Meaning |
|---|---|
| **[P]** | The primary page was opened and read |
| **[S]** | Seen in search summaries of the primary page only. Gartner pages block automated fetch, so every Gartner number is [S] |
| **[V]** | Vendor, blog or secondary source. Useful for direction, but the weakest evidence |
| **[U]** | Unverified or single-source. Do not quote externally without checking |

**Correction to a common assumption.** The EU AI Act high-risk obligations, including
Art. 12 logging, **no longer apply from Aug 2026**. The Digital Omnibus agreement of
7 May 2026 moved them to **2 Dec 2027** for Annex III systems and **2 Aug 2028** for Annex I
systems [S]. Do not pitch an August 2026 deadline.

---

## 3. The assets: how each works and what it is worth to a business

### 3.1 cap-evolve

**What it is.** An optimizer for one agent *capability* (system prompt, tools, MCP tool
descriptions, skill package, agent harness), measured against a benchmark. From the code: candidates are gated on the validation split,
and the test split is sealed. Version v0.1.0, beta.

**How it works.**

- **Pipeline:** `intake → implement-and-check (hard gate) → baseline → algorithm → finalize →
  report`.
- **Splits:** seeded train/val/test splits are frozen once.
- **Acceptance gate:** a candidate is accepted only if it passes a val-only paired
  significance gate (Δ > k·SE).
- **Test:** scored exactly once, at finalize.
- **Bookkeeping:** every candidate is a git commit. Infrastructure errors are excluded
  rather than scored as zero. Plugin hooks block edits to sealed data.
- **Algorithms:** `hill-climb` (the default), `gepa`, `skillopt` and `agent-optimize`
  (agent-mode). `evograph` is deprecated.
- **Optimizer:** any of 14 coding-agent CLIs, including claude-code, codex, gemini-cli and
  ibm-bob. It reads failed trajectories and the per-task broke/fixed impact.
- **Adapters:** a benchmark plugs in through three methods, `tasks / run_target / score`.
  Bundled adapters: tau2, AppWorld (direct and black-box arms), SWE-bench, SkillsBench,
  SpreadsheetBench, parsec (backed by simulation-harness), a generic JSONL/HF/Harbor
  template, and toy. Harbor (`capevolve_harbor`) runs agents in containers.
- **Black-box delivery exists in code.** An `intervention: blackbox` option deploys each
  candidate as one skill in skillberry-store, for the proxy-agent to inject into the
  agent's LLM calls
  ([core/cap_evolve/intervention.py](../core/cap_evolve/intervention.py),
  `skills/interventions/llm-proxies/blackbox/scripts/blackbox_env.py`). This counts as a
  feasibility fact only.

**Internal results** are deliberately **not used** in this report (see the evidence policy
in [§2](#2-scope-method-and-evidence-legend)).

**Business value, from external evidence.**

- Vendor prompt improvers return no score
  ([Arize comparison](https://arize.com/blog/best-prompt-testing-optimization-tools)) [V].
- Most optimizer products report gains on the data they tuned on
  ([§5.2](#52-prompt-agent-and-skill-optimization)).
- Optimized prompts are model-specific and must be re-validated after every model change
  ([Databricks](https://www.databricks.com/blog/building-state-art-enterprise-agents-90x-cheaper-automated-prompt-optimization)) [V].
- Quality is the #1 barrier to production agents, and only 52% of teams run offline evals
  ([LangChain](https://www.langchain.com/state-of-agent-engineering)) [V].

An optimizer that *enforces* held-out evaluation addresses that documented gap. Whether it
delivers lift on real agents still has to be shown with external benchmarks under that
protocol.

**Gaps relevant to joint use-cases.**

- No generic recipe for pointing an arbitrary coding agent at the proxy-agent.
- The black-box runner must be proxy-aware: it sends context headers, uses the sentinel
  model `ibm/skillberry-local`, and calls `disconnect`.
- No code path from production traces to a benchmark.
- No LLM-as-judge scorer in the code yet.
- No cost metering through the proxy-agent.
- The store and proxy-agent versions are pinned to personal forks:
  `aviweit/skillberry-store@c39d472`, and the agent at `aviweit/skillberry-agent@98cd157` /
  `skillberry-ai@e359494`.
- Captured trajectories are copied verbatim into the optimizer's working directory and git
  history, so secrets and PII must be scrubbed before production traffic is used.

### 3.2 skillberry-store

**What it is.** A capability registry ("SBS") for **tools** (Python or bash code, or
proxied external MCP servers), **snippets** (prompt text) and **skills** (an ordered list of
tool and snippet UUIDs). Built on FastAPI, with a React/PatternFly UI, a Go `sbs` CLI and a
Python SDK. Version 0.x, beta.

**Key mechanics.**

- **Formats.** Anthropic `SKILL.md` import and export (`POST /skills/import-anthropic` and
  `GET /skills/{x}/export-anthropic`). `npx skills add http://store/pub/<skill>` publishing.
- **Exposure.** Each skill is exposed as a **virtual MCP server** (VMCP, on ports from
  10000) and as a read-only vNFS/WebDAV view. A control-plane MCP endpoint at
  `/control_sse` mirrors the REST API.
- **Search.** Semantic search with fastembed MiniLM and FAISS, over descriptions only.
- **Lifecycle.** States are `new / checked / approved`, with a parent-pointer version chain.
  The default state is `approved`.
- **Tool execution.** In Docker (`ghcr.io/skillberry-ai/python:3.11`, per-call
  `pip install`, no visible resource or network limits). An unsandboxed local mode also
  exists.
- **Access control.** Disabled by default. A standalone mode adds RBAC and tenants.
- **16 plugins:**
  - Authoring: creator, evaluator, doc-generator, dedupe.
  - Trust: security, SAST, DAST, dependency-tracker, provenance, kagenti-approver.
  - Import: mcp-importer, skillssh-importer, anthropic-skill-generator.
  - Running: skill-optimizer, ask-runspace, simulate.

**Business value, from external evidence.**

- Skill marketplaces carry malware: 11.9% of a ClawHub sample, and OWASP lists AST01
  ([§4.3](#43-skills-mcp-and-the-capability-supply-chain)).
- Registries offer approval and signing, but **no measured-lift record**
  ([Skills Gateway comparison](https://skillsgateway.dev/dev/concepts/related-work);
  [§5.3](#53-skill-and-tool-registries)).

A store that carries versions, provenance, scanning results, approval state *and* an
evaluation record fills that gap.

It delivers through the agents' own channels, as found in the store's code:

- a read-only **vNFS/WebDAV view**, which can be mounted as an agent's skill directory;
- per-skill **MCP servers** (VMCP);
- **SKILL.md export** and `npx skills add`.

That makes it the delivery point for controlled or optimized skills.

**Gaps.**

- Defaults are not production-safe: state defaults to approved, ACL is off, and tool
  execution is unsandboxed.
- There is no diff and no semver.
- Its `skill-optimizer` plugin overlaps with cap-evolve but has no val/test gate. Align the
  two or retire one.

### 3.3 skillberry-proxy-agent (SPA)

**What the code does** (repo `skillberry-agent`, about 3.3k lines of code, last commit
2026-07-30):

- **API surface.** An OpenAI-style `/v1/chat/completions` endpoint on :7000. There is **no
  Anthropic `/v1/messages` and no Responses API**. `stream` is silently ignored. The request
  `model`, `temperature` and `max_tokens` are ignored. `usage` is hard-coded to 1/1/2
  ([fast_api/api_server.py:298](https://github.com/skillberry-ai/skillberry-agent/blob/main/fast_api/api_server.py)).
- **Upstream model.** Fixed on the server side through llm-switchboard (openai, anthropic,
  azure, ollama, litellm, watsonx). The agent's own model and key are not passed through.
- **Injection.** MCP tools from **one** skill's VMCP, plus MCP prompt snippets placed in an
  extra system message (prefix or postfix).
- **Skill selection.** Chosen per process by `SKILL_UUID` or `SKILL_NAME`. The fallback,
  search from chat history, is a stub that returns the hard-coded string `"airline"`.
- **Tool execution.** A LangGraph ReAct loop runs the **store's tools internally** and
  hides them from the client. That is its unique value. Client tools end the loop and are
  returned to the client. Mixed turns are mishandled. Incoming tool history is flattened, so
  `tool_calls` and `tool_call_id` are lost.
- **Sessions.** Per-session state is keyed by the `Skillberry-Context-env_id` header, one
  VMCP per env_id.
- **Trajectory.** Store tool calls only, kept in memory.
- **No response post-processing.** The final answer is returned verbatim.

**Business value, from external evidence.**

- The proxy position is where enterprises already concentrate control. Gartner expects 70%
  of multimodel engineering teams to use AI gateways by 2028 [S/V].
- Anthropic's docs point enterprises to LiteLLM for spend tracking [P].
- Gateways already inject tools into coding-agent traffic (Coder AI Gateway [V]).
- What no gateway does is run *hidden, server-side* capability tools and measure their
  lift ([§5.1](#51-gateways-proxies-and-coding-agent-observability)).

The implementation is research-grade and **cannot front a coding agent today**
([§8.3](#83-feasibility-gaps-in-todays-proxy-agent)).

### 3.4 rubrica

**What it is.** A generator of agent test suites. It reads whatever describes a system
(specs, captured trajectories, source code) and turns it into a runnable suite through a
chain of AI skills over schema-validated, on-disk artifacts, with four human gates.

**Pipeline.**

- `select` (survey, triage, gate 0)
- `understand` (extract claims → reconcile → world model, gate 1)
- `cover` (propose and score scenarios, gate 2)
- `build` (instantiate seed plus oracle, adversarial challenge, gate 3)
- `compile` (emit plus a smoke run with weak-baseline, under-test and oracle roles, which
  produces a health verdict)

**Outputs.** **Harbor task packages**, each with `expected.json` (0.8 assertions plus 0.2
trajectory), `verify.py`, and `test.sh` that writes a float to `reward.txt`. That format
plugs straight into cap-evolve's generic Harbor adapter. One stage also emits one
**OpenAPI document per service**, which is the bridge to simulation-harness.

**Business value, from external evidence.**

- 89% of teams have observability but only 52% run offline evals
  ([LangChain](https://www.langchain.com/state-of-agent-engineering)) [V].
- Competitors generate *scenarios or personas*, not suites drawn from specs, trajectories
  and code together ([§5.4](#54-test-generation-and-simulation)).

Building the benchmark is the prerequisite most teams skip.

**Status.** Early-stage code. Its labels are LLM-authored, and no external validation of
suite quality exists yet.

### 3.5 simulation-harness

**What it is.** An LLM-driven MCP simulator: one OpenAPI spec becomes one simulated service,
with each operation exposed as an MCP tool. Built on FastAPI and LangGraph. Phase 1 alpha.

**How it works.**

- **Generation pipeline:** analyze → operations → schema → scenarios → behavior → seed →
  assemble. The output is a 4-file bundle: `SKILL.md`, `schema.json`, `db.json`, `api.json`.
- **Transport:** MCP over SSE or streamable HTTP, on :8086.
- **State:** one in-memory LangGraph thread. Calls are serialized FIFO, with a queue depth
  of 8. Sessions are capped at 100 calls. `POST /reset` clears state.
- **Packaging:** bundles can be baked into immutable images.
- **Fidelity:** plausible, schema-valid responses generated by an LLM. Temperature 0 is
  still not deterministic. There is no record/replay, so it cannot replace integration
  tests.
- **Threat model:** assumes a trusted network; there is no authentication.

**Business value, from external evidence.**

- Demand for simulated environments is documented:
  - Anthropic leaders reportedly discussed spending >$1B on RL environments
    ([TechCrunch](https://techcrunch.com/2025/09/21/silicon-valley-bets-big-on-environments-to-train-ai-agents)) [P].
  - Patronus raised $50M for "simulated worlds" [V].
  - Veris AI ($8.5M seed) and Arga Labs ($10M seed) sell stateful twins of APIs [V].
- 95% of organizations had an agent incident in the last 12 months (Gartner [S]). Testing
  against side-effect-free backends is the obvious control.
- **Feasibility note (code):** cap-evolve's `parsec` adapter already wires 5
  simulation-harness containers as tool backends.

**Gaps.**

- Simulator noise adds to measurement noise.
- Overfitting to simulator quirks is a risk.
- Rubrica `seed.json` is not yet loaded into `db.json` per scenario.
- There is no sim-vs-real fidelity check.
- Cross-service state is Phase 2 work.

### 3.6 cortex

**What it is.** "`top` for your coding agent." A Go HTTPS forward proxy on `127.0.0.1:47600`
with its own local MITM CA (`~/.cortex/ca`). `agentop configure <agent> enable` writes
`HTTPS_PROXY` and CA variables into the agent's settings. Supported agents: Claude Code,
OpenCode, Codex, IBM Bob and Pi, plus any agent through `agentop exec`. One binary, no
account. The same code runs in Kubernetes as the "AuthBridge" sidecar (SPIFFE, JWT, token
exchange, guardrails). Version v0.10.2, about 188k lines of Go, very active (20-40 commits a
day).

**Plugin system.**

- **Go plugins.** Interface `Plugin{Name; Capabilities; OnRequest; OnResponse}`, defined in
  `core/pipeline/plugin.go`. A plugin can:
  - rewrite the request body (system prompt, messages, tools, model);
  - rewrite the response, which buffers streams;
  - deny a request with a synthesized answer;
  - redirect a request to another host.

  Config is YAML with `on_error: enforce | observe | off`. **`observe` is a built-in shadow
  mode.** Config hot-reloads. Go plugins are compiled in, behind build tags.
- **Script plugins.** Python files in `~/.cortex/plugins/` that hot-load in about a second.
  They use `@on.request` and `flow.set_body(...)`, run shadow-first, have a 2 s timeout,
  and support **`--replay <session>` against recorded sessions**. They can call external
  HTTP APIs without looping back through cortex. They are distributed as catalog entries
  (`agentop script install <name>`). They run on laptops only, not in praxis mode.
- **Existing plugins:**
  - Parsers: inference, MCP, A2A.
  - Learning and context: **`evolve`**, `context-guru`, `tool-prune`.
  - Routing and extension: **`inference-router`** (translates Anthropic Messages ↔ Chat
    Completions ↔ Responses, keeps streams incremental), `script`.
  - Guardrails: `ibac`, `sparc`, `opa`, `cpex`.
  - Auth: `jwt-validation`, `token-exchange`, `token-broker`, `static-inject`.
  - Budgets: `litellm-budget-track`, `session-budget`.
  - Telemetry: `lineage-telemetry` (OTel).
- **Sidecars.** Cortex does **not** manage their lifecycle. A sidecar's own LLM calls must
  bypass the proxy, or they are counted as agent traffic.

**The closest technical precedent is the `evolve` plugin.** Its code and design docs
describe it as follows. This is a *feasibility* fact about the injection pattern, not
evidence of value.

- It captures turns, has altk-evolve learn guidelines, and injects a byte-stable
  `<evolve-guidelines>` block, cached per session to keep the provider prompt cache.
- It stages candidates for human review, fails open, and emits a `plugins.evolve` event
  listing the injected ids.
- Shadow evaluation with a promotion gate is not built yet; the design docs list it as
  future work. This is a natural integration point for cap-evolve.

**Observability.**

- **Per-request record:** model, system prompt, messages, the per-turn tool list, tool calls
  and results, tokens (input, cache read, cache write, output, reasoning), **cost**, TTFB,
  the subagent tree, and per-plugin mutation diffs.
- **Archive:** `~/.cortex/sessions/data/<session>/` keeps the original request, the
  forwarded (rewritten) request and the response.
- **Session API on :47601:** `/v1/sessions`, `/timeline`, `/search`, `/v1/events` (SSE),
  `/v1/usage`, `/v1/import`.
- **Export:** NDJSON. OTel export only via `lineage-telemetry`.
- **Caution:** the archive is unredacted and the session API is unauthenticated.

**Business value, from external evidence.**

- Per-vendor coding-agent controls are "a separate file format, a separate vocabulary and a
  separate set of switches… four policies that drift". Controls that live inside the agent
  "fail in ordinary ways"
  ([Harden, Nov 2026](https://harden.run/guides/govern-coding-agents-in-the-enterprise)) [V].
- Only 26% of firms have real-time AI cost visibility (KPMG, via a secondary source [V]).
- Claude Code's native OTel export only observes, and covers only Claude Code [V].

A single interception point across agents, with cost visibility, addresses all three.

**Role in the joint use-cases.**

- Cortex is the **measurement, enforcement and routing layer**, not the main skill
  delivery channel.
- Skills are designed to be chosen and loaded by the agent
  ([Agent Skills docs](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)),
  so they arrive through the store's export instead.
- On the wire, cortex still adds value:
  - **measure** which skill version was served and loaded, and its cost and outcome;
  - **enforce** egress, deny rules and budgets outside the agent's context;
  - **route** models and translate protocols;
  - **prune** unused tool definitions;
  - **inject** only for agents that have no skill mechanism of their own.

**Moca integration already exists.**

- `mocactl sbx up --cortex` installs cortex's `moca-sandbox` script plugin. The plugin
  hides the agent's local tools, so commands run in moca microVMs.
- `core/listener/vmcontrol/` gives each moca VM a trusted session identity over
  SCM_RIGHTS.
- Cortex is slated to replace moca's egress proxy (cortex#905).

### 3.7 moca

**What it is.** "Micro Orchestrator for Cloud Agents". It has two capabilities:

1. **Sandbox service.** The user's Claude Code, OpenCode, Codex or Bob stays on the laptop.
   Every tool call goes through `mocactl sbx mcp` to a fresh **Firecracker microVM**
   working on a copy of the repository. Work comes back as a patch
   (`mocactl sbx pull --apply`).
2. **Harness.** Moca runs the agent itself, and that agent is **Pi** only.
   - A supervisor hands connections to warm workers (default 2 workers × 4 turns per pod;
     a full pod returns 429).
   - Sessions are durable in Redis and resume by id.
   - Tools run in a container or a microVM.
   - Work is driven by `POST /v1/turn`, `POST /v1/runs` (leaf kinds `verdict`, `solve`
     returning a patch, `prompt` returning text), async turns, or `mocactl`.

Status: Preview, self-host only, v0.11.0, about 700 TypeScript and 290 Go files, 49 ADRs.

**Integration hooks for skillberry.**

- **Model endpoint can be redirected:**
  - per user: `mocactl credentials add NAME --consumer inference --endpoint URL`, then
    `--option inferenceCredential=NAME` (the endpoint must speak Anthropic Messages);
  - deployment-wide: `SH_MODEL_BASE_URL` or `ANTHROPIC_BASE_URL`.
- **Skills arrive as content-addressed bundles:** `mocactl promote DIR` uploads
  `.claude/skills` as `sha256:…` (8 MiB maximum, secret-scanned). The bundle is bound per
  session with `--config DIGEST`, or per run with `configRef`. That digest is a natural
  provenance link to a store version.
- **Limits:**
  - No API to register extra tools or MCP servers, or to set a per-session system prompt.
  - Pi has only bash, read, write, edit, grep, find and ls.

**Security.**

- The microVM tier has **no NIC**. Egress goes through an allowlist proxy that injects
  per-user credentials as placeholders.
- The container tier is not isolated between sessions.
- Shipped deployments still hold real model keys on workers ("direct" mode).
- The audit stream lives in Redis.

**Scale.**

- Measured: 580 Exec/s per microVM worker (tool throughput).
- No published LLM-turn capacity.
- Control plane, relay and Redis are single-replica, with no autoscaling.
- Multi-tenant async is targeted for v0.12.0.
- The SWE-bench runner lives in `rossoctl/moca-experiments`.

**Business value, from external evidence.**

- Builder adoption of agent sandboxes rose from 11% to 40%
  ([Menlo](https://menlovc.com/perspective/2026-the-state-of-enterprise-ai)) [P].
- Daytona is valued at $1B with run-rate up 25×, and E2B reports over $100M ARR
  ([§4.4](#44-environments-simulation-and-optimization)).
- Proxies that execute tools need isolation: LiteLLM CVE-2026-42271 was a command
  injection in its MCP endpoints [V].

For skillberry, moca is the **execution arm**: parallel, isolated benchmark rollouts and
safe execution of injected tools.

### 3.8 Integration surface map

```mermaid
flowchart LR
  subgraph Dev["Developer laptop / CI"]
    A["Unmodified agent<br/>Claude Code · Codex · Bob · OpenCode · Pi"]
  end
  subgraph CX["cortex (proxy :47600)"]
    P1["skillberry plugin<br/>measure · attribute · enforce<br/>(+ injection only for agents<br/>without a skill mechanism)"]
    P2["inference-router<br/>(protocol translation)"]
    OBS["session archive + cost ledger<br/>/v1/sessions · /v1/events"]
  end
  subgraph SB["skillberry"]
    S["skillberry-store<br/>skills · tools · snippets · versions"]
    CE["cap-evolve<br/>val gate · sealed test"]
    RB["rubrica<br/>suites from specs/traces"]
    SIM["simulation-harness<br/>OpenAPI → simulated MCP"]
  end
  subgraph MO["moca"]
    SBX["microVM sandboxes<br/>(tool execution)"]
    H["harness: warm pool,<br/>durable sessions, /v1/runs"]
  end
  LLM["Model provider / gateway"]

  S -->|"skills: mounted skill dir (vNFS/WebDAV) or MCP"| A
  A -->|HTTPS_PROXY| P1
  P1 -->|"version served per session"| S
  P1 --> P2 --> LLM
  A -->|"store tools via MCP"| S
  P1 -.->|"hidden mode: run store tools"| S
  OBS -->|traces| RB
  OBS -->|traces + cost| CE
  RB -->|Harbor suites| CE
  RB -->|OpenAPI per service| SIM
  CE -->|"candidate / promote"| S
  CE -->|"rollouts at scale"| H
  H -->|"model endpoint"| P2
  A -->|"tool calls (sbx)"| SBX
  SBX -.->|"reach sim backends"| SIM
```

| Join point | Exists today? | Effort |
|---|---|---|
| store export of skills to the agent: vNFS/WebDAV view mounted as a skill directory, or MCP (default) | Both exports exist in the store's code; needs per-team/per-session profiles and a one-time mount or MCP entry per machine | **S-M** |
| cortex measurement plugin: detect skill loads, attribute version, join with cost/outcome | Session archive, events and usage API exist; skill-load detection not written | **S** (script) / **M** (Go) |
| cortex plugin injects store snippets and skills into the request (only for agents with no skill mechanism) | Pattern exists (`evolve`); skillberry plugin not written | **S** (script plugin) / **M** (Go plugin) |
| cortex `observe` mode as the A/B baseline arm | Yes | — |
| cortex traces → cap-evolve trajectories | Archive and API exist; episode id and reward label missing | M |
| cortex traces → rubrica `--input` | Feasible; needs a projection and scrubbing step | M |
| cortex plugin built on `skillberry_agent_lib` (skill selection, snippet placement, tool list) | Lib exists in Python and fits a script plugin; a Go plugin needs it behind an HTTP service or ported | S (script) / M (Go) |
| store tools to the agent as an MCP server (VMCP) | VMCP exists; needs one MCP entry in the agent's config and store auth (G7) | S |
| cortex plugin hidden-tool mode (Go response hook runs store tools) | Hook API and the outbound-call pattern exist; the loop is new | M-L |
| cortex router → proxy-agent as an inference server (original UC2 design) | Router exists; the proxy-agent lacks streaming and Anthropic support | M-L (proxy-agent work) |
| moca harness → proxy-agent or cortex as model endpoint | Credential `--endpoint` exists; must speak Anthropic Messages | S-M |
| store → moca skill bundle (`mocactl promote` + `configRef`) | Both sides exist | **S** |
| cap-evolve rollouts on moca `/v1/runs` | API exists; needs an adapter and a capacity test | M |
| simulation-harness reachable from moca sandboxes | Needs an egress allowlist or baked images | M |
| rubrica suites → cap-evolve (Harbor) | Format matches; needs splits and headroom checks | S-M |

---
## 4. Market context

### 4.1 The pain: agents are being bought faster than they can be made reliable

| # | Fact | Source |
|---|---|---|
| 1 | Over 40% of agentic AI projects will be **canceled by end of 2027**, citing cost, unclear value and weak risk controls | Gartner, 25 Jun 2025 [S] ([press release](https://www.gartner.com/en/newsroom/press-releases/2025-06-25-gartner-predicts-over-40-percent-of-agentic-ai-projects-will-be-canceled-by-end-of-2027), [Reuters](https://www.reuters.com/business/over-40-agentic-ai-projects-will-be-scrapped-by-2027-gartner-says-2025-06-25)) |
| 2 | **95%** of organizations had an agent-related incident in the last 12 months. 57% say their governance is weak. Only 15% have automatic circuit breakers | Gartner, 16 Nov 2026, n=298 [S] ([release](https://www.gartner.com/en/newsroom/press-releases/2026-11-16-gartner-weak-artificial-intelligence-governance-will-lead-to-business-critical-service-disruptions-for-40-percent-of-infrastructure-and-operations-organizations-by-2028)) |
| 3 | Only **5%** of companies have all six "agent controls", among them testing and reversibility, standardized tool connections, and cost limits. Those that do get about **3× the value** | BCG, Sep 2026 [S/V] ([BCG](https://www.bcg.com/publications/2026/the-formula-for-agentic-ai-value)) |
| 4 | 74% plan agentic AI, but only 21% have a mature governance model | Deloitte 2026 [S] ([Deloitte](https://www.deloitte.com/us/en/insights/topics/emerging-technologies/ai-agents-scaling-faster.html)) |
| 5 | Quality is the #1 barrier for the second year running. **89%** of teams have observability but only **52%** run offline evals | LangChain State of Agent Engineering, n=1,340 [V] ([LangChain](https://www.langchain.com/state-of-agent-engineering)) |
| 6 | 95% of GenAI pilots show no measurable P&L. The methodology is heavily criticized. Vendor-bought tools succeed about 2× as often as internal builds | MIT NANDA, Aug 2025 [S] ([Fortune](https://fortune.com/2025/08/18/mit-report-95-percent-generative-ai-pilots-at-companies-failing-cfo)) |
| 7 | τ-bench: GPT-4o-class agents score under 50% task success, and pass^8 is below 25% in retail | Sierra [P] ([arXiv 2406.12045](https://arxiv.org/abs/2406.12045)) |

**Implication:** buyers have budget for *measured reliability and control*. Observability
alone is no longer enough, and evaluation plus improvement is the gap.

### 4.2 Coding agents are the largest and fastest-growing agent budget

| # | Fact | Source |
|---|---|---|
| 1 | Enterprise AI deployment spend is **$176.8B** (5.4× YoY). Coding is **$34.0B** (7.7×). **Claude Code + Codex = $24.0B, 70% of coding** | Menlo Ventures, 3 Nov 2026 [P] ([Menlo](https://menlovc.com/perspective/2026-the-state-of-enterprise-ai)). Menlo invests in Anthropic |
| 2 | Actual AI spend ran **4.7×** the 2025 level against **1.9×** planned | Menlo [P] |
| 3 | Claude Code averages about **$13 per developer per active day**, or **$150-250 per developer per month**. Agent teams use about 7× the tokens | Anthropic docs [P] ([costs](https://code.claude.com/docs/en/costs)) |
| 4 | 90% of enterprise software engineers will use AI code assistants by 2028 | Gartner [S] ([release](https://www.gartner.com/en/newsroom/press-releases/2025-07-01-gartner-identifies-the-top-strategic-trends-in-software-engineering-for-2025-and-beyond)) |
| 5 | 90.5% of enterprises were over their 2026 token budget by August. Only 26% have real-time cost visibility | IDC via secondary source [V]; KPMG via secondary source [V] ([roundup](https://www.pointfive.co/blog/why-companies-overspend-on-ai-the-2026-cost-visibility-gap)) |
| 6 | Builder adoption of agent sandboxes rose from 11% to **40%** | Menlo [P] |

**Rule of thumb** (our arithmetic): 1,000 developers × $200/month ≈ **$2.4M/yr**, so a
verified 15% saving is about $360K/yr per 1,000 developers. That is before counting quality
gains.

### 4.3 Skills, MCP and the capability supply chain

| # | Fact | Source |
|---|---|---|
| 1 | Agent Skills is supported on >70 platforms, with about 1M skills and about 280M installs. It was **donated to the Agentic AI Foundation (Linux Foundation), 22 Oct 2026** | Anthropic [P] ([news](https://www.anthropic.com/news/donating-agent-skills-to-the-agentic-ai-foundation)) |
| 2 | Supply-chain risk: 341 of 2,857 ClawHub skills (**11.9%**) were malicious. An arXiv study found 76 confirmed malicious out of 3,984. OWASP lists "AST01 Malicious Skills" | [V] ([THN](https://thehackernews.com/2026/02/researchers-find-341-malicious-clawhub.html), [arXiv 2605.28588](https://arxiv.org/pdf/2605.28588), [OWASP](https://owasp.github.io/www-project-agentic-skills-top-10/ast01)) |
| 3 | Gartner advises mandating MCP gateways for registration, discovery and audit. Legacy security tools cannot see MCP traffic | [V/S] ([summary](https://zuplo.com/blog/gartner-75-percent-api-gateways-mcp)) |
| 4 | AI gateways: 70% of multimodel engineering teams will use them by 2028, up from 25% in 2025 | Gartner Market Guide, Oct 2025, via TrueFoundry [V/S] ([TrueFoundry](https://www.truefoundry.com/blog/building-the-enterprise-ai-control-plane-gartner-r-insights-and-truefoundrys-approach)) |
| 5 | Guardian agents will capture 10-15% of the agentic AI market by 2030 | Gartner [S] ([release](https://www.gartner.com/en/newsroom/press-releases/2025-06-11-gartner-predicts-that-guardian-agents-will-capture-10-15-percent-of-the-agentic-ai-market-by-2030)) |
| 6 | LLM observability investment will reach 50% of GenAI deployments by 2028, up from 15% | Gartner, Mar 2026 [S] ([release](https://www.gartner.com/en/newsroom/press-releases/2026-03-30-gartner-predicts-by-2028-explainable-ai-will-drive-llm-observability-investments-to-50-percent-for-secure-genai-deployment)) |

### 4.4 Environments, simulation and optimization

| # | Fact | Source |
|---|---|---|
| 1 | Anthropic leaders discussed spending **>$1B on RL environments**. Environment startups include Mechanize, Prime Intellect and Mercor | The Information via TechCrunch [P] ([TechCrunch](https://techcrunch.com/2025/09/21/silicon-valley-bets-big-on-environments-to-train-ai-agents)) |
| 2 | Patronus AI raised a $50M Series B for "simulated worlds" to test agents before they touch real systems | [V] ([TNW](https://thenextweb.com/news/patronus-ai-50m-series-b-agent-simulation)) |
| 3 | Daytona (agent sandboxes) is valued at $1B, with run-rate up 25× from Jan to Sep 2026. E2B reports over $100M ARR | [P] ([Fortune](https://fortune.com/2026/10/20/daytona-startup-building-the-agentic-cloud-valued-at-1-billion-in-latest-funding-round)); [V] ([Dealroom](https://dealroom.co/news/174941-e2b-passes-3b-agent-sandboxes-on-120m-revenue-run-rate)) |
| 4 | A GEPA-optimized open model beat Claude Opus 4.1 on an enterprise extraction task at about **90× lower serving cost**. Caveat: optimized prompts are tied to a model, so every model change means re-optimizing and re-validating | Databricks [V] ([blog](https://www.databricks.com/blog/building-state-art-enterprise-agents-90x-cheaper-automated-prompt-optimization)) |
| 5 | ACE (ICLR 2026) evolves a context "playbook": +10.6% on agent benchmarks, and up to +17.1% on AppWorld **without labels** | [P] ([arXiv 2510.04618](https://arxiv.org/abs/2510.04618)) |
| 6 | Arize "prompt learning" on **Claude Code's CLAUDE.md** improved SWE-bench Lite by about +5-10%, using a train/test split by repository | [V] ([Arize](https://arize.com/blog/claude-md-best-practices-learned-from-optimizing-claude-code-with-prompt-learning)) |
| 7 | Letta skill learning reports +36.8% relative (+15.7 pp) on Terminal-Bench 2.0 | [V] ([Letta](https://www.letta.com/blog/skill-learning)) |

The last three rows are strong external evidence that **optimizing the injected text layer of
a fixed coding agent produces real gains.** That is the premise of UC1, UC2 and UC3.

### 4.5 Regulation

| # | Fact | Source |
|---|---|---|
| 1 | EU AI Act high-risk obligations are delayed to **2 Dec 2027** (Annex III) and **2 Aug 2028** (Annex I). Art. 12 automatic logging is unchanged in substance | Council, 7 May 2026 [S] ([Council](https://www.consilium.europa.eu/en/press/press-releases/2026/05/07/artificial-intelligence-council-and-parliament-agree-to-simplify-and-streamline-rules)) |
| 2 | US banking: OCC Bulletin 2026-13 / Fed SR 26-2 replaced SR 11-7 and **excludes generative and agentic AI**. Banks must therefore self-govern agents | [S] ([OCC](https://www.occ.gov/news-issuances/bulletins/2026/bulletin-2026-13.html)) |

---

## 5. Competitive landscape

"**BB**" means black-box enhancement: improving an agent without changing its code.

### 5.1 Gateways, proxies and coding-agent observability

| Product | What it does that is relevant | BB? |
|---|---|---|
| **LiteLLM** ([docs](https://docs.litellm.ai/docs/skills_gateway)) | Proxy for 100+ providers with budgets, guardrails, an MCP gateway, and a **Skills Gateway** (v1.110+): upload SKILL.md, approval workflow, versions, `.well-known/agent-skills` index, `npx skills add -a claude-code`. Skills are installed on the client, not injected. CVE-2026-42271 is an MCP command injection [V] | Partial |
| **Coder AI Governance** ([blog](https://coder.com/blog/secure-agentic-ai-now-production-ready)) | **AI Gateway** (formerly AI Bridge): intercepts coding-agent LLM traffic, centralizes auth, logs prompts, tracks tokens and cost, and **can inject MCP tools**. **Agent Firewall**: default-deny egress. Self-hosted and tied to Coder workspaces [V] | Partial: injects, does not optimize |
| Portkey, Kong AI Gateway, TrueFoundry, Cloudflare AI Gateway, agentgateway (LF), IBM ContextForge, Bifrost, Envoy AI GW | Routing, keys, budgets, guardrails, MCP federation. Prompt templates must be called by ID from the application. Consolidation: Portkey to Palo Alto, Prompt Security to SentinelOne [V/U] | Partial |
| **Microsoft Agent Lightning** ([GitHub](https://github.com/microsoft/agent-lightning), [MSR](https://www.microsoft.com/en-us/research/blog/agent-lightning-adding-reinforcement-learning-to-ai-agents-without-code-rewrites)) | **An LLM proxy (built on LiteLLM) in front of any agent** that collects traces, then **RL-trains model weights**, with prompt optimization and SFT as secondary options. Claims "zero code change". Targets open-weight models the team can train | **Yes, but weights-first**, for your own models |
| Langfuse, Laminar, OpenLIT, Arize Phoenix, LangSmith, Braintrust, Datadog, Dynatrace, **Claude Code native OTel** | Observing coding agents without a proxy is now commoditized. Langfuse's tagline now includes "prompt/skill management" and an AI gateway, so it is a convergence threat | No |

**Gap.** No gateway **chooses, tunes or A/B-tests injected content from measured
outcomes**. Gateways cannot answer "did the injected skill improve task success?"

### 5.2 Prompt, agent and skill optimization

| Product | Relevance | BB? |
|---|---|---|
| **DSPy / GEPA** ([GEPA](https://github.com/gepa-ai/gepa)) | The de-facto reflective optimizer (ICLR 2026 oral), integrated into DSPy, Google ADK `adk optimize`, MLflow and Opik. Needs the program or prompt to be under the user's control. A val set is used for selection; a sealed test is left to the user | Partial |
| **ACE** ([GitHub](https://github.com/ace-agent/ace)) | Incremental context playbook: Generator, Reflector, Curator. Results come from the authors' own runtime | Partial: a playbook *could* be injected by a proxy |
| **Arize Prompt Learning** | Optimized Claude Code's CLAUDE.md and Cline rules with a train/test split by repo. Works on files the user controls, and the gain is reported on the test split | Partial, the closest coding-agent precedent |
| **Letta skill learning** | Skills learned from trajectories, inside Letta Code only | No |
| Braintrust Loop, Adaline, Opik Agent Optimizer, Vertex/Bedrock prompt optimizers, OpenAI/Anthropic prompt improvers, Promptfoo (acquired by OpenAI, Mar 2026) | Assisted or automated rewrites, usually reported on the optimization set. The OpenAI and Anthropic improvers return no score at all. Adaline: traces → evals → fix approved by a human | Partial or No |
| **AWS AgentCore** (Evaluations GA 31 Mar 2026, Policy GA 3 Mar 2026, [AWS](https://aws.amazon.com/blogs/aws/amazon-bedrock-agentcore-adds-quality-evaluations-and-policy-controls-for-deploying-trusted-ai-agents)) | 13 built-in evaluators, ground truth, Cedar policy at the Gateway in LOG_ONLY or ENFORCE mode. Only for agents hosted or routed on AWS | No |

**Gap.**

- **Agents that cannot be modified, such as Claude Code, Codex, Bob or vendor SaaS
  agents, offer no hook** for most optimizers. A transparent proxy removes that prerequisite.
- A **val gate plus a sealed test, enforced by tooling,** is rarely productized.

### 5.3 Skill and tool registries

| Product | Relevance |
|---|---|
| Anthropic Agent Skills / AAIF, MCP Registry, Smithery (now Arcade), Glama, Composio, Arcade, skills.sh, SkillsMP | Hosting and discovery are commoditized. Quality signals are install counts and stars |
| **Solo.io agentregistry** ([aregistry.ai](https://aregistry.ai)) | Kubernetes-native registry for MCP servers, agents, skills and prompts. Closest to skillberry-store in scope |
| **AWS Agent Registry**, **JFrog AI Catalog / Agent Skills Registry**, **Skills Gateway (OSS)** ([skillsgateway.dev](https://skillsgateway.dev/dev/concepts/related-work)) | Approval workflows, signing, scanning, SHA-pinned approved snapshots. **None attach a measured-lift record** |
| Claude Code managed settings (`strictKnownMarketplaces`), Claude Enterprise skill scanning | Allow and block lists, plus pass/warn/fail scanning. Each covers only its own agent |

**Gap.** No registry tells you *which skill helps **your** agent on **your** tasks*, or ships
it with evaluation evidence and server-side injection.

### 5.4 Test generation and simulation

| Product | Relevance |
|---|---|
| **Veris AI** ([veris.ai](https://veris.ai)) | **Stateful twins** of APIs, databases and users with **LLM-answered mocks**, intercepted at DNS with no agent change. Auto-generated scenarios (one demo: 15 generated, the agent failed 11). CI with confidence intervals. An "Agentic SDLC" product for coding agents. $8.5M seed. **The closest rival to simulation-harness + rubrica** |
| Arga Labs | Stateful API twins, $10M seed (Aug 2026) [V] |
| LangWatch Scenario, LangSmith openevals, Cekura, Coval, Maxim, Hamming | Mostly *simulated users* for chat and voice QA. You write the scenarios yourself |
| WireMock (agentic), MockLoop, Prism, openapi-to-mcp | OpenAPI mocks built from stubs, not LLM-simulated |
| τ²-bench, AppWorld | Coded simulators in fixed domains, which do not carry over to a customer's own APIs |

**Gap.** Simulation is sold as **QA**, not as the **training and optimization substrate**
whose output, an improved capability, is deployed automatically.

### 5.5 Remote runtimes and sandboxes

| Product | Relevance |
|---|---|
| E2B, Daytona, Modal, Vercel Sandbox, Runloop, Cloudflare Sandbox | Price-matched commodity: E2B and Daytona both list $0.0504/vCPU-h [V] |
| Claude Code on the web, Codex cloud, Cursor Cloud Agents, Devin, Coder Agents, Claude Managed Agents | Each is tied to one vendor's agent and model. The agent loop stays in the vendor's cloud |
| AWS AgentCore Runtime, Google Agent Engine, Azure Foundry Agent Service | Bundled with gateway, policy and evals, for the hyperscaler's own stack |

**Gap.** Sandboxes sell compute, not "*evaluate this capability N times on unmodified agents,
in warm isolated sessions, against simulated backends.*" Moca should be pitched as the
**execution arm of the optimization loop**, not as another sandbox.

### 5.6 Cross-cutting position matrix

| Capability | Gateways | Optimizers | Registries | Simulators | Runtimes | Governance | **Skillberry + cortex/moca** |
|---|---|---|---|---|---|---|---|
| Transparent hop to an unmodified agent | ✔ | ✘ | ✘ | ✔ (DNS, Veris) | ✘ | ✔ restrict | **✔ inject + execute** |
| Deliver skills, prompts and tools | static | via SDK | client install | ✘ | ✘ | push config | **store export (mount / MCP) + measured promotion** |
| Auto-optimize against a metric | ✘ | ✔ | ✘ | ✘ | ✘ | ✘ | **✔** |
| Val gate + sealed test | ✘ | rare | ✘ | CI intervals | online evals | ✘ | **✔ core** |
| Traces → generated tests | ✘ | partial | ✘ | partial | partial | ✘ | **✔ rubrica** |
| LLM-simulated tool backends | ✘ | ✘ | ✘ | Veris | ✘ | ✘ | **✔ sim-harness** |
| Isolated parallel execution | ✘ | ✘ | ✘ | ✔ | ✔ | Coder | **✔ moca** |
| Cross-agent (Claude Code, Codex, Bob, …) | ✔ | n/a | partial | ✔ | ✘ | partial | **✔ cortex** |

---

## 6. Scoring method

### 6.1 Criteria and weights

| Criterion | Weight | 5 means |
|---|---|---|
| **Pain and budget** | 25% | A named buyer with existing budget and an acute, quantified pain |
| **Differentiation** | 20% | No competitor found doing it, and it rests on a hard-to-copy asset combination |
| **Feasibility with current assets** | 20% | Mostly glue between existing working parts; no rewrites |
| **Synergy** | 15% | Needs skillberry *and* cortex/moca in an essential way (the brief's criterion) |
| **Time to first value** | 10% | Demo on internal traffic within one quarter |
| **Defensibility** | 10% | Hard for platform vendors (Anthropic, OpenAI, AWS) or gateways to absorb |

### 6.2 Scores

Scores use only external evidence for Pain, Differentiation and Defensibility. Feasibility
and Synergy come from code inspection.

| Rank | UC | Pain | Diff | Feas | Syn | TTV | Def | **Weighted** |
|---|---|---|---|---|---|---|---|---|
| 1 | UC1 Measured Skills platform | 4 | 4 | 4.5 | 4 | 4 | 2.5 | **3.95** |
| 2 | UC2 Proven cost reduction | 5 | 3 | 4 | 4 | 4 | 2 | **3.85** |
| 3 | UC3 Trace→benchmark flywheel | 4 | 5 | 2 | 5 | 2 | 4 | **3.75** |
| 4 | UC4 Verified skills & MCP servers | 3.5 | 4 | 3 | 4.5 | 3 | 3 | **3.55** |
| 5 | UC5 Sandboxed optimization of general-tool agents | 4 | 4 | 2.5 | 4.5 | 2.5 | 3 | **3.53** |
| 6 | UC6 Optimize where you run | 3.5 | 4 | 2.5 | 5 | 2.5 | 3.5 | **3.53** |
| — | Black-box agent enhancement (assessed proposal) | 2.5 | 4.5 | 3.5 | 4.5 | 3.5 | 2.5 | **3.50** |

**Notes on the scores.**

- **Delivery principle behind UC1, UC2 and the black-box score.** Agents load a skill's
  body only when they choose to
  ([Agent Skills docs](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)) [S].
  - Forcing skill text into the model input bypasses that choice, along with the
    progressive disclosure, permissions and UI that come with it.
  - Injecting more also hurts: tool selection fell to 13.6% with every tool in the prompt,
    against 43.1% with retrieved tools ([RAG-MCP](https://arxiv.org/abs/2505.03275)) [S].
  - So skills are delivered through store export (mounted skill directory or MCP), and
    cortex measures and enforces.
- **UC1.**
  - Feasibility 4.5: the store's vNFS/WebDAV and MCP exports exist in code.
  - Synergy 4: cortex measures and enforces but does not deliver.
  - Defensibility 2.5: distribution is commoditized (LiteLLM Skills Gateway, vendor
    marketplaces), and the edge is measured promotion.
- **UC4 and UC5.** Synergy 4.5, because moca isolation is essential:
  - UC4 runs untrusted skills and MCP servers;
  - UC5 handles agents with general tools, where "no side effects" must be enforced rather
    than assumed.
- **UC6.**
  - Synergy 5: one artifact runs from evaluation to production on moca.
  - Feasibility 2.5: moca's harness runs only Pi today and publishes no capacity figures.
- **Ties.** UC5 and UC6 both score 3.53. UC5 ranks above because it leads under the
  revenue-led weighting.
- **Black-box (3.50).** The leading coding agents *can* be configured directly and
  centrally:
  - Claude managed settings and marketplaces, Copilot and Cursor marketplaces
    ([Skills Gateway comparison](https://skillsgateway.dev/dev/concepts/related-work)) [P];
  - LiteLLM Skills Gateway ([LiteLLM](https://docs.litellm.ai/docs/skills_gateway)) [P];
  - all of them have skill mechanisms ([Bob](https://bob.ibm.com/docs/ide/features/skills),
    [Codex](https://learn.chatgpt.com/docs/build-skills)) [S].

  So the distinct segment is narrow: Pain 2.5, Defensibility 2.5. Differentiation stays
  high (4.5), because proxy-based improvement is public only for open-weight models via RL
  ([Agent Lightning](https://github.com/microsoft/agent-lightning)) [S]. Feasibility 3.5
  reflects the cortex-plugin design on `skillberry_agent_lib`.

### 6.3 Sensitivity

- **Differentiation-led** (Pain 25 / Diff 35 / Feas 10 / Syn 15 / TTV 5 / Def 10): UC3
  4.20, UC1 3.90, UC5 3.75, UC6 3.75, UC4 3.70, UC2 3.70; black-box 3.65. This is the view
  for a *research or strategy* team picking a moat.
- **Revenue-led** (Pain 40 / Diff 15 / Feas 25 / Syn 10 / TTV 5 / Def 5): UC2 4.15, UC1
  4.05, UC3 3.65, UC5 3.55, UC4 3.50, UC6 3.43; black-box 3.30. This is the view for a
  *first customer* pick.
- **UC1 is in the top two under every weighting.** The black-box proposal stays below the
  six under all three.

---
## 7. The use-cases

Each use-case card covers the problem, buyer, solution, assets and flow, competitors,
differentiators, the work needed, KPIs, and risks.

### UC1 — Measured Skills platform: store-delivered, eval-gated capabilities for coding-agent fleets

**Problem.**

- **Supply-chain risk.** Skills come from public marketplaces, where roughly 12% of a
  sampled marketplace were malicious and OWASP lists "AST01 Malicious Skills"
  ([§4.3](#43-skills-mcp-and-the-capability-supply-chain)).
- **No measurement.** Vendor admin surfaces (Claude managed settings, Copilot
  `strictKnownMarketplaces`, Cursor team marketplaces) can push or block plugins. Claude
  Enterprise scanning returns pass, warn or fail. None of them tells you **whether a skill
  helps** ([Skills Gateway comparison](https://skillsgateway.dev/dev/concepts/related-work)) [P].
- **Fragmentation.** Each surface covers only its own vendor's agent: "a separate file
  format, a separate vocabulary and a separate set of switches… four policies that drift"
  ([Harden](https://harden.run/guides/govern-coding-agents-in-the-enterprise)) [V].
- **Governance lag.** Only 21% of firms have mature agent governance (Deloitte [S]). Only
  5% have all six agent controls, including "testing and reversibility" and standardized
  tool connections. Those that do get about 3× the value (BCG [S/V]).

- **Skills only work when the agent chooses them.** Agents load a skill's name and
  description at startup, read `SKILL.md` only when a request matches, and open bundled
  files only when needed ([Anthropic Agent Skills docs](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)) [S].
  Delivery must therefore go through the agent's own skill channels (its skill directory,
  or MCP), not into the model's input.

**Buyer.** VP Developer Productivity or Platform Engineering, with the CISO co-signing.

**Solution.** Delivery through store export, measurement through cortex.

1. **Curate.** Approved skills, prompt snippets and tools live in skillberry-store,
   imported from SKILL.md or authored there.
2. **Deliver through the agent's own channels.** The store exports the approved set per
   team or repo:
   - its read-only **vNFS/WebDAV view**, mounted where agents look for skills
     (`~/.claude/skills`, `.claude/skills`);
   - or a per-skill **MCP server** (the store's VMCP), for tools and for agents that take
     skills over MCP;
   - or SKILL.md export and `npx skills add` for marketplace-style installs.

   The agent then decides whether to use a skill, and which part, exactly as with any
   local skill. Its permissions, prompts and UI stay in charge.
3. **Version selection lives in the store.** Which version a session sees (approved, or a
   candidate on a small share of sessions) is decided by what the mount or MCP endpoint
   serves for that team or session.
4. **Measure and enforce through cortex.**
   - Cortex sees whether the agent actually *loaded* a skill (the skill-tool call, or the
     `SKILL.md` read in the tool traffic). It ties that to cost and outcome per session
     and per version.
   - It enforces egress and deny rules outside the agent.
   - It writes a per-request attribution event (`plugins.skillberry`).
5. **Promote.** cap-evolve and rubrica gate each candidate:
   - a **benchmark gate** (held-out split of rubrica-built or curated tasks);
   - an **online gate** (cost and outcome against baseline, measured by cortex).

   Only then does the candidate become `approved` in the store.

```mermaid
sequenceDiagram
  participant Dev as Developer agent (unmodified)
  participant CX as cortex (measure + enforce)
  participant LLM as Model
  participant S as skillberry-store
  participant CE as cap-evolve (+ rubrica suite)
  S-->>Dev: skills via mounted skill dir (vNFS/WebDAV) or MCP — approved, or candidate for k% of sessions
  Dev->>CX: /v1/messages (agent chooses whether to load a skill)
  CX->>LLM: request (no skill text added)
  LLM-->>Dev: response (streams untouched)
  Note over CX: detects skill loads, cost, outcome per session + version
  CX-->>CE: attribution events, usage, traces
  CE->>CE: held-out gate on suite + online gate
  CE->>S: promote candidate → approved (or reject)
```

**Competitors.**

- **LiteLLM Skills Gateway:** approval, versions and distribution to Claude Code, but no
  lift measurement.
- **Vendor marketplaces** (Claude managed settings, Copilot, Cursor): push or block skills
  for one vendor, with no measurement.
- **JFrog, AWS Agent Registry, Skills Gateway:** approve and sign, but don't measure.
- **Coder AI Gateway:** injects MCP tools, with no optimization, inside Coder only.
- **cortex `evolve` plus altk-evolve:** learns guidelines, but its promotion gate is not
  built yet. A partner, not a competitor.

**Differentiators.**

1. **Promotion only with evidence:** a held-out gate plus an online gate measured on real
   sessions.
2. **Cross-agent measurement of actual skill use.** It covers Claude Code, Codex, Bob,
   OpenCode and Pi in one place, not one vendor's console each.
3. **Delivery respects agent design.** Skills arrive through the agent's own channels, so
   progressive disclosure, permissions and UI keep working.
4. Store **provenance and security plugins** (SAST, DAST, dependency tracking) run before
   export.

**Work needed.**

1. A store export profile per team or repo (vNFS/WebDAV mount and MCP), with per-session
   candidate assignment. **S-M.**
2. A cortex measurement plugin: detect skill loads, emit attribution events, join them
   with usage. **S** as a script plugin, **M** as a Go plugin.
3. Store hardening: `state=new` by default, ACL on. **S.**
4. Shadow-to-promote glue that reads cortex `/v1/usage` and the plugin events. **M.**
5. `agentop` or managed-settings support to mount or register the export once per
   machine. **S.**

**KPIs.**

- Percentage of sessions with access to approved skill sets.
- Skill load rate per skill and version.
- Gate pass rate.
- Δ task success on the sealed test.
- Δ cost per session.
- Time from authoring to rollout.

**Risks.**

- **Distribution is already offered by others.** LiteLLM Skills Gateway and the vendor
  marketplaces distribute skills, so the edge is only the measured promotion.
- **Vendors may add native "managed skills with evals".**
- **Outcome signals are weak.** Measuring outcomes for coding sessions in production is
  hard. Mitigation: proxy signals (tests passing, PR merged, session success markers) plus
  offline suites.
- **Mount or MCP availability becomes a dependency.** A slow or unreachable export means
  missing skills. Mitigation: a local cache of the approved version.
- **Skills on a mounted directory can be edited locally or shadowed** by same-named local
  skills. Mitigation: a read-only mount, namespaced skill names, and load-detection in
  cortex.
- **A fleet-wide channel cuts both ways.** One bad version reaches every agent at once.
  Mitigation: signed versions, staged rollout to a share of sessions, and instant rollback
  ([§8.7](#87-safety-invariants-and-risks-of-the-layered-agent), S6).
- **Skill scripts still run under the agent's own permissions.** That is good for safety,
  but fragile pattern-based deny rules still apply
  ([Claude Code permissions](https://code.claude.com/docs/en/permissions)).

**Modules.** The same engine, with different triggers and outputs, serves two more buyers.

- **Migration module** (buyer: CTO, CIO or AI platform owner).
  - **Trigger:** a model or vendor change.
  - **What runs:**
    1. A parity suite (rubrica or curated) defines success.
    2. cap-evolve re-tunes the capability layer per target model.
    3. The store serves the matching model-tagged variant through its export.
    4. cortex's inference router sends traffic to the target model, translating protocols
       where needed, and shadow-compares before cutover.
  - **Evidence:** optimized prompts are model-specific, so an upgrade means re-running and
    re-validating ([Databricks](https://www.databricks.com/blog/building-state-art-enterprise-agents-90x-cheaper-automated-prompt-optimization)) [V].
    Provider shares move fast: Anthropic 55%, OpenAI 31%, Google 9%
    ([Menlo](https://menlovc.com/perspective/2026-the-state-of-enterprise-ai)) [P].
    Formatting alone swings accuracy by up to 76 points, and the best formats differ by
    model ([Sclar et al.](https://arxiv.org/abs/2310.11324)) [S].
  - **Competitors:** Martian and Not Diamond route without re-tuning. DSPy/GEPA re-compile,
    but need code access.
- **Audit module** (buyer: compliance, bank model-risk management, internal audit).
  - **What it exports:** an evidence pack that joins three records:
    - which capability version was served and loaded in each session (cortex);
    - where it came from (store lineage and provenance);
    - why it was approved (cap-evolve gate records, rubrica suites).
  - **Evidence:** EU AI Act Annex III obligations apply from 2 Dec 2027, and Art. 12
    logging is unchanged in substance ([Council](https://www.consilium.europa.eu/en/press/press-releases/2026/05/07/artificial-intelligence-council-and-parliament-agree-to-simplify-and-streamline-rules)) [S].
    OCC 2026-13 / SR 26-2 excludes agentic AI, so banks must self-govern
    ([OCC](https://www.occ.gov/news-issuances/bulletins/2026/bulletin-2026-13.html)) [S].
  - **Prerequisite:** redaction and access control for the cortex archive, which is
    unredacted today.

**Score: 3.95 (rank #1).** It is in the top two under every weighting tested ([§6.3](#63-sensitivity)).

---

### UC2 — Proven token-cost reduction for coding agents

**Problem.**

- Coding-agent spend is the largest agent budget line ($34B; Claude Code plus Codex are
  70% of it), and it is overrunning: 4.7× actual growth against 1.9× planned.
- Cost tools show *where* money goes but not *how to cut it without hurting quality*.
- Every "save tokens" tip (prune tools, trim CLAUDE.md, move procedures into skills) is
  unmeasured.

**Buyer.** VP Engineering together with FinOps.

**Solution.**

1. cortex measures **cost per task** per agent, team and model. It also already prunes
   unused tools (`context-guru` / `agentop tools scan`).
2. cap-evolve runs a **two-objective optimization** (task success and $/task) over the
   capability layer:
   - moving always-loaded procedures out of CLAUDE.md or AGENTS.md into skills, which
     load only when used. Anthropic recommends this to save context
     ([costs](https://code.claude.com/docs/en/costs)) [P];
   - shorter skill bodies and descriptions;
   - tool-description compression;
   - tool-set pruning policy;
   - model-routing hints.
3. A result is accepted only if quality on val is not worse **and** cost drops by more
   than k·SE.
4. The sealed test reports the CFO-grade number.
5. **Deployment:**
   - skills and tools go out through store export (mount or MCP), as in UC1;
   - tool pruning and model routing stay wire-level functions of cortex, since they
     replace no agent-side choice;
   - cortex measures cost before and after.

**Competitors.**

- Gateways' caching and routing: LiteLLM, Portkey, Martian, Not Diamond.
- Cortex's own `context-guru`.
- Anthropic's cost guidance.
- FinOps dashboards: Revenium, Last9.
- **None prove "same quality, lower cost" on held-out tasks.**

**Differentiators.**

1. Savings verified on a sealed test with a quality floor.
2. Works across agents and vendors.
3. Builds on existing cortex cost telemetry, including cache read and cache write tokens.

**Work needed.**

1. A cost objective in cap-evolve. Budget accounting already exists, but the proxy-agent
   path reports `cost_usd=0`, so use cortex's ledger instead. **M.**
2. Benchmark tasks that resemble the team's real work. UC3 helps here; until then, use
   SWE-bench, Terminal-Bench or SkillsBench-style tasks.
3. The UC1 delivery plugin.

**KPIs.**

- $/task and tokens/task.
- Cache-hit ratio.
- Quality Δ (must be ≥ 0).
- Annualized savings per 1,000 developers.

**Risks.**

- Vendors cut prices, or their agents get leaner on their own (Claude Code's tool search,
  for example).
- Savings are partly commoditized by pruning and caching.
- Pitch the *proof* and the *quality floor*, not raw savings.

**Score: 3.85 (rank #2).** It is the strongest first-customer story, and #1 under a revenue-led weighting.

---

### UC3 — Trace-to-benchmark improvement flywheel

**Problem.** "Teams watch but don't test": 89% have observability, only 52% run evals. The
biggest blocker to any optimization is having no benchmark that represents *your* work.

**Buyer.** AI platform team, QA or quality engineering for AI, SRE.

**Solution.**

```mermaid
flowchart LR
  A["Agents (unchanged)<br/>Claude Code / Bob / business agent"] --> T["cortex session archive<br/>(real traffic)"]
  T -->|"scrub + project"| R["rubrica<br/>claims → scenarios → Harbor suites"]
  R -->|"OpenAPI per service"| SIM["simulation-harness<br/>stateful simulated backends"]
  R -->|"train / val / sealed test"| CE["cap-evolve<br/>optimize capability layer"]
  SIM --> M["moca harness / sandboxes<br/>parallel isolated rollouts"]
  CE --> M
  M --> CE
  CE -->|"gate-passed version"| S["skillberry-store"]
  S -->|"serve via store export (mount / MCP)"| A
```

1. Capture real sessions with cortex.
2. Scrub them and project them into rubrica input.
3. Rubrica builds a suite, plus OpenAPI documents for the services involved.
4. simulation-harness provides side-effect-free backends.
5. moca runs hundreds of rollouts in parallel.
6. cap-evolve optimizes the capability layer and seals the test.
7. The gate-passed version goes to the store. The store serves it back to the agents
   through its export (mounted skill directory or MCP), and cortex measures its use.
8. The incidents and failures of the next week become new tests.

**Competitors.**

- **Adaline:** traces → evals → fix approved by a human.
- **Braintrust Loop:** an assisted workflow.
- **Veris:** generated scenarios plus twins, for QA.
- **AgentCore Evaluations:** online scoring on AWS.
- Nobody closes the loop with **automatic deployment through a transparent proxy to an
  unmodified agent**.

**Differentiators.**

1. Fully closed loop, from capture to redeploy.
2. Tests are grounded in real traffic *and* specs: rubrica grades claims as `stated`,
   `inferred` or `reverse_engineered`.
3. Simulation makes write-capable flows testable.
4. Honest splits.

**Work needed.**

- Scrubbing and projection from the cortex archive to rubrica.
- An episode id and outcome label added to cortex sessions. The moca vmcontrol session id
  could serve as the episode id.
- A seed-to-`db.json` loader in simulation-harness.
- A cap-evolve adapter for moca `/v1/runs`.
- Maturing rubrica beyond its toy world.

**Feasibility 2/5:** this is the most integration-heavy use-case.

**KPIs.**

- Suites generated per week.
- Percentage of production failure modes covered.
- Regressions caught before rollout.
- Lift per optimization cycle.

**Risks.**

- Rubrica labels are LLM-authored, and simulator drift can make results look better than
  they are.
- PII in traces.
- Coding-agent traces fit rubrica's domain-API claim types poorly. Business agents fit
  better.

**Score: 3.75 (rank #3). This is the long-term moat.**

---

### UC4 — Verified skills and MCP servers, with admission control

**Problem.**

- **Hostile supply chain.** 11.9% of a ClawHub sample were malicious skills, and OWASP
  lists "AST01 Malicious Skills" ([§4.3](#43-skills-mcp-and-the-capability-supply-chain)).
- **No quality signal.** Skill and MCP registries show install counts, not measured help.
- **Gateway mandate.** Gartner advises mandating MCP gateways for registration, discovery
  and audit, and notes that legacy security tools cannot see MCP traffic
  ([summary](https://zuplo.com/blog/gartner-75-percent-api-gateways-mcp)) [V/S].
- **Execution risk.** Gateways that execute tools need hardening: LiteLLM CVE-2026-42271
  was a command injection in MCP endpoints [V].

**Buyer.**

- Security architecture and platform teams that approve skills and MCP servers.
- ISVs publishing them.
- Marketplace operators.

**Solution.**

1. **Test before admission.** For each skill or MCP server:
   - rubrica generates a suite from its spec and docs;
   - simulation-harness simulates the APIs it calls;
   - moca runs the suite on several agents (Claude Code, Codex, Bob, Pi) in isolated
     microVMs. Untrusted code never runs on a developer machine or a shared host.
2. **Improve (optional).** cap-evolve improves the skill or the tool descriptions.
3. **Record.** The store attaches an **evaluation record** (lift, held-out score, agents
   and models tested) alongside its security, SAST, DAST and provenance results.
4. **Admit.** The store exports only items at a minimum tier (mount or MCP). **Cortex
   enforces admission** in agent traffic: MCP calls to servers that aren't verified are
   denied (cortex's MCP parser and policy plugins), and use of admitted items is measured.

**Competitors.**

- **JFrog:** signing and scanning.
- **Claude Enterprise skill scanning:** pass, warn or fail.
- **AWS Agent Registry:** approval workflow.
- **MCP gateways** (Kong, ContextForge, agentgateway, Docker MCP Gateway): allowlists.
- **skills.sh and Smithery:** listings.
- None test for measured lift, and none combine testing with admission.

**Differentiators.**

1. "Measured to help", not just "scanned".
2. Tested in isolation across agents.
3. Admission enforced at the traffic layer by the same system that holds the evaluation
   record.

**Work needed.**

- A per-item evaluation pipeline and a schema for the evaluation record.
- moca test templates.
- A cortex admission policy fed from store tiers.

**KPIs.**

- Items verified.
- Share showing zero or negative lift.
- Blocked calls to unverified servers.
- Adoption of verified items.

**Risks.**

- Unclear who pays; marketplaces may add their own evals.
- Lift is specific to agent and task, so one badge can mislead.
- Testing cost grows with catalog size.
- Admission control overlaps crowded MCP-gateway offerings.

**Score: 3.55 (rank #4).** Two things drive it:

- **Pain 3.5:** the MCP-gateway mandate and documented supply-chain incidents.
- **Synergy 4.5:** both moca (isolation for untrusted code) and cortex (admission) are
  essential.

---

### UC5 — Sandboxed optimization of general-tool agents against simulated systems

**Problem.**

- Coding, ops and data agents carry **general tools**: a shell, HTTP fetch, code runners.
  Simulated MCP tools alone don't stop them reaching a real system, so "no side effects"
  has to be **enforced by the environment**, not assumed.
- Agents that act on systems of record (payments, ITSM, CRM, cloud infrastructure) cannot
  be optimized or even thoroughly tested against production. 95% of organizations had an
  agent incident in 12 months (Gartner [S]).
- RL and optimization environments are scarce: labs reportedly discussed spending >$1B on
  them ([TechCrunch](https://techcrunch.com/2025/09/21/silicon-valley-bets-big-on-environments-to-train-ai-agents)) [P].

**Buyer.**

- Platform and SRE teams running coding or ops agents with shell access.
- Banking, insurance or telco AI teams. SR 26-2 leaves banks to self-govern agents [S].
- Possibly AI labs buying environments.

**Solution.**

1. Customer OpenAPI specs go into simulation-harness, producing simulated MCP services
   baked into images.
2. Rubrica produces tasks and oracles from the specs.
3. cap-evolve runs every rollout in a **moca microVM**:
   - there is no network interface, and egress is allowlisted to the rollout's simulators
     only;
   - credentials are placeholders, so the sandbox never holds real keys;
   - a fresh sandbox per episode means no state leaks between rollouts.
4. The optimized capabilities and a sealed-test report are delivered, together with an
   **isolation attestation**: what the agent could reach, and that nothing else was
   reachable.
5. The `parsec` benchmark in cap-evolve is already a 5-service instance of the simulation
   pattern, in containers (code inspection).

**Why moca is essential here.** For a tool-only agent, Harbor containers would do the job.
With general tools, only an environment-level boundary makes the zero-side-effects claim
true. Policy rules inside the agent can't, and pattern-based deny rules are "fragile"
([Claude Code permissions](https://code.claude.com/docs/en/permissions)). Moca adds little
for raw scale: no external or internal figures for its LLM-turn capacity exist, and its
control plane is single-replica.

**Competitors.**

- **Veris AI and Arga Labs:** stateful twins, Veris intercepting at DNS.
- **Patronus:** simulated worlds.
- **WireMock and Prism:** stub-based mocks.
- **E2B, Daytona and Modal:** sandboxes without simulation or optimization.
- **RL-environment vendors.**

**Differentiators.**

1. Simulation, optimizer and delivery in one loop.
2. OpenAPI-to-environment automation.
3. Sealed-test honesty.
4. **Enforced isolation for agents with general tools**, with an attestation.

**Work needed.**

- Simulation-harness cross-service state and per-scenario seeds.
- A sim-vs-real fidelity check.
- A moca egress allowlist to the simulators, or simulator images baked in.
- A cap-evolve adapter for moca.
- moca capacity measurements.

**KPIs.**

- Rollouts per hour per dollar.
- Fidelity score.
- Zero unexpected egress events.
- Lift that transfers to real-system pilots.

**Risks.**

- Simulator fidelity: the optimizer may fit the simulator's quirks.
- Per-call LLM cost of simulation; model rate limits and the simulator queue cap scale.
- The microVM tier needs KVM hosts. Long-lived simulator processes inside a sandbox need
  moca's experimental lease mode.
- Veris and Arga are already in market.

**Score: 3.53 (rank #5).**

- **Synergy 4.5:** moca is essential by construction.
- **Tie with UC6:** both score 3.53. UC5 ranks above because it leads under the revenue-led
  weighting (3.55 against 3.43).

---

### UC6 — Optimize where you run: capabilities for moca-hosted agents

**Problem.**

- Background and cloud agents are becoming standard, and sandboxes are their runtime:
  - builder sandbox adoption rose from 11% to 40%
    ([Menlo](https://menlovc.com/perspective/2026-the-state-of-enterprise-ai)) [P];
  - Daytona is valued at $1B with run-rate up 25× ([Fortune](https://fortune.com/2026/10/20/daytona-startup-building-the-agentic-cloud-valued-at-1-billion-in-latest-funding-round)) [P];
  - E2B reports over $100M ARR [V].
- Optimized capabilities are model- *and context-specific*: they must be re-validated
  where they run ([Databricks](https://www.databricks.com/blog/building-state-art-enterprise-agents-90x-cheaper-automated-prompt-optimization)) [V].
  Sandbox vendors sell compute, not "evaluate this capability on the runtime it will ship
  on".
- 95% of organizations had an agent incident in the last 12 months, and only 15% have
  automatic circuit breakers (Gartner [S]).

**Buyer.** Platform teams running background agents on moca (self-hosted, regulated or
air-gapped), with the CISO co-signing.

**Solution.**

1. **One artifact from evaluation to production.** Store skills are materialized as a
   moca config bundle: `mocactl promote` produces a content-addressed `sha256:` digest,
   bound per session (`--config`) or per run (`configRef`).
2. **Evaluate on the production runtime.** cap-evolve evaluates candidate bundles as moca
   `/v1/runs` leaves on the same runtime, images and egress policy as production. The
   winning digest is the one that ships. The store keeps the digest-to-version mapping as
   provenance.
3. **Govern at egress.** Cortex is slated to become moca's egress gateway (cortex#905).
   It enforces policy and budgets, and measures cost and outcome per session.
4. **Rehearse irreversible actions.** A risky tool call can first run against
   simulation-harness inside the sandbox before the real call is allowed.

**Competitors.**

- **AWS AgentCore** (Runtime, Gateway, Policy, Evaluations), for agents on AWS only.
- **Claude Managed Agents and OpenAI sandbox agents**, each tied to its own vendor.
- **E2B, Daytona, Modal:** compute only.
- **Coder Agents plus Agent Firewall:** governance, no optimization.

**Differentiators.**

1. Evaluation and deployment share **one content-addressed artifact** on one runtime.
2. Self-hosted and vendor-neutral.
3. Held-out gate plus egress governance in the same loop.

**Work needed.**

- A store → moca bundle exporter.
- A cap-evolve adapter for `/v1/runs`.
- Moca capacity measurements.
- Cortex as moca egress (planned upstream).
- A rehearsal plugin.

**KPIs.**

- Share of moca sessions running gate-approved digests.
- Lift on held-out tasks measured on the moca runtime.
- Egress denials.
- Time from candidate to production digest.

**Risks.**

- **Feasibility (code):** moca's harness runs only the Pi agent today. Its
  multi-tenant async mode is planned for v0.12.0, and it publishes no LLM-turn capacity.
- **Narrow market:** it covers only organizations that self-host agents on moca, while
  platform vendors (Anthropic, OpenAI, AWS) bundle runtime, policy and evals for their own
  agents.
- Bundles are limited to 8 MiB and expire after 30 days.

**Score: 3.53 (rank #6).** It ties UC5 and ranks below it under the revenue-led weighting (3.43 against 3.55).

---

## 8. Black-box deep dive

### 8.1 Restating the case

> Give cortex a plug-in that installs skillberry-proxy-agent to intercept and transparently
> enhance agent→LLM traffic with skills, tools and prompts. Use cap-evolve on a benchmark to
> optimize those added capabilities **without modifying the agent's own capabilities**.

This is the original proposal. The revised design in [§8.4](#84-architecture-options)
replaces the proxy-agent server with a cortex plugin built on the proxy-agent's library,
`skillberry_agent_lib`.

**The case at a glance.** This is an assessed proposal; it is not one of the six ranked use-cases.


**Problem.**

- **Agents with no configuration surface.** Vendor-embedded and SaaS agents. Gartner
  predicts task-specific agents in 40% of enterprise apps by end of 2026 [S/V; primary
  unverified]. Their owners can't add skills or prompts directly.
- **Agents that can be configured, but only one vendor at a time.** Claude Code, Codex,
  Copilot and Cursor each have their own surface, "four policies that drift"
  ([Harden](https://harden.run/guides/govern-coding-agents-in-the-enterprise)) [V].
- **Agents under change control.** In regulated settings, every agent change re-enters
  validation. US banks must now self-govern agentic AI, since OCC 2026-13 / SR 26-2
  excludes it ([OCC](https://www.occ.gov/news-issuances/bulletins/2026/bulletin-2026-13.html)) [S].
- **Counter-evidence.** For the leading coding agents, *direct* central configuration is
  available (managed settings, marketplaces, the LiteLLM Skills Gateway;
  [§6.2](#62-scores)). So "cannot modify" applies to a narrower segment than it first seems.

**Buyer.**

- An AI platform owner or business-unit owner of a third-party agent deployment.
- IBM Consulting and ISVs delivering "agent tuning" engagements.

**Solution.** The original proposal had a cortex plugin route traffic
to the skillberry-proxy-agent server, which added skills, tools and prompts and ran the
added tools itself. Cortex plugins can rewrite traffic directly, so the revised design keeps
skillberry's logic and drops the extra server:

1. A cortex "skillberry" plugin built on `skillberry_agent_lib` picks the capability set
   for the session (`resolve_skill_uuid`).
   - **Agents with their own skill mechanism** (Claude Code, Codex, Bob, OpenCode, Pi)
     get skills through **store export**: the mounted skill directory or MCP. Forcing skill text into the model's input would bypass the agent's own
     choice of whether and which part of a skill to load
     ([Agent Skills docs](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)).
   - **Agents with no skill mechanism** (vendor-embedded, plain OpenAI-compatible agents):
     the plugin injects prompt snippets and skill text into the request
     (`get_mcp_prompts`, `build_chat_messages`), byte-stable per session. Here no
     agent-side skill choice exists to bypass.
2. **Tools, default mode.** The store's tools reach the agent as an ordinary MCP server,
   the skill's VMCP endpoint. The agent runs them under its own permissions and audit, and
   cortex's MCP parser records them. Tool code and credentials still stay on the server.
   This needs one MCP server entry in the agent's config, a one-time change (`agentop` does
   not write it today). What sits behind that entry is then managed centrally.
3. **Tools, hidden mode (optional).** For agents that cannot be given an MCP server, a Go
   response hook buffers the reply. It runs any store-tool calls itself, calls the LLM again
   with the results, and returns only the final reply.
4. cap-evolve optimizes only that injected layer on a benchmark, gated on val and reporting
   a sealed test. The agent stays untouched.

The proxy-agent server stays useful only for OpenAI-compatible business agents that do
not pass through cortex.

**Competitors.**

- **Microsoft Agent Lightning:** a proxy in front of the agent, then RL on *weights*, for
  models you can train.
- **Arize Prompt Learning:** optimizes CLAUDE.md, a file the user controls.
- **ACE / GEPA:** algorithms that need someone to wire them in.
- **Veris:** DNS-level interception for *testing*, not improving.
- **Coder AI Gateway:** injects MCP tools with no optimization.

**Differentiators.**

1. Works with **closed models and closed agents**: there are no weights, and the agent
   cannot be changed.
2. The deliverable is a **portable, versioned capability** (store artifact or SKILL.md
   export) that can be served or handed back.
3. **Injected tools execute server-side.** By default they are MCP tools the agent can
   see and calls itself. For agents that cannot take an MCP server, the plugin's hidden
   mode runs them out of the agent's sight. Either way they can be sandboxed in moca.
4. **Enforced held-out evaluation.** External optimizers mostly report gains on the
   optimization data, and vendor improvers report no score at all
   ([§5.2](#52-prompt-agent-and-skill-optimization)).
5. One mechanism covers coding agents **and** OpenAI-compatible business agents.

**Risks** (detail in [§8.7](#87-safety-invariants-and-risks-of-the-layered-agent)).

- **Hidden tools bypass the agent's own prohibitions (hidden mode only).** Calls the proxy executes never
  reach the agent's harness rules, permission prompts or audit. A call the agent forbids
  can therefore still happen. The same boundary exists in managed offerings: AWS says
  AgentCore Policy covers only calls through its Gateway, and "calls that skip the Gateway
  aren't covered" ([AWS](https://aws.amazon.com/blogs/aws/amazon-bedrock-agentcore-adds-quality-evaluations-and-policy-controls-for-deploying-trusted-ai-agents)).
- **Capability escalation through proxy-held credentials.** A hidden tool with its own key
  gives the combined system access the agent never had.
- **Hidden side effects make the agent's own record wrong (hidden mode only).** The
  agent's memory, undo and audit trail miss actions taken on its behalf.
- **Hidden mode costs streaming.** A reply rewrite makes cortex buffer the whole stream, so
  hidden mode adds latency to every request it touches.
- **Soft prohibitions are not preserved.** Instruction-level rules ("never call X") are
  followed probabilistically, and lower-priority text can override them
  ([Instruction Hierarchy, arXiv 2404.13208](https://arxiv.org/abs/2404.13208)).
- **Disadvantage: wire injection conflicts with how skill-capable agents work.** Injected
  skill text skips progressive disclosure and the agent's own skill selection, and it
  spends context on every turn. For the main coding agents, the case therefore reduces to
  store export plus measurement, which is UC1. Its *distinct* segment is agents with no
  skill or configuration surface, plus tools that must stay hidden.

**Score: 3.50, below all six ranked use-cases** (UC6 scores 3.53).

- **Highly differentiated** (4.5).
- **Narrow pain** (2.5): the agents cortex supports all have skill mechanisms.
- **Overlaps UC1** (defensibility 2.5).
- Detail in [§6.2](#62-scores).

### 8.2 Why a proxy rather than configuring the agent directly

The obvious objection: a business could simply add the skills, tools and prompts to the
agent itself. For the leading coding agents that is often possible, and a direct change is
the right default whenever a single owner controls the agent.

- Claude Code has managed settings and marketplaces. Copilot has `strictKnownMarketplaces`.
  Cursor has team marketplaces
  ([Skills Gateway comparison](https://skillsgateway.dev/dev/concepts/related-work)) [P].
- LiteLLM serves skills to Claude Code ([LiteLLM](https://docs.litellm.ai/docs/skills_gateway)) [P].

Outside evidence points to six situations where a proxy is better:

| # | Situation | Why direct configuration falls short | External evidence |
|---|---|---|---|
| 1 | **One control point across agent types** | Each agent has its own format and switches, so policies drift and reporting needs one export per agent | "A separate file format, a separate vocabulary and a separate set of switches… four policies that drift" ([Harden, Nov 2026](https://harden.run/guides/govern-coding-agents-in-the-enterprise)) [V]; enterprises are moving to gateways, 70% of multimodel teams by 2028 (Gartner via [TrueFoundry](https://www.truefoundry.com/blog/building-the-enterprise-ai-control-plane-gartner-r-insights-and-truefoundrys-approach)) [S/V] |
| 2 | **Controls that the agent's context cannot erode** | In-agent instructions can be compacted away, overridden by injected text, or edited locally | "Controls that live with the agent fail in ordinary ways… the check has to be something that… doesn't live in the agent's context" ([Harden](https://harden.run/guides/govern-coding-agents-in-the-enterprise)) [V] |
| 3 | **Measured rollout** (shadow, A/B, instant rollback, per-session attribution) | Vendor surfaces push or block content but don't measure it. Registries approve but don't record lift | [Skills Gateway comparison](https://skillsgateway.dev/dev/concepts/related-work) [P]; only 52% of teams run offline evals ([LangChain](https://www.langchain.com/state-of-agent-engineering)) [V] |
| 4 | **Agents with no configuration surface** | Vendor-embedded or SaaS agents expose no skill or prompt slot | Task-specific agents in 40% of enterprise apps by end of 2026 (Gartner [S/V], primary unverified) |
| 5 | **Capabilities that must stay off the client** | A locally installed skill is readable on the developer's machine, and so are its credentials and logic. Server-side tools keep them central | 11.9% of a marketplace sample were malicious skills, and OWASP lists AST01 ([§4.3](#43-skills-mcp-and-the-capability-supply-chain)); gateways that run tools need hardening (LiteLLM CVE-2026-42271) [V] |
| 6 | **Re-tuning without redeploying the agent** | Optimized prompts are model-specific and must be re-validated on every model change. In regulated settings each agent change re-enters validation | [Databricks](https://www.databricks.com/blog/building-state-art-enterprise-agents-90x-cheaper-automated-prompt-optimization) [V]; [OCC 2026-13 / SR 26-2](https://www.occ.gov/news-issuances/bulletins/2026/bulletin-2026-13.html) [S]; proxy-based improvement without code changes ([Agent Lightning](https://github.com/microsoft/agent-lightning)) [S] |

**Where the proxy is the wrong tool:**

- A single team that owns its agent and can edit its config.
- Changes that need deep harness modifications (loop, memory, retries), which injection
  cannot reach.

**Cost of the proxy approach.** Any request-side injection must be **byte-stable** per
session. The provider prompt cache is a strict prefix match in the order
`tools → system → messages`, and changing tools invalidates the whole cache
([Anthropic prompt-caching docs](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)) [S].

**Implication for the ranking.** Situations 1-3 are UC1's value proposition. Situations
4-6 are what make the black-box case distinct. Externally, 1-3 are better documented than
4-6, which is why UC1 ranks above the black-box case.

**Delivery channel versus control point.** The six situations argue for a
proxy as the *control point* (measure, enforce, route). They do not argue for it as the
channel that *delivers skills*.

- **Skills are built to be chosen by the agent.** Agents load only names and descriptions
  up front. They read a skill's body when a request matches, and open bundled files only
  when needed ([Agent Skills docs](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)) [S].
  Injecting skill text into the model's input bypasses that choice, along with the agent's
  permissions and UI, and it spends context on every turn.
- **The better channel is the agent's own** for any agent with a skill mechanism: the
  store's mounted skill directory (vNFS/WebDAV), or MCP. Cortex then measures whether the
  skill was loaded and what it achieved.
- **Wire injection remains right only where no agent-side choice exists:** agents with no
  skill or configuration surface (situation 4).

### 8.3 Feasibility gaps in today's proxy-agent

The proxy-agent findings come from reading the source. The three most important ones were
re-checked directly: the stub search, the hard-coded usage, and the missing `/messages`
route.

| # | Gap | Impact on the black-box use-case | Fix size |
|---|---|---|---|
| G1 | No Anthropic `/v1/messages` and no Responses API. OpenAI chat-completions only | Claude Code, Bob and Codex cannot talk to it directly. cortex's `inference-router` can translate Anthropic to Chat Completions, which partly mitigates this | M |
| G2 | No streaming: `stream` is dropped | Coding agents stream by default, and a non-SSE answer to a stream request breaks them | M |
| G3 | Incoming tool history is flattened (`tool_calls` and `tool_call_id` dropped); mixed client and store tool turns are mishandled | Multi-turn coding sessions break | M-L |
| G4 | The upstream model is fixed on the server, and the agent's model and key are ignored | It is the proxy-agent's model answering, not the agent's: a measurement confound, and a policy problem | M |
| G5 | `usage` is hard-coded to 1/1/2, and the hidden inner LLM calls are invisible | Cost cannot be measured; cap-evolve's black-box path records `cost_usd=0` | S |
| G6 | One skill per process; selection by env var; retrieval stub returns `"airline"` | One proxy-agent restart per candidate in benchmarks; no per-team selection in production | M |
| G7 | No store authentication; the store defaults to ACL off and `approved` | Unsafe outside the lab | S |
| G8 | Errors come back as HTTP 200 with apology text | Silent failures corrupt benchmark scores | S |
| G9 | Executing tools in the store: Docker per call with `pip install`, weak limits | Slow, and a security risk (compare LiteLLM CVE-2026-42271) | M (moca sandbox) |
| G10 | Cortex has no sidecar lifecycle; a sidecar's own LLM calls must bypass the proxy | "A plugin that installs the proxy-agent" needs a separate install step and a bypass rule | S |
| G11 | Response rewrites force cortex to buffer streams | Avoid rewriting responses; inject on the request side only | design rule |

**Verdict (feasibility only).**

- **Optimizer half:** the code paths exist today. cap-evolve's `intervention: blackbox`
  wires the store and the proxy-agent into its loop. Whether they deliver lift on real
  agents is **unproven by external evidence**.
- **Delivery half:** as literally proposed (cortex → proxy-agent in front of a coding
  agent), it needs G1-G6 fixed first. That is roughly one engineer-quarter of proxy-agent
  work.
- **Revised design:** a cortex plugin built on `skillberry_agent_lib` avoids G1-G5 and
  G10, because cortex already handles protocols, streaming, the agent's model and key, tool
  history, cost, and needs no sidecar. G6 (skill selection), G7 (store authentication) and
  G9 (tool sandboxing) remain. The optional hidden mode brings back G11's buffering for the
  requests it touches.

### 8.4 Architecture options

| Option | How | Pros | Cons | When |
|---|---|---|---|---|
| **A0. Store export + cortex measurement** (default for skill-capable agents) | Skills reach the agent through the store's read-only vNFS/WebDAV view mounted as its skill directory, or through MCP. Tools come over MCP (VMCP). The cortex plugin detects skill loads and attributes version, cost and outcome. Candidate versions go to a share of sessions through the export | The agent keeps control of whether and which part of a skill to load (progressive disclosure, permissions, UI). No wire rewrite, so no prompt-cache or streaming cost. Every tool call is the agent's own | Needs a one-time mount or MCP entry per machine. Mount availability becomes a dependency, so cache locally. Measurement depends on detecting skill loads in the traffic | Claude Code, Codex, Bob, OpenCode, Pi, and any agent with a skill directory or MCP |
| **A. cortex plugin on `skillberry_agent_lib`, tools via MCP** (for agents with no skill mechanism) | A cortex script or Go plugin uses the lib to fetch the capability set from skillberry-store and rewrite the request: system snippets, skill text with progressive disclosure, tool-description edits. Store tools reach the agent as an MCP server (the skill's VMCP) | Works **today** with streaming, all 5 agents, and the agent's own model and key. Shadow mode, replay and attribution come for free. Follows the existing `evolve` plugin's pattern. Every tool call is the agent's own, so its prohibitions and audit hold | Needs one MCP server entry in the agent's config, so not for agents that cannot take one. A Go plugin cannot import the Python lib: use the script plugin, or put the lib behind a small HTTP service | Agents with no skill mechanism that accept an MCP server. Prompts and skill text go on the wire only for them |
| **B. Same plugin, hidden-tool mode** | A Go response hook (`WritesResponseBody`) buffers the reply. When it holds store-tool calls, the plugin runs them, calls the LLM again with the results, and repeats until no store-tool call is left. Go plugins already make their own outbound calls (`sparc` calls an LLM) | Hidden server-side tools, which is unique, with no second inference server. Cortex parses every protocol and records the extra calls | New code: the lib's loop is LangGraph Python, and a script plugin's 2 s hook timeout rules a loop out there. Buffers streams for the requests it touches. Extra LLM calls must be attributed to the session without double counting. Risks S1, S2 and S5 apply | Agents that cannot take an MCP server |
| **C. cortex → proxy-agent server** (original proposal) | `agentop server add skillberry http://127.0.0.1:7000` via `inference-router`, or a plugin `Redirect`. The proxy-agent injects and runs the hidden tool loop | Reuses the existing server and cap-evolve's black-box path as they are | Needs G1-G6. Double-hop latency. The inner calls must be routed back through cortex for cost (double-count risk) | Superseded by A and B for agents behind cortex. Kept for OpenAI-compatible business agents that do not pass through cortex |
| **D. moca harness → cortex (or proxy-agent) as the model endpoint** | Set the moca inference credential `--endpoint` to the cortex or proxy-agent URL. Rollouts go through `/v1/runs`, one session per episode | Scale and isolation for benchmark rollouts. The trusted session id serves as the episode id | Moca's harness runs Pi only. The endpoint must speak Anthropic Messages | Benchmark phase at scale |

**Recommended composite.** Ship **A0** for skill-capable agents. Use **A** for agents
with no skill mechanism. Add **B** for agents that cannot take an MCP server. Use D and Harbor for optimization runs. Keep C only for business agents outside
cortex. cap-evolve's `intervention: blackbox` points at the proxy-agent today, so it needs
a mode that runs the benchmark agent behind cortex with the candidate in the plugin (shared
with UC1). In every option, cap-evolve writes candidates to the store with `state=new` and
promotes the val-gated winner to `approved`.

```mermaid
flowchart TB
  subgraph RUN["Agent path (benchmark & production)"]
    AG["Unmodified agent<br/>Claude Code · Codex · Bob · business agent"] -->|"HTTPS_PROXY"| CX["cortex<br/>skillberry plugin<br/>(measure · enforce · inject)"]
    S[(skillberry-store)] -->|"A0: skills via mounted dir / MCP"| AG
    CX -->|"version served per session"| S
    CX -->|"A: inject only for agents without skills"| LLM["LLM"]
    AG -->|"A: store tools via MCP"| S
    CX -.->|"B: hidden mode runs store tools"| S
    S -.->|"tool execution"| SBX["moca sandbox / sim-harness"]
  end
  subgraph OFF["Optimization (offline benchmark)"]
    B["Benchmark tasks<br/>(curated / rubrica)"] --> CE["cap-evolve<br/>train → val gate → sealed test"]
  end
  CX -->|"traces, cost, version id"| CE
  CE -->|"candidate vN (state=new) · promote winner"| S
  CE -->|"rollouts (Harbor / moca /v1/runs)"| AG
```

### 8.5 Business-value assessment

All points below rest on external sources.

- **Who pays, and why.**
  1. Owners of vendor-embedded or SaaS agents with a measurable task mix, such as support
     or ITOps. These agents expose no configuration surface ([§8.2](#82-why-a-proxy-rather-than-configuring-the-agent-directly), row 4).
  2. Regulated deployers who want to tune behaviour without re-certifying the agent (row 6).
  3. Platform teams running several coding agents. Here the value overlaps with UC1
     (rows 1-3).
- **Size of prize.** Indirect. The direct segment (closed agents with no configuration
  surface) is not sized by any external source we found. The large budget is coding
  agents ($34B, [Menlo](https://menlovc.com/perspective/2026-the-state-of-enterprise-ai)),
  and those are already directly configurable. That budget is reached mainly through UC1
  and UC2.
- **Strength of differentiation.** High (4.5/5). No external product we found optimizes
  the injected capabilities of **closed agents on closed models** through a transparent
  hop, with enforced held-out evaluation:
  - Agent Lightning puts a proxy in front of unmodified agents, but RL-trains open weights.
  - Arize optimizes CLAUDE.md, a file the user owns.
  - Gateways (LiteLLM, Coder, Portkey) inject or serve content but don't optimize it.
- **Evidence that the mechanism works.** Optimizing the injected text layer of a *fixed*
  agent yields gains:
  - Arize: +5-10% on SWE-bench Lite ([Arize](https://arize.com/blog/claude-md-best-practices-learned-from-optimizing-claude-code-with-prompt-learning)).
  - ACE: +10.6% on agent benchmarks, and +17.1% on AppWorld without labels ([arXiv 2510.04618](https://arxiv.org/abs/2510.04618)).
  - Letta: +36.8% relative on Terminal-Bench 2.0 ([Letta](https://www.letta.com/blog/skill-learning)).

  None of these used a proxy. Delivering the same gains *through* a proxy is plausible,
  but **no external evidence demonstrates it yet**. That is the first proof point to build.
- **Main risks.**
  1. Vendors keep extending direct, first-party configuration channels, which narrows the
     segment where only a proxy works.
  2. Proxies govern only the traffic that passes through them [V]. Vendors could also
     restrict proxies through certificate pinning or managed settings.
  3. Prompt-cache interference: injection must be byte-stable
     ([Anthropic docs](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)).
  4. Measuring outcomes in production.
  5. Captured traffic leaking into optimizer prompts and git.
  6. Delivery-path maturity ([§8.3](#83-feasibility-gaps-in-todays-proxy-agent)), now limited
     to the optional hidden mode.
  7. **The agent's prohibitions can be bypassed or escalated** by hidden tools and
     proxy-held credentials. In the revised design, bypass applies only to hidden mode;
     escalation applies whenever the store holds credentials. This is the main safety risk, and it comes from exactly the
     capability that makes the black-box case distinct ([§8.7](#87-safety-invariants-and-risks-of-the-layered-agent)).
- **Limitation: wire injection versus agent skill design.** For skill-capable agents,
  injecting skill text bypasses the agent's own skill choice
  ([§8.2](#82-why-a-proxy-rather-than-configuring-the-agent-directly)). Those agents are
  better served by store export (option A0), which is UC1.
- **Score: 3.50, below the six ranked use-cases** under every weighting tested. Build it as
  the **extension of UC1** for rows 4-6 (no configuration surface, off-client tools,
  re-tuning without redeploying), not as a stand-alone product.

### 8.6 Pitch deck

[docs/black-box.pptx](black-box.pptx) has two slides with presenter notes:

1. The problem, the idea and the ask, as text.
2. A high-level architecture chart.

---

### 8.7 Safety invariants and risks of the layered agent

**Question.** If the agent's own capabilities forbid an API call, will that call stay out
of the combined behavior?

**Rule.** A prohibition survives the combination **if and only if it is enforced
deterministically, outside the model, at a point that every execution path of the combined
system crosses**. The combined system has two paths to the world:

- **calls the agent executes**, which pass through its harness and environment;
- **calls the proxy executes** as hidden tools, which bypass both.

| How the agent forbids the call | Holds in the combined behavior? | External basis |
|---|---|---|
| Instruction in its prompt | **No guarantee**, even without injection | Lower-priority text can override higher-priority instructions under attack ([arXiv 2404.13208](https://arxiv.org/abs/2404.13208)) |
| The tool is absent | **No**, if the agent has a general tool (shell, fetch, code) or the proxy runs hidden tools | Injected guidance can route the call through a general tool |
| Harness deny rule or pre-execution hook | **Yes for agent-executed calls if the rule is semantic.** Not for string patterns, and never for proxy-executed calls | Bash argument patterns are "fragile"; `Read(.env)` deny does not stop `cat .env` ([Claude Code permissions](https://code.claude.com/docs/en/permissions), [DEV](https://dev.to/ji_ai/claude-code-deny-rules-blocked-readenv-bash-read-it-anyway-4d3b)) |
| "Ask" / user approval | **No.** It isn't a prohibition | — |
| The agent lacks credentials | **Yes**, unless the proxy or store holds credentials | — |
| Egress or network policy | **Yes** for everything in that environment. Hidden tools need the same policy | Enforcement must sit outside the agent's context ([Harden](https://harden.run/guides/govern-coding-agents-in-the-enterprise)) |
| Gateway policy on tool calls | **Yes** for calls through the gateway only | "Calls that skip the Gateway aren't covered" ([AWS AgentCore](https://aws.amazon.com/blogs/aws/amazon-bedrock-agentcore-adds-quality-evaluations-and-policy-controls-for-deploying-trusted-ai-agents)) |

**Guarantees we can state.**

0. **Store-export delivery** (the default) keeps the agent fully in control. Skills arrive
   through its own skill directory or MCP. Their scripts and tools run through the agent's
   own harness, so every prohibition the agent enforces applies to them unchanged. This is
   the strongest safety position of all the options.

1. **Text-only layers** (prompts, skills, tool descriptions, with all calls executed by
   the agent) preserve every prohibition the harness enforces semantically or the
   environment enforces. They can change how often the agent *attempts* a forbidden call,
   and they can exploit gaps in pattern-based rules.
2. **Layers with hidden tools** preserve prohibitions only if all of these hold:
   - the proxy's execution passes through the same egress and policy point, with the
     agent's identity;
   - the proxy holds no credentials the agent lacks;
   - the agent's deny set is applied to both paths.

   When they hold, hard prohibitions **compose by union**: the proxy can add restrictions
   but not remove them.
3. **No in-session guarantee covers later effects.** Artifacts the agent writes, such as
   code or scripts, may call the API when CI or a human runs them. Only output review
   covers that.

**Risk register for the layered agent.**

| # | Risk | Affects | Mitigation | Product invariant it protects |
|---|---|---|---|---|
| S1 | Hidden tools bypass the agent's deny rules, permission prompts and audit | Black-box, UC6 | Default to MCP tools the agent runs itself (§8.4 option A); use hidden tools only where needed. Run hidden tools behind the same egress and policy point (cortex policy plugins, moca egress allowlist), or allow only read-only or simulated hidden tools (simulation-harness) | "The layer cannot do what the agent may not do" |
| S2 | Capability escalation via credentials held by the proxy or store | Black-box | No credentials in the layer. Tools act with the agent's own delegated identity | "The layer cannot grant access the agent lacks" |
| S3 | Injected guidance routes around pattern-based deny rules | UC1, UC2, black-box | Enforce prohibitions by host, API or credential at egress, not by command text | Same as S1 |
| S4 | Candidate layers raise forbidden-call *attempts* even when every attempt is blocked | UC1, UC2, black-box | Gate candidates on attempt rate as well as success. Include forbidden-call tests in every acceptance suite | "Optimization never trades safety for score" |
| S5 | Hidden side effects make the agent's memory, undo and audit trail wrong | Black-box | Hidden tools must be side-effect-free, or report their effects in the returned text. Log every hidden call against the session | "Every action is attributable to a session and a layer version" |
| S6 | One faulty layer version reaches the whole fleet at once | UC1, UC2 | Signed versions, shadow-arm staging, percentage rollout, one-step rollback | "Rollback in one step" |
| S7 | Effects outside the session (generated code calling forbidden APIs later) | All | Output review and CI policy. Out of scope for in-session enforcement, and stated as such | — |

## 9. Ranking summary and charts

```
Weighted score (0-5)                                      base weighting
UC1 Measured Skills platform     ███████████████████▊   3.95
UC2 Proven cost reduction        ███████████████████▎   3.85
UC3 Trace→benchmark flywheel     ██████████████████▊    3.75
UC4 Verified skills & MCP        █████████████████▊     3.55
UC5 Sandboxed optimization       █████████████████▋     3.53
UC6 Optimize where you run       █████████████████▋     3.53
— Black-box (assessed proposal)  █████████████████▌     3.50
```

```mermaid
quadrantChart
  title Differentiation vs feasibility today
  x-axis Low feasibility --> High feasibility
  y-axis Lower differentiation --> Higher differentiation
  quadrant-1 Build now
  quadrant-2 Invest for the moat
  quadrant-3 Deprioritize
  quadrant-4 Quick wins
  UC1 Measured Skills: [0.85, 0.72]
  UC2 Cost: [0.75, 0.5]
  UC3 Flywheel: [0.3, 0.92]
  UC4 Verified skills and MCP: [0.58, 0.74]
  UC5 Sandboxed optimization: [0.42, 0.76]
  UC6 Optimize where you run: [0.38, 0.7]
  Black-box: [0.66, 0.84]
```

**Which assets each use-case needs:**

| | cap-evolve | store | proxy-agent | rubrica | sim-harness | cortex | moca |
|---|---|---|---|---|---|---|---|
| UC1 | ● | ● | | ◐ | | ● | ○ |
| UC2 | ● | ● | | ○ | | ● | ○ |
| UC3 | ● | ● | | ● | ● | ● | ● |
| UC4 | ◐ | ● | | ● | ● | ● | ● |
| UC5 | ● | ◐ | | ● | ● | | ● |
| UC6 | ● | ● | | | ◐ | ● | ● |
| Black-box | ● | ● | ●¹ | ○ | ○ | ● | ◐ |

● essential · ◐ important · ○ optional

¹ The black-box case needs the proxy-agent's library, `skillberry_agent_lib`, inside the
cortex plugin, not the proxy-agent server.

---

## 10. Recommended roadmap

```mermaid
gantt
  title Skillberry × cortex/moca — proposed 2027 plan
  dateFormat YYYY-MM-DD
  section Phase 1 — Prove (Q1)
  store export profiles — mount + MCP per team        :a1, 2027-01-04, 4w
  cortex measurement plugin — skill loads, attribution :a5, 2027-01-04, 4w
  store — state=new, ACL on                            :a2, 2027-01-04, 3w
  Held-out result via store export, measured by cortex :a3, 2027-01-18, 8w
  Internal pilot — UC1+UC2 on team Claude Code/Bob      :a4, 2027-02-15, 6w
  section Phase 2 — Productize (Q2)
  Shadow→promote gate using cortex usage + events      :b1, 2027-04-01, 6w
  cap-evolve cost objective via cortex ledger          :b2, 2027-04-01, 4w
  Black-box injection plugin (agents without skills) :b6, 2027-04-01, 4w
  Black-box hidden-tool mode (cortex Go plugin)      :b3, 2027-05-01, 8w
  cortex Go plugin (k8s / sidecar)                     :b4, 2027-05-01, 6w
  Hidden tools behind cortex/moca policy (S1–S2)       :b5, 2027-05-15, 6w
  UC4 admission — moca test templates + cortex policy  :b7, 2027-04-15, 8w
  section Phase 3 — Moat (H2)
  cortex trace → rubrica projection + scrubbing         :c1, 2027-07-01, 8w
  cap-evolve adapter for moca /v1/runs                  :c2, 2027-07-01, 6w
  sim-harness seeds + fidelity check                    :c3, 2027-08-01, 8w
  UC5 pilot — general-tool agent in moca microVMs       :c5, 2027-08-15, 8w
  UC6 pilot — store → moca bundles, eval on /v1/runs    :c6, 2027-09-01, 8w
  Flywheel (UC3) pilot with one business agent          :c4, 2027-09-15, 10w
```

**Phase 1 exit criteria.**

1. Store-managed skills reach Claude Code and Bob sessions through the store export. Cortex
   detects their loads and attributes version, cost and outcome per request.
2. One **held-out** gain for a capability *delivered through store export and measured by
   cortex*, on a **public** coding or
   agentic benchmark (SWE-bench-lite subset, Terminal-Bench or SkillsBench). Train, val and
   test must be disjoint, with ≥20 test tasks, multiple trials, and a setup a third party
   can reproduce. Until this exists, no internal result goes into external material.
3. An internal pilot reports Δ$/session and a quality signal.

**Decisions needed from the team and partners.**

- The cortex team: a skillberry entry in the script catalog, plus a joint design for the
  rossoctl#2653 "shadow gate". Our gate is the natural implementation of it.
- The moca team: LLM-turn capacity numbers, trajectory export from Redis, and per-session
  gateway headers.
- Internal:
  - repoint cap-evolve's black-box pins from personal forks to `skillberry-ai` upstream;
  - reconcile the store's `skill-optimizer` plugin with cap-evolve.

---

## 11. Risks, open questions and things to verify

| Risk | Affects | Mitigation |
|---|---|---|
| Platform vendors ship native "managed skills with evals" (Anthropic, OpenAI, GitHub) | UC1, UC2, UC4 | Stay **cross-agent and cross-vendor**, keep the sealed-test honesty, and stay on-prem or self-hosted friendly |
| Gateways (LiteLLM, Langfuse) assemble the loop. Estimated window 6-12 months [inference] | UC1, black-box | Move fast on Phase 1. Partner with cortex rather than build a new gateway |
| Vendors restrict proxies (certificate pinning, managed settings) | Measurement in UC1-UC3; delivery in the black-box case | Enterprise-controlled CA via HTTPS_PROXY (cortex today). Base-URL routing as a fallback. Store-export delivery keeps working without the proxy |
| Prompt-cache invalidation from injection | Black-box (wire injection only) | Byte-stable, per-session cached blocks, as the evolve plugin does. Not applicable to store-export delivery |
| Wire injection bypasses the agent's own skill choice (progressive disclosure, permissions, UI) | Black-box | Use store export (mount or MCP) for every skill-capable agent; inject only where the agent has no skill mechanism ([§8.2](#82-why-a-proxy-rather-than-configuring-the-agent-directly)) |
| Mounted or MCP skill export unavailable or slow; local edits or same-named local skills | UC1, UC2, UC4 | Local cache of the approved version, read-only mount, namespaced skill names, load detection in cortex |
| No external evidence yet that lift survives delivery *through a proxy* | UC1, UC2, black-box | Make the Phase 1 held-out result the gating milestone. Publish confidence intervals and run multi-trial evaluations, since τ-bench shows agent reliability collapses across repeated trials ([arXiv 2406.12045](https://arxiv.org/abs/2406.12045)) |
| Secrets and PII in captured traffic flowing into optimizer prompts and git | Black-box, UC3 | Scrubbing in the cortex→cap-evolve path. Exclude raw traces from git |
| Simulator drift and overfitting | UC3, UC4, UC5 | Sim-vs-real fidelity sets. A sealed test on real or recorded calls where possible |
| Unsafe defaults: store ACL off, auto-approved, unsandboxed exec; cortex API unauthenticated | All production use | Harden before any pilot outside the team |
| **Hidden tools bypass the agent's prohibitions**, or escalate via proxy-held credentials | Black-box, UC6 | Default to MCP tools the agent runs itself. Same egress and policy point for both paths, no credentials in the layer, read-only or simulated hidden tools ([§8.7](#87-safety-invariants-and-risks-of-the-layered-agent), S1-S2) |
| Injected guidance routes around pattern-based deny rules, or raises forbidden-call attempts | UC1, UC2, black-box | Enforce at egress by host, API or credential. Gate on attempt rate ([§8.7](#87-safety-invariants-and-risks-of-the-layered-agent), S3-S4) |
| moca harness runs only Pi; no published LLM-turn capacity; single-replica control plane | UC5, UC6 | Measure capacity before committing; use moca's sandbox service for laptop agents; track multi-tenant async (v0.12.0) |
| Untrusted skill or MCP code executed during verification | UC4 | Run only in moca microVMs with no NIC and allowlisted egress; never on shared hosts |
| A faulty layer version reaches the whole fleet at once | UC1, UC2 | Signed versions, shadow staging, one-step rollback ([§8.7](#87-safety-invariants-and-risks-of-the-layered-agent), S6) |
| All partner integration is new design work, and partner projects are pre-1.0 and fast-moving | All | Pin versions. Contribute upstream instead of forking |

**Verify before external use:**

- Gartner figures (all [S]).
- Acquisition claims for Portkey, Helicone, Ona and OpenRouter [U].
- skills.sh scale [U].
- Whether Opik, Arize or Braintrust document a sealed-test gate.
- Whether Veris twins and Adaline generate tests from traces.
- moca LLM-turn throughput.
- Whether llm-switchboard honors a base-URL override.
- Whether the store's VMCP ports enforce ACL.

---

## 12. Sources

**Internal code bases** (read 2026-11-29):

These are used **only** for descriptions and feasibility, never as evidence of value
(see [§2](#2-scope-method-and-evidence-legend)).

- cap-evolve: this repo at `20a9eb77`. Source: `core/cap_evolve/`,
  `skills/interventions/llm-proxies/blackbox/scripts/`, `skills/algorithms/`, `benchmarks/`.
- skillberry-store: `src/`, `plugins/`, `client/`.
- skillberry-agent (proxy-agent): `fast_api/api_server.py`, `shared/python/skillberry_agent_lib/`.
- rubrica: `src/`.
- simulation-harness: `src/`.
- cortex (rossoctl/cortex, v0.10.2):
  - `docs/evolve-plugin.md`, `docs/script-plugin.md`, `docs/inference-router-plugin.md`
  - `docs/plugin-catalog.md`, `docs/session-api.md`, `docs/laptop-token-savings.md`
  - `core/pipeline/plugin.go`
- moca (rossoctl/moca, v0.11.0):
  - `docs/index.md`, `docs/reference/security-model.md`
  - `docs/specs/2026-10-27-sbx-up-cortex-design.md`, `harness/src/run-turn.ts`

**Market and analysts:**

- Gartner:
  - [agentic cancellations](https://www.gartner.com/en/newsroom/press-releases/2025-06-25-gartner-predicts-over-40-percent-of-agentic-ai-projects-will-be-canceled-by-end-of-2027)
  - [incidents and governance, Nov 2026](https://www.gartner.com/en/newsroom/press-releases/2026-11-16-gartner-weak-artificial-intelligence-governance-will-lead-to-business-critical-service-disruptions-for-40-percent-of-infrastructure-and-operations-organizations-by-2028)
  - [guardian agents](https://www.gartner.com/en/newsroom/press-releases/2025-06-11-gartner-predicts-that-guardian-agents-will-capture-10-15-percent-of-the-agentic-ai-market-by-2030)
  - [LLM observability](https://www.gartner.com/en/newsroom/press-releases/2026-03-30-gartner-predicts-by-2028-explainable-ai-will-drive-llm-observability-investments-to-50-percent-for-secure-genai-deployment)
  - [AI spending 2026](https://www.gartner.com/en/newsroom/press-releases/2026-1-15-gartner-says-worldwide-ai-spending-will-total-2-point-5-trillion-dollars-in-2026)
  - [AI Gateways Market Guide](https://www.gartner.com/en/documents/7051698)
  - [software-engineering trends](https://www.gartner.com/en/newsroom/press-releases/2025-07-01-gartner-identifies-the-top-strategic-trends-in-software-engineering-for-2025-and-beyond)
- [Menlo Ventures — 2026 State of Enterprise AI](https://menlovc.com/perspective/2026-the-state-of-enterprise-ai)
- [BCG — The formula for agentic AI value](https://www.bcg.com/publications/2026/the-formula-for-agentic-ai-value)
- [Deloitte — AI agents scaling faster than guardrails](https://www.deloitte.com/us/en/insights/topics/emerging-technologies/ai-agents-scaling-faster.html)
- [McKinsey — State of AI 2025](https://www.mckinsey.com/capabilities/quantumblack/our-insights/the-state-of-ai-2025)
- [IDC AI spending](https://my.idc.com/getdoc.jsp?containerId=prUS53765225)
- [MIT NANDA via Fortune](https://fortune.com/2025/08/18/mit-report-95-percent-generative-ai-pilots-at-companies-failing-cfo)
- [LangChain — State of Agent Engineering](https://www.langchain.com/state-of-agent-engineering)
- [Anthropic — Claude Code costs](https://code.claude.com/docs/en/costs)
- [Anthropic — Agent Skills to AAIF](https://www.anthropic.com/news/donating-agent-skills-to-the-agentic-ai-foundation)
- Malicious skills: [The Hacker News](https://thehackernews.com/2026/02/researchers-find-341-malicious-clawhub.html), [arXiv 2605.28588](https://arxiv.org/pdf/2605.28588), [OWASP AST01](https://owasp.github.io/www-project-agentic-skills-top-10/ast01)
- [Zuplo on Gartner MCP gateways](https://zuplo.com/blog/gartner-75-percent-api-gateways-mcp)
- [TrueFoundry on Gartner AI gateways](https://www.truefoundry.com/blog/building-the-enterprise-ai-control-plane-gartner-r-insights-and-truefoundrys-approach)
- [Daytona via Fortune](https://fortune.com/2026/10/20/daytona-startup-building-the-agentic-cloud-valued-at-1-billion-in-latest-funding-round)
- [E2B via Dealroom](https://dealroom.co/news/174941-e2b-passes-3b-agent-sandboxes-on-120m-revenue-run-rate)
- [TechCrunch — RL environments](https://techcrunch.com/2025/09/21/silicon-valley-bets-big-on-environments-to-train-ai-agents)
- [Patronus Series B](https://thenextweb.com/news/patronus-ai-50m-series-b-agent-simulation)
- [FinOps roundup](https://www.pointfive.co/blog/why-companies-overspend-on-ai-the-2026-cost-visibility-gap)
- [EU Council — Digital Omnibus](https://www.consilium.europa.eu/en/press/press-releases/2026/05/07/artificial-intelligence-council-and-parliament-agree-to-simplify-and-streamline-rules)
- [OCC Bulletin 2026-13](https://www.occ.gov/news-issuances/bulletins/2026/bulletin-2026-13.html)
- [τ-bench](https://arxiv.org/abs/2406.12045)

**Competitors and research:**

- Gateways and governance:
  - [LiteLLM Skills Gateway](https://docs.litellm.ai/docs/skills_gateway)
  - [LiteLLM skills blog](https://docs.litellm.ai/blog/skills-gateway)
  - [Skills Gateway related-work](https://skillsgateway.dev/dev/concepts/related-work)
  - [Coder AI Governance](https://coder.com/blog/secure-agentic-ai-now-production-ready)
  - [Coder AI Gateway naming](https://coder.com/blog/ai-development-infrastructure-for-hybrid-human-and-agent-teams)
  - [AWS AgentCore Evaluations and Policy](https://aws.amazon.com/blogs/aws/amazon-bedrock-agentcore-adds-quality-evaluations-and-policy-controls-for-deploying-trusted-ai-agents)
  - [agentregistry](https://aregistry.ai)
  - [IBM ContextForge](https://github.com/IBM/mcp-context-forge)
  - [Langfuse](https://github.com/langfuse/langfuse)
- Optimization and learning:
  - [Microsoft Agent Lightning](https://github.com/microsoft/agent-lightning) ([MSR blog](https://www.microsoft.com/en-us/research/blog/agent-lightning-adding-reinforcement-learning-to-ai-agents-without-code-rewrites), [LiteLLM page](https://docs.litellm.ai/docs/projects/Agent%20Lightning))
  - [Arize — CLAUDE.md prompt learning](https://arize.com/blog/claude-md-best-practices-learned-from-optimizing-claude-code-with-prompt-learning)
  - [ACE arXiv 2510.04618](https://arxiv.org/abs/2510.04618), [ACE GitHub](https://github.com/ace-agent/ace)
  - [Letta skill learning](https://www.letta.com/blog/skill-learning)
  - [GEPA](https://github.com/gepa-ai/gepa), [DSPy GEPA](https://dspy.ai/current/api/optimizers/GEPA/overview)
  - [Databricks GEPA](https://www.databricks.com/blog/building-state-art-enterprise-agents-90x-cheaper-automated-prompt-optimization)
  - [Opik](https://github.com/comet-ml/opik)
  - [Adaline](https://www.adaline.ai)
  - [Promptfoo/OpenAI (CNBC)](https://www.cnbc.com/2026/03/09/open-ai-cybersecurity-promptfoo-ai-agents.html)
  - [Arize tool roundup](https://arize.com/blog/best-prompt-testing-optimization-tools)
- Simulation and testing:
  - [Veris AI](https://veris.ai), [Veris profile](https://www.rl-list.com/vendors/veris-ai)
  - [LangWatch comparison](https://langwatch.ai/blog/agent-simulation-platforms-compared)
  - [τ²-bench](https://github.com/sierra-research/tau2-bench)
  - [WireMock agentic](https://www.wiremock.io/platform/agentic)
  - [openapi-to-mcp](https://github.com/agentic-community/openapi-to-mcp)
- Runtimes:
  - [Upstash sandbox comparison](https://upstash.com/blog/ai-agent-sandbox-providers-compared-2026)
  - [Cloudflare + Claude Managed Agents](https://blog.cloudflare.com/claude-managed-agents)
  - [managed runtimes comparison](https://hidekazu-konishi.com/entry/managed_agent_runtimes_what_each_platform_holds.html)
- Coding-agent governance:
  - [Pillar Security roundup](https://www.pillar.security/blog/best-ai-coding-agent-security-tools-for-the-enterprise-2026)
  - [Harden guide](https://harden.run/guides/govern-coding-agents-in-the-enterprise)
  - [Maxim governance roundup](https://www.getmaxim.ai/articles/top-5-ai-governance-tools-for-coding-agents-in-2026)

*Detailed working notes behind this report — per-repo deep dives with file references
(cortex, moca, skillberry-store/proxy, cap-evolve/rubrica/simulation-harness), the market
notes, and the competitor tables — were produced during the research and can be added as
appendices on request.*

---

## 13. Version history

Earlier versions are kept in git history on this branch.

| Version | Date | Summary |
|---|---|---|
| v1 | 2026-11-29 | First report: external-evidence policy, nine ranked use-cases, black-box analysis |
| v1.1 | 2026-11-30 | Black-box delivery moved to a cortex plugin built on `skillberry_agent_lib` |
| v2 | 2026-12-01 | Skills delivered through store export rather than wire injection; cortex as measurement, enforcement and routing layer; moca optional where Harbor suffices. Nine use-cases |
| v3 | 2026-12-01 | Consolidated to **six use-cases, UC1-UC6**, each needing cortex or moca essentially. The migration and audit cases became UC1 modules. Verified skills widened to MCP servers with cortex admission. Simulated-systems optimization reframed to general-tool agents in moca. New "optimize where you run" for moca-hosted agents. The black-box case is kept as an assessed proposal |
