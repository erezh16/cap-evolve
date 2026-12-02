# acp-mock optimizer

The offline ACP counterpart of `mock`: a deterministic, zero-API ACP **agent**
(`scripts/_mock_acp_agent.py`) launched over stdio exactly like a real one. It applies the same
`mock_script.json` edits through `_mock_apply.apply_edits`, so it exercises the whole ACP
transport (see `references/acp.md`) in tests and CI with no model.

- **Install / auth:** none (`offline: "true"`, which on an ACP row only skips the PATH check;
  budgets, pricing and the permission policy still apply).
- **Edit script:** `CAPEVOLVE_MOCK_SCRIPT`, or `mock_script.json` in the session cwd or its
  parent: `{ "edits": [...], "cost": 0.0123, "acp": {...} }`.
- Per edit it emits a `tool_call` (kind `edit`) and its completion, then a `usage_update` with
  `cost: {amount: <cost>, currency: "USD"}`, and ends the turn with `end_turn`.
- Optional `acp` keys drive protocol paths for tests: `request_permission`, `terminal`,
  `fs_write`/`fs_read`, `tool_calls`/`cost_per_call`, `sleep`, `no_cost`, `crash_after`,
  `error`, `stop_reason`, `usage`, `config_options`, `ignore_cancel`, `say`. The full list is in
  the script's docstring.
