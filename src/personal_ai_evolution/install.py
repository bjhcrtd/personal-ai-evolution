"""Universal agent bootstrap: install the core skill and merge a managed rules block.

Works both from a source checkout and from an installed wheel. The skill and
templates are shipped as package data under ``personal_ai_evolution/assets``;
the checkout layout is only a fallback for contributors.

No model vendor is required. ``universal`` (the default) and ``generic`` use
the self-contained workspace layout. Named host presets are optional path
shortcuts only; arbitrary agents can pass ``skills_dir`` / ``rules_file``.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

from .store import PaeError, as_paths, atomic_write_text, init_home, update_profile

PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parents[1]
ASSETS_ROOT = PACKAGE_ROOT / "assets"
BEGIN = "<!-- PAE:BEGIN -->"
END = "<!-- PAE:END -->"

HOST_SKILL_DIRS = {
    "dsh": Path(".dsh") / "skills",
    "claude": Path(".claude") / "skills",
    "codex": Path(".agents") / "skills",
    "openclaw": Path(".openclaw") / "skills",
    "hermes": Path(".hermes") / "skills",
}
UNIVERSAL_HOSTS = {"universal", "generic"}


def skill_source() -> Path:
    """Return the core skill directory, preferring packaged assets."""
    for candidate in (ASSETS_ROOT / "skills" / "personal-ai-evolution",
                      REPO_ROOT / "skills" / "personal-ai-evolution"):
        if (candidate / "SKILL.md").is_file():
            return candidate
    raise PaeError("找不到核心技能源目录；请重新安装 personal-ai-evolution 包")


def templates_source() -> Path:
    """Return the templates directory, preferring packaged assets."""
    for candidate in (ASSETS_ROOT / "templates", REPO_ROOT / "templates"):
        if (candidate / "fragments" / "AGENTS.fragment.md").is_file():
            return candidate
    raise PaeError("找不到项目模板目录；请重新安装 personal-ai-evolution 包")


def launcher_command() -> str:
    """The documented CLI command written into agent instruction files."""
    return "pae"


def fallback_command() -> str:
    """A command that works even when the console script is not on PATH."""
    if (REPO_ROOT / "pae.py").is_file():
        return f'"{sys.executable}" "{REPO_ROOT / "pae.py"}"'
    return f'"{sys.executable}" -m personal_ai_evolution'


def merge_managed_block(existing: str, block: str) -> str:
    existing = existing or ""
    if BEGIN in existing or END in existing:
        start = existing.find(BEGIN)
        end = existing.find(END)
        if start < 0 or end < 0 or end < start:
            raise PaeError("规则文件中的 PAE 标记不成对；请修复后重试，安装器不会猜测覆盖")
        updated = existing[:start] + block + existing[end + len(END):]
        return updated.rstrip() + "\n"
    prefix = existing.rstrip()
    return (prefix + "\n\n" if prefix else "") + block + "\n"


def bootstrap(home, host: str = "universal", workspace=None, skills_dir=None, rules_file=None,
              profile_fields=None, user_home=None, dry_run: bool = False) -> dict:
    host = (host or "universal").strip().lower()
    if host not in {*HOST_SKILL_DIRS, *UNIVERSAL_HOSTS}:
        raise PaeError(f"未知宿主: {host}")
    # universal / generic: plain Markdown + workspace files, no vendor runtime.
    adapter = "generic" if host in UNIVERSAL_HOSTS else host
    p = as_paths(home) if dry_run else init_home(home, profile_fields=profile_fields)
    workspace_path = Path(workspace or Path.cwd()).expanduser().resolve()
    user_home_path = Path(user_home or Path.home()).expanduser().resolve()
    if skills_dir:
        target_root = Path(skills_dir).expanduser().resolve()
    elif adapter == "generic":
        target_root = workspace_path / "skills"
    else:
        target_root = user_home_path / HOST_SKILL_DIRS[host]
    target_skill = target_root / "personal-ai-evolution"
    source = skill_source()
    if rules_file:
        rule_path = Path(rules_file).expanduser().resolve()
    else:
        rule_path = workspace_path / ("CLAUDE.md" if adapter == "claude" else "AGENTS.md")
    template_name = "CLAUDE.fragment.md" if adapter == "claude" else "AGENTS.fragment.md"
    template = (templates_source() / "fragments" / template_name).read_text(encoding="utf-8")
    fallback = fallback_command()
    if shutil.which(launcher_command()):
        fallback_note = f"`pae` is on PATH; if a host shell cannot see it, use `{fallback}` with the same subcommands."
    else:
        fallback_note = f"If `pae` is not on PATH yet, replace `pae` in the examples with `{fallback}` (or run `python -m pip install -e .`)."
    template = (template.replace("{{PAE_CMD}}", launcher_command())
                .replace("{{PAE_HOME}}", str(p.home))
                .replace("{{PAE_FALLBACK}}", fallback_note))
    block = f"{BEGIN}\n{template.rstrip()}\n{END}"
    existing = rule_path.read_text(encoding="utf-8") if rule_path.exists() else ""
    updated = merge_managed_block(existing, block)
    action = "updated" if rule_path.exists() else "created"
    if dry_run:
        return {"home": str(p.home), "host": host, "skill_source": str(source),
                "skill_target": str(target_skill), "rules_file": str(rule_path),
                "rules_action": "would_" + action, "launcher": launcher_command(),
                "fallback_launcher": fallback, "workspace": str(workspace_path), "persona": str(p.persona), "dry_run": True}
    target_root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, target_skill, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
    atomic_write_text(rule_path, updated)
    update_profile(p, {})  # keeps profile timestamp consistent
    return {"home": str(p.home), "host": host, "skill_source": str(source), "skill_target": str(target_skill),
            "rules_file": str(rule_path), "rules_action": action, "launcher": launcher_command(),
            "fallback_launcher": fallback, "workspace": str(workspace_path), "persona": str(p.persona)}
