"""Cross-session evolution lineage: evidence graph, dedupe, frontier and fold.

Only the standard library is used. A node is an append-only claim made by an
agent about work it performed. Synthesis nodes are deterministic projections
of those nodes: they preserve provenance and never mark a claim as verified.
"""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
import unicodedata
from collections import defaultdict
from pathlib import Path

from .store import PaeError, append_jsonl, as_paths, atomic_write_text, clean_list, now_iso, read_jsonl

KINDS = {"upgrade", "decision", "lesson", "artifact", "status", "synthesis"}
STATUSES = {"exploring", "in_progress", "verified", "blocked", "rejected", "superseded", "derived"}
ACTIVE = {"exploring", "in_progress", "verified", "blocked", "derived"}
STATUS_ALIASES = {
    "doing": "in_progress", "running": "in_progress", "open": "exploring",
    "done": "verified", "completed": "verified", "passed": "verified", "accepted": "verified",
    "fail": "blocked", "failed": "blocked", "pending": "exploring",
}


def _norm(value: str) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).lower()
    return re.sub(r"[\W_]+", "", text, flags=re.UNICODE)


def _digest(value: str, length: int = 12) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:length]


def _store(home) -> Path:
    p = as_paths(home).ensure()
    directory = p.home / "lineage"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "nodes.jsonl"


def _topic(value: str) -> str:
    topic = re.sub(r"\s+", " ", str(value or "").strip()).lower()
    if not topic:
        raise PaeError("lineage topic 不能为空")
    return topic


def _project(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "default").strip()).lower() or "default"


def _status(value: str) -> str:
    status = str(value or "exploring").strip().lower()
    status = STATUS_ALIASES.get(status, status)
    if status not in STATUSES:
        raise PaeError("lineage status 只能是 " + "、".join(sorted(STATUSES)))
    return status


def load_nodes(home) -> list[dict]:
    return read_jsonl(_store(home))


def record_node(home, *, topic: str, kind: str, title: str, summary: str,
                status: str = "exploring", actor: str = "unknown",
                source: str = "", evidence=None, parents=None, borrowed_from=None,
                tags=None, project: str = "default") -> tuple[dict, bool]:
    """Append one evidence node; replay by the same actor and content is idempotent."""
    kind = str(kind or "").strip().lower()
    if kind not in KINDS or kind == "synthesis":
        raise PaeError("record 的 kind 只能是 upgrade/decision/lesson/artifact/status")
    title = re.sub(r"\s+", " ", str(title or "").strip())
    summary = str(summary or "").strip()
    if not title or not summary:
        raise PaeError("lineage title 和 summary 不能为空")
    actor = str(actor or "").strip()
    if not actor:
        raise PaeError("lineage actor 不能为空；写清哪个对话/模型/代理产生的节点")
    topic, project, status = _topic(topic), _project(project), _status(status)
    evidence = clean_list(evidence)
    parents = clean_list(parents)
    borrowed_from = clean_list(borrowed_from)
    tags = [re.sub(r"\s+", "-", str(t).strip().lower()) for t in clean_list(tags)]
    status = status.strip().lower()
    status = STATUS_ALIASES.get(status, status)
    if status == "derived":
        raise PaeError("derived 只保留给确定性合成节点")
    content = "\n".join([_norm(title), _norm(summary)])
    dedupe_key = _digest(content, 16)
    origin = _digest(str(actor).strip().lower() + "\n" + str(source or "").strip(), 12)
    node_id = "L-" + _digest(dedupe_key + "\n" + origin, 12)
    nodes = load_nodes(home)
    existing = next((n for n in nodes if n.get("id") == node_id), None)
    if existing:
        return existing, False
    node = {
        "schema_version": 1, "id": node_id, "project": project, "topic": topic,
        "kind": kind, "title": title, "summary": summary, "status": status,
        "actor": actor.strip(), "source": str(source or "").strip(), "evidence": evidence,
        "parents": parents, "borrowed_from": borrowed_from, "tags": tags,
        "dedupe_key": dedupe_key, "created_at": now_iso(),
    }
    append_jsonl(_store(home), node)
    return node, True


def ingest_file(home, path) -> dict:
    """Import a JSON array/object or JSONL of cards; invalid input changes nothing."""
    path = Path(path).expanduser()
    if not path.is_file():
        raise PaeError(f"lineage 导入文件不存在：{path}")
    raw = path.read_text(encoding="utf-8-sig")
    cards = []
    try:
        parsed = json.loads(raw)
        cards = parsed if isinstance(parsed, list) else parsed.get("nodes", [parsed]) if isinstance(parsed, dict) else []
    except json.JSONDecodeError:
        try:
            cards = [json.loads(line) for line in raw.splitlines() if line.strip()]
        except json.JSONDecodeError as exc:
            raise PaeError(f"lineage 导入文件不是合法 JSON/JSONL：{exc}") from exc
    if not isinstance(cards, list) or not cards:
        raise PaeError("lineage 导入文件没有可读取的节点")
    valid = []
    for i, card in enumerate(cards, 1):
        if not isinstance(card, dict):
            raise PaeError(f"第 {i} 条不是对象")
        if str(card.get("kind", "")).lower() == "synthesis":
            raise PaeError("禁止导入 synthesis 节点；合成只能由本地证据折叠生成")
        try:
            valid.append({k: card.get(k) for k in ("topic", "kind", "title", "summary", "status", "actor", "source", "evidence", "parents", "borrowed_from", "tags", "project") if card.get(k) is not None})
        except Exception as exc:
            raise PaeError(f"第 {i} 条读取失败：{exc}") from exc
    # Validate the whole batch in a scratch vault first: a bad later card must
    # not leave earlier cards in the real append-only lineage.
    with tempfile.TemporaryDirectory(prefix="pae-lineage-validate-") as scratch:
        for i, card in enumerate(valid, 1):
            try:
                record_node(scratch, **card)
            except (PaeError, TypeError, ValueError) as exc:
                raise PaeError(f"第 {i} 条校验失败，整批未导入：{exc}") from exc
    added, skipped = [], []
    for card in valid:
        node, created = record_node(home, **card)
        (added if created else skipped).append(node["id"])
    return {"total": len(valid), "added": added, "skipped": skipped}


def _related(query: str, node: dict) -> bool:
    from .store import score_tokens, tokenize

    tokens = tokenize(query)
    haystack = " ".join([node.get("project", ""), node.get("topic", ""), node.get("title", ""),
                         node.get("summary", ""), " ".join(node.get("tags", []))])
    return bool(tokens) and score_tokens(tokens, haystack) > 0


def scout(home, query: str, limit: int = 6) -> list[dict]:
    """Return active frontier nodes relevant to a task without inventing matches."""
    if not str(query or "").strip():
        return []
    grouped = _group(load_nodes(home))
    hits = []
    for nodes in grouped.values():
        frontier = _frontier(nodes)
        for node in frontier:
            if _related(query, node):
                hits.append({"id": node["id"], "project": node["project"], "topic": node["topic"],
                             "title": node["title"], "summary": node["summary"],
                             "kind": node["kind"], "status": node["status"],
                             "actor": node["actor"], "created_at": node["created_at"]})
    hits.sort(key=lambda item: item["created_at"], reverse=True)
    return hits[: max(1, int(limit))]


def _group(nodes: list[dict]) -> dict[tuple[str, str], list[dict]]:
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for node in nodes:
        groups[(node.get("project", "default"), node.get("topic", "general"))].append(node)
    return groups


def _frontier(nodes: list[dict]) -> list[dict]:
    by_id = {n["id"]: n for n in nodes}
    referenced = set()
    for node in nodes:
        if node.get("status") in {"rejected", "superseded"}:
            continue
        for parent in node.get("parents", []):
            if parent in by_id:
                referenced.add(parent)
    return sorted([n for n in nodes if n["id"] not in referenced and n.get("status") in ACTIVE],
                  key=lambda n: (n.get("created_at", ""), n["id"]))


def _clusters(nodes: list[dict]) -> list[dict]:
    by_key = defaultdict(list)
    for node in nodes:
        if node.get("kind") != "synthesis":
            by_key[node.get("dedupe_key")].append(node)
    result = []
    for key, items in by_key.items():
        origins = {(i.get("actor", ""), i.get("source", "")) for i in items}
        if len(origins) > 1:
            result.append({"dedupe_key": key, "count": len(items),
                           "origins": [{"actor": a, "source": s, "id": i["id"]} for i in items for a, s in [(i.get("actor", ""), i.get("source", ""))]],
                           "title": items[0].get("title", "")})
    return result


def status(home, topic: str | None = None, project: str | None = None) -> dict:
    grouped = _group(load_nodes(home))
    topics = []
    for (proj, top), nodes in sorted(grouped.items()):
        if topic and top != _topic(topic):
            continue
        if project and proj != _project(project):
            continue
        frontier = _frontier(nodes)
        topics.append({"project": proj, "topic": top, "total_nodes": len(nodes),
                       "statuses": {s: sum(1 for n in nodes if n.get("status") == s) for s in sorted(STATUSES) if any(n.get("status") == s for n in nodes)},
                       "frontier": [{"id": n["id"], "kind": n["kind"], "title": n["title"],
                                     "status": n["status"], "actor": n["actor"], "summary": n["summary"],
                                     "created_at": n["created_at"]} for n in frontier],
                       "duplicates": _clusters(nodes),
                       "adoptions": [{"id": n["id"], "title": n["title"], "borrowed_from": n.get("borrowed_from", [])}
                                     for n in nodes if n.get("borrowed_from")]})
    return {"generated_at": now_iso(), "topics": topics}


def _bullet(lines: list[str], items: list[dict], empty: str = "") -> None:
    if not items and empty:
        lines.append(empty)
    for n in items:
        lines.append(f"- **{n['title']}** — {n['summary']} `[{n['id']}; {n['actor']}; {n['status']}]`")


def synthesize(home, *, topic: str, project: str = "default", write: bool = True) -> dict:
    """Fold all non-rejected evidence into an idempotent, parent-linked projection."""
    p = as_paths(home)
    nodes_all = load_nodes(home)
    project, topic = _project(project), _topic(topic)
    nodes = [n for n in nodes_all if n.get("project", "default") == project and n.get("topic") == topic]
    if not nodes:
        raise PaeError(f"没有找到 project={project}, topic={topic} 的升级节点")
    source = [n for n in nodes if n.get("kind") != "synthesis" and n.get("status") not in {"rejected", "superseded"}]
    if not source:
        raise PaeError("该主题没有可合成的有效证据节点")
    basis = "\n".join(sorted(n["id"] for n in source))
    basis_hash = _digest(project + "\n" + topic + "\n" + basis, 16)
    node_id = "S-" + basis_hash
    existing = next((n for n in nodes if n.get("id") == node_id and n.get("kind") == "synthesis"), None)
    if existing:
        node, created = existing, False
    else:
        verified = [n for n in source if n.get("status") == "verified"]
        doing = [n for n in source if n.get("status") in {"in_progress", "exploring"}]
        blocked = [n for n in source if n.get("status") == "blocked"]
        lessons = [n for n in source if n.get("kind") == "lesson"]
        upgrades = [n for n in source if n.get("kind") in {"upgrade", "decision", "artifact"}]
        actors = sorted({n["actor"] for n in source})
        parents = [n["id"] for n in _frontier(nodes) if n.get("kind") != "synthesis"]
        if not parents:
            parents = [n["id"] for n in source]
        summary_lines = [f"递归合成第 {sum(1 for n in nodes if n.get('kind') == 'synthesis') + 1} 版：汇总 {len(source)} 个证据节点，来自 {len(actors)} 个来源身份；不新增未提供的事实。"]
        summary_lines += ["已验证成果：" + ("；".join(n["title"] for n in verified) if verified else "暂无")]
        summary_lines += ["正在推进：" + ("；".join(n["title"] for n in doing) if doing else "暂无")]
        summary_lines += ["阻塞：" + ("；".join(n["title"] for n in blocked) if blocked else "无")]
        summary = "\n".join(summary_lines)
        node = {"schema_version": 1, "id": node_id, "project": project, "topic": topic,
                "kind": "synthesis", "title": f"{topic} · 当前递归成果", "summary": summary,
                "status": "derived", "actor": "pae-lineage", "source": "deterministic-fold",
                "evidence": sorted({e for n in source for e in n.get("evidence", [])}),
                "parents": parents, "borrowed_from": sorted({b for n in source for b in n.get("borrowed_from", [])}),
                "tags": sorted({t for n in source for t in n.get("tags", [])}),
                "dedupe_key": basis_hash, "basis_ids": sorted(n["id"] for n in source),
                "basis_hash": basis_hash, "created_at": now_iso()}
        append_jsonl(_store(home), node)
        created = True
    stamp = basis_hash[:10]
    report_dir = p.home / "lineage" / "reports"
    report_md = report_dir / f"{_digest(project, 8)}-{_digest(topic, 8)}-{stamp}.md"
    report_json = report_dir / f"{_digest(project, 8)}-{_digest(topic, 8)}-{stamp}.json"
    lines = [f"# {project} / {topic} · 递归成果报告", "", f"> 合成节点 `{node_id}`；证据基础 `{basis_hash}`；生成时间 {now_iso()}。", "",
             "> 这是确定性的证据汇总：只有标为 verified 的节点才是其作者已验收的成果；合成本身不等于独立验证。", "",
             "## 当前合成", "", node["summary"], "", "## 前沿任务", ""]
    _bullet(lines, _frontier(nodes), "暂无活跃前沿节点。")
    lines += ["", "## 已验证成果", ""]
    _bullet(lines, [n for n in source if n.get("status") == "verified"], "暂无已验证节点。")
    lines += ["", "## 进行中与待探索", ""]
    _bullet(lines, [n for n in source if n.get("status") in {"in_progress", "exploring"}], "暂无。")
    lines += ["", "## 阻塞", ""]
    _bullet(lines, [n for n in source if n.get("status") == "blocked"], "暂无。")
    lines += ["", "## 经验与判据", ""]
    _bullet(lines, [n for n in source if n.get("kind") == "lesson"], "暂无。")
    lines += ["", "## 重复或竞争实现", ""]
    clusters = _clusters(nodes)
    if clusters:
        for cluster in clusters:
            lines.append(f"- {cluster['title']}：{cluster['count']} 个来源重复实现（`{cluster['dedupe_key']}`）")
    else:
        lines.append("未发现完全同文的跨来源重复；不同表述的语义重复仍需人工审阅。")
    lines += ["", "## 相互借鉴", ""]
    adopts = [n for n in nodes if n.get("borrowed_from")]
    if adopts:
        for n in adopts:
            lines.append(f"- {n['id']} {n['title']} ← 引用 {', '.join(n['borrowed_from'])}")
    else:
        lines.append("尚无显式 borrowed_from 引用。")
    lines += ["", "## 全量升级历史", ""]
    for n in sorted(nodes, key=lambda x: (x.get("created_at", ""), x["id"])):
        ev = "；".join(n.get("evidence", [])) or "未附路径"
        lines.append(f"- {n['created_at']} `{n['id']}` [{n['kind']}/{n['status']}] **{n['title']}** — {n['actor']} — {n['summary']} — 证据：{ev}")
    report = {"node": node, "created": created, "markdown": "\n".join(lines) + "\n",
              "report_md": str(report_md), "report_json": str(report_json),
              "status": status(home, topic=topic, project=project)}
    if write:
        report_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(report_md, report["markdown"])
        atomic_write_text(report_json, json.dumps({k: v for k, v in report.items() if k != "markdown"}, ensure_ascii=False, indent=2) + "\n")
    return report
