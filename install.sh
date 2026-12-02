#!/usr/bin/env bash
# Universal installer: place the cap-evolve skills into ANY host's skills dir and
# (re)build the registry manifest. Host-agnostic by design — Claude Code, Codex,
# Gemini CLI, opencode, openclaw, IBM Bob, or a bare clone all work.
#
# Usage:
#   ./install.sh                  # auto-detect destination
#   ./install.sh --dest DIR       # explicit destination
#   ./install.sh --host claude    # pick a known host's conventional dir
#   ./install.sh --link           # symlink instead of copy (dev mode)
#   ./install.sh --host opencode --with-router [--project DIR]
#                                 # also write the cap-evolve router block into DIR's
#                                 # always-on instructions file (AGENTS.md; GEMINI.md for
#                                 # gemini; CLAUDE.md for claude), idempotently, between markers
#
# Detection precedence: $CAPEVOLVE_SKILLS_DIR > ./.claude/skills > ~/.claude/skills
#                       > ~/.config/<host>/skills > ~/.capevolve/skills
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$REPO_DIR/skills"
DEST=""
HOST=""
LINK=0
ROUTER=0
PROJECT_DIR="$PWD"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dest) DEST="$2"; shift 2;;
    --host) HOST="$2"; shift 2;;
    --link) LINK=1; shift;;
    --with-router) ROUTER=1; shift;;
    --project) PROJECT_DIR="$2"; shift 2;;
    -h|--help) sed -n '2,16p' "$0"; exit 0;;
    *) echo "unknown arg: $1" >&2; exit 2;;
  esac
done

detect_dest() {
  if [[ -n "${CAPEVOLVE_SKILLS_DIR:-}" ]]; then echo "$CAPEVOLVE_SKILLS_DIR"; return; fi
  if [[ -n "$HOST" ]]; then
    # Per-host skill dirs verified against current docs (2026). Codex uses
    # .agents/skills (NOT ~/.codex); opencode reads .claude/skills natively;
    # Gemini bundles skills inside extensions; IBM Bob has no SKILL.md concept.
    # cursor/droid/copilot/kimi/pi/antigravity dirs follow each tool's dotdir
    # convention (best-guess) — override with --dest or $CAPEVOLVE_SKILLS_DIR if
    # your build differs. See skills/optimizers/run-optimizer/references/<host>.md.
    case "$HOST" in
      claude|claude-code)          echo "$HOME/.claude/skills"; return;;
      codex)                       echo "$HOME/.agents/skills"; return;;
      gemini|gemini-cli)           echo "$HOME/.gemini/extensions/cap-evolve/skills"; return;;
      opencode)                    echo "$HOME/.config/opencode/skills"; return;;
      openclaw)                    echo "$HOME/.openclaw/workspace/skills"; return;;
      cursor)                      echo "$PWD/.cursor/skills"; return;;
      droid|factory|factory-droid) echo "$HOME/.factory/skills"; return;;
      copilot|github-copilot)      echo "$HOME/.copilot/skills"; return;;
      # Verified 2026-12-01 against each tool's docs: goose and the newer Kimi Code CLI both
      # read the cross-agent ~/.agents/skills; cline reads ~/.cline/skills; the original
      # kimi-cli reads ~/.kimi/skills and the newer Kimi Code CLI ~/.kimi-code/skills.
      kimi)                        echo "$HOME/.kimi/skills"; return;;
      kimi-code)                   echo "$HOME/.kimi-code/skills"; return;;
      goose)                       echo "$HOME/.agents/skills"; return;;
      cline)                       echo "$HOME/.cline/skills"; return;;
      qwen|qwen-code)              echo "$HOME/.qwen/skills"; return;;   # UNVERIFIED: dotdir convention
      pi)                          echo "$HOME/.pi/skills"; return;;
      antigravity|agy)             echo "$HOME/.antigravity/skills"; return;;
      bob|ibm-bob)                 echo "$HOME/.bob/skills"; return;;
      *)                           echo "$HOME/.config/$HOST/skills"; return;;
    esac
  fi
  if [[ -d "./.claude/skills" ]]; then echo "./.claude/skills"; return; fi
  if [[ -d "$HOME/.claude/skills" ]]; then echo "$HOME/.claude/skills"; return; fi
  echo "$HOME/.capevolve/skills"
}

[[ -n "$DEST" ]] || DEST="$(detect_dest)"
mkdir -p "$DEST"

echo "cap-evolve: installing skills"
echo "  from: $SRC"
echo "  to:   $DEST"

shopt -s nullglob
COMPONENTS=(orchestrate phases capabilities algorithms optimizers interventions)
for comp in "${COMPONENTS[@]}"; do
  # A skill dir is one that HOLDS a meta.yaml — found at any depth, because a component
  # may group its skills in sub-directories (interventions/llm-proxies/blackbox). A fixed
  # */ glob would copy the GROUP dir as if it were a skill and lose the skill itself.
  while IFS= read -r meta; do
    skill="$(dirname "$meta")/"
    name="$(basename "$skill")"
    target="$DEST/$name"
    rm -rf "$target"
    if [[ "$LINK" -eq 1 ]]; then
      ln -s "$(cd "$skill" && pwd)" "$target"
    else
      cp -R "$skill" "$target"
    fi
    echo "  + $comp/$name"
  done < <(find "$SRC/$comp" -name meta.yaml -type f 2>/dev/null | sort)
  # Component-level plain files, not just skill dirs. `optimizers/registry.yaml` is
  # one, and without it every install is unable to run an optimizer at all — the
  # directory-only glob above silently dropped it. Copy the whole class, keeping the
  # component dir so run-optimizer's parent-walk finds `optimizers/registry.yaml`.
  for f in "$SRC/$comp"/*; do
    [[ -f "$f" ]] || continue
    mkdir -p "$DEST/$comp"
    if [[ "$LINK" -eq 1 ]]; then
      ln -sfn "$f" "$DEST/$comp/$(basename "$f")"
    else
      cp "$f" "$DEST/$comp/"
    fi
    echo "  + $comp/$(basename "$f")"
  done
done

# (Re)build the manifest for both the repo (component layout) and the installed
# tree (flat layout). build_manifest handles either, so `cap-evolve run` works whether
# it points at the repo skills or the installed dir.
python3 "$SRC/_registry/build_manifest.py" "$SRC"
python3 "$SRC/_registry/build_manifest.py" "$DEST"

# Verify the install before claiming success. An installer that exits 0 on a broken
# install is worse than one that fails: CI and users both believe it, and the damage
# only surfaces later as an optimizer that quietly keeps the seed and reports 0.0.
missing=()
for comp in "${COMPONENTS[@]}"; do
  # Same discovery rule as the copy loop above: a skill is a dir that HOLDS a
  # meta.yaml, at any depth. A fixed */ glob made this verify step expect the GROUP
  # dir (interventions/llm-proxies) to be an installed skill, so a correct install
  # failed on a file that was never supposed to exist.
  while IFS= read -r meta; do
    name="$(basename "$(dirname "$meta")")"
    [[ -f "$DEST/$name/SKILL.md" ]] || missing+=("$name/SKILL.md")
  done < <(find "$SRC/$comp" -name meta.yaml -type f 2>/dev/null | sort)
  for f in "$SRC/$comp"/*; do
    [[ -f "$f" ]] || continue
    [[ -e "$DEST/$comp/$(basename "$f")" ]] || missing+=("$comp/$(basename "$f")")
  done
done
[[ -f "$DEST/_registry/manifest.json" ]] || missing+=("_registry/manifest.json")

if ((${#missing[@]})); then
  {
    echo
    echo "cap-evolve: INSTALL FAILED — $DEST is not usable."
    echo "Missing from the installed tree:"
    printf '  - %s\n' "${missing[@]}"
    echo
    echo "Fix it by reinstalling from a complete checkout:"
    echo "  cd $REPO_DIR && git status --short && ./install.sh --dest $DEST"
    echo "If it still fails, install in dev mode instead:"
    echo "  cd $REPO_DIR && ./install.sh --link --dest $DEST"
  } >&2
  exit 1
fi

# --with-router: the host-neutral counterpart of the Claude Code plugin's SessionStart router
# (plugins/cap-evolve/hooks/inject_router.py). Agents without hooks read their always-on
# instructions file every session, so the router lives there, between markers, replaced in place
# on a re-run and never touching the rest of the file.
if [[ "$ROUTER" -eq 1 ]]; then
  case "$HOST" in
    gemini|gemini-cli)   RFILE="$PROJECT_DIR/GEMINI.md" ;;
    claude|claude-code)  RFILE="$PROJECT_DIR/CLAUDE.md" ;;
    *)                   RFILE="$PROJECT_DIR/AGENTS.md" ;;
  esac
  mkdir -p "$PROJECT_DIR"
  python3 - "$RFILE" "$DEST" <<'PYEOF'
import sys
from pathlib import Path
path, skills = Path(sys.argv[1]), sys.argv[2]
BEGIN, END = "<!-- cap-evolve:router:begin -->", "<!-- cap-evolve:router:end -->"
block = f"""{BEGIN}
## cap-evolve

cap-evolve is installed (skills in `{skills}`). When the user wants an agent capability (a skill,
a tool/MCP surface, a system/agent prompt) to score higher on an eval — "optimize my skill",
"raise the pass rate on these tasks", "my agent keeps failing these cases" — read the
`using-cap-evolve` skill first: it resolves the on-disk state and names the next step. The paths:
the phase chain (intake -> implement-and-check -> baseline -> the algorithm -> finalize ->
report); `cap-evolve run --spec .capevolve/project/capevolve.yaml`, which presumes intake and
enforces the check gate before spending budget; or `orchestration_mode: agent`, where
`cap-evolve run` stops after baseline and hands the loop to you (unattended:
`cap-evolve run --agent-driver <row>`, e.g. an ACP row such as `acp-opencode`).

Honesty rules — enforced by cap-evolve's core, not by this file (this host has no hooks): never
edit the test split, test rollouts, `splits.json` or gold/answer files; gate only on val; seal
test exactly once; never finish an iteration while `cap-evolve check` is red.
{END}
"""
text = path.read_text(encoding="utf-8") if path.exists() else ""
if BEGIN in text and END in text:
    head, rest = text.split(BEGIN, 1)
    tail = rest.split(END, 1)[1].lstrip("\n")
    text = head + block + (("\n" + tail) if tail else "")
else:
    text = (text.rstrip("\n") + "\n\n" if text.strip() else "") + block
path.write_text(text, encoding="utf-8")
print(f"  + router block in {path}")
PYEOF
fi

cat <<EOF

Done. Skills installed to: $DEST
Next:
  1) pip install $REPO_DIR/core        # the honest-eval substrate (or set CAPEVOLVE_CORE=$REPO_DIR/core)
  2) point your agent at $REPO_DIR/RUN.md   — or run: cap-evolve run --spec .capevolve/project/capevolve.yaml
EOF
