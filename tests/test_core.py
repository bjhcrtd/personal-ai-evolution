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

from personal_ai_evolution import engine, install, memory, recommend, skills, worker  # noqa: E402
from personal_ai_evolution.store import (  # noqa: E402
    PaeError, init_home, load_config, load_json, load_profile, set_config_value, update_profile,
)

PY = f'"{sys.executable}"'


class TempHome(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.home = Path(self.tmp.name) / "vault"
        init_home(self.home, {"display_name": "Tester", "language": "zh-CN", "interests": ["security"], "reply_format": "先结论后证据"})

    def tearDown(self):
        self.tmp.cleanup()

    def completed(self, title="回归测试", tags=None, summary="完成交付并通过检查"):
        run = engine.start_run(self.home, title, tags=tags or ["qa"], checks=[])
        engine.verify_run(self.home, run["id"], add_checks=[{"type": "attest", "value": "Read back the deliverable and checked it against acceptance criteria"}])
        return engine.close_run(self.home, run["id"], summary, lessons=["先写可执行的验收检查"], improvements=["把检查命令放进任务模板"])


class MemoryTests(TempHome):
    def test_add_dedupe_and_pin(self):
        first, created = memory.add_memory(self.home, "fact", "项目使用 Python  3.11", tags=["env"])
        again, created2 = memory.add_memory(self.home, "fact", "项目使用 Python 3.11", tags=["env"])
        self.assertTrue(created)
        self.assertFalse(created2)
        self.assertEqual(first["id"], again["id"])
        self.assertEqual(again["seen_count"], 2)
        pinned, _ = memory.add_memory(self.home, "criterion", "不要删除未确认的数据", pinned=True)
        hits = memory.recall_memories(self.home, "完全无关的问题", always_pinned=True)
        self.assertIn(pinned["id"], [h["id"] for h in hits])

    def test_key_supersedes_and_preserves_history(self):
        old, _ = memory.add_memory(self.home, "preference", "默认用中文回复", key="reply.lang")
        new, _ = memory.add_memory(self.home, "preference", "默认用英文回复", key="reply.lang")
        events = memory.load_memories(self.home)
        self.assertFalse(next(e for e in events if e["id"] == old["id"])["active"])
        self.assertEqual(next(e for e in events if e["id"] == new["id"])["supersedes"], old["id"])
        active = memory.recall_memories(self.home, "回复语言 中文 英文")
        self.assertNotIn(old["id"], [e["id"] for e in active])
        self.assertIn(new["id"], [e["id"] for e in active])

    def test_cjk_recall_and_markdown_index(self):
        memory.add_memory(self.home, "lesson", "端口被占用时先查监听进程再重启服务", tags=["部署", "排障"])
        hits = memory.recall_memories(self.home, "部署失败 端口占用")
        self.assertTrue(hits)
        self.assertIn("端口", hits[0]["text"])
        text = (self.home / "memory" / "MEMORY.md").read_text(encoding="utf-8")
        self.assertIn("端口被占用", text)
        self.assertIn("Standing constraints", text)
        self.assertIn("先结论后证据", text)

    def test_invalid_input_rejected(self):
        with self.assertRaises(PaeError):
            memory.add_memory(self.home, "unknown", "x")
        with self.assertRaises(PaeError):
            memory.add_memory(self.home, "fact", "   ")


class WorkflowTests(TempHome):
    def test_start_recall_snapshot_and_ledger(self):
        memory.add_memory(self.home, "lesson", "部署失败先检查端口占用", tags=["deploy"])
        run = engine.start_run(self.home, "排查部署端口失败", tags=["deploy"], checks=[{"type": "file", "value": "missing.txt"}])
        self.assertTrue(run["recall"]["memories"])
        self.assertEqual(run["recall"]["profile"]["reply_format"], "先结论后证据")
        self.assertEqual(run["state"], "open")
        update_profile(self.home, {"reply_format": "被修改后的格式"})
        stored = engine.load_run(self.home, run["id"])
        self.assertEqual(stored["recall"]["profile"]["reply_format"], "先结论后证据")
        events = [r["event"] for r in [json.loads(line) for line in (self.home / "ledger.jsonl").read_text(encoding="utf-8").splitlines()]]
        self.assertEqual(events, ["run.started"])

    def test_completed_requires_passing_verification(self):
        run = engine.start_run(self.home, "写报告")
        with self.assertRaises(PaeError):
            engine.close_run(self.home, run["id"], "已写报告")
        failed = engine.verify_run(self.home, run["id"], add_checks=[{"type": "cmd", "value": f'{PY} -c "import sys; sys.exit(3)"'}])
        self.assertFalse(failed["verification"]["passed"])
        self.assertEqual(failed["state"], "open")
        with self.assertRaises(PaeError):
            engine.close_run(self.home, run["id"], "已写报告")
        # A later passing check must not erase an earlier failing check on the same run.
        still_failed = engine.verify_run(self.home, run["id"], add_checks=[{"type": "attest", "value": "Read the report back and mapped every requirement to a paragraph"}])
        self.assertFalse(still_failed["verification"]["passed"])
        passed_run = engine.start_run(self.home, "写报告（复验通过）")
        passed = engine.verify_run(self.home, passed_run["id"], add_checks=[{"type": "attest", "value": "Read the report back and mapped every requirement to a paragraph"}])
        self.assertTrue(passed["verification"]["passed"])
        closed = engine.close_run(self.home, passed_run["id"], "已写报告", problems=["报告引用旧数据|未刷新来源|先重跑统计再引用"], lessons=["交付前重新生成引用"], improvements=["报告模板加入来源时间戳"], evidence=["report.md"])
        self.assertEqual(closed["state"], "closed")
        kinds = {e["kind"] for e in memory.load_memories(self.home)}
        self.assertTrue({"outcome", "lesson", "pitfall", "criterion"}.issubset(kinds))
        with self.assertRaises(PaeError):
            engine.verify_run(self.home, passed_run["id"], add_checks=[{"type": "attest", "value": "another check after closed"}])
        with self.assertRaises(PaeError):
            engine.close_run(self.home, passed_run["id"], "重复关闭")

    def test_file_check_and_partial_blocked(self):
        target = self.home / "out.txt"
        target.write_text("delivered", encoding="utf-8")
        run = engine.start_run(self.home, "写文件", checks=[{"type": "file", "value": str(target)}])
        engine.verify_run(self.home, run["id"])
        self.assertTrue(engine.load_run(self.home, run["id"])["verification"]["passed"])
        partial = engine.start_run(self.home, "只完成一半")
        engine.verify_run(self.home, partial["id"], add_checks=[{"type": "attest", "value": "Part read-back confirmed only half the requested items exist"}])
        with self.assertRaises(PaeError):
            engine.close_run(self.home, partial["id"], "完成一半", status="partial")
        closed = engine.close_run(self.home, partial["id"], "完成一半", status="partial", limits=["剩余三项未验证"])
        self.assertEqual(closed["status"], "partial")
        blocked = engine.start_run(self.home, "等待外部账号")
        with self.assertRaises(PaeError):
            engine.close_run(self.home, blocked["id"], "无法继续", status="blocked")
        closed_blocked = engine.close_run(self.home, blocked["id"], "无法继续", status="blocked", blocker="缺少外部平台登录凭据")
        self.assertEqual(closed_blocked["status"], "blocked")


class SkillTests(TempHome):
    def propose(self, run_id, name="api-regression-check"):
        return skills.propose_skill(
            self.home, run_id, name, "新增接口需要做回归验证",
            ["启动测试服务并等待健康检查通过", "运行接口契约测试", "保存失败请求与响应证据"],
            "测试命令退出码为 0 且证据文件非空", pitfalls=["不要用生产数据做回归"], tags=["api", "qa"],
        )

    def test_two_verified_runs_promote(self):
        first = self.completed("接口回归一", ["api"])
        result = self.propose(first["id"])
        self.assertFalse(result["promoted"])
        self.assertEqual(result["evidence_count"], 1)
        self.assertEqual(skills.list_skills(self.home), [])
        second = self.completed("接口回归二", ["api"])
        result = self.propose(second["id"])
        self.assertTrue(result["promoted"])
        entry = skills.get_skill(self.home, "api-regression-check")
        body = (self.home / entry["path"]).read_text(encoding="utf-8")
        self.assertTrue(body.startswith("---\nname: api-regression-check\ndescription: "))
        self.assertIn("## Procedure", body)
        self.assertIn("Verified run IDs", body)
        self.assertEqual(len(entry["verified_runs"]), 2)
        with self.assertRaises(PaeError):
            self.propose(second["id"])

    def test_same_run_twice_does_not_promote(self):
        run = self.completed("接口回归一", ["api"])
        self.propose(run["id"])
        result = self.propose(run["id"])
        self.assertFalse(result["promoted"])
        self.assertEqual(result["evidence_count"], 1)

    def test_only_verified_completed_runs_accepted(self):
        open_run = engine.start_run(self.home, "未完成")
        with self.assertRaises(PaeError):
            self.propose(open_run["id"])
        blocked = engine.start_run(self.home, "受阻")
        engine.close_run(self.home, blocked["id"], "缺账号", status="blocked", blocker="缺少账号")
        with self.assertRaises(PaeError):
            self.propose(blocked["id"])
        run = self.completed("接口回归一", ["api"])
        with self.assertRaises(PaeError):
            skills.propose_skill(self.home, run["id"], "Bad Name", "x", ["a", "b"], "v")
        with self.assertRaises(PaeError):
            skills.propose_skill(self.home, run["id"], "valid-name", "x", ["只有一步"], "v")

    def test_threshold_one_and_remembered_skill_on_start(self):
        set_config_value(self.home, "skill_promotion_threshold", 1)
        run = self.completed("接口回归一", ["api"])
        result = self.propose(run["id"])
        self.assertTrue(result["promoted"])
        recalled = skills.recall_skills(self.home, "接口 回归 测试 api")
        self.assertEqual(recalled[0]["name"], "api-regression-check")
        next_run = engine.start_run(self.home, "接口回归再验证", tags=["api"])
        self.assertIn("api-regression-check", [s["name"] for s in next_run["recall"]["skills"]])


class RecommendTests(TempHome):
    def test_parse_and_conditional_recommendation(self):
        gh = recommend.parse_github_payload({"items": [{"full_name": "acme/demo", "html_url": "https://github.com/acme/demo", "description": "Demo", "stargazers_count": 42}]}, "demo")
        self.assertEqual(gh[0]["locator"], "acme/demo")
        sh = recommend.parse_skillhub_output(json.dumps({"results": [{"slug": "@tools/demo", "publicSlug": "demo", "name": "Demo Skill", "description": "d", "version": "1.0.0", "namespace": "tools"}]}), "demo")
        self.assertEqual(sh[0]["locator"], "skillhub:@tools/demo")
        self.assertEqual(sh[0]["install"], "skillhub install demo --namespace tools")
        run = self.completed("分析依赖漏洞")
        calls = []
        def fake_github(query, limit=2):
            calls.append(query)
            return gh
        def fake_skillhub(query, limit=2):
            return sh
        record = recommend.recommend_for_run(self.home, run["id"], "缺少漏洞扫描工具", ["vulnerability scanner"], limit=2, github_searcher=fake_github, skillhub_searcher=fake_skillhub)
        self.assertEqual(len(record["items"]), 2)
        self.assertEqual({i["source"] for i in record["items"]}, {"github", "skillhub"})
        self.assertEqual(record["profile_interests"], ["security"])
        stored = engine.load_run(self.home, run["id"])
        self.assertEqual(len(stored["recommendations"]), 1)
        record2 = recommend.recommend_for_run(self.home, run["id"], "缺少其他工具", ["other"], limit=2, github_searcher=lambda q, limit=2: (_ for _ in ()).throw(RuntimeError("offline")), skillhub_searcher=fake_skillhub)
        self.assertEqual(len(record2["items"]), 1)
        self.assertEqual(record2["errors"][0]["source"], "github")
        with self.assertRaises(PaeError):
            recommend.recommend_for_run(self.home, engine.start_run(self.home, "未关闭任务")["id"], "缺口")

    def test_requires_closed_run_and_gap(self):
        run = engine.start_run(self.home, "未关闭")
        with self.assertRaises(PaeError):
            recommend.recommend_for_run(self.home, run["id"], "gap")
        done = self.completed("完成")
        with self.assertRaises(PaeError):
            recommend.recommend_for_run(self.home, done["id"], "  ")


class WorkerAndInstallTests(TempHome):
    def test_bootstrap_is_idempotent_and_preserves_rules(self):
        ws = Path(self.tmp.name) / "workspace"
        ws.mkdir()
        rule = ws / "AGENTS.md"
        rule.write_text("# Team rules\n\nKeep this line.\n", encoding="utf-8")
        skills_root = Path(self.tmp.name) / "agent-skills"
        first = install.bootstrap(self.home, host="codex", workspace=ws, skills_dir=skills_root)
        self.assertTrue((skills_root / "personal-ai-evolution" / "SKILL.md").exists())
        self.assertTrue((skills_root / "personal-ai-evolution" / "references" / "protocol.md").exists())
        text = rule.read_text(encoding="utf-8")
        self.assertIn("Keep this line.", text)
        self.assertEqual(text.count("<!-- PAE:BEGIN -->"), 1)
        self.assertIn("pae start", text)
        second = install.bootstrap(self.home, host="codex", workspace=ws, skills_dir=skills_root)
        self.assertEqual(second["rules_action"], "updated")
        self.assertEqual(rule.read_text(encoding="utf-8").count("<!-- PAE:BEGIN -->"), 1)
        self.assertEqual(rule.read_text(encoding="utf-8").count("<!-- PAE:END -->"), 1)

    def test_claude_uses_claude_md_and_preserves_unrelated_content(self):
        ws = Path(self.tmp.name) / "claude-ws"
        ws.mkdir()
        (ws / "CLAUDE.md").write_text("# Mine\n\nCustom.\n", encoding="utf-8")
        result = install.bootstrap(self.home, host="claude", workspace=ws, skills_dir=Path(self.tmp.name) / "cskills")
        self.assertEqual(Path(result["rules_file"]).name, "CLAUDE.md")
        self.assertIn("Custom.", (ws / "CLAUDE.md").read_text(encoding="utf-8"))

    def test_queue_worker_runs_fake_agent_and_promotes_after_two_runs(self):
        ws = Path(self.tmp.name) / "job"
        ws.mkdir()
        set_config_value(self.home, "runner.argv", [sys.executable, str(ROOT / "tests" / "fake_agent.py")])
        set_config_value(self.home, "runner.timeout_sec", 60)
        tasks = []
        for title in ("Generate report A", "Generate report B"):
            tasks.append(worker.add_task(self.home, title, goal="Write result.txt", tags=["artifact"], checks=[{"type": "file", "value": "result.txt"}], cwd=str(ws)))
        result = worker.process_one(self.home)
        self.assertTrue(result["processed"])
        self.assertEqual(result["task"]["status"], "done")
        self.assertEqual((ws / "result.txt").read_text(encoding="utf-8").strip(), "Generate report A")
        self.assertEqual(skills.list_skills(self.home), [])
        result2 = worker.process_one(self.home)
        self.assertEqual(result2["task"]["status"], "done")
        self.assertEqual((ws / "result.txt").read_text(encoding="utf-8").strip(), "Generate report B")
        self.assertEqual([s["name"] for s in skills.list_skills(self.home)], ["create-result-artifact"])
        self.assertFalse(worker.process_one(self.home)["processed"])
        tasks_after = worker.load_tasks(self.home)
        self.assertTrue(all(t["status"] == "done" for t in tasks_after))

    def test_worker_without_runner_is_explicit_error(self):
        ws = Path(self.tmp.name) / "job2"
        ws.mkdir()
        worker.add_task(self.home, "No runner", cwd=str(ws))
        with self.assertRaises(PaeError):
            worker.process_one(self.home)

    def test_patrol_and_status(self):
        run = self.completed("巡检样本")
        report = engine.patrol(self.home, stale_hours=0)
        self.assertEqual(report["active_skills"], 0)
        self.assertTrue(Path(report["report_files"][0]).exists())
        self.assertEqual(report["stale_runs"], [])


class CliTests(TempHome):
    def run_cli(self, *args, input=None):
        env = os.environ.copy()
        env.pop("PAE_HOME", None)
        return subprocess.run([sys.executable, str(ROOT / "pae.py"), "--home", str(Path(self.tmp.name) / "cli-vault"), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", input=input, env=env)

    def test_cli_full_lifecycle_and_markers(self):
        r = self.run_cli("init", "--name", "CLI User", "--interest", "security")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.run_cli("remember", "用户要求回复先给结论", "--kind", "preference", "--pin").returncode, 0)
        r = self.run_cli("start", "漏洞验证脚本", "--tag", "security")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("━━━ 跑前查取 ━━━", r.stdout)
        self.assertIn("用户要求回复先给结论", r.stdout)
        run_id = json.loads(self.run_cli("start", "临时任务", "--json").stdout)["id"]
        target = Path(self.tmp.name) / "cli-vault" / "artifact.txt"
        target.write_text("ok", encoding="utf-8")
        r = self.run_cli("verify", run_id, "--add-file", str(target))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("PASS", r.stdout)
        r = self.run_cli("close", run_id, "--summary", "交付产物", "--lesson", "先落盘再声明完成", "--problem", "脚本未检查退出码|只看最后一行输出|同时校验退出码与关键输出", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        closed = json.loads(r.stdout)
        self.assertEqual(closed["status"], "completed")
        r = self.run_cli("skill", "propose", run_id, "--name", "cli-demo-skill", "--when-to-use", "需要验证命令行产物", "--procedure", "生成输出文件", "--procedure", "校验文件存在且非空", "--verification", "文件检查通过")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("尚未晋升", r.stdout)
        r = self.run_cli("close", run_id, "--summary", "重复关闭")
        self.assertEqual(r.returncode, 2)
        r = self.run_cli("status", "--json")
        self.assertEqual(r.returncode, 0)
        self.assertGreaterEqual(json.loads(r.stdout)["closed_runs"], 1)


if __name__ == "__main__":
    unittest.main()
