"""Shared recipe for end-to-end ``cap-evolve run`` tests on the offline toy-calc project.

Mirrors ``benchmarks/toy/examples/calc/run.sh`` in a temp dir (docs/acp-agent.md §7.2):
adapter, seed capability, the scaffold spec and its ``optimizer/`` dir, then flat-key rewrites of
the spec. toy-calc's scorer is offline (a candidate scores 1.0 only if ``prompt.txt`` contains
``[CALC]``), so a run's only possible spend is the optimizer's. Used by the zero-API ACP e2e
test and by the opt-in real-agent e2e test.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "benchmarks" / "toy" / "examples" / "calc"
SCAFFOLD = REPO / "benchmarks" / "_scaffold" / "project"


def setkey(text: str, key: str, val) -> str:
    """Rewrite (or append) one FLAT ``key: value`` line, as ``ci/e2e_all_algorithms.sh`` does.
    Only scalars: the zero-dependency spec reader does not parse inline maps."""
    pat = re.compile(rf"^({re.escape(key)}:)([^\n]*)$", re.M)
    line = f"{key}: {val}"
    return pat.sub(lambda m: line, text) if pat.search(text) else text + f"\n{line}\n"


def make_toy_project(root: Path, **keys) -> Path:
    """Lay out a toy-calc project under ``root``; ``keys`` are flat spec overrides.

    Returns the project dir (``root/.capevolve/project``).
    """
    proj = root / ".capevolve" / "project"
    (proj / "adapters").mkdir(parents=True)
    shutil.copy(EXAMPLE / "adapter.py", proj / "adapters" / "adapter.py")
    shutil.copytree(EXAMPLE / "capability", root / "seed_capability")
    shutil.copy(SCAFFOLD / "capevolve.yaml", proj / "capevolve.yaml")
    shutil.copytree(SCAFFOLD / "optimizer", proj / "optimizer")
    spec = (proj / "capevolve.yaml").read_text(encoding="utf-8")
    for k, v in keys.items():
        spec = setkey(spec, k, v)
    (proj / "capevolve.yaml").write_text(spec, encoding="utf-8")
    return proj


def toy_env(*, mock_script: Path | None = None, **extra) -> dict:
    env = dict(os.environ)
    env.update(CAPEVOLVE_CORE=str(REPO / "core"), PYTHONPATH=str(REPO / "core"),
               CAPEVOLVE_SKILLS_DIR=str(REPO / "skills"), CAPEVOLVE_TOY_DATA=str(EXAMPLE))
    env.pop("CAPEVOLVE_MOCK_SCRIPT", None)
    env.pop("CAPEVOLVE_RUN_DIR", None)
    if mock_script is not None:
        env["CAPEVOLVE_MOCK_SCRIPT"] = str(mock_script)
    env.update({k: str(v) for k, v in extra.items()})
    return env


@dataclass
class ToyRun:
    returncode: int
    stdout: str
    stderr: str
    run_dir: Path

    def json(self, name: str):
        p = self.run_dir / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def events(self) -> list[dict]:
        p = self.run_dir / "events.jsonl"
        if not p.exists():
            return []
        return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]


def run_toy(proj: Path, env: dict, *, timeout: float = 600, extra_args=()) -> ToyRun:
    """``cap-evolve run`` on the project with ``--run-ts e2e``; the run dir is ``run_e2e``."""
    proc = subprocess.run(
        [sys.executable, "-m", "cap_evolve.cli", "run", "--spec", str(proj / "capevolve.yaml"),
         "--project", str(proj), "--run-ts", "e2e", *extra_args],
        cwd=proj.parent.parent, capture_output=True, text=True, env=env, timeout=timeout)
    return ToyRun(proc.returncode, proc.stdout, proc.stderr, proj.parent / "run_e2e")


def transcript_lines(path: Path) -> list[dict]:
    """The JSONL lines of an optimizer transcript (``CAPEVOLVE_OPTIMIZER_TRANSCRIPT``); the loop
    overwrites it each step, so this is the LAST step's record."""
    if not Path(path).exists():
        return []
    out = []
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out
