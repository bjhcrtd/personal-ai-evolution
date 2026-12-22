from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from personal_ai_evolution import engine, lineage
from personal_ai_evolution.cli import main
from personal_ai_evolution.store import PaeError, init_home


class LineageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self.tmp.name) / "vault"
        self.home = init_home(self.vault)

    def tearDown(self):
        self.tmp.cleanup()

    def node(self, **overrides):
        payload = dict(topic="晨星 升级", kind="upgrade", title="加入独立复验",
                       summary="关闭前必须真实执行验收命令。", status="verified",
                       actor="会话A", source="session-a", evidence=["reports/a.md"])
        payload.update(overrides)
        return lineage.record_node(self.home, **payload)

    def test_same_origin_replay_is_idempotent(self):
        first, created = self.node()
        again, created_again = self.node(title="加入独立复验。", summary=" 关闭前必须真实执行验收命令 ")
        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(first["id"], again["id"])
        self.assertEqual(1, len(lineage.load_nodes(self.home)))

    def test_same_claim_from_two_origins_is_a_duplicate_cluster(self):
        first, _ = self.node()
        second, created = self.node(actor="会话B", source="session-b")
        self.assertTrue(created)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["dedupe_key"], second["dedupe_key"])
        topic = lineage.status(self.home)["topics"][0]
        self.assertEqual(1, len(topic["duplicates"]))
        self.assertEqual(2, topic["duplicates"][0]["count"])

    def test_different_claims_are_not_called_duplicates(self):
        self.node()
        self.node(title="增加经验回放", summary="每周回放失败样本并记录修复。", actor="会话B", source="session-b")
        self.assertEqual([], lineage.status(self.home)["topics"][0]["duplicates"])

    def test_parent_leaves_frontier_and_remains_in_history(self):
        old, _ = self.node()
        new, _ = self.node(title="复验增加证据路径核对", summary="除退出码外还检查产物存在。",
                           status="in_progress", parents=[old["id"]])
        topic = lineage.status(self.home)["topics"][0]
        self.assertEqual([new["id"]], [n["id"] for n in topic["frontier"]])
        self.assertEqual(2, topic["total_nodes"])
        self.assertEqual(1, topic["statuses"]["verified"])

    def test_rejected_child_does_not_hide_parent(self):
        old, _ = self.node()
        self.node(title="删除全部检查", summary="直接相信模型声明。", status="rejected", parents=[old["id"]])
        topic = lineage.status(self.home)["topics"][0]
        self.assertEqual([old["id"]], [n["id"] for n in topic["frontier"]])
        self.assertEqual(1, topic["statuses"]["rejected"])

    def test_borrowed_from_is_explicit(self):
        old, _ = self.node()
        adopted, _ = self.node(title="引入回放门槛", summary="借鉴已验证的关闭规则。", actor="会话B",
                               source="session-b", borrowed_from=[old["id"]])
        adoptions = lineage.status(self.home)["topics"][0]["adoptions"]
        self.assertEqual([adopted["id"]], [a["id"] for a in adoptions])
        self.assertEqual([old["id"]], adoptions[0]["borrowed_from"])

    def test_scout_only_returns_active_frontier(self):
        old, _ = self.node()
        self.assertIn(old["id"], [n["id"] for n in lineage.scout(self.home, "晨星 复验")])
        child, _ = self.node(title="复验改为命令执行", summary="独立执行验收命令并记录退出码。", parents=[old["id"]])
        self.assertEqual([child["id"]], [n["id"] for n in lineage.scout(self.home, "晨星 复验")])
        self.assertEqual([], lineage.scout(self.home, "完全无关的量子色动力学"))
        self.assertEqual([], lineage.scout(self.home, ""))

    def test_synthesis_is_idempotent_and_parent_linked(self):
        a, _ = self.node()
        b, _ = self.node(kind="lesson", title="先复验再宣布完成", summary="退出码与产物都存在才算证据。",
                         actor="会话B", source="session-b", status="exploring")
        first = lineage.synthesize(self.home, topic="晨星 升级")
        again = lineage.synthesize(self.home, topic="晨星 升级")
        self.assertTrue(first["created"])
        self.assertFalse(again["created"])
        self.assertEqual(first["node"]["id"], again["node"]["id"])
        self.assertEqual("derived", first["node"]["status"])
        self.assertEqual("pae-lineage", first["node"]["actor"])
        self.assertEqual({a["id"], b["id"]}, set(first["node"]["parents"]))
        self.assertIn("不新增未提供的事实", first["node"]["summary"])
        self.assertTrue(Path(first["report_md"]).is_file())
        self.assertTrue(Path(first["report_json"]).is_file())
        self.assertEqual(1, len([n for n in lineage.load_nodes(self.home) if n["kind"] == "synthesis"]))

    def test_new_upgrade_creates_new_synthesis_and_keeps_old_one(self):
        first, _ = self.node()
        old = lineage.synthesize(self.home, topic="晨星 升级")["node"]
        new, _ = self.node(title="接入经验回放", summary="失败修复进入下次开工召回。", actor="会话B", source="session-b")
        report = lineage.synthesize(self.home, topic="晨星 升级")
        self.assertTrue(report["created"])
        self.assertNotEqual(old["id"], report["node"]["id"])
        self.assertNotIn(old["id"], report["node"]["basis_ids"])
        self.assertEqual({first["id"], new["id"]}, set(report["node"]["basis_ids"]))
        self.assertEqual(2, len([n for n in lineage.load_nodes(self.home) if n["kind"] == "synthesis"]))

    def test_rejected_evidence_stays_in_history_but_not_synthesis(self):
        good, _ = self.node()
        bad, _ = self.node(title="跳过验收", summary="直接关闭任务。", status="rejected", actor="会话B", source="session-b")
        report = lineage.synthesize(self.home, topic="晨星 升级")
        self.assertEqual([good["id"]], report["node"]["basis_ids"])
        self.assertNotIn(bad["id"], report["node"]["basis_ids"])
        self.assertIn(bad["id"], report["markdown"])
        self.assertNotIn("直接关闭任务", report["node"]["summary"])

    def test_ingest_accepts_cards_but_not_synthesis(self):
        path = Path(self.tmp.name) / "cards.json"
        path.write_text(json.dumps([
            {"topic":"备赛", "kind":"upgrade", "title":"题目分类", "summary":"按题型路由。", "actor":"会话A", "status":"verified"},
            {"topic":"备赛", "kind":"upgrade", "title":"题目分类", "summary":"按题型路由。", "actor":"会话B", "status":"verified"},
        ], ensure_ascii=False), encoding="utf-8")
        result = lineage.ingest_file(self.home, path)
        self.assertEqual((2, 2, 0), (result["total"], len(result["added"]), len(result["skipped"])))
        before = len(lineage.load_nodes(self.home))
        path.write_text(json.dumps([
            {"topic":"备赛", "kind":"status", "title":"正常", "summary":"合法", "actor":"A"},
            {"topic":"备赛", "kind":"synthesis", "title":"伪造汇总", "summary":"跳过证据", "actor":"A"},
        ], ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(PaeError):
            lineage.ingest_file(self.home, path)
        self.assertEqual(before, len(lineage.load_nodes(self.home)))

    def test_invalid_kind_or_status_is_rejected(self):
        with self.assertRaises(PaeError):
            self.node(kind="synthesis")
        with self.assertRaises(PaeError):
            self.node(status="magic")
        with self.assertRaises(PaeError):
            self.node(kind="bad")

    def test_cli_record_start_and_synthesize(self):
        args = ["--home", str(self.vault)]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(0, main(args + ["lineage", "record", "--topic", "晨星 升级", "--kind", "upgrade",
                                             "--title", "加入独立复验", "--summary", "执行验收命令。",
                                             "--status", "verified", "--actor", "会话A", "--json"]))
        self.assertEqual("upgrade", json.loads(buf.getvalue())["node"]["kind"])
        run = engine.start_run(self.home, "晨星升级复验", goal="继续完善复验", tags=["晨星升级"])
        self.assertEqual(1, len(run["recall"]["lineage"]))
        self.assertEqual("L-"[:2], run["recall"]["lineage"][0]["id"][:2])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(0, main(args + ["lineage", "synthesize", "--topic", "晨星 升级", "--no-write"]))
        self.assertIn("递归成果报告", buf.getvalue())
        self.assertIn("加入独立复验", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
