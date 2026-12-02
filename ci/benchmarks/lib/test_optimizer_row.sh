#!/usr/bin/env bash
# Plain-assertion bash tests for optimizer_row.sh (docs/acp-agent.md Stage 6): the spec lines and
# provider wiring run_suite.sh uses for each optimizer row, in dry mode — no gateway, no npm, no
# proxy. Same pattern as test_resolve_provider.sh.
set -euo pipefail
LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${CAPEVOLVE_PY:-python3}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

fail=0
check() {
  local desc="$1" got="$2" want="$3"
  if [ "$got" != "$want" ]; then
    echo "FAIL: $desc — got '$got', want '$want'"; fail=1
  else
    echo "ok: $desc"
  fi
}

# shellcheck source=ci/benchmarks/lib/optimizer_row.sh
. "$LIB_DIR/optimizer_row.sh"

SECRET="sk-rits-secret-value-1234567890"
reset() {
  unset ANTHROPIC_BASE_URL ANTHROPIC_AUTH_TOKEN OPENCODE_CONFIG CAPEVOLVE_OPENCODE_KEY
  export OPTIMIZER_API_BASE="http://lite-rits.example:4000" OPTIMIZER_API_KEY="$SECRET"
  export OPTIMIZER_MODEL_WIRE="$1"
}

# ---- families -----------------------------------------------------------------------------
check "claude-code family"  "$(optimizer_family claude-code)"  claude
check "acp-claude family"   "$(optimizer_family acp-claude)"   claude
check "acp-opencode family" "$(optimizer_family acp-opencode)" opencode
check "mock family"         "$(optimizer_family mock)"         mock
check "acp-mock family"     "$(optimizer_family acp-mock)"     mock
check "default family"      "$(optimizer_family)"              claude

# ---- claude-code: the default, byte-identical to the old heredoc --------------------------------
reset "aws/claude-opus-5"
wire_optimizer claude-code ibm-ete-int "$WORK/cc"
check "claude-code spec lines" "$(optimizer_spec_lines claude-code)" \
"optimizer_skill:    claude-code
optimizer_model:    aws/claude-opus-5"
check "claude-code exports ANTHROPIC_BASE_URL" "$ANTHROPIC_BASE_URL" "$OPTIMIZER_API_BASE"
check "claude-code on a gateway needs no proxy" "$OPTIMIZER_NEEDS_RITS_PROXY" 0
check "claude-code on a gateway: no price lines" "$OPTIMIZER_PRICE_YAML" ""

reset "rits/zai-org/glm-5-3"
wire_optimizer claude-code ibm-rits "$WORK/cc-rits"
check "claude-code on RITS needs the Messages proxy" "$OPTIMIZER_NEEDS_RITS_PROXY" 1
check "claude-code on RITS: spec unchanged, no price lines (D12)" "$(optimizer_spec_lines claude-code)" \
"optimizer_skill:    claude-code
optimizer_model:    rits/zai-org/glm-5-3"

reset "rits/zai-org/glm-5-3"
wire_optimizer acp-claude ibm-rits "$WORK/acpc"
check "acp-claude on RITS needs the Messages proxy" "$OPTIMIZER_NEEDS_RITS_PROXY" 1
check "acp-claude spec skill" "$(optimizer_spec_lines acp-claude | head -1)" "optimizer_skill:    acp-claude"
check "acp-claude on RITS is priced 0" "$(optimizer_spec_lines acp-claude | tail -2)" \
"optimizer_price_in:     0
optimizer_price_out:    0"

# ---- acp-opencode: OpenAI-compatible natively, no Claude component --------------------------------
reset "rits/zai-org/glm-5-3"
wire_optimizer acp-opencode ibm-rits "$WORK/oc"
check "acp-opencode needs no Messages proxy" "$OPTIMIZER_NEEDS_RITS_PROXY" 0
check "acp-opencode OPENCODE_CONFIG path" "$OPENCODE_CONFIG" "$WORK/oc/opencode.json"
check "acp-opencode key in the env" "$CAPEVOLVE_OPENCODE_KEY" "$SECRET"
check "acp-opencode spec lines" "$(optimizer_spec_lines acp-opencode)" \
"optimizer_skill:    acp-opencode
optimizer_model:    capevolve/rits/zai-org/glm-5-3
optimizer_price_in:     0
optimizer_price_out:    0"
check "OPENCODE_CONFIG is valid JSON with the provider and model" "$("$PY" -c '
import json, sys
c = json.load(open(sys.argv[1]))
p = c["provider"]["capevolve"]
print(c["model"], p["npm"], p["options"]["baseURL"], p["options"]["apiKey"], list(p["models"]))
' "$OPENCODE_CONFIG")" "capevolve/rits/zai-org/glm-5-3 @ai-sdk/openai-compatible http://lite-rits.example:4000 {env:CAPEVOLVE_OPENCODE_KEY} ['rits/zai-org/glm-5-3']"
if grep -q "$SECRET" "$OPENCODE_CONFIG"; then
  echo "FAIL: OPENCODE_CONFIG contains the secret key"; fail=1
else
  echo "ok: OPENCODE_CONFIG holds no secret value"
fi
check "OPENCODE_CONFIG is 0600" "$(stat -c %a "$OPENCODE_CONFIG")" 600

reset "aws/gpt-oss-120b"
wire_optimizer acp-opencode ibm-ete-int "$WORK/oc-gw"
check "acp-opencode on a gateway: no price lines (pricing.py or unknown)" "$OPTIMIZER_PRICE_YAML" ""
check "acp-opencode on a gateway model" "$OPTIMIZER_SPEC_MODEL" "capevolve/aws/gpt-oss-120b"

# ---- mock rows: nothing to wire or price ----------------------------------------------------------
reset "rits/zai-org/glm-5-3"
wire_optimizer acp-mock ibm-rits "$WORK/mock"
check "acp-mock on RITS: no price lines" "$OPTIMIZER_PRICE_YAML" ""
check "acp-mock: no proxy" "$OPTIMIZER_NEEDS_RITS_PROXY" 0

# ---- run_suite.sh renders through these functions (no hard-coded claude-code left) ---------------
if grep -q "optimizer_skill:    claude-code\|--agent claude-code" "$LIB_DIR/run_suite.sh"; then
  echo "FAIL: run_suite.sh still hard-codes the claude-code optimizer"; fail=1
else
  echo "ok: run_suite.sh renders the optimizer row through optimizer_row.sh"
fi

exit "$fail"
