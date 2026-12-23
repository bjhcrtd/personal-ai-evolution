from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from personal_ai_evolution import publish  # noqa: E402
from personal_ai_evolution.publish import GithubApiError, PaeError, publish_project, resolve_token  # noqa: E402


class FakeGitHub:
    """Stateful in-memory transport implementing the REST endpoints publish uses."""

    def __init__(self, fail_blobs: bool = False):
        self.calls: list[tuple[str, str, bytes | None]] = []
        self.repos: dict[tuple[str, str], dict] = {}
        self.refs: dict[tuple[str, str, str], str] = {}
        self.commits: dict[str, dict] = {}
        self.trees: dict[str, list] = {}
        self.blobs: dict[str, bytes] = {}
        self.releases: dict[int, dict] = {}
        self.assets: dict[int, dict] = {}
        self.uploads: dict[str, bytes] = {}
        self.next_id = 1
        self.fail_blobs = fail_blobs

    def _send(self, status: int, payload=None):
        body = b"" if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        return status, {"Content-Type": "application/json"}, body

    def __call__(self, method, url, headers, data, timeout):
        parsed = urllib.parse.urlparse(url)
        path = parsed.path
        body = None
        if data is not None and headers.get("Content-Type") == "application/json":
            body = json.loads(data.decode("utf-8"))
        self.calls.append((method, url, data))

        if method == "GET" and path == "/user":
            return self._send(200, {"login": "alice"})

        if method == "POST" and path == "/user/repos":
            owner = "alice"
            name = body["name"]
            if (owner, name) in self.repos:
                return self._send(422, {"message": "name already exists on this account"})
            info = {
                "full_name": f"{owner}/{name}", "html_url": f"https://github.com/{owner}/{name}",
                "private": bool(body.get("private")), "default_branch": "main",
            }
            self.repos[(owner, name)] = info
            return self._send(201, info)

        match = __import__("re").match(r"^/repos/([^/]+)/([^/]+)$", path)
        if match and method == "GET":
            key = match.groups()
            if key not in self.repos:
                return self._send(404, {"message": "Not Found"})
            return self._send(200, self.repos[key])

        match = __import__("re").match(r"^/repos/([^/]+)/([^/]+)/git/ref/heads/(.+)$", path)
        if match and method == "GET":
            owner, repo, branch = match.groups()
            branch = urllib.parse.unquote(branch)
            sha = self.refs.get((owner, repo, branch))
            if not sha:
                return self._send(404, {"message": "Not Found"})
            return self._send(200, {"ref": f"refs/heads/{branch}", "object": {"sha": sha, "type": "commit"}})

        match = __import__("re").match(r"^/repos/([^/]+)/([^/]+)/git/blobs$", path)
        if match and method == "POST":
            if self.fail_blobs:
                return self._send(403, {"message": "Resource not accessible by personal access token"})
            assert body["encoding"] == "base64"
            raw = base64.b64decode(body["content"])
            sha = "blob-" + hashlib.sha1(raw).hexdigest()[:12]
            self.blobs[sha] = raw
            return self._send(201, {"sha": sha, "size": len(raw)})

        match = __import__("re").match(r"^/repos/([^/]+)/([^/]+)/git/trees$", path)
        if match and method == "POST":
            assert "base_tree" not in body, "full snapshot tree must not inherit remote files"
            canonical = json.dumps(body["tree"], ensure_ascii=False, sort_keys=True).encode("utf-8")
            sha = "tree-" + hashlib.sha1(canonical).hexdigest()[:12]
            self.trees[sha] = body["tree"]
            return self._send(201, {"sha": sha, "tree": body["tree"]})

        match = __import__("re").match(r"^/repos/([^/]+)/([^/]+)/git/commits$", path)
        if match and method == "POST":
            sha = f"commit-{len(self.commits) + 1}"
            self.commits[sha] = {
                "tree": {"sha": body["tree"]}, "parents": [{"sha": p} for p in body.get("parents", [])],
                "message": body["message"],
            }
            return self._send(201, {"sha": sha})

        match = __import__("re").match(r"^/repos/([^/]+)/([^/]+)/git/commits/([^/]+)$", path)
        if match and method == "GET":
            sha = match.group(3)
            if sha not in self.commits:
                return self._send(404, {"message": "Not Found"})
            return self._send(200, self.commits[sha])

        match = __import__("re").match(r"^/repos/([^/]+)/([^/]+)/git/refs/heads/(.+)$", path)
        if match and method == "PATCH":
            owner, repo, branch = match.groups()
            self.refs[(owner, repo, urllib.parse.unquote(branch))] = body["sha"]
            return self._send(200, {"ref": f"refs/heads/{branch}", "object": {"sha": body["sha"]}})

        match = __import__("re").match(r"^/repos/([^/]+)/([^/]+)/git/refs$", path)
        if match and method == "POST":
            owner, repo = match.groups()
            branch = body["ref"].removeprefix("refs/heads/")
            self.refs[(owner, repo, branch)] = body["sha"]
            return self._send(201, {"ref": body["ref"], "object": {"sha": body["sha"]}})

        match = __import__("re").match(r"^/repos/([^/]+)/([^/]+)/releases/tags/(.+)$", path)
        if match and method == "GET":
            owner, repo, tag = match.groups()
            tag = urllib.parse.unquote(tag)
            for release in self.releases.values():
                if release["_owner"] == owner and release["_repo"] == repo and release["tag_name"] == tag:
                    return self._send(200, self._public_release(release))
            return self._send(404, {"message": "Not Found"})

        match = __import__("re").match(r"^/repos/([^/]+)/([^/]+)/releases$", path)
        if match and method == "POST":
            owner, repo = match.groups()
            release_id = self.next_id
            self.next_id += 1
            release = {
                "_owner": owner, "_repo": repo, "_assets": [], "id": release_id,
                "tag_name": body["tag_name"], "name": body["name"], "body": body["body"],
                "html_url": f"https://github.com/{owner}/{repo}/releases/tag/{body['tag_name']}",
                "upload_url": f"https://uploads.github.com/repos/{owner}/{repo}/releases/{release_id}/assets{{?name,label}}",
            }
            self.releases[release_id] = release
            return self._send(201, self._public_release(release))

        match = __import__("re").match(r"^/repos/([^/]+)/([^/]+)/releases/assets/(\d+)$", path)
        if match and method == "DELETE":
            asset_id = int(match.group(3))
            asset = self.assets.pop(asset_id, None)
            for release in self.releases.values():
                release["_assets"] = [a for a in release["_assets"] if a["id"] != asset_id]
            return self._send(204, None) if asset else self._send(404, {"message": "Not Found"})

        match = __import__("re").match(r"^/repos/([^/]+)/([^/]+)/releases/(\d+)/assets$", path)
        if match and method == "POST" and parsed.netloc == "uploads.github.com":
            owner, repo, release_id = match.group(1), match.group(2), int(match.group(3))
            query = urllib.parse.parse_qs(parsed.query)
            name = query["name"][0]
            asset_id = self.next_id
            self.next_id += 1
            asset = {"id": asset_id, "name": name, "size": len(data or b""), "state": "uploaded"}
            self.assets[asset_id] = asset
            self.uploads[name] = data or b""
            self.releases[release_id]["_assets"].append(asset)
            return self._send(201, asset)

        raise AssertionError(f"Unexpected fake GitHub call: {method} {url}")

    @staticmethod
    def _public_release(release: dict) -> dict:
        return {key: value for key, value in release.items() if not key.startswith("_")} | {"assets": list(release["_assets"])}


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.project = Path(self.tmp.name) / "demo"
        (self.project / "src").mkdir(parents=True)
        (self.project / "dist").mkdir()
        (self.project / "pyproject.toml").write_text(
            '[project]\nname = "demo"\nversion = "1.0.0"\ndescription = "Demo project"\nrequires-python = ">=3.10"\n',
            encoding="utf-8",
        )
        (self.project / ".gitignore").write_text("dist/\nsecret.env\n__pycache__/\n", encoding="utf-8")
        (self.project / "README.md").write_text("# Demo\n", encoding="utf-8")
        (self.project / "src" / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self.project / "secret.env").write_text("TOKEN=must-not-publish\n", encoding="utf-8")
        (self.project / "dist" / "demo-1.0.0-py3-none-any.whl").write_bytes(b"fake-wheel")
        (self.project / "dist" / "demo-1.0.0.tar.gz").write_bytes(b"fake-sdist")
        subprocess.run(["git", "init", "-q"], cwd=self.project, check=True)
        subprocess.run(
            ["git", "add", ".gitignore", "README.md", "pyproject.toml", "src/module.py"],
            cwd=self.project, check=True,
        )

    def tearDown(self):
        self.tmp.cleanup()

    def _publish(self, fake, **overrides):
        kwargs = dict(repo="alice/demo", branch="main", tag="v1.0.0", token="test-token",
                      transport=fake, skip_check=True)
        kwargs.update(overrides)
        return publish_project(self.project, **kwargs)

    def test_new_repo_pushes_snapshot_and_release_assets(self):
        fake = FakeGitHub()
        result = self._publish(fake)
        self.assertTrue(result["repo_created"])
        self.assertTrue(result["commit_created"])
        self.assertTrue(result["release_created"])
        self.assertEqual(result["repo"], "alice/demo")
        self.assertEqual(result["commit"], "commit-1")
        self.assertEqual(set(result["assets_uploaded"]), {"demo-1.0.0-py3-none-any.whl", "demo-1.0.0.tar.gz"})
        self.assertEqual(result["assets_skipped"], [])
        self.assertNotIn("test-token", json.dumps(result))
        tree = fake.trees[result["tree"]]
        paths = {entry["path"] for entry in tree}
        self.assertIn("README.md", paths)
        self.assertIn("src/module.py", paths)
        self.assertNotIn("secret.env", paths)
        self.assertFalse(any(path.startswith("dist/") for path in paths))
        self.assertEqual(fake.refs[("alice", "demo", "main")], "commit-1")
        release = next(iter(fake.releases.values()))
        self.assertEqual(release["tag_name"], "v1.0.0")
        self.assertIn("demo-1.0.0-py3-none-any.whl", {a["name"] for a in release["_assets"]})
        auth_headers = [call for call in fake.calls if call[0] == "POST"]
        self.assertTrue(auth_headers)

    def test_rerun_is_idempotent_for_same_tree_and_assets(self):
        fake = FakeGitHub()
        first = self._publish(fake)
        second = self._publish(fake)
        self.assertFalse(second["repo_created"])
        self.assertFalse(second["commit_created"])
        self.assertEqual(second["commit"], first["commit"])
        self.assertFalse(second["release_created"])
        self.assertEqual(second["assets_uploaded"], [])
        self.assertEqual(set(second["assets_skipped"]), {"demo-1.0.0-py3-none-any.whl", "demo-1.0.0.tar.gz"})
        self.assertEqual(len(fake.releases), 1)
        self.assertEqual(fake.refs[("alice", "demo", "main")], first["commit"])

    def test_changed_file_creates_child_commit(self):
        fake = FakeGitHub()
        first = self._publish(fake)
        (self.project / "README.md").write_text("# Demo\n\nUpdated.\n", encoding="utf-8")
        second = self._publish(fake)
        self.assertTrue(second["commit_created"])
        self.assertNotEqual(second["commit"], first["commit"])
        self.assertEqual(fake.commits[second["commit"]]["parents"], [{"sha": first["commit"]}])
        self.assertEqual(fake.refs[("alice", "demo", "main")], second["commit"])

    def test_permission_error_names_required_permissions_without_token(self):
        fake = FakeGitHub(fail_blobs=True)
        with self.assertRaises(GithubApiError) as caught:
            self._publish(fake)
        message = str(caught.exception)
        self.assertIn("403", message)
        self.assertIn("Contents: Read and write", message)
        self.assertIn("Workflows: Read and write", message)
        self.assertNotIn("test-token", message)

    def test_dry_run_never_calls_network_or_needs_token(self):
        def forbidden(*_args, **_kwargs):
            raise AssertionError("dry-run must not touch the network")

        result = publish_project(self.project, repo="alice/demo", branch="main", tag="v1.0.0",
                                 dry_run=True, transport=forbidden)
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["network"], "not_called")
        self.assertEqual(result["files"], 4)
        self.assertEqual(set(result["assets"]), {"demo-1.0.0-py3-none-any.whl", "demo-1.0.0.tar.gz"})
        self.assertNotIn("secret.env", result["sample_files"])

    def test_successful_rebuild_refreshes_checksum_manifest(self):
        scripts = self.project / "scripts"
        scripts.mkdir()
        (scripts / "release_check.py").write_text("\n".join([
            "import argparse",
            "import pathlib",
            "parser = argparse.ArgumentParser()",
            "parser.add_argument('--require-assets', action='store_true')",
            "parser.add_argument('--out-dir', required=True)",
            "args = parser.parse_args()",
            "dist = pathlib.Path(args.out_dir)",
            "(dist / 'demo-1.0.0-py3-none-any.whl').write_bytes(b'rebuilt-wheel')",
            "(dist / 'demo-1.0.0.tar.gz').write_bytes(b'rebuilt-sdist')",
            "print('RESULT PASS')",
            "",
        ]), encoding="utf-8")
        (self.project / "dist" / "demo-0.9.0-py3-none-any.whl").write_bytes(b"stale-version")
        (self.project / "dist" / "SHA256SUMS.txt").write_text("stale manifest\n", encoding="utf-8")
        fake = FakeGitHub()

        result = self._publish(fake, skip_check=False)

        self.assertEqual(result["local_check"], "passed")
        self.assertEqual(fake.uploads["demo-1.0.0-py3-none-any.whl"], b"rebuilt-wheel")
        self.assertEqual(fake.uploads["demo-1.0.0.tar.gz"], b"rebuilt-sdist")
        self.assertEqual(set(result["assets_uploaded"]), {"demo-1.0.0-py3-none-any.whl", "demo-1.0.0.tar.gz"})
        self.assertNotIn("demo-0.9.0-py3-none-any.whl", fake.uploads)
        expected = [
            f"{hashlib.sha256(b'rebuilt-wheel').hexdigest()}  demo-1.0.0-py3-none-any.whl",
            f"{hashlib.sha256(b'rebuilt-sdist').hexdigest()}  demo-1.0.0.tar.gz",
        ]
        manifest = (self.project / "dist" / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(manifest, expected)

    def test_token_resolution_from_file_and_environment(self):
        token_file = Path(self.tmp.name) / "credentials.yaml"
        token_file.write_text('# local only\ncredentials:\n  GITHUB_TOKEN: "ghp_demo_token_value"\n', encoding="utf-8")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(resolve_token(token_file), "ghp_demo_token_value")
            with self.assertRaises(PaeError):
                resolve_token()
        with mock.patch.dict(os.environ, {"PAE_TEST_TOKEN": "env-token"}, clear=True):
            self.assertEqual(resolve_token(token_env="PAE_TEST_TOKEN"), "env-token")


if __name__ == "__main__":
    unittest.main()
