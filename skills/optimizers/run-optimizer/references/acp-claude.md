# acp-claude optimizer

Claude through [`@agentclientprotocol/claude-agent-acp`](https://www.npmjs.com/package/@agentclientprotocol/claude-agent-acp)
(an ACP adapter on the Claude Agent SDK), driven over ACP (see `references/acp.md`).

- **Install (pinned):** `npm i -g @agentclientprotocol/claude-agent-acp@0.113.0`. The binary
  `claude-agent-acp` must be on PATH. Do not use `npx`: it needs the network at run time and
  defeats the PATH check.
- **Auth:** the environment's `ANTHROPIC_*` variables, as for Claude Code (a logged-in session,
  `ANTHROPIC_API_KEY`, or `ANTHROPIC_BASE_URL` + `ANTHROPIC_AUTH_TOKEN` for a gateway).
- **Mode:** `bypassPermissions` (unattended; edits and shell commands run without asking).
- **Model:** `--model` sets `ANTHROPIC_MODEL` before spawn and is matched against the adapter's
  model aliases. A gateway id such as `aws/claude-sonnet-5-5` selects the alias whose
  description names it (`sonnet`).
- **Budget:** `--budget N` is passed natively as `_meta.claudeCode.options.maxTurns`.
  `disallowedTools: ["Monitor"]` mirrors the `claude-code` row (#431).
- **Cost:** reported by the adapter itself (`usage_update.cost`, cumulative USD).

## Native skills, instructions, and subagents

Same as `claude-code`: skills in `.claude/skills/<name>/SKILL.md`, always-on instructions in
`CLAUDE.md`. The shell tool can background commands (`background_tasks: "true"`). Parallel
subagent fan-out (`parallel`) is **not** declared until it is verified over ACP.
