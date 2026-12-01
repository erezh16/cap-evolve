# acp-generic optimizer

Any ACP-compliant agent (see `references/acp.md`). The launch command comes from
`CAPEVOLVE_ACP_AGENT_CMD`, e.g.:

    export CAPEVOLVE_ACP_AGENT_CMD="goose acp"          # or "kimi acp", "qwen --acp", …

The command must start the agent speaking ACP on stdin/stdout, with `cwd` = the candidate
workdir. Auth is the agent's own. Agents with ACP support are listed at
<https://agentclientprotocol.com/overview/agents>.

- No mode is set and no model env var is known, so `--model` must match one of the agent's
  `model` config values (exact, `…/<model>`, or named in its description), or the run exits 2
  listing them.
- No native skills dir or instructions file is declared: the agent reads `./INSTRUCTIONS.md`
  and `./guidance/` from its cwd. Use a dedicated row if your agent has a native skills dir.
