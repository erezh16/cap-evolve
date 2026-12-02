"""`install.sh --host <non-Claude agent> --with-router` (docs/acp-agent.md Stage 8): the skills land
in that agent's skills dir, and the cap-evolve router is written into the project's always-on
instructions file once, idempotently, without touching the rest of it."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BEGIN = "<!-- cap-evolve:router:begin -->"


def _install(home: Path, *args) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "CAPEVOLVE_SKILLS_DIR"}
    env["HOME"] = str(home)
    return subprocess.run(["bash", str(REPO / "install.sh"), *args], capture_output=True,
                          text=True, env=env, timeout=300)


def test_opencode_with_router_installs_and_is_idempotent(tmp_path):
    home, proj = tmp_path / "home", tmp_path / "proj"
    proj.mkdir()
    (proj / "AGENTS.md").write_text("# My project\n\nKeep this line.\n", encoding="utf-8")
    for _ in range(2):
        p = _install(home, "--host", "opencode", "--with-router", "--project", str(proj))
        assert p.returncode == 0, p.stderr[-2000:]
    skills = home / ".config" / "opencode" / "skills"
    assert (skills / "using-cap-evolve" / "SKILL.md").exists()
    assert (skills / "optimizers" / "registry.yaml").exists()
    text = (proj / "AGENTS.md").read_text(encoding="utf-8")
    assert text.startswith("# My project\n\nKeep this line.\n")
    assert text.count(BEGIN) == 1 and text.count("<!-- cap-evolve:router:end -->") == 1
    assert "using-cap-evolve" in text and str(skills) in text
    assert "--agent-driver" in text and "no hooks" in text


def test_gemini_router_goes_to_gemini_md_and_a_new_file_is_created(tmp_path):
    home, proj = tmp_path / "home", tmp_path / "proj"
    p = _install(home, "--host", "gemini", "--with-router", "--project", str(proj))
    assert p.returncode == 0, p.stderr[-2000:]
    assert (proj / "GEMINI.md").read_text(encoding="utf-8").startswith(BEGIN)
    assert not (proj / "AGENTS.md").exists()


def test_new_host_dirs(tmp_path):
    for host, rel in (("goose", ".agents/skills"), ("cline", ".cline/skills"),
                      ("kimi-code", ".kimi-code/skills")):
        home = tmp_path / host
        p = _install(home, "--host", host)
        assert p.returncode == 0, p.stderr[-2000:]
        assert (home / rel / "using-cap-evolve" / "SKILL.md").exists(), host
