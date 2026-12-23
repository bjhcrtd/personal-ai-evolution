"""One-command GitHub publishing for Personal AI Evolution.

The publisher uses only the Python standard library and GitHub's REST API over
HTTPS. It deliberately does not shell out to ``git push``: repositories that
block ``github.com`` SSH/HTTPS can still be published through ``api.github.com``
when a fine-grained token has the required write permissions.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import __version__
from .store import PaeError

DEFAULT_API_URL = "https://api.github.com"
DEFAULT_UPLOAD_URL = "https://uploads.github.com"
API_VERSION = "2022-11-28"
USER_AGENT = f"pae-publish/{__version__}"
MAX_BLOB_BYTES = 50 * 1024 * 1024


class GithubApiError(PaeError):
    """A non-retryable GitHub API error with a safe, actionable message."""

    def __init__(self, status: int, message: str, path: str):
        self.status = status
        self.api_message = message
        self.path = path
        if status == 403:
            hint = (
                "当前 Token 缺少写入权限。细粒度 PAT 请检查 Repository permissions → "
                "Contents: Read and write；提交 .github/workflows 时还需要 Workflows: Read and write。"
            )
        elif status == 404:
            hint = "若仓库已存在，请检查仓库名、分支名，以及 Token 是否有该仓库的 Contents 读取权限。"
        else:
            hint = ""
        super().__init__(f"GitHub API {status}: {message}（{path}）。{hint}".rstrip())


def _urllib_transport(method: str, url: str, headers: dict, data: bytes | None, timeout: float):
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read()


class GitHubClient:
    """Small GitHub REST client with retry, error hints, and injectable transport."""

    def __init__(
        self,
        token: str,
        *,
        api_url: str = DEFAULT_API_URL,
        upload_url: str | None = None,
        transport=None,
        timeout: float = 30,
        retries: int = 3,
        sleep=time.sleep,
    ):
        self.token = token
        self.api_url = api_url.rstrip("/")
        self.upload_url = (upload_url or DEFAULT_UPLOAD_URL).rstrip("/")
        self.transport = transport or _urllib_transport
        self.timeout = timeout
        self.retries = max(1, int(retries))
        self.sleep = sleep

    def request(
        self,
        method: str,
        path: str,
        payload=None,
        *,
        raw: bytes | None = None,
        content_type: str | None = None,
        allow=(),
        absolute: bool = False,
    ):
        url = path if absolute else self.api_url + "/" + path.lstrip("/")
        data = None
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": USER_AGENT,
            "Authorization": f"Bearer {self.token}",
        }
        if raw is not None:
            data = raw
            headers["Content-Type"] = content_type or "application/octet-stream"
        elif payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = content_type or "application/json"

        last_error: Exception | None = None
        status = 0
        body = b""
        for attempt in range(self.retries):
            try:
                status, _response_headers, body = self.transport(method, url, headers, data, self.timeout)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = exc
                if attempt + 1 < self.retries:
                    self.sleep(0.5 * (attempt + 1))
                    continue
                raise PaeError(f"GitHub API 网络请求失败（{method} {url}）：{exc}") from exc
            if status in (429, 500, 502, 503, 504) and attempt + 1 < self.retries:
                self.sleep(0.5 * (attempt + 1))
                continue
            break
        else:  # pragma: no cover - loop always returns or raises
            raise PaeError(f"GitHub API 请求失败：{last_error}")

        text = body.decode("utf-8", errors="replace") if body else ""
        parsed = None
        if text:
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                parsed = text

        if status in allow or 200 <= status < 300:
            return status, parsed
        message = parsed.get("message") if isinstance(parsed, dict) else str(parsed or "未知错误")
        raise GithubApiError(status, str(message)[:500], url)


def _read_token_file(path: Path) -> str:
    if not path.is_file():
        raise PaeError(f"Token 文件不存在：{path}")
    raw = path.read_text(encoding="utf-8-sig").strip()
    if not raw:
        raise PaeError(f"Token 文件为空：{path}")
    if raw.startswith("{"):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            data = {}
        if isinstance(data, dict):
            for key in ("GITHUB_TOKEN", "GH_TOKEN", "github_token", "githubToken", "token"):
                value = data.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
    pattern = re.compile(
        r"""^["']?(GITHUB_TOKEN|GH_TOKEN|github_token|githubToken|token)["']?\s*[:=]\s*(.+?)\s*$""",
        re.IGNORECASE,
    )
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("export "):
            line = line[7:].strip()
        match = pattern.match(line)
        if match:
            value = match.group(2).strip().rstrip(",").strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if value:
                return value
    if "\n" not in raw and re.fullmatch(r"[A-Za-z0-9_\-\.]{20,}", raw):
        return raw
    raise PaeError(f"在 {path} 中找不到 GITHUB_TOKEN / GH_TOKEN；请使用环境变量或只含 Token 的文件。")


def resolve_token(token_file: str | os.PathLike | None = None, token_env: str | None = None) -> str:
    """Resolve a token without ever logging or persisting its value."""
    if token_env:
        value = os.environ.get(token_env, "").strip()
        if not value:
            raise PaeError(f"环境变量 {token_env} 未设置或为空。")
        return value
    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    path = token_file or os.environ.get("PAE_GITHUB_TOKEN_FILE")
    if path:
        return _read_token_file(Path(path).expanduser())
    raise PaeError(
        "缺少 GitHub Token。请设置 GITHUB_TOKEN 或 GH_TOKEN，或用 --token-file 指向本机凭据文件；"
        "不要把 Token 写入仓库或提交历史。"
    )


def parse_repo(value: str) -> str:
    text = value.strip()
    for prefix in ("https://github.com/", "http://github.com/", "git@github.com:"):
        if text.startswith(prefix):
            text = text[len(prefix):]
    text = text.strip("/")
    if text.endswith(".git"):
        text = text[:-4]
    parts = text.split("/")
    if len(parts) != 2 or not all(re.fullmatch(r"[A-Za-z0-9_.-]+", part) for part in parts):
        raise PaeError(f"仓库格式应为 OWNER/NAME，收到：{value!r}")
    return f"{parts[0]}/{parts[1]}"


def read_project_meta(root: Path) -> dict:
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        raise PaeError(f"未找到 {pyproject}；请在项目根目录运行 pae publish，或用 --root 指定。")
    text = pyproject.read_text(encoding="utf-8")
    project: dict = {}
    try:
        import tomllib  # Python 3.11+

        project = tomllib.loads(text).get("project", {})
    except ImportError:  # pragma: no cover - exercised on Python 3.10
        name_match = re.search(r'(?m)^name\s*=\s*["\']([^"\']+)["\']', text)
        desc_match = re.search(r'(?m)^description\s*=\s*["\']([^"\']*)["\']', text)
        version_match = re.search(r'(?m)^version\s*=\s*["\']([^"\']+)["\']', text)
        project = {
            "name": name_match.group(1) if name_match else root.name,
            "description": desc_match.group(1) if desc_match else "",
            "version": version_match.group(1) if version_match else None,
        }
    name = project.get("name") or root.name
    version = project.get("version") or __version__
    return {
        "name": str(name),
        "version": str(version),
        "description": str(project.get("description") or ""),
    }


def _git(root: Path, *args: str) -> bytes | None:
    proc = subprocess.run(["git", *args], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return proc.stdout if proc.returncode == 0 else None


def current_branch(root: Path) -> str:
    raw = _git(root, "branch", "--show-current")
    branch = raw.decode("utf-8", errors="replace").strip() if raw else ""
    return branch or "main"


def discover_files(root: Path) -> list[tuple[str, Path, str]]:
    """Return publishable files as (repo-relative path, local path, git mode)."""
    raw = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    paths: set[str] = set()
    if raw is not None:
        for item in raw.split(b"\0"):
            if item:
                paths.add(item.decode("utf-8", errors="surrogateescape").replace("\\", "/"))
    else:
        skipped = {".git", ".venv", "venv", "env", "dist", "build", "node_modules", "__pycache__"}
        for path in root.rglob("*"):
            if not path.is_file() or any(part in skipped for part in path.relative_to(root).parts):
                continue
            if path.name.endswith(".pyc") or path.name == ".DS_Store":
                continue
            paths.add(path.relative_to(root).as_posix())

    modes: dict[str, str] = {}
    stage = _git(root, "ls-files", "-s", "-z")
    if stage:
        for record in stage.split(b"\0"):
            if not record or b"\t" not in record:
                continue
            meta, name = record.split(b"\t", 1)
            parts = meta.split()
            if len(parts) >= 3 and parts[2] == b"0":
                rel = name.decode("utf-8", errors="surrogateescape").replace("\\", "/")
                modes[rel] = "100755" if parts[0] == b"100755" else "100644"

    files: list[tuple[str, Path, str]] = []
    for rel in sorted(paths):
        if rel == ".git" or rel.startswith(".git/"):
            continue
        path = root / rel
        if not path.is_file():
            continue
        if path.is_symlink():
            raise PaeError(f"发布器暂不支持符号链接：{rel}；请改为普通文件后重试。")
        files.append((rel, path, modes.get(rel, "100644")))
    return files


def _collect_assets(dist_dir: Path, project_name: str | None = None, version: str | None = None) -> list[Path]:
    if not dist_dir.is_dir():
        return []
    assets = sorted(
        [path for path in dist_dir.iterdir() if path.is_file() and (path.suffix == ".whl" or path.name.endswith(".tar.gz"))],
        key=lambda item: item.name,
    )
    if project_name and version:
        normalized_name = re.sub(r"[^A-Za-z0-9]+", "_", project_name).strip("_").lower()
        normalized_version = version.replace("-", "_")
        wanted_prefix = f"{normalized_name}-{normalized_version}"
        assets = [path for path in assets if path.name.startswith(wanted_prefix)]
    return assets


def _write_asset_checksums(dist_dir: Path, assets: list[Path]) -> Path | None:
    """Synchronize SHA256SUMS.txt after a local rebuild replaces release assets."""
    if not assets:
        return None
    lines: list[str] = []
    for path in assets:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        lines.append(f"{digest.hexdigest()}  {path.name}")
    manifest = dist_dir / "SHA256SUMS.txt"
    temporary = manifest.with_name(manifest.name + ".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    os.replace(temporary, manifest)
    return manifest


def _run_release_check(root: Path, dist_dir: Path) -> dict:
    script = root / "scripts" / "release_check.py"
    if not script.is_file():
        return {"status": "skipped", "reason": "未找到 scripts/release_check.py"}
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    proc = subprocess.run(
        [sys.executable, str(script), "--require-assets", "--out-dir", str(dist_dir)],
        cwd=root,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=900,
    )
    if proc.returncode != 0:
        tail = "\n".join((proc.stdout or "").splitlines()[-25:])
        raise PaeError(f"本地发布自检失败（exit {proc.returncode}），已停止发布：\n{tail}")
    return {"status": "passed", "output_tail": "\n".join((proc.stdout or "").splitlines()[-3:])}


def default_release_notes(meta: dict, tag: str, repo_full: str) -> str:
    name = meta["name"]
    version = meta["version"]
    description = meta.get("description", "").strip()
    lines = [f"## {name} {tag}", "", description, ""] if description else [f"## {name} {tag}", ""]
    lines += [
        "### 安装",
        "",
        "```bash",
        f"python -m pip install {name}=={version}",
        "```",
        "",
        "### 快速开始",
        "",
        "```bash",
        "pae --version",
        "pae persona",
        "pae install --help",
        "```",
        "",
        "本版本由 `pae publish` 从通过本地发布自检的工作树发布；验收记录见仓库的 `docs/VERIFICATION.md`，发布步骤见 `docs/PUBLISHING.md`。",
        "",
        f"仓库：https://github.com/{repo_full}",
    ]
    return "\n".join(lines).rstrip() + "\n"


def publish_project(
    root,
    *,
    repo: str | None = None,
    branch: str | None = None,
    tag: str | None = None,
    title: str | None = None,
    notes: str | None = None,
    notes_file=None,
    private: bool = False,
    dry_run: bool = False,
    skip_check: bool = False,
    skip_release: bool = False,
    skip_assets: bool = False,
    replace_assets: bool = False,
    token: str | None = None,
    token_file=None,
    token_env: str | None = None,
    dist_dir=None,
    message: str | None = None,
    api_url: str = DEFAULT_API_URL,
    upload_url: str | None = None,
    transport=None,
    sleep=time.sleep,
    timeout: float = 30,
    retries: int = 3,
) -> dict:
    """Publish a verified local snapshot to GitHub without git push."""
    root_path = Path(root).expanduser().resolve()
    meta = read_project_meta(root_path)
    branch = branch or current_branch(root_path)
    tag = tag or f"v{meta['version']}"
    dist_path = Path(dist_dir).expanduser().resolve() if dist_dir else root_path / "dist"
    if dist_dir and not Path(dist_dir).expanduser().is_absolute():
        dist_path = (root_path / dist_dir).resolve()
    files = discover_files(root_path)
    if not files:
        raise PaeError(f"在 {root_path} 中没有找到可发布的文件。")
    assets = _collect_assets(dist_path, meta["name"], meta["version"])
    parsed_repo = parse_repo(repo) if repo else None
    commit_message = message or f"release: {meta['name']} {tag}"

    if dry_run:
        return {
            "dry_run": True,
            "repo": parsed_repo or f"<github-login>/{meta['name']}",
            "branch": branch,
            "tag": tag,
            "title": title or f"{meta['name']} {tag}",
            "commit_message": commit_message,
            "files": len(files),
            "sample_files": [rel for rel, _path, _mode in files[:12]],
            "assets": [path.name for path in assets],
            "local_check": "would_run" if (not skip_check and (root_path / "scripts" / "release_check.py").is_file()) else "skipped",
            "network": "not_called",
        }

    check_result = {"status": "skipped"} if skip_check else _run_release_check(root_path, dist_path)
    assets = _collect_assets(dist_path, meta["name"], meta["version"])  # release_check may have just (re)built them
    if check_result.get("status") == "passed":
        _write_asset_checksums(dist_path, assets)
    token_value = token or resolve_token(token_file, token_env)
    client = GitHubClient(
        token_value,
        api_url=api_url,
        upload_url=upload_url,
        transport=transport,
        timeout=timeout,
        retries=retries,
        sleep=sleep,
    )

    _status, user = client.request("GET", "/user")
    if not isinstance(user, dict) or not user.get("login"):
        raise PaeError("GitHub /user 返回不包含 login，无法确定发布账号。")
    login = str(user["login"])
    repo_full = parsed_repo or f"{login}/{meta['name']}"
    owner, repo_name = repo_full.split("/", 1)

    repo_created = False
    status, repo_info = client.request("GET", f"/repos/{owner}/{repo_name}", allow=(404,))
    if status == 404:
        if owner.lower() != login.lower():
            raise PaeError(f"仓库 {repo_full} 不存在，且当前 Token 属于 {login}，不能替其他账号创建仓库。")
        status, repo_info = client.request(
            "POST",
            "/user/repos",
            {
                "name": repo_name,
                "description": meta.get("description", ""),
                "private": bool(private),
                "auto_init": False,
            },
        )
        repo_created = True
    html_url = (repo_info or {}).get("html_url") or f"https://github.com/{repo_full}"

    encoded_branch = urllib.parse.quote(branch, safe="/")
    status, ref_info = client.request(
        "GET", f"/repos/{owner}/{repo_name}/git/ref/heads/{encoded_branch}", allow=(404, 409)
    )
    head_sha = ref_info.get("object", {}).get("sha") if status == 200 and isinstance(ref_info, dict) else None
    base_tree_sha = None
    if head_sha:
        _status, commit_info = client.request("GET", f"/repos/{owner}/{repo_name}/git/commits/{head_sha}")
        base_tree_sha = (commit_info or {}).get("tree", {}).get("sha")

    entries = []
    for rel, path, mode in files:
        size = path.stat().st_size
        if size > MAX_BLOB_BYTES:
            raise PaeError(f"文件 {rel} 为 {size} 字节，超过单文件发布上限 {MAX_BLOB_BYTES} 字节。")
        content = base64.b64encode(path.read_bytes()).decode("ascii")
        _status, blob = client.request(
            "POST", f"/repos/{owner}/{repo_name}/git/blobs", {"content": content, "encoding": "base64"}
        )
        entries.append({"path": rel, "mode": mode, "type": "blob", "sha": blob["sha"]})

    _status, tree = client.request(
        "POST", f"/repos/{owner}/{repo_name}/git/trees", {"tree": entries}
    )
    tree_sha = tree["sha"]
    commit_created = False
    if head_sha and tree_sha == base_tree_sha:
        commit_sha = head_sha
    else:
        commit_payload = {"message": commit_message, "tree": tree_sha}
        if head_sha:
            commit_payload["parents"] = [head_sha]
        _status, commit = client.request(
            "POST", f"/repos/{owner}/{repo_name}/git/commits", commit_payload
        )
        commit_sha = commit["sha"]
        if head_sha:
            client.request(
                "PATCH",
                f"/repos/{owner}/{repo_name}/git/refs/heads/{encoded_branch}",
                {"sha": commit_sha, "force": False},
            )
        else:
            client.request(
                "POST",
                f"/repos/{owner}/{repo_name}/git/refs",
                {"ref": f"refs/heads/{branch}", "sha": commit_sha},
            )
        commit_created = True

    release = None
    release_created = False
    release_url = None
    uploaded: list[str] = []
    skipped: list[str] = []
    if not skip_release:
        encoded_tag = urllib.parse.quote(tag, safe="")
        status, release = client.request(
            "GET", f"/repos/{owner}/{repo_name}/releases/tags/{encoded_tag}", allow=(404,)
        )
        if status == 404 or not release:
            body = notes
            if body is None and notes_file:
                body = Path(notes_file).expanduser().read_text(encoding="utf-8")
            if body is None:
                body = default_release_notes(meta, tag, repo_full)
            _status, release = client.request(
                "POST",
                f"/repos/{owner}/{repo_name}/releases",
                {
                    "tag_name": tag,
                    "target_commitish": commit_sha,
                    "name": title or f"{meta['name']} {tag}",
                    "body": body,
                    "draft": False,
                    "prerelease": False,
                },
            )
            release_created = True
        release_url = (release or {}).get("html_url")
        existing_assets = {
            asset.get("name"): asset
            for asset in (release or {}).get("assets", [])
            if isinstance(asset, dict) and asset.get("name")
        }
        if not skip_assets:
            for asset_path in assets:
                asset_name = asset_path.name
                existing = existing_assets.get(asset_name)
                if existing and not replace_assets:
                    skipped.append(asset_name)
                    continue
                if existing and replace_assets:
                    client.request("DELETE", f"/repos/{owner}/{repo_name}/releases/assets/{existing['id']}")
                endpoint = (release or {}).get("upload_url", "").split("{", 1)[0]
                if endpoint and upload_url and endpoint.startswith(DEFAULT_UPLOAD_URL):
                    endpoint = upload_url.rstrip("/") + endpoint[len(DEFAULT_UPLOAD_URL):]
                if not endpoint:
                    endpoint = client.upload_url + f"/repos/{owner}/{repo_name}/releases/{release['id']}/assets"
                try:
                    _status, _asset = client.request(
                        "POST",
                        f"{endpoint}?name={urllib.parse.quote(asset_name, safe='')}",
                        raw=asset_path.read_bytes(),
                        content_type="application/octet-stream",
                        absolute=True,
                    )
                except PaeError as exc:
                    raise PaeError(
                        f"提交 {commit_sha[:12]} 与 Release {tag} 已保存，但资产 {asset_name} 上传失败：{exc}。"
                        "修正网络或权限后重跑 pae publish，会复用已有 Release 并跳过已上传的资产。"
                    ) from exc
                uploaded.append(asset_name)

    return {
        "dry_run": False,
        "repo": repo_full,
        "repo_url": html_url,
        "repo_created": repo_created,
        "branch": branch,
        "tag": tag,
        "files": len(files),
        "tree": tree_sha,
        "commit": commit_sha,
        "commit_created": commit_created,
        "commit_message": commit_message,
        "release_url": release_url,
        "release_created": release_created,
        "assets_uploaded": uploaded,
        "assets_skipped": skipped,
        "local_check": check_result.get("status", "skipped"),
    }
