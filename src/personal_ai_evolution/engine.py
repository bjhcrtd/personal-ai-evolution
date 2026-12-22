"""Task lifecycle engine: recall -> execute -> verify -> review -> evolve."""
from __future__ import annotations

import os
import subprocess
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from . import memory as memory_mod
from . import persona as persona_mod
from . import skills as skills_mod
from . import lineage as lineage_mod
from .store import (
    PaeError, append_ledger, as_paths, clean_list, clip, init_home,
    load_config, load_json, now_iso, save_json, score_tokens, tokenize,
)


def ensure_home(home):
    return init_home(home)


def normalize_check(spec) -> dict:
    if isinstance(spec, dict):
        kind = str(spec.get("type", "cmd")).strip().lower()
        value = str(spec.get("value", "")).strip()
    else:
        text = str(spec or "").strip()
        if text.startswith("cmd:"):
            kind, value = "cmd", text[4:].strip()
        elif text.startswith("file:"):
            kind, value = "file", text[5:].strip()
        elif text.startswith("attest:"):
            kind, value = "attest", text[7:].strip()
        else:
            kind, value = "cmd", text
    if kind not in {"cmd", "file", "attest"}:
        raise PaeError("校验类型只能是 cmd、file 或 attest")
    if not value:
        raise PaeError("校验内容不能为空")
    return {"type": kind, "value": value}


def normalize_checks(checks) -> list[dict]:
    result = []
    for item in checks or []:
        check = normalize_check(item)
        if check not in result:
            result.append(check)
    return result


def start_run(home, title: str, goal: str = "", tags=None, checks=None, cwd: str | None = None) -> dict:
    p = ensure_home(home)
    title = (title or "").strip()
    if not title:
        raise PaeError("任务标题不能为空")
    tags = [str(t).strip().lower() for t in clean_list(tags) if str(t).strip()]
    run_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    query = " ".join([title, goal or "", " ".join(tags)])
    memories = memory_mod.recall_memories(p, query, tags=tags, limit=6, always_pinned=True)
    matched_skills = skills_mod.recall_skills(p, query, tags=tags, limit=4)
    skills_mod.bump_skill_use(p, [s["name"] for s in matched_skills])
    lineage_hits = lineage_mod.scout(p, query, limit=6)
    q_tokens = tokenize(query)
    related = []
    for path in sorted(p.runs.glob("*.json")):
        if path.stem == run_id:
            continue
        other = load_json(path, {}) or {}
        haystack = " ".join([other.get("title", ""), other.get("goal", ""), " ".join(other.get("tags", []))])
        score = score_tokens(q_tokens, haystack)
        if score > 0:
            related.append({"run_id": other.get("id", path.stem), "title": other.get("title", ""), "status": other.get("status"), "state": other.get("state"), "score": round(score, 3)})
    related.sort(key=lambda r: r["score"], reverse=True)
    persona_view = persona_mod.build_persona(p)
    run = {
        "schema_version": 1,
        "id": run_id,
        "title": title,
        "goal": (goal or "").strip(),
        "tags": tags,
        "state": "open",
        "status": None,
        "cwd": str(Path(cwd or os.getcwd()).expanduser().resolve()),
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "checks": normalize_checks(checks),
        "recall": {
            "profile": None,
            "persona": persona_view,
            "memories": memories,
            "skills": matched_skills,
            "related_runs": related[:3],
            "lineage": lineage_hits,
        },
        "verification": {"passed": False, "checks": [], "verified_at": None},
        "review": None,
        "recommendations": [],
    }
    # Snapshot the profile actually used, so later edits cannot rewrite pre-run evidence.
    profile = load_json(p.profile, {}) or {}
    run["recall"]["profile"] = {
        "display_name": profile.get("display_name", ""),
        "language": profile.get("language", "auto"),
        "reply_style": profile.get("reply_style", ""),
        "reply_format": profile.get("reply_format", ""),
        "interests": profile.get("interests", []),
        "domains": profile.get("domains", []),
        "constraints": profile.get("constraints", []),
        "capabilities": profile.get("capabilities", []),
    }
    save_json(p.run_file(run_id), run)
    append_ledger(p, "run.started", run_id=run_id, title=title, recall_memories=len(memories), recall_skills=len(matched_skills))
    return run


def load_run(home, run_id: str) -> dict:
    return skills_mod.load_run(as_paths(home), run_id)


def save_run(home, run: dict) -> None:
    p = as_paths(home).ensure()
    run["updated_at"] = now_iso()
    save_json(p.run_file(run["id"]), run)


def _run_check(check: dict, cwd: Path, timeout: int) -> dict:
    kind, value = check["type"], check["value"]
    result = {"type": kind, "value": value, "passed": False, "started_at": now_iso()}
    if kind == "attest":
        result["passed"] = len(value.strip()) >= 8
        result["detail"] = "agent attestation: read-back reviewed against the user's acceptance criteria" if result["passed"] else "attestation too short"
        return result
    if kind == "file":
        target = Path(value).expanduser()
        if not target.is_absolute():
            target = cwd / target
        try:
            info = target.stat()
            result["passed"] = target.is_file() and info.st_size > 0
            result["path"] = str(target)
            result["size"] = info.st_size
            result["detail"] = "file exists and is non-empty" if result["passed"] else "file is empty"
        except OSError as exc:
            result["path"] = str(target)
            result["detail"] = f"file check failed: {exc}"
        return result
    started = time.monotonic()
    try:
        completed = subprocess.run(value, shell=True, cwd=str(cwd), capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=max(1, int(timeout)))
        result.update({"passed": completed.returncode == 0, "returncode": completed.returncode,
                       "stdout": clip(completed.stdout, 4000), "stderr": clip(completed.stderr, 4000)})
    except subprocess.TimeoutExpired as exc:
        result.update({"passed": False, "returncode": None, "detail": f"timeout after {timeout}s",
                       "stdout": clip(exc.stdout or "", 2000) if isinstance(exc.stdout, str) else "",
                       "stderr": clip(exc.stderr or "", 2000) if isinstance(exc.stderr, str) else ""})
    except OSError as exc:
        result.update({"passed": False, "returncode": None, "detail": str(exc)})
    result["duration_ms"] = int((time.monotonic() - started) * 1000)
    return result


def verify_run(home, run_id: str, add_checks=None, timeout: int | None = None, cwd: str | None = None) -> dict:
    p = ensure_home(home)
    run = load_run(p, run_id)
    if run.get("state") == "closed":
        raise PaeError("任务已关闭，不能再修改复验记录")
    checks = list(run.get("checks", []))
    for item in normalize_checks(add_checks):
        if item not in checks:
            checks.append(item)
    if not checks:
        raise PaeError("还没有复验项；请先添加 --add-cmd/--add-file/--attest（或建 run 时传 --check-cmd/--check-file）")
    run["checks"] = checks
    config = load_config(p)
    seconds = int(timeout if timeout is not None else config.get("verify_timeout_sec", 120))
    base = Path(cwd or run.get("cwd") or os.getcwd()).expanduser().resolve()
    results = [_run_check(check, base, seconds) for check in checks]
    passed = bool(results) and all(item["passed"] for item in results)
    run["verification"] = {"passed": passed, "checks": results, "verified_at": now_iso(), "cwd": str(base)}
    run["state"] = "verified" if passed else "open"
    save_run(p, run)
    append_ledger(p, "run.verified", run_id=run_id, passed=passed, checks=len(results))
    return run


def _parse_problems(problems) -> list[dict]:
    result = []
    for item in problems or []:
        if isinstance(item, dict):
            phenomenon = str(item.get("phenomenon", "")).strip()
            cause = str(item.get("cause", "")).strip()
            fix = str(item.get("fix", "")).strip()
        else:
            parts = [part.strip() for part in str(item).split("|", 2)]
            phenomenon = parts[0] if parts else ""
            cause = parts[1] if len(parts) > 1 else ""
            fix = parts[2] if len(parts) > 2 else ""
        if not phenomenon and not cause and not fix:
            continue
        result.append({"phenomenon": phenomenon, "cause": cause, "fix": fix})
    return result


def close_run(home, run_id: str, summary: str, status: str = "completed", problems=None,
              lessons=None, worked=None, improvements=None, limits=None, blocker=None, evidence=None) -> dict:
    p = ensure_home(home)
    run = load_run(p, run_id)
    if run.get("state") == "closed":
        raise PaeError("任务已关闭；复盘记录不可覆盖")
    status = (status or "completed").strip().lower()
    if status not in {"completed", "partial", "blocked"}:
        raise PaeError("status 只能是 completed、partial 或 blocked")
    summary = (summary or "").strip()
    if not summary:
        raise PaeError("summary 不能为空；写清实际交付或阻塞事实")
    if status == "completed" and not (run.get("verification") or {}).get("passed"):
        raise PaeError("status=completed 需要先通过交付复验；请运行 pae verify RUN_ID 并确保全部检查通过")
    if status == "partial" and not (clean_list(limits) or (blocker or "").strip()):
        raise PaeError("status=partial 需要 --limit 或 --blocker 说明未完成范围")
    if status == "blocked" and not (blocker or "").strip():
        raise PaeError("status=blocked 需要 --blocker 写明具体阻塞条件")
    problems = _parse_problems(problems)
    lessons = clean_list(lessons)
    worked = clean_list(worked)
    improvements = clean_list(improvements)
    limits = clean_list(limits)
    evidence = clean_list(evidence)
    memory_ids = []
    outcome, _ = memory_mod.add_memory(
        p, "outcome", f"任务「{run['title']}」{status}：{summary}",
        tags=run.get("tags", []) + ["outcome", status], run_id=run_id, source="agent",
    )
    memory_ids.append(outcome["id"])
    for lesson in lessons:
        if lesson.lower() in {"无", "none", "n/a"}:
            continue
        event, _ = memory_mod.add_memory(p, "lesson", lesson, tags=run.get("tags", []) + ["lesson"], run_id=run_id, source="agent",
                                         confidence="verified" if status == "completed" else "inferred")
        memory_ids.append(event["id"])
    for problem in problems:
        text = f"现象：{problem['phenomenon'] or '未记录'}；根因：{problem['cause'] or '待查'}；修复：{problem['fix'] or '待验证'}"
        event, _ = memory_mod.add_memory(p, "pitfall", text, tags=run.get("tags", []) + ["pitfall"], run_id=run_id, source="agent",
                                         confidence="verified" if status == "completed" and problem["fix"] else "inferred")
        memory_ids.append(event["id"])
    for improvement in improvements:
        if improvement.lower() in {"无", "none", "n/a"}:
            continue
        event, _ = memory_mod.add_memory(p, "criterion", improvement, tags=run.get("tags", []) + ["improvement"], run_id=run_id, source="agent",
                                         confidence="verified" if status == "completed" else "inferred")
        memory_ids.append(event["id"])
    run["status"] = status
    run["state"] = "closed"
    run["closed_at"] = now_iso()
    run["review"] = {
        "summary": summary, "problems": problems, "lessons": lessons, "worked": worked,
        "improvements": improvements, "limits": limits, "blocker": (blocker or "").strip() or None,
        "evidence": evidence, "memory_ids": memory_ids,
    }
    save_run(p, run)
    promoted = skills_mod.apply_pending_promotions(p)
    run["skills_promoted"] = [item["name"] for item in promoted]
    save_run(p, run)
    memory_mod.render_memory_md(p)
    append_ledger(p, "run.closed", run_id=run_id, status=status, memories_written=len(memory_ids), skills_promoted=run["skills_promoted"])
    return run


def recall_runs(home, query: str, limit: int = 5) -> list[dict]:
    p = as_paths(home)
    tokens = tokenize(query or "")
    if not tokens:
        return []
    found = []
    for path in p.runs.glob("*.json"):
        run = load_json(path, {}) or {}
        haystack = " ".join([run.get("title", ""), run.get("goal", ""), " ".join(run.get("tags", []))])
        score = score_tokens(tokens, haystack)
        if score > 0:
            found.append({"id": run.get("id", path.stem), "title": run.get("title", ""), "status": run.get("status"), "state": run.get("state"),
                          "closed_at": run.get("closed_at"), "score": round(score, 3)})
    found.sort(key=lambda item: (item["score"], item.get("closed_at") or ""), reverse=True)
    return found[: max(1, int(limit))]


def patrol(home, stale_hours: int | None = None) -> dict:
    p = ensure_home(home)
    config = load_config(p)
    hours = float(stale_hours if stale_hours is not None else config.get("stale_run_hours", 24))
    promoted = skills_mod.apply_pending_promotions(p)
    threshold = max(1, int(config.get("skill_promotion_threshold", 2)))
    candidates = []
    for path in sorted(p.candidates.glob("*.json")):
        candidate = load_json(path, {}) or {}
        if candidate.get("status") == "candidate":
            candidates.append({"name": candidate["name"], "evidence_count": len(candidate.get("evidence_runs", [])), "threshold": threshold})
    stale = []
    cutoff = datetime.now().astimezone() - timedelta(hours=hours)
    for path in sorted(p.runs.glob("*.json")):
        run = load_json(path, {}) or {}
        if run.get("state") == "closed":
            continue
        try:
            created = datetime.fromisoformat(run.get("created_at"))
        except (TypeError, ValueError):
            continue
        if created < cutoff:
            stale.append({"run_id": run.get("id", path.stem), "title": run.get("title", ""), "state": run.get("state"), "created_at": run.get("created_at")})
    report = {"generated_at": now_iso(), "stale_hours": hours, "stale_runs": stale, "pending_candidates": candidates, "promoted_now": promoted,
              "active_skills": len(skills_mod.list_skills(p))}
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    report_json = p.reports / f"patrol-{stamp}.json"
    report_md = p.reports / f"patrol-{stamp}.md"
    save_json(report_json, report)
    lines = [f"# Patrol report {stamp}", "", f"- Stale open runs (>{hours:g}h): {len(stale)}", f"- Promoted now: {len(promoted)}", f"- Pending candidates: {len(candidates)}", ""]
    lines += [f"- Stale run `{item['run_id']}`: {item['title']} ({item['state']})" for item in stale]
    lines += [f"- Candidate `{item['name']}`: {item['evidence_count']}/{item['threshold']}" for item in candidates]
    report_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    report["report_files"] = [str(report_md), str(report_json)]
    return report
