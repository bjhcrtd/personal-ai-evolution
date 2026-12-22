from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from personal_ai_evolution import engine, persona, skills  # noqa: E402
from personal_ai_evolution.store import init_home, load_profile, update_profile  # noqa: E402


def run_cli(*args):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(ROOT / "pae.py"), *args],
        cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
    )


class PersonaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_fixed_card_is_shared_but_capabilities_are_isolated(self):
        alice, bob, plain = self.root / "alice", self.root / "bob", self.root / "plain"
        init_home(alice, {
            "display_name": "小安", "language": "zh-CN", "interests": ["安全研究"],
            "domains": ["代码评审"], "capabilities": ["熟悉 Python 与 SQL"],
        })
        init_home(bob, {
            "display_name": "小北", "language": "en", "interests": ["数据分析"],
            "capabilities": ["熟悉 R 与统计"],
        })
        init_home(plain, {})

        a = persona.build_persona(alice)
        b = persona.build_persona(bob)
        p = persona.build_persona(plain)
        self.assertEqual(a["preset_id"], "dafeiyu-personal-steward")
        self.assertEqual(b["preset_id"], a["preset_id"])
        self.assertEqual(a["identity"]["display_name"], "大肥鱼 · 个人总管")
        self.assertEqual(b["identity"], a["identity"])
        self.assertEqual(a["mode"], "personalized")
        self.assertEqual(p["mode"], "base")
        self.assertEqual(a["declared_capabilities"], ["熟悉 Python 与 SQL"])
        self.assertEqual(b["declared_capabilities"], ["熟悉 R 与统计"])
        self.assertTrue(any("熟悉 Python 与 SQL" in item for item in a["capabilities"]["effective"]))
        self.assertFalse(any("熟悉 R 与统计" in item for item in a["capabilities"]["effective"]))
        self.assertFalse(any("熟悉 Python 与 SQL" in item for item in b["capabilities"]["effective"]))
        self.assertEqual(p["capabilities"]["effective"], p["capabilities"]["baseline"])
        alice_file = (alice / "PERSONA.md").read_text(encoding="utf-8")
        bob_file = (bob / "PERSONA.md").read_text(encoding="utf-8")
        self.assertIn("大肥鱼 · 个人总管", alice_file)
        self.assertIn("熟悉 Python 与 SQL", alice_file)
        self.assertNotIn("熟悉 R 与统计", alice_file)
        self.assertIn("熟悉 R 与统计", bob_file)
        self.assertNotIn("熟悉 Python 与 SQL", bob_file)
        self.assertNotIn("安全研究", bob_file)

    def test_promoted_skill_enters_owner_view_and_inactive_is_excluded(self):
        alice, bob = self.root / "alice", self.root / "bob"
        init_home(alice, {"capabilities": ["熟悉 Python"]})
        init_home(bob, {"capabilities": ["熟悉 Go"]})
        name = "contract-regression-check"

        def complete(title):
            run = engine.start_run(alice, title, tags=["qa"])
            engine.verify_run(alice, run["id"], add_checks=[{
                "type": "attest", "value": "Read the report back and checked it against the contract",
            }])
            engine.close_run(alice, run["id"], "完成并通过检查", lessons=["先写可执行验收"], improvements=["固定检查模板"])
            return run["id"]

        kwargs = dict(
            name=name, when_to_use="接口回归或契约校验时",
            procedure=["列出输入输出契约", "执行复验并记录证据"], verification="在两次独立任务中通过同一检查",
        )
        first = skills.propose_skill(alice, complete("接口 回归 第一次"), **kwargs)
        self.assertFalse(first["promoted"])
        before = persona.build_persona(alice)
        self.assertNotIn(name, before["capabilities"]["learned"])
        second = skills.propose_skill(alice, complete("接口 回归 第二次"), **kwargs)
        self.assertTrue(second["promoted"])
        after = persona.build_persona(alice)
        self.assertIn(name, after["capabilities"]["learned"])
        self.assertTrue(any(item["name"] == name for item in after["promoted_skills"]))
        self.assertIn(name, (alice / "PERSONA.md").read_text(encoding="utf-8"))
        self.assertNotIn(name, persona.build_persona(bob)["capabilities"]["learned"])
        self.assertNotIn(name, (bob / "PERSONA.md").read_text(encoding="utf-8"))

        registry_path = alice / "skills" / "registry.json"
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        next(item for item in registry["skills"] if item["name"] == name)["status"] = "retired"
        registry_path.write_text(json.dumps(registry, ensure_ascii=False), encoding="utf-8")
        persona.render_persona_md(alice)
        retired = persona.build_persona(alice)
        self.assertNotIn(name, retired["capabilities"]["learned"])
        self.assertNotIn(name, (alice / "PERSONA.md").read_text(encoding="utf-8"))

    def test_cli_capability_update_and_run_snapshot(self):
        home = self.root / "vault"
        created = run_cli("--home", str(home), "init", "--name", "测试者", "--capability", "会写单元测试", "--json")
        self.assertEqual(created.returncode, 0, created.stderr)
        created_data = json.loads(created.stdout)
        self.assertTrue(Path(created_data["persona"]).exists())
        self.assertIn("会写单元测试", Path(created_data["persona"]).read_text(encoding="utf-8"))
        self.assertEqual(load_profile(home)["capabilities"], ["会写单元测试"])

        updated = run_cli("--home", str(home), "profile", "set", "--add-capability", "熟悉 SQLite", "--json")
        self.assertEqual(updated.returncode, 0, updated.stderr)
        self.assertEqual(json.loads(updated.stdout)["capabilities"], ["会写单元测试", "熟悉 SQLite"])
        self.assertIn("熟悉 SQLite", (home / "PERSONA.md").read_text(encoding="utf-8"))
        viewed = run_cli("--home", str(home), "persona", "--json")
        self.assertEqual(viewed.returncode, 0, viewed.stderr)
        view = json.loads(viewed.stdout)
        self.assertEqual(view["identity"]["display_name"], "大肥鱼 · 个人总管")
        self.assertEqual(view["declared_capabilities"], ["会写单元测试", "熟悉 SQLite"])

        first = engine.start_run(home, "使用当前档案执行任务")
        update_profile(home, {"capabilities": ["熟悉 Docker"]})
        second = engine.start_run(home, "档案修改后的任务")
        stored_first = engine.load_run(home, first["id"])
        stored_second = engine.load_run(home, second["id"])
        self.assertEqual(stored_first["recall"]["persona"]["declared_capabilities"], ["会写单元测试", "熟悉 SQLite"])
        self.assertEqual(stored_first["recall"]["profile"]["capabilities"], ["会写单元测试", "熟悉 SQLite"])
        self.assertEqual(stored_second["recall"]["persona"]["declared_capabilities"], ["熟悉 Docker"])
        self.assertIn("熟悉 Docker", (home / "PERSONA.md").read_text(encoding="utf-8"))
        self.assertNotIn("会写单元测试", (home / "PERSONA.md").read_text(encoding="utf-8"))

    def test_cli_persona_requires_initialization(self):
        missing = self.root / "missing"
        result = run_cli("--home", str(missing), "persona", "--json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("记忆库尚未初始化", result.stderr)
        self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()
