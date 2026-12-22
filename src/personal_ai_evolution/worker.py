"""Unattended queue worker: runs a configured agent CLI for queued tasks."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import engine
from .store import (
    PaeError, append_jsonl, append_ledger, clip, load_config, load_json, new_id, normalize_tags,
    now_iso, read_jsonl, write_jsonl,
)


def load_tasks(home) -> list[dict]:
    p = engine.ensure_home(home)
    return read_jsonl(p.queue)


def save_tasks(home, tasks: list[dict]) -> None:
    write_jsonl(engine.ensure_home(home).queue, tasks)


def add_task(home, title: str, goal: str = "", tags=None, checks=None, priority: int = 5,
             due: str | None = None, cwd: str | None = None) -> dict:
    p = engine.ensure_home(home)
    title = (title or "").strip()
    if not title:
        raise PaeError("队列任务标题不能为空")
    task = {
        "id": new_id("Q"), "title": title, "goal": (goal or "").strip(),
        "tags": normalize_tags(tags), "checks": engine.normalize_checks(checks),
        "priority": int(priority), "due": due, "cwd": str(Path(cwd or os.getcwd()).expanduser().resolve()),
        "status": "pending", "created_at": now_iso(), "updated_at": now_iso(), "run_id": None,
        "last_error": None, "runner_returncode": None,
    }
    tasks = load_tasks(p)
    tasks.append(task)
    save_tasks(p, tasks)
    append_ledger(p, "queue.added", task_id=task["id"], title=title)
    return task


def _due(task: dict) -> bool:
    value = task.get("due")
    if not value:
        return True
    try:
        from datetime import datetime
        due = datetime.fromisoformat(value)
        now = datetime.now(due.tzinfo) if due.tzinfo else datetime.now()
        return due <= now
    except (TypeError, ValueError):
        return True


def _pick(tasks: list[dict]) -> dict | None:
    ready = [t for t in tasks if t.get("status") == "pending" and _due(t)]
    if not ready:
        return None
    ready.sort(key=lambda t: (int(t.get("priority", 5)), t.get("created_at", "")))
    return ready[0]


def _worker_prompt(task: dict, run: dict, home) -> str:
    p = home.home if hasattr(home, "home") else Path(home)
    recalled = run.get("recall", {})
    mem_lines = [f"- [{m.get('kind')}] {m.get('text')}" for m in recalled.get("memories", [])] or ["- (no matching memory; do not invent one)"]
    skill_lines = [f"- {s.get('name')}: {s.get('description')}" for s in recalled.get("skills", [])] or ["- (no matching promoted skill)"]
    check_lines = [f"- {c['type']}: {c['value']}" for c in run.get("checks", [])] or ["- (none yet; use --add-cmd/--add-file/--attest during verify)"]
    pae_cmd = os.environ.get("PAE_CMD") or f'"{sys.executable}" -m personal_ai_evolution'
    return "\n".join([
        "You are running as the Personal AI Evolution autonomous worker.",
        "Load and follow the `personal-ai-evolution` skill. Work only within the task's authorized scope, budget, and stop conditions.",
        "Continue within scope until the task is completed, verified, or genuinely blocked. Do not stop merely to report intermediate progress.",
        "",
        f"Task: {task['title']}",
        f"Goal: {task.get('goal') or '(same as title)'}",
        f"Run ID: {run['id']}",
        f"Workspace: {task['cwd']}",
        f"Vault: {p}",
        f"CLI: {pae_cmd}",
        "",
        "Pre-run recall (already recorded in the run; use it, do not fabricate):",
        *mem_lines,
        "Matched skills:",
        *skill_lines,
        "",
        "Pre-registered verification checks:",
        *check_lines,
        "",
        "Required closing sequence:",
        f'1. `{pae_cmd} verify {run["id"]}` (add executable checks first if none exist). Fix and re-verify on failure.',
        f'2. `{pae_cmd} close {run["id"]} --status completed --summary "<actual deliverable>" --lesson "<reusable lesson>" --problem "<phenomenon|cause|fix>"` (status partial/blocked only with real --limit/--blocker evidence).',
        "3. Only if a verified, reusable procedure emerged: `pae skill propose ...`; otherwise state no skill was written.",
        "4. Only if a concrete capability gap remains: `pae recommend RUN_ID --gap ... --query ...`; otherwise skip recommendations.",
        "Never fabricate results. Do not commit or push git unless the task explicitly asks.",
    ]) + "\n"


def _runner_env(home, run_id: str) -> dict:
    env = os.environ.copy()
    p = Path(home.home if hasattr(home, "home") else home)
    env["PAE_HOME"] = str(p)
    env["PAE_RUN_ID"] = run_id
    src = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = src + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PAE_CMD"] = f'"{sys.executable}" -m personal_ai_evolution'
    return env


def process_one(home, timeout: int | None = None) -> dict:
    p = engine.ensure_home(home)
    config = load_config(p)
    tasks = load_tasks(p)
    task = _pick(tasks)
    if task is None:
        return {"processed": False, "reason": "no pending task is due"}
    argv = config.get("runner", {}).get("argv") or []
    if not argv:
        raise PaeError("未配置 runner.argv；请先在 config.json 中配置自动代理启动命令")
    run = engine.start_run(p, task["title"], task.get("goal", ""), tags=task.get("tags", []),
                           checks=task.get("checks", []), cwd=task.get("cwd"))
    task.update({"status": "running", "run_id": run["id"], "updated_at": now_iso()})
    save_tasks(p, tasks)
    prompt = _worker_prompt(task, run, p)
    env = _runner_env(p, run["id"])
    seconds = int(timeout if timeout is not None else config.get("runner", {}).get("timeout_sec", 1800))
    prompt_mode = config.get("runner", {}).get("prompt_mode", "stdin")
    args = [sys.executable if str(argv[0]) == "{python}" else str(argv[0]), *[str(a) for a in argv[1:]]]
    if prompt_mode == "arg":
        args.append(prompt)
    started = time.monotonic()
    try:
        completed = subprocess.run(args, input=prompt if prompt_mode != "arg" else None, cwd=task.get("cwd"),
                                   env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=seconds)
        returncode, stdout, stderr = completed.returncode, completed.stdout or "", completed.stderr or ""
    except FileNotFoundError as exc:
        returncode, stdout, stderr = None, "", f"runner not found: {exc}"
    except subprocess.TimeoutExpired as exc:
        returncode, stdout, stderr = None, str(exc.stdout or ""), f"runner timeout after {seconds}s"
    except OSError as exc:
        returncode, stdout, stderr = None, "", str(exc)
    duration = int((time.monotonic() - started) * 1000)
    log_file = p.logs / f"worker-{run['id']}.log"
    log_file.write_text(f"$ {' '.join(args)}\n\n[stdout]\n{stdout}\n[stderr]\n{stderr}\n", encoding="utf-8")
    fresh = engine.load_run(p, run["id"])
    fresh["worker"] = {"argv": args, "cwd": task.get("cwd"), "returncode": returncode, "duration_ms": duration,
                       "stdout_tail": clip(stdout, 3000), "stderr_tail": clip(stderr, 2000), "log": str(log_file)}
    engine.save_run(p, fresh)
    tasks = load_tasks(p)
    for item in tasks:
        if item["id"] == task["id"]:
            item.update({"updated_at": now_iso(), "runner_returncode": returncode, "last_error": None if returncode == 0 else clip(stderr or stdout, 500)})
            if returncode is None:
                item["status"] = "needs_attention"
            elif fresh.get("state") == "closed":
                item["status"] = {"completed": "done", "partial": "partial", "blocked": "blocked"}.get(fresh.get("status"), "needs_attention")
            else:
                item["status"] = "needs_attention"
                item["last_error"] = "runner exited without closing the PAE run"
            task = item
            break
    save_tasks(p, tasks)
    append_ledger(p, "worker.finished", task_id=task["id"], run_id=run["id"], status=task["status"], returncode=returncode)
    return {"processed": True, "task": task, "run_id": run["id"], "run_state": fresh.get("state"), "run_status": fresh.get("status"),
            "returncode": returncode, "duration_ms": duration, "log": str(log_file)}


def run_worker(home, once: bool = True, interval: int = 30, max_tasks: int | None = None) -> list[dict]:
    results = []
    count = 0
    while True:
        result = process_one(home)
        results.append(result)
        if result.get("processed"):
            count += 1
        if once or (max_tasks is not None and count >= max_tasks):
            break
        if not result.get("processed"):
            time.sleep(max(1, int(interval)))
    return results
