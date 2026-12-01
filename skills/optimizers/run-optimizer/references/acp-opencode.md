# acp-opencode optimizer

[OpenCode](https://opencode.ai) (MIT-licensed) in ACP mode (`opencode acp`), driven over ACP
(see `references/acp.md`). It talks to any OpenAI-compatible endpoint natively, so an optimisation
run can use an open model with no Claude component and no Messages-API proxy.

- **Install (pinned):** `npm i -g opencode-ai@1.19.6`.
- **Mode:** `build` (the default agent; executes tools per its configured permissions).
- **Model / provider:** from opencode's config. Point `OPENCODE_CONFIG` at a file such as:

```json
{"$schema": "https://opencode.ai/config.json",
 "provider": {"rits": {"npm": "@ai-sdk/openai-compatible", "name": "rits",
   "options": {"baseURL": "https://<openai-compatible-endpoint>/v1", "apiKey": "{env:GLM_KEY}"},
   "models": {"zai-org/glm-5-3": {"name": "glm-5.3"}}}},
 "model": "rits/zai-org/glm-5-3"}
```

  Keep the key in the environment (`{env:VAR}`), never in the file. The model config values are
  `provider/model` (e.g. `rits/zai-org/glm-5-3`); `--model` matches one exactly or by its
  `/<model>` suffix.
- **Cost:** opencode reports token usage but **no cost**, so `cost.source` is `none` (and
  `max_optimizer_usd` is inert) unless a price is configured (on RITS:
  `optimizer_price_in: 0`, `optimizer_price_out: 0`).
- **Permissions:** in `build` mode opencode asks before touching any path outside its cwd, and
  cap-evolve's policy refuses: the candidate workdir is the optimizer's whole world. The row's
  `acp_env` sets `OPENCODE_CONFIG_CONTENT={"experimental":{"continue_loop_on_deny":true}}`
  (merged over your `OPENCODE_CONFIG`), so a refusal is reported to the model and the turn goes
  on. Without it opencode ends its turn on the first refusal and the iteration produces no edit.
  If you set `OPENCODE_CONFIG_CONTENT` yourself, include that key.

## Native skills, instructions, and subagents

As for the `opencode` CLI row: skills in `.opencode/skills/<name>/SKILL.md`, always-on
instructions in `AGENTS.md`. Parallel fan-out is not declared for this row.
