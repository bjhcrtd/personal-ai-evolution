"""Conditional, evidence-backed recommendations from GitHub and SkillHub."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request

from . import engine
from .store import PaeError, clip, load_config, load_profile, now_iso, save_json


def _github_headers() -> dict:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "personal-ai-evolution/0.1"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def search_github(query: str, limit: int = 2, timeout: int = 12) -> list[dict]:
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode({
        "q": query, "sort": "stars", "order": "desc", "per_page": max(1, min(int(limit), 10)),
    })
    request = urllib.request.Request(url, headers=_github_headers())
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return parse_github_payload(payload, query)


def parse_github_payload(payload: dict, query: str = "") -> list[dict]:
    items = []
    for item in (payload or {}).get("items", []):
        full_name = item.get("full_name")
        html_url = item.get("html_url")
        if not full_name or not html_url or not html_url.startswith("https://github.com/"):
            continue
        items.append({
            "source": "github", "title": full_name, "url": html_url, "locator": full_name,
            "description": clip(item.get("description") or "(no description)", 180),
            "stars": item.get("stargazers_count", 0), "query": query,
            "install": f"git clone {html_url}.git",
        })
    return items


def _parse_json_output(text: str):
    text = (text or "").strip()
    if not text:
        raise ValueError("empty output")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        if start < 0:
            raise
        return json.loads(text[start:])


def parse_skillhub_output(text: str, query: str = "") -> list[dict]:
    payload = _parse_json_output(text)
    items = []
    for item in (payload or {}).get("results", []) or (payload or {}).get("items", []):
        raw_slug = str(item.get("slug") or item.get("publicSlug") or "").strip()
        if not raw_slug:
            continue
        raw_ns = item.get("namespace")
        if isinstance(raw_ns, dict):
            # Live SkillHub search returns an object here. The installer's
            # --namespace flag expects the community *handle* (not the object
            # and not the display name); canonicalName is the stable locator.
            namespace = str(raw_ns.get("handle") or raw_ns.get("displayName") or "").strip().lstrip("@")
            canonical = str(raw_ns.get("canonicalName") or raw_slug).strip()
            public = str(item.get("publicSlug") or raw_ns.get("publicSlug") or "").strip()
        else:
            namespace = str(raw_ns or "").strip().lstrip("@")
            canonical = raw_slug
            public = str(item.get("publicSlug") or "").strip()
        if canonical.startswith("@") and "/" in canonical:
            ns_from_canonical, name_from_canonical = canonical[1:].split("/", 1)
            namespace = namespace or ns_from_canonical
            if not public:
                public = name_from_canonical
        if not public:
            public = raw_slug.rsplit("/", 1)[-1]
        # Only advertise installation commands whose components are literal
        # CLI arguments; external titles/descriptions never enter this string.
        safe = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
        if not safe.match(public) or (namespace and not safe.match(namespace)):
            continue
        install = f"skillhub install {public}" + (f" --namespace {namespace}" if namespace else "")
        items.append({
            "source": "skillhub", "title": item.get("name") or public, "url": None,
            "locator": f"skillhub:{canonical}", "description": clip(item.get("description") or "(no description)", 180),
            "version": item.get("version"), "namespace": namespace or None, "query": query, "install": install,
        })
    return items


def search_skillhub(query: str, limit: int = 2, timeout: int = 20, command=None) -> list[dict]:
    argv = list(command or []) or ["skillhub"]
    executable = shutil.which(argv[0]) or argv[0]
    args = [executable, *argv[1:], "--skip-self-upgrade", "search", query, "--json", "--search-limit", str(max(1, min(int(limit), 10))),
            "--search-timeout", "6"]
    completed = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if completed.returncode != 0:
        raise RuntimeError(f"skillhub exit {completed.returncode}: {clip(completed.stderr or completed.stdout, 300)}")
    return parse_skillhub_output(completed.stdout, query)


def recommend_for_run(home, run_id: str, gap: str, queries=None, limit: int | None = None,
                      sources=("github", "skillhub"), github_searcher=None, skillhub_searcher=None) -> dict:
    p = engine.ensure_home(home)
    run = engine.load_run(p, run_id)
    if run.get("state") != "closed":
        raise PaeError("任务尚未关闭；推荐只能在复盘阶段、确有具体缺口时生成")
    gap = (gap or "").strip()
    if not gap:
        raise PaeError("--gap 不能为空；写清当前缺少的能力或知识")
    queries = [q.strip() for q in (queries or []) if q and q.strip()] or [gap]
    config = load_config(p)
    limit = max(1, min(int(limit if limit is not None else config.get("recommend_limit", 3)), 10))
    if sources in (None, "all", ["all"]):
        sources = ["github", "skillhub"]
    else:
        sources = list(dict.fromkeys(s for s in sources if s in ("github", "skillhub")))
    if not sources:
        raise PaeError("--source 必须是 all、github 或 skillhub")
    profile = load_profile(p)
    github_searcher = github_searcher or search_github
    skillhub_searcher = skillhub_searcher or (lambda query, limit=2, timeout=20: search_skillhub(query, limit, timeout, config.get("skillhub_command")))
    # Fetch into independent per-source buckets, then interleave. This prevents
    # a full GitHub page from consuming the whole budget before SkillHub runs,
    # while still letting the other source fill leftover slots after failures.
    buckets = {source: [] for source in sources}
    errors, seen = [], set()
    for query in queries:
        for source in sources:
            try:
                found = github_searcher(query, limit=limit) if source == "github" else skillhub_searcher(query, limit=limit)
            except Exception as exc:  # live sources fail independently; record honestly
                errors.append({"source": source, "query": query, "error": clip(str(exc), 300)})
                continue
            for item in found:
                key = (item.get("source"), item.get("url") or item.get("locator"))
                if key in seen:
                    continue
                seen.add(key)
                buckets[source].append(item)
    items = []
    while len(items) < limit and any(buckets[source] for source in sources):
        progressed = False
        for source in sources:
            if buckets[source] and len(items) < limit:
                items.append(buckets[source].pop(0))
                progressed = True
        if not progressed:
            break
    record = {
        "ts": now_iso(), "gap": gap, "queries": queries, "items": items, "errors": errors,
        "profile_interests": profile.get("interests", []), "domains": profile.get("domains", []),
        "note": "Live lookup results; unavailable sources are reported as errors, never filled with guessed links.",
    }
    run.setdefault("recommendations", []).append(record)
    save_json(p.run_file(run["id"]), run)
    return record


def format_recommendations(record: dict) -> str:
    lines = [
        f"条件推荐（缺口：{record['gap']}）",
        "以下是实时检索的原始候选，未经质量、安全或相关性审核；先按缺口核验，不相关就不要推荐或安装。",
    ]
    if record.get("items"):
        for item in record["items"]:
            if item.get("source") == "github":
                lines.append(f"- [GitHub] {item['title']} — {item['description']} ({item.get('stars', 0)}★)\n  {item['url']}\n  安装参考：{item.get('install', '')}")
            else:
                lines.append(f"- [SkillHub] {item['title']} — {item['description']} ({item.get('locator', '')})\n  安装参考：{item.get('install', '')}")
    else:
        lines.append("- 本次实时检索没有可用结果；不要假装已找到替代资源。")
    for error in record.get("errors", []):
        lines.append(f"! {error['source']} 检索失败（{error['query']}）：{error['error']}")
    return "\n".join(lines)
