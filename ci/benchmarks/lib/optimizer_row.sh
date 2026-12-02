#!/usr/bin/env bash
# optimizer_row.sh — the optimizer ROW a benchmark job runs (OPTIMIZER_SKILL), and how it reaches
# its model. Sourced by run_suite.sh (spec + provider wiring) and ci_setup.sh (installs), and by
# test_optimizer_row.sh in dry mode.
#
# OPTIMIZER_SKILL is a row of skills/optimizers/registry.yaml; CI dispatches offer claude-code
# (the default, D12 of docs/acp-agent.md), acp-claude, acp-opencode and mock. Rows fall in three
# families, and each reaches an OpenAI-compatible provider (RITS via lite-rits, or a LiteLLM
# gateway, already resolved into OPTIMIZER_API_BASE / OPTIMIZER_API_KEY / OPTIMIZER_MODEL_WIRE)
# differently:
#
#   claude   claude-code, acp-claude  — the claude CLI / Claude Agent SDK speak only the Anthropic
#            Messages API: ANTHROPIC_BASE_URL/ANTHROPIC_AUTH_TOKEN point at the provider, and an
#            ibm-rits optimizer needs the per-job Messages proxy (rits_messages_proxy.sh).
#   opencode acp-opencode — OpenCode talks OpenAI-compatible APIs natively: an OPENCODE_CONFIG file
#            with one @ai-sdk/openai-compatible provider, NO Messages proxy, no Claude component.
#   mock     mock, acp-mock — offline; nothing to wire.
#
# ANTHROPIC_BASE_URL/ANTHROPIC_AUTH_TOKEN are exported for EVERY row, exactly as before this file
# existed: later benchmark arms read them as the optimizer's gateway (see run_suite.sh), and the
# default claude-code path must stay byte-identical.

OPENCODE_PIN="${OPENCODE_PIN:-1.19.6}"
CLAUDE_AGENT_ACP_PIN="${CLAUDE_AGENT_ACP_PIN:-0.113.0}"
#: The provider name the generated OPENCODE_CONFIG declares; opencode's model values are
#: "<provider>/<model>", so the spec's optimizer_model is "capevolve/<wire model>".
OPENCODE_PROVIDER_NAME="capevolve"

# optimizer_family <row> -> claude | opencode | mock | other
optimizer_family() {
  case "${1:-claude-code}" in
    claude-code|acp-claude) printf '%s\n' claude ;;
    acp-opencode)           printf '%s\n' opencode ;;
    mock|acp-mock)          printf '%s\n' mock ;;
    *)                      printf '%s\n' other ;;
  esac
}

# write_opencode_config <path> <api base> <wire model>
# The KEY is not in the file: it is read from $CAPEVOLVE_OPENCODE_KEY ({env:…}), so the config can
# be uploaded with the run's artifacts. 0600 anyway.
write_opencode_config() {
  local out="$1" base="$2" wire="$3"
  ( umask 077
    PYV="${PY:-${CAPEVOLVE_PY:-python3}}"
    "$PYV" - "$out" "$base" "$wire" "$OPENCODE_PROVIDER_NAME" <<'PYEOF'
import json, sys
out, base, wire, name = sys.argv[1:5]
cfg = {"$schema": "https://opencode.ai/config.json",
       "provider": {name: {"npm": "@ai-sdk/openai-compatible", "name": name,
                           "options": {"baseURL": base, "apiKey": "{env:CAPEVOLVE_OPENCODE_KEY}"},
                           "models": {wire: {"name": wire}}}},
       "model": f"{name}/{wire}"}
with open(out, "w", encoding="utf-8") as f:
    json.dump(cfg, f, indent=1)
PYEOF
  )
}

# wire_optimizer <row> <resolved provider> <work dir>
# Reads OPTIMIZER_API_BASE / OPTIMIZER_API_KEY / OPTIMIZER_MODEL_WIRE. Exports the env the row
# needs and sets, for the spec and host.py:
#   OPTIMIZER_SPEC_MODEL  the value for capevolve.yaml's optimizer_model / host.py --model
#   OPTIMIZER_PRICE_YAML  optimizer_price_in/out lines (0 on RITS, which bills nothing), or ""
#   OPTIMIZER_NEEDS_RITS_PROXY  1 when the caller must start rits_messages_proxy.sh
# In CAPEVOLVE_OPTIMIZER_DRY_RUN=1 nothing is started; the variables are still set.
wire_optimizer() {
  local row="${1:-claude-code}" provider="${2:-}" work="${3:-${TMPDIR:-/tmp}}"
  local family
  family="$(optimizer_family "$row")"
  export ANTHROPIC_BASE_URL="$OPTIMIZER_API_BASE"
  export ANTHROPIC_AUTH_TOKEN="$OPTIMIZER_API_KEY"
  OPTIMIZER_SPEC_MODEL="$OPTIMIZER_MODEL_WIRE"
  OPTIMIZER_NEEDS_RITS_PROXY=0
  OPTIMIZER_PRICE_YAML=""
  case "$family" in
    claude)
      [ "$provider" = "ibm-rits" ] && OPTIMIZER_NEEDS_RITS_PROXY=1 ;;
    opencode)
      mkdir -p "$work"
      export OPENCODE_CONFIG="$work/opencode.json"
      export CAPEVOLVE_OPENCODE_KEY="$OPTIMIZER_API_KEY"
      write_opencode_config "$OPENCODE_CONFIG" "$OPTIMIZER_API_BASE" "$OPTIMIZER_MODEL_WIRE" || return 1
      # opencode lists its own providers' models too; the exact config value avoids any ambiguity.
      OPTIMIZER_SPEC_MODEL="$OPENCODE_PROVIDER_NAME/$OPTIMIZER_MODEL_WIRE" ;;
  esac
  # RITS bills nothing: price it at 0 so cost is BOOKED as 0.0, not unknown, and
  # max_optimizer_usd stays meaningful. Elsewhere leave it unset: acp-claude reports real cost,
  # and opencode on a gateway model is priced from cap_evolve.pricing, or reported as unknown
  # (with max_optimizer_usd inert) for an unpriced model.
  # ACP rows only: a CLI row (claude-code) takes its cost from the CLI and ignores prices, and its
  # spec stays byte-identical to what it was before ACP rows existed (D12).
  if [ "$provider" = "ibm-rits" ] && [ "$family" != "mock" ] && [ "${row#acp-}" != "$row" ]; then
    OPTIMIZER_PRICE_YAML="optimizer_price_in:     0
optimizer_price_out:    0"
  fi
  export OPTIMIZER_SPEC_MODEL OPTIMIZER_PRICE_YAML OPTIMIZER_NEEDS_RITS_PROXY
}

# optimizer_spec_lines <row> -> the capevolve.yaml lines naming the optimizer (after wire_optimizer).
optimizer_spec_lines() {
  printf 'optimizer_skill:    %s\n' "${1:-claude-code}"
  printf 'optimizer_model:    %s\n' "$OPTIMIZER_SPEC_MODEL"
  [ -n "$OPTIMIZER_PRICE_YAML" ] && printf '%s\n' "$OPTIMIZER_PRICE_YAML"
  return 0
}

# install_optimizer <row> — make the row's binary available (ci_setup.sh), into $HOME/.local.
# claude-code keeps its own install + hard check in ci_setup.sh; this covers the ACP rows.
# claude-agent-acp does NOT need the claude CLI (§9 Q1 of docs/acp-agent.md: the SDK ships it).
install_optimizer() {
  local row="${1:-claude-code}"
  case "$row" in
    acp-claude)
      if ! command -v claude-agent-acp >/dev/null 2>&1; then
        command -v npm >/dev/null || { echo "::error:: npm required to install claude-agent-acp"; return 1; }
        npm install -g --no-audit --no-fund --prefix "$HOME/.local" \
          "@agentclientprotocol/claude-agent-acp@$CLAUDE_AGENT_ACP_PIN" || return 1
      fi
      PATH="$HOME/.local/bin:$PATH" command -v claude-agent-acp >/dev/null || {
        echo "::error:: claude-agent-acp unavailable after install — aborting."; return 1; } ;;
    acp-opencode)
      if ! command -v opencode >/dev/null 2>&1; then
        command -v npm >/dev/null || { echo "::error:: npm required to install opencode"; return 1; }
        npm install -g --no-audit --no-fund --prefix "$HOME/.local" "opencode-ai@$OPENCODE_PIN" || return 1
      fi
      PATH="$HOME/.local/bin:$PATH" command -v opencode >/dev/null || {
        echo "::error:: opencode unavailable after install — aborting."; return 1; } ;;
  esac
  return 0
}
