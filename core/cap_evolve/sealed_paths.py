"""Which paths an optimizer agent must not touch: the sealed test split and answer keys.

One implementation of the rules two guards enforce:

  * the Claude Code plugin hook ``plugins/cap-evolve/hooks/deny_sealed_edits.py`` (PreToolUse on
    Edit/Write), which calls this module whenever ``cap_evolve`` is importable and keeps its own
    copy of the rules only as a fallback for a plugin installed without core;
  * the ACP client's permission policy (``cap_evolve.acp_client.default_policy``), which applies
    them to every agent that asks cap-evolve for permission, whatever its vendor.

Both are EARLY, model-visible guards. The honesty guarantees themselves (frozen splits, a
val-only gate, a single sealed test evaluation) are enforced inside the loop and do not depend
on either guard.

Run-dir discovery mirrors ``plugins/cap-evolve/hooks/_hooklib.py``: ``$CAPEVOLVE_RUN_DIR`` first
(``cap-evolve run`` exports it after baseline), else the newest ``.capevolve/run_*`` with a
``splits.json`` or ``state.json`` walking up from a start directory.
"""

from __future__ import annotations

import fnmatch
import json
import os
from pathlib import Path

#: Env var naming the active run dir (exported by ``cap-evolve run`` and host.py).
RUN_DIR_ENV = "CAPEVOLVE_RUN_DIR"


def find_run_dir(start) -> Path | None:
    """The active run dir, or ``None`` when ``start`` is not inside a run."""
    env = os.environ.get(RUN_DIR_ENV)
    if env:
        p = Path(env)
        if (p / "splits.json").exists() or (p / "state.json").exists():
            return p
    try:
        here = Path(start).resolve()
    except OSError:
        return None
    for parent in [here, *here.parents]:
        base = parent / ".capevolve"
        if base.is_dir():
            runs = sorted((r for r in base.glob("run_*")
                           if (r / "splits.json").exists() or (r / "state.json").exists()),
                          key=lambda r: r.name)
            if runs:
                return runs[-1]      # newest run under the nearest base wins
    return None


def project_dir_for(run_dir) -> Path | None:
    """The ``.capevolve/project`` sibling of a run dir (it must hold an adapter)."""
    proj = Path(run_dir).parent / "project"
    return proj if (proj / "adapters" / "adapter.py").exists() else None


def load_sealed_test_ids(run_dir) -> list[str]:
    """The held-out test ids from ``splits.json`` (empty when unreadable)."""
    sp = Path(run_dir) / "splits.json"
    if not sp.exists():
        return []
    try:
        d = json.loads(sp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(x) for x in (d.get("test") or [])]


def is_gold(path_str: str) -> bool:
    """A gold/answer-key file: ``*test*gold*`` or ``*gold*test*``, case-insensitive."""
    low = str(path_str).lower()
    return fnmatch.fnmatch(low, "*test*gold*") or fnmatch.fnmatch(low, "*gold*test*")


def _resolve(path, base) -> Path:
    p = Path(str(path))
    if not p.is_absolute() and base is not None:
        p = Path(base) / p
    try:
        return p.resolve()
    except OSError:
        return p


def is_protected(path, *, run_dir=None, project=None, workdir=None,
                 protected_patterns=None) -> str | None:
    """Why ``path`` must not be written (or read, by an ACP agent), or ``None`` if it may.

    A relative ``path`` is taken relative to ``workdir`` (the agent's cwd). Rules, in order:

      1. a gold/answer-key file (anywhere, with or without a run);
      2. the run's ``splits.json`` (the sealed partition and the seal flag);
      3. anything under the run's ``rollouts/test/`` (the held-out rollouts);
      4. a file named for a sealed test id under a ``test`` directory;
      5. a ``protected_patterns`` glob (the spec's ``protected_paths``) matching the path
         relative to ``workdir`` — the files the integrity seal hashes.

    Rules 2–4 apply only with a ``run_dir``. ``project`` is accepted for callers that know it;
    its spec's ``protected_paths`` are read when ``protected_patterns`` is not given.
    """
    tstr = str(path)
    if is_gold(tstr):
        return (f"cap-evolve: refusing to edit a gold/answer-key file ({tstr}). "
                "The scorer grades against gold; editing it poisons every score. "
                "Optimize the capability (skill/tool/prompt), not the answer key.")
    rt = _resolve(path, workdir)
    if run_dir is not None:
        rd = _resolve(run_dir, None)
        if rt == _resolve(rd / "splits.json", None):
            return (f"cap-evolve: refusing to edit {tstr} — this run's splits.json holds the "
                    "sealed test partition and the seal flag. The split is frozen once, with a "
                    "seed; re-partitioning would invalidate the honest test number.")
        try:
            rt.relative_to(_resolve(rd / "rollouts" / "test", None))
            return (f"cap-evolve: refusing to edit {tstr} — it lives under the sealed test "
                    "rollouts (rollouts/test/). Test rollouts are written once by finalize; "
                    "editing them leaks/poisons the held-out set.")
        except ValueError:
            pass
        sealed = set(load_sealed_test_ids(rd))
        if sealed and "test" in {p.lower() for p in rt.parts}:
            if rt.stem in sealed or any(rt.stem.startswith(tid + "__") for tid in sealed):
                return (f"cap-evolve: refusing to edit {tstr} — its name matches a sealed test "
                        "task id under a test rollout directory. Held-out test artifacts are "
                        "read-only outside finalize().")
    patterns = protected_patterns
    if patterns is None and project is not None:
        patterns = _spec_protected_patterns(project)
    if patterns and workdir is not None:
        from .integrity import _match, _rel
        rel = _rel(Path(rt), Path(workdir))
        if rel is not None and _match(rel, patterns):
            return (f"cap-evolve: refusing to edit {tstr} — it matches this run's "
                    "protected_paths (the evaluation surface the integrity seal hashes).")
    return None


def _spec_protected_patterns(project) -> tuple[str, ...] | None:
    spec_path = Path(project) / "capevolve.yaml"
    if not spec_path.exists():
        return None
    try:
        from .harness import parse_protected_paths
        from .specfile import read_yaml
        spec = read_yaml(spec_path.read_text(encoding="utf-8")) or {}
        return parse_protected_paths(spec.get("protected_paths"))
    except Exception:  # noqa: BLE001 — an unreadable spec adds no patterns; the core seal stands
        return None


def mentions_sealed_path(command: str, *, run_dir=None) -> str | None:
    """Why a shell ``command`` that names the run's sealed files must not run, or ``None``.

    Deliberately narrow (no gold glob over a whole command line, which would refuse an
    innocent ``pytest tests/golden``): only the run's own ``splits.json`` and ``rollouts/test``
    paths, absolute or as written relative to the run dir.
    """
    if run_dir is None or not command:
        return None
    rd = _resolve(run_dir, None)
    for needle in (str(rd / "splits.json"), str(rd / "rollouts" / "test")):
        if needle in command:
            return (f"cap-evolve: refusing a command that touches {needle} — the run's sealed "
                    "test partition / held-out rollouts are not optimizer inputs.")
    return None
