"""Packaging, bootstrap and host-merging guarantees (stdlib unittest only)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from personal_ai_evolution import install  # noqa: E402
from personal_ai_evolution.store import PaeError  # noqa: E402


def _asset_files(root: Path) -> dict[str, bytes]:
    ignored_dirs = {"__pycache__"}
    ignored_suffixes = {".pyc", ".pyo"}
    result = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix in ignored_suffixes or ignored_dirs.intersection(path.parts):
            continue
        result[path.relative_to(root).as_posix()] = path.read_bytes()
    return result


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pae-install-")
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        env = os.environ.copy()
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(ROOT / "src") + (os.pathsep + existing if existing else "")
        return subprocess.run(
            [sys.executable, str(ROOT / "pae.py"), *args],
            cwd=str(ROOT), env=env, capture_output=True, text=True, encoding="utf-8", timeout=45,
        )

    def test_packaged_assets_are_the_source_and_have_no_drift(self):
        self.assertEqual(install.skill_source(), install.ASSETS_ROOT / "skills" / "personal-ai-evolution")
        self.assertEqual(install.templates_source(), install.ASSETS_ROOT / "templates")
        self.assertEqual(
            _asset_files(ROOT / "skills" / "personal-ai-evolution"),
            _asset_files(install.ASSETS_ROOT / "skills" / "personal-ai-evolution"),
            "源码 skills/ 与打包 assets/ 不一致；发布前重新同步包内资源",
        )
        self.assertEqual(
            _asset_files(ROOT / "templates"),
            _asset_files(install.ASSETS_ROOT / "templates"),
            "源码 templates/ 与打包 assets/ 不一致；发布前重新同步包内资源",
        )

    def test_install_dry_run_creates_nothing(self):
        home, workspace = self.root / "home", self.root / "workspace"
        skills, rules = self.root / "skills-target", self.root / "rules" / "AGENTS.md"
        workspace.mkdir()
        result = self.run_cli(
            "--home", str(home), "install", "--host", "codex",
            "--workspace", str(workspace), "--skills-dir", str(skills), "--rules-file", str(rules),
            "--dry-run", "--json", "--interest", "security research",
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["dry_run"])
        self.assertEqual(payload["rules_action"], "would_created")
        self.assertEqual(payload["skill_target"], str(skills.resolve() / "personal-ai-evolution"))
        self.assertFalse(home.exists(), "dry-run 不应初始化 home")
        self.assertFalse(skills.exists(), "dry-run 不应写技能目录")
        self.assertFalse(rules.exists(), "dry-run 不应写规则文件")

    def test_install_alias_merges_idempotently_and_preserves_user_rules(self):
        home, workspace = self.root / "home", self.root / "workspace"
        skills, rules = self.root / "skills-target", self.root / "rules" / "AGENTS.md"
        workspace.mkdir()
        rules.parent.mkdir()
        rules.write_text("# 用户自己的规则\n\nKEEP-MY-RULE\n", encoding="utf-8")
        args = [
            "--home", str(home), "install", "--host", "openclaw",
            "--workspace", str(workspace), "--skills-dir", str(skills), "--rules-file", str(rules),
            "--name", "QA Owner", "--language", "zh-CN", "--reply-format", "先结论后证据",
            "--interest", "vulnerability research", "--constraint", "不编造执行结果", "--json",
        ]
        first = self.run_cli(*args)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        payload = json.loads(first.stdout)
        self.assertEqual(payload["rules_action"], "updated")
        self.assertEqual(payload["host"], "openclaw")
        installed = Path(payload["skill_target"])
        self.assertTrue((installed / "SKILL.md").is_file())
        self.assertTrue((installed / "references" / "protocol.md").is_file())
        self.assertTrue((installed / "references" / "memory-model.md").is_file())
        copied_rule = rules.read_text(encoding="utf-8")
        self.assertIn("KEEP-MY-RULE", copied_rule)
        self.assertEqual(copied_rule.count(install.BEGIN), 1)
        self.assertEqual(copied_rule.count(install.END), 1)
        self.assertNotIn("{{PAE_", copied_rule)
        self.assertIn("跑前查取", copied_rule)
        self.assertIn(str(home.resolve()), copied_rule)
        profile = json.loads((home / "profile.json").read_text(encoding="utf-8"))
        self.assertEqual(profile["display_name"], "QA Owner")
        self.assertEqual(profile["reply_format"], "先结论后证据")
        self.assertIn("vulnerability research", profile["interests"])
        # A second run updates the managed block in place; it never duplicates or drops user text.
        second = self.run_cli(*args)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        again = rules.read_text(encoding="utf-8")
        self.assertEqual(again.count(install.BEGIN), 1)
        self.assertEqual(again, copied_rule)
        self.assertIn("KEEP-MY-RULE", again)

    def test_default_install_is_universal_for_any_model_or_agent(self):
        home, workspace = self.root / "home", self.root / "workspace"
        workspace.mkdir()
        result = self.run_cli("--home", str(home), "install", "--workspace", str(workspace), "--json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["host"], "universal")
        self.assertEqual(Path(payload["skill_target"]), (workspace / "skills" / "personal-ai-evolution").resolve())
        self.assertEqual(Path(payload["rules_file"]), (workspace / "AGENTS.md").resolve())
        self.assertTrue((workspace / "skills" / "personal-ai-evolution" / "SKILL.md").is_file())
        rules = (workspace / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("Mandatory loop", rules)
        self.assertNotIn("{{PAE_", rules)
        self.assertNotIn("Claude Code", rules)
        self.assertNotIn("Codex", rules)

    def test_malformed_managed_markers_are_rejected(self):
        with self.assertRaises(PaeError):
            install.merge_managed_block("before\n" + install.BEGIN + "\nuser text", "block")
        with self.assertRaises(PaeError):
            install.merge_managed_block(install.END + "\n" + install.BEGIN, "block")


if __name__ == "__main__":
    unittest.main()
