"""Regression fixtures taken from live SkillHub/GitHub response shapes."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from personal_ai_evolution import engine, recommend  # noqa: E402
from personal_ai_evolution.store import init_home  # noqa: E402


class RecommendLiveShapeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pae-recommend-", ignore_cleanup_errors=True)
        self.home = Path(self.tmp.name) / "vault"
        init_home(self.home, {"interests": ["security research"], "language": "zh-CN"})
        run = engine.start_run(self.home, "推荐回归", tags=["security"])
        engine.verify_run(self.home, run["id"], add_checks=[{"type": "attest", "value": "fixture verified"}])
        self.run = engine.close_run(self.home, run["id"], "完成 fixture 验证", lessons=["用真实返回形状写回归"])

    def tearDown(self):
        self.tmp.cleanup()

    def test_live_namespace_object_uses_handle_for_install_command(self):
        payload = {
            "query": "security audit",
            "count": 1,
            "results": [{
                "slug": "@clawhub_leek-w/ai-security-audit",
                "publicSlug": "ai-security-audit",
                "name": "Ai Security Audit",
                "description": "Audit exposed AI service endpoints.",
                "version": "0.1.0",
                "source": "community",
                "namespace": {
                    "canonicalName": "@clawhub_leek-w/ai-security-audit",
                    "displayName": "leek-w",
                    "handle": "clawhub_leek-w",
                    "publicSlug": "ai-security-audit",
                },
            }],
            "warnings": [],
        }
        parsed = recommend.parse_skillhub_output(json.dumps(payload), "security audit")
        self.assertEqual(len(parsed), 1)
        item = parsed[0]
        self.assertEqual(item["locator"], "skillhub:@clawhub_leek-w/ai-security-audit")
        self.assertEqual(item["namespace"], "clawhub_leek-w")
        self.assertEqual(item["install"], "skillhub install ai-security-audit --namespace clawhub_leek-w")
        self.assertNotIn("{", item["install"])
        self.assertNotIn("displayName", item["install"])
        formatted = recommend.format_recommendations({"gap": "缺少安全审计能力", "items": parsed, "errors": []})
        self.assertIn("skillhub install ai-security-audit --namespace clawhub_leek-w", formatted)
        self.assertIn("skillhub:@clawhub_leek-w/ai-security-audit", formatted)

    def test_legacy_string_namespace_still_supported(self):
        payload = {"results": [{"slug": "@tools/demo", "publicSlug": "demo", "name": "Demo", "namespace": "tools"}]}
        item = recommend.parse_skillhub_output(json.dumps(payload), "demo")[0]
        self.assertEqual(item["install"], "skillhub install demo --namespace tools")
        self.assertEqual(item["locator"], "skillhub:@tools/demo")

    def test_github_flood_cannot_starve_skillhub_and_failures_do_not_hide_source(self):
        many_github = [{
            "source": "github", "locator": f"acme/repo-{n}", "url": f"https://github.com/acme/repo-{n}",
            "title": f"acme/repo-{n}", "description": "x", "stars": 100 - n, "install": "git clone",
        } for n in range(10)]
        many_skillhub = [{
            "source": "skillhub", "locator": f"skillhub:@ns/skill-{n}", "url": None,
            "title": f"skill-{n}", "description": "y", "namespace": "ns",
            "install": f"skillhub install skill-{n} --namespace ns",
        } for n in range(10)]
        record = recommend.recommend_for_run(
            self.home, self.run["id"], "缺少漏洞验证工作流", ["vulnerability validation"],
            limit=4, github_searcher=lambda q, limit=4: many_github, skillhub_searcher=lambda q, limit=4: many_skillhub,
        )
        self.assertEqual([i["source"] for i in record["items"]], ["github", "skillhub", "github", "skillhub"])
        self.assertEqual(len(record["items"]), 4)
        self.assertEqual(record["errors"], [])
        record2 = recommend.recommend_for_run(
            self.home, self.run["id"], "缺少 fuzzing 清单", ["fuzzing checklist"], limit=3,
            github_searcher=lambda q, limit=3: many_github[:2],
            skillhub_searcher=lambda q, limit=3: many_skillhub[:1],
        )
        self.assertEqual([i["source"] for i in record2["items"]], ["github", "skillhub", "github"])
        record3 = recommend.recommend_for_run(
            self.home, self.run["id"], "GitHub 暂时不可用", ["offline"], limit=2,
            github_searcher=lambda q, limit=2: (_ for _ in ()).throw(RuntimeError("offline")),
            skillhub_searcher=lambda q, limit=2: many_skillhub[:2],
        )
        self.assertEqual([i["source"] for i in record3["items"]], ["skillhub", "skillhub"])
        self.assertEqual(record3["errors"][0]["source"], "github")


if __name__ == "__main__":
    unittest.main()
