"""Command-line interface for Personal AI Evolution."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__, engine, install, lineage, memory, persona, publish as publisher, recommend, skills, worker
from .store import (
    PaeError, Paths, as_paths, init_home, json_line, load_config, load_json, load_profile,
    now_iso, save_config, set_config_value, update_profile,
)

MARK_START = "━━━ 跑前查取 ━━━"
MARK_VERIFY = "━━━ 交付复验 ━━━"
MARK_REVIEW = "━━━ 复盘与自进化 ━━━"
MARK_RECOMMEND = "━━━ 条件推荐 ━━━"


def resolve_home(args) -> Paths:
    raw = getattr(args, "home", None) or os.environ.get("PAE_HOME") or (Path.home() / ".pae")
    return Paths(raw)


def out(args, obj, text: str) -> None:
    if getattr(args, "json", False):
        print(json_line(obj))
    else:
        print(text)


def profile_fields_from_args(args) -> dict:
    fields = {}
    for arg, key in (("name", "display_name"), ("language", "language"), ("reply_style", "reply_style"), ("reply_format", "reply_format")):
        value = getattr(args, arg, None)
        if value is not None:
            fields[key] = value
    if getattr(args, "interest", None) is not None:
        fields["interests"] = args.interest
    if getattr(args, "domain", None) is not None:
        fields["domains"] = args.domain
    if getattr(args, "constraint", None) is not None:
        fields["constraints"] = args.constraint
    if getattr(args, "capability", None) is not None:
        fields["capabilities"] = args.capability
    return fields


def add_profile_capture(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--name", default=None, help="显示名")
    parser.add_argument("--language", default=None, help="回复语言，例如 zh-CN / en")
    parser.add_argument("--reply-style", default=None, help="回复风格")
    parser.add_argument("--reply-format", default=None, help="用户希望 AI 每次采用的回复格式")
    parser.add_argument("--interest", action="append", default=None, help="个人兴趣/关注领域，可重复")
    parser.add_argument("--domain", action="append", default=None, help="常做任务领域，可重复")
    parser.add_argument("--constraint", action="append", default=None, help="长期约束，可重复")
    parser.add_argument("--capability", action="append", default=None, help="用户声明自己具备的能力，可重复；不是兴趣，也不代表已验证")


def cmd_init(args) -> int:
    p = init_home(resolve_home(args), profile_fields=profile_fields_from_args(args))
    text = "\n".join([f"Personal AI Evolution 记忆库已就绪：{p.home}", f"配置文件：{p.config}", f"个人档案：{p.profile}",
        f"下一步：python pae.py --home \"{p.home}\" install --host universal --workspace <你的工作区>"])
    out(args, {"home": str(p.home), "config": str(p.config), "profile": str(p.profile), "persona": str(p.persona)}, text)
    return 0


def cmd_bootstrap(args) -> int:
    p = resolve_home(args)
    result = install.bootstrap(p, host=args.host, workspace=args.workspace, skills_dir=args.skills_dir,
                               rules_file=args.rules_file, profile_fields=profile_fields_from_args(args),
                               dry_run=args.dry_run)
    if result.get("dry_run"):
        text = "\n".join([
            "Personal AI Evolution 安装预演（--dry-run，未写入任何文件）。",
            f"记忆库：{result['home']}",
            f"核心技能将复制到：{result['skill_target']}",
            f"宿主规则文件将{ '更新' if result['rules_action'] == 'would_updated' else '创建'}：{result['rules_file']}",
            f"CLI 启动命令：{result['launcher']}；若不在 PATH：{result['fallback_launcher']}",
        ])
    else:
        text = "\n".join([
            "Personal AI Evolution 安装完成。",
            f"记忆库：{result['home']}",
            f"核心技能已复制到：{result['skill_target']}",
            f"宿主规则文件已{'更新' if result['rules_action'] == 'updated' else '创建'}：{result['rules_file']}",
            f"CLI 启动命令：{result['launcher']}；若不在 PATH：{result['fallback_launcher']}",
            "请新开一个会话，让 AI 先加载 personal-ai-evolution 技能；也可以直接说：开始一个任务，先做跑前查取。",
        ])
    out(args, result, text)
    return 0


def cmd_publish(args) -> int:
    result = publisher.publish_project(
        args.root or Path.cwd(),
        repo=args.repo,
        branch=args.branch,
        tag=args.tag,
        title=args.title,
        notes=args.notes,
        notes_file=args.notes_file,
        private=args.private,
        dry_run=args.dry_run,
        skip_check=args.skip_check,
        skip_release=args.skip_release,
        skip_assets=args.skip_assets,
        replace_assets=args.replace_assets,
        token_file=args.token_file,
        token_env=args.token_env,
        dist_dir=args.dist_dir,
        message=args.message,
        api_url=args.api_url,
        upload_url=args.upload_url,
    )
    if args.json:
        print(json_line(result))
        return 0
    if result.get("dry_run"):
        print("一键发布预演（未联网、未写入）。")
        print(f"目标仓库：{result['repo']}；分支：{result['branch']}；标签：{result['tag']}")
        print(f"将发布 {result['files']} 个文件；提交信息：{result['commit_message']}")
        print("发行包：" + (", ".join(result.get("assets", [])) or "(尚未构建)"))
        print("本地自检：" + ("将通过 pae publish 执行" if result.get("local_check") == "would_run" else "跳过"))
        return 0
    print(f"发布完成：{result['repo_url']}（分支 {result['branch']}）")
    print(
        f"提交 {result['commit'][:12]}："
        + ("新建提交" if result.get("commit_created") else "远端文件已一致，复用现有提交")
        + f"；本地文件 {result['files']} 个；本地自检={result.get('local_check')}"
    )
    if result.get("release_url"):
        print("Release：" + result["release_url"] + ("（新建）" if result.get("release_created") else "（复用已有）"))
        uploaded = result.get("assets_uploaded", [])
        skipped = result.get("assets_skipped", [])
        print("已上传资产：" + (", ".join(uploaded) or "无"))
        if skipped:
            print("已存在而跳过：" + ", ".join(skipped))
    else:
        print("Release：已跳过")
    return 0


def cmd_profile(args) -> int:
    p = resolve_home(args)
    if args.profile_command == "show":
        profile = load_profile(p)
        if args.json:
            print(json_line(profile))
            return 0
        lines = ["个人 AI 档案", f"显示名：{profile.get('display_name') or '(未设置)'}", f"语言：{profile.get('language')}",
                 f"回复风格：{profile.get('reply_style')}", f"回复格式：{profile.get('reply_format') or '(未设置)'}",
                 f"兴趣：{', '.join(profile.get('interests', [])) or '(无)'}", f"领域：{', '.join(profile.get('domains', [])) or '(无)'}",
                 f"能力声明：{', '.join(profile.get('capabilities', [])) or '(无)'}", "长期约束："]
        lines += [f"- {c}" for c in profile.get("constraints", [])]
        print("\n".join(lines))
        return 0
    fields = {}
    for arg, key in (("name", "display_name"), ("language", "language"), ("reply_style", "reply_style"), ("reply_format", "reply_format")):
        value = getattr(args, arg, None)
        if value is not None:
            fields[key] = value
    current = load_profile(p)
    if args.clear_interests:
        fields["interests"] = []
    if args.clear_constraints:
        fields["constraints"] = []
    if args.clear_capabilities:
        fields["capabilities"] = []
    if args.interest is not None:
        fields["interests"] = args.interest
    if args.add_interest:
        fields["interests"] = current.get("interests", []) + args.add_interest
    if args.domain is not None:
        fields["domains"] = args.domain
    if args.add_domain:
        fields["domains"] = current.get("domains", []) + args.add_domain
    if args.constraint is not None:
        fields["constraints"] = args.constraint
    if args.add_constraint:
        fields["constraints"] = current.get("constraints", []) + args.add_constraint
    if args.capability is not None:
        fields["capabilities"] = args.capability
    if args.add_capability:
        fields["capabilities"] = current.get("capabilities", []) + args.add_capability
    profile = update_profile(p, fields)
    out(args, profile, "个人 AI 档案已更新。\n" + json.dumps(profile, ensure_ascii=False, indent=2))
    return 0


def cmd_persona(args) -> int:
    p = resolve_home(args)
    data = persona.render_persona_md(p)
    out(args, data, persona.format_persona(data))
    return 0


def cmd_remember(args) -> int:
    p = resolve_home(args)
    event, created = memory.add_memory(p, args.kind, args.text, tags=args.tag, key=args.key, source=args.source,
                                       confidence=args.confidence, pinned=args.pin)
    text = ("已写入长期记忆：" if created else "已合并到既有长期记忆：") + memory.format_memory(event)
    out(args, {"created": created, "event": event}, text)
    return 0


def cmd_recall(args) -> int:
    p = resolve_home(args)
    memories = memory.recall_memories(p, args.query, tags=args.tag, limit=args.limit)
    matched_skills = skills.recall_skills(p, args.query, tags=args.tag, limit=4)
    runs = engine.recall_runs(p, args.query, limit=5)
    lineage_hits = lineage.scout(p, args.query, limit=6)
    if args.json:
        print(json_line({"memories": memories, "skills": matched_skills, "runs": runs, "lineage": lineage_hits}))
        return 0
    print("记忆召回" + (f"（{args.query}）" if args.query else ""))
    print("记忆：" + ("无命中" if not memories else ""))
    for event in memories:
        print(f"  - {memory.format_memory(event)}")
    print("技能：" + ("无命中" if not matched_skills else ""))
    for skill in matched_skills:
        print(f"  - {skill['name']}：{skill['description']}")
    if runs:
        print("相关历史任务：")
        for run in runs:
            print(f"  - {run['id']} {run['title']}（{run.get('status') or run.get('state')}）")
    if lineage_hits:
        print("相关升级前沿：")
        for item in lineage_hits:
            print(f"  - [{item['kind']}/{item['status']}] {item['title']}（{item['actor']}，{item['id']}）")
    return 0


def format_start(run: dict) -> str:
    recall = run.get("recall", {})
    profile = recall.get("profile") or {}
    lines = [MARK_START, f"Run: {run['id']}  任务: {run['title']}"]
    if profile:
        lines.append(f"档案: 语言={profile.get('language')} 风格={profile.get('reply_style') or '(默认)'} 格式={profile.get('reply_format') or '(默认)'}")
        if profile.get("interests"):
            lines.append("兴趣: " + "、".join(profile["interests"]))
        for constraint in profile.get("constraints", []):
            lines.append(f"约束: {constraint}")
    persona_view = recall.get("persona") or {}
    if persona_view:
        identity = persona_view.get("identity", {})
        lines.append(f"预设: {identity.get('display_name', '')}（{persona_view.get('mode')}）")
        caps = persona_view.get("capabilities", {})
        extras = caps.get("declared", []) + caps.get("learned", [])
        lines.append("当前能力: 通用工作能力" + ("；" + "；".join(extras) if extras else "（尚未声明或晋升额外能力）"))
    mems = recall.get("memories", [])
    if mems:
        lines.append("命中记忆:")
        lines += [f"  - {memory.format_memory(m)}" for m in mems]
    else:
        lines.append("命中记忆: 无（不要假装记得未记录的事）")
    matched = recall.get("skills", [])
    if matched:
        lines.append("命中技能:")
        lines += [f"  - {s['name']}：{s['description']}" for s in matched]
    else:
        lines.append("命中技能: 无")
    related = recall.get("related_runs", [])
    if related:
        lines.append("相关历史任务: " + "；".join(f"{r['run_id']} {r['title']}（{r.get('status') or r.get('state')}）" for r in related))
    lineage_hits = recall.get("lineage", [])
    if lineage_hits:
        lines.append("相关升级前沿:")
        lines.extend(f"  - [{n['kind']}/{n['status']}] {n['title']}（{n['actor']}，{n['id']}）" for n in lineage_hits)
    if run.get("checks"):
        lines.append("预置复验: " + "；".join(f"{c['type']}:{c['value']}" for c in run["checks"]))
    lines.append(f"执行后请复验：pae verify {run['id']}；再 close。")
    return "\n".join(lines)


def cmd_start(args) -> int:
    p = resolve_home(args)
    checks = []
    for cmd in args.check_cmd or []:
        checks.append({"type": "cmd", "value": cmd})
    for path in args.check_file or []:
        checks.append({"type": "file", "value": path})
    for spec in args.check or []:
        checks.append(spec)
    run = engine.start_run(p, args.title, goal=args.goal or "", tags=args.tag, checks=checks, cwd=args.cwd)
    out(args, run, format_start(run))
    return 0


def format_verify(run: dict) -> str:
    verification = run.get("verification") or {}
    lines = [MARK_VERIFY, f"Run: {run['id']}  结果: {'PASS ✅' if verification.get('passed') else 'FAIL ❌'}"]
    for check in verification.get("checks", []):
        status = "PASS" if check.get("passed") else "FAIL"
        lines.append(f"[{status}] {check.get('type')}: {check.get('value')}")
        if check.get("type") == "cmd":
            if check.get("returncode") is not None:
                lines.append(f"  exit={check['returncode']} duration={check.get('duration_ms', 0)}ms")
            if not check.get("passed"):
                if check.get("detail"):
                    lines.append(f"  detail: {check['detail']}")
                if check.get("stderr"):
                    lines.append("  stderr: " + check["stderr"].strip().replace("\n", " | ")[:600])
                if check.get("stdout"):
                    lines.append("  stdout: " + check["stdout"].strip().replace("\n", " | ")[:600])
        elif check.get("detail"):
            lines.append(f"  detail: {check['detail']}")
    if verification.get("passed"):
        lines.append(f"下一步：pae close {run['id']} --status completed --summary \"<实际交付>\"")
    else:
        lines.append("尚有复验未通过；修复后重新 verify，不要宣称完成。")
    return "\n".join(lines)


def cmd_verify(args) -> int:
    p = resolve_home(args)
    checks = []
    for cmd in args.add_cmd or []:
        checks.append({"type": "cmd", "value": cmd})
    for path in args.add_file or []:
        checks.append({"type": "file", "value": path})
    for statement in args.attest or []:
        checks.append({"type": "attest", "value": statement})
    run = engine.verify_run(p, args.run_id, add_checks=checks, timeout=args.timeout, cwd=args.cwd)
    out(args, run, format_verify(run))
    return 0 if run.get("verification", {}).get("passed") else 1


def format_close(run: dict) -> str:
    review = run.get("review") or {}
    lines = [MARK_REVIEW, f"结论: {run.get('status')}  Run: {run['id']}", f"交付与复盘: {review.get('summary')}"]
    problems = review.get("problems", [])
    if problems:
        for problem in problems:
            lines.append(f"⚠️ 问题：{problem.get('phenomenon') or '未记录'}")
            lines.append(f"   根因：{problem.get('cause') or '待查'}")
            lines.append(f"   修复：{problem.get('fix') or '待验证'}")
    else:
        lines.append("⚠️ 问题：本次未记录到明确问题（无则如实留空，不硬凑）。")
    for lesson in review.get("lessons", []):
        lines.append(f"✅ 已沉淀经验：{lesson}")
    for improvement in review.get("improvements", []):
        lines.append(f"🔁 改进动作：{improvement}")
    for item in review.get("limits", []):
        lines.append(f"范围限制：{item}")
    if review.get("blocker"):
        lines.append(f"阻塞：{review['blocker']}")
    if review.get("worked"):
        lines.append("做得好的：" + "；".join(review["worked"]))
    if review.get("evidence"):
        lines.append("证据：" + "；".join(review["evidence"]))
    lines.append(f"✅ 记忆库：写入/合并 {len(review.get('memory_ids', []))} 条（outcome/lesson/pitfall/improvement）。")
    promoted = run.get("skills_promoted", [])
    if promoted:
        lines.append("🧩 技能晋升：" + "、".join(f"`{name}`" for name in promoted))
    else:
        lines.append("🧩 技能：本次无技能晋升。如已提出候选，请用 `pae skill propose` 补写并在达到门槛后自动晋升；如无可复用流程则如实说明“本次不写技能”。")
    return "\n".join(lines)


def cmd_close(args) -> int:
    p = resolve_home(args)
    run = engine.close_run(p, args.run_id, args.summary, status=args.status, problems=args.problem, lessons=args.lesson,
                           worked=args.worked, improvements=args.improvement, limits=args.limit, blocker=args.blocker, evidence=args.evidence)
    out(args, run, format_close(run))
    return 0


def cmd_show(args) -> int:
    run = engine.load_run(resolve_home(args), args.run_id)
    if args.json:
        print(json_line(run))
    else:
        print(f"{run['id']} | {run['state']} | {run.get('status')} | {run['title']}")
        if run.get("review"):
            print(format_close(run))
        elif run.get("verification", {}).get("checks"):
            print(format_verify(run))
        else:
            print(format_start(run))
    return 0


def cmd_skill(args) -> int:
    p = resolve_home(args)
    if args.skill_command == "list":
        items = skills.list_skills(p)
        if args.json:
            print(json_line(items))
            return 0
        if not items:
            print("还没有已晋升技能。候选达到验证门槛后会自动晋升。")
        for item in items:
            print(f"- {item['name']} — {item['description']}（已用 {item.get('use_count', 0)} 次）")
        return 0
    if args.skill_command == "show":
        entry = skills.get_skill(p, args.name)
        if args.json:
            print(json_line(entry))
        else:
            print((p.home / entry["path"]).read_text(encoding="utf-8"))
        return 0
    result = skills.propose_skill(p, args.run_id, args.name, args.when_to_use, args.procedure, args.verification,
                                  pitfalls=args.pitfall, tags=args.tag)
    if args.json:
        print(json_line(result))
        return 0
    if result["promoted"]:
        skill = result["skill"]
        print("🧩 技能已晋升：" + f"`{skill['name']}`（证据 {result['evidence_count']}/{result['threshold']}）")
        print(f"文件：{skill['path']}")
        print(f"适用：{skill['description']}")
    else:
        print(f"🧩 技能候选已保存：`{args.name}`（证据 {result['evidence_count']}/{result['threshold']}，尚未晋升）")
        print("达到门槛后可自动晋升；届时 AI 必须在复盘里明确告诉用户。")
    return 0


def cmd_recommend(args) -> int:
    p = resolve_home(args)
    sources = ["github", "skillhub"] if args.source == "all" else [args.source]
    record = recommend.recommend_for_run(p, args.run_id, args.gap, queries=args.query, limit=args.limit, sources=sources)
    out(args, record, MARK_RECOMMEND + "\n" + recommend.format_recommendations(record))
    return 0


def cmd_queue(args) -> int:
    p = resolve_home(args)
    if args.queue_command == "list":
        tasks = worker.load_tasks(p)
        if args.status:
            tasks = [t for t in tasks if t.get("status") == args.status]
        if args.json:
            print(json_line(tasks))
            return 0
        if not tasks:
            print("队列为空。")
        for task in tasks:
            print(f"- {task['id']} [{task['status']}] p{task.get('priority', 5)} {task['title']}" + (f" (run {task['run_id']})" if task.get("run_id") else ""))
        return 0
    checks = [{"type": "cmd", "value": c} for c in (args.check_cmd or [])] + [{"type": "file", "value": f} for f in (args.check_file or [])]
    task = worker.add_task(p, args.title, goal=args.goal or "", tags=args.tag, checks=checks, priority=args.priority, due=args.due, cwd=args.cwd)
    out(args, task, f"已加入队列：{task['id']} {task['title']}（优先级 {task['priority']}）")
    return 0


def cmd_worker(args) -> int:
    p = resolve_home(args)
    if args.loop and args.once:
        raise PaeError("--once 与 --loop 不能同时使用")
    results = worker.run_worker(p, once=not args.loop, interval=args.interval, max_tasks=args.max_tasks)
    if args.json:
        print(json_line(results))
        return 0
    processed = [r for r in results if r.get("processed")]
    if not processed:
        print("没有到期的待办任务。")
        return 0
    for result in processed:
        task = result["task"]
        print(f"- {task['id']} → {task['status']}；run={result['run_id']} state={result.get('run_state')} status={result.get('run_status')} exit={result.get('returncode')}")
        if task.get("last_error"):
            print("  error: " + task["last_error"])
    return 0


def cmd_patrol(args) -> int:
    p = resolve_home(args)
    report = engine.patrol(p, stale_hours=args.stale_hours)
    if args.json:
        print(json_line(report))
        return 0
    print(f"巡检完成：陈旧未闭环 {len(report['stale_runs'])} 个；本轮晋升技能 {len(report['promoted_now'])} 个；候选中 {len(report['pending_candidates'])} 个。")
    for item in report["stale_runs"]:
        print(f"  - 待处理 {item['run_id']} {item['title']} ({item['state']})")
    for item in report["pending_candidates"]:
        print(f"  - 候选 {item['name']} {item['evidence_count']}/{item['threshold']}")
    print("报告：" + "；".join(report.get("report_files", [])))
    return 0


def cmd_status(args) -> int:
    p = resolve_home(args).ensure()
    runs = [load_json(path, {}) or {} for path in sorted(p.runs.glob("*.json"))]
    tasks = worker.load_tasks(p)
    report = {
        "version": __version__, "home": str(p.home), "memory": memory.memory_stats(p),
        "skills": len(skills.list_skills(p)), "candidates": len(list(p.candidates.glob("*.json"))),
        "open_runs": sum(1 for r in runs if r.get("state") != "closed"), "closed_runs": sum(1 for r in runs if r.get("state") == "closed"),
        "queue": {status: sum(1 for t in tasks if t.get("status") == status) for status in sorted({t.get("status") for t in tasks})},
    }
    if args.json:
        print(json_line(report))
        return 0
    print(f"Personal AI Evolution {__version__} | vault={p.home}")
    print(f"记忆：active={report['memory']['active']} pinned={report['memory']['pinned']}；技能：{report['skills']}；候选：{report['candidates']}")
    print(f"运行：未闭环 {report['open_runs']}，已关闭 {report['closed_runs']}；队列：{report['queue'] or '空'}")
    return 0


def cmd_config(args) -> int:
    p = resolve_home(args)
    if args.config_command == "show":
        config = load_config(p)
        out(args, config, json.dumps(config, ensure_ascii=False, indent=2))
        return 0
    raw = args.value
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        value = raw
    config = set_config_value(p, args.key, value)
    out(args, config, f"已更新配置 {args.key} = {value!r}")
    return 0


def _print_lineage_status(report: dict) -> None:
    topics = report.get("topics", [])
    if not topics:
        print("升级血缘：暂无记录。")
        return
    for item in topics:
        counts = "，".join(f"{key}={value}" for key, value in item.get("statuses", {}).items())
        print(f"[{item['project']} / {item['topic']}] {item['total_nodes']} 个节点：{counts}")
        print("当前前沿：")
        if not item.get("frontier"):
            print("  - 暂无；可 record 新节点，或 synthesize 从历史生成汇总。")
        for node in item.get("frontier", []):
            print(f"  - [{node['kind']}/{node['status']}] {node['title']} — {node['summary']}（{node['actor']}，{node['id']}）")
        for cluster in item.get("duplicates", []):
            print(f"  ! 同文重复：{cluster['title']}（{cluster['count']} 条）")
        for adoption in item.get("adoptions", []):
            print(f"  ← 借鉴：{adoption['id']} {adoption['title']} 引用 {', '.join(adoption['borrowed_from'])}")


def cmd_lineage(args) -> int:
    p = resolve_home(args)
    action = args.lineage_command
    if action == "record":
        node, created = lineage.record_node(
            p, topic=args.topic, project=args.project, kind=args.kind, title=args.title,
            summary=args.summary, status=args.status, actor=args.actor, source=args.source,
            evidence=args.evidence, parents=args.parent, borrowed_from=args.borrowed_from,
            tags=args.tag,
        )
        if args.json:
            print(json_line({"created": created, "node": node}))
        else:
            print(("已记录升级节点：" if created else "节点已存在，未重复写入：") + f"{node['id']} [{node['kind']}/{node['status']}] {node['title']}")
        return 0
    if action == "ingest":
        result = lineage.ingest_file(p, args.path)
        if args.json:
            print(json_line(result))
        else:
            print(f"导入 {result['total']} 条：新增 {len(result['added'])}，幂等跳过 {len(result['skipped'])}。")
        return 0
    if action == "status":
        report = lineage.status(p, topic=args.topic, project=args.project)
        if args.json:
            print(json_line(report))
        else:
            _print_lineage_status(report)
        return 0
    if action == "scout":
        hits = lineage.scout(p, args.query, limit=args.limit)
        if args.json:
            print(json_line(hits))
        else:
            if not hits:
                print("相关升级前沿：无命中。")
            for node in hits:
                print(f"[{node['kind']}/{node['status']}] {node['title']} — {node['summary']}（{node['actor']}，{node['id']}）")
        return 0
    if action == "synthesize":
        report = lineage.synthesize(p, topic=args.topic, project=args.project, write=not args.no_write)
        if args.json:
            print(json_line(report))
        else:
            print(report["markdown"], end="")
            if not args.no_write:
                print(f"\n报告：{report['report_md']}")
        return 0
    raise PaeError(f"未知 lineage 子命令：{action}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pae", description="Personal AI Evolution：长期记忆、交付复验与选择性自进化")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--home", default=None, help="数据目录；默认 PAE_HOME 或 ~/.pae")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="初始化本地记忆库")
    add_profile_capture(p)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("install", aliases=["bootstrap"], help="安装通用技能并写入工作区规则文件（别名 bootstrap）")
    p.add_argument("--host", default="universal", choices=["universal", "generic", "codex", "claude", "openclaw", "hermes", "dsh"],
                   help="默认 universal：模型/宿主无关的工作区布局；具名宿主仅是可选路径预设，任意代理可用 --skills-dir/--rules-file")
    p.add_argument("--workspace", default=None)
    p.add_argument("--skills-dir", default=None)
    p.add_argument("--rules-file", default=None)
    p.add_argument("--dry-run", action="store_true", help="只预览目标路径和动作，不创建或修改任何文件")
    add_profile_capture(p)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_bootstrap)

    p = sub.add_parser("publish", help="一键发布：自检后通过 GitHub API 推送文件、创建 Release 并上传发行包")
    p.add_argument("--root", default=None, help="本地项目根目录；默认当前目录")
    p.add_argument("--repo", default=None, help="OWNER/NAME；省略时使用当前 Token 账号/<项目名>")
    p.add_argument("--branch", default=None, help="目标分支；默认当前 Git 分支")
    p.add_argument("--tag", default=None, help="Release 标签；默认 v<项目版本>")
    p.add_argument("--title", default=None, help="Release 标题")
    p.add_argument("--notes", default=None, help="Release 说明正文")
    p.add_argument("--notes-file", default=None, help="从 Markdown 文件读取 Release 说明")
    p.add_argument("--message", default=None, help="提交信息")
    p.add_argument("--dist-dir", default=None, help="发行包目录；默认 <root>/dist")
    p.add_argument("--private", action="store_true", help="新建仓库时设为私有（已存在仓库不改可见性）")
    p.add_argument("--dry-run", action="store_true", help="只预览目标、文件数与资产，不联网、不写入")
    p.add_argument("--skip-check", action="store_true", help="跳过本地 scripts/release_check.py 自检（不推荐）")
    p.add_argument("--skip-release", action="store_true", help="只推送文件，不创建 Release")
    p.add_argument("--skip-assets", action="store_true", help="创建 Release 但不上传发行包")
    p.add_argument("--replace-assets", action="store_true", help="同名 Release 资产已存在时删除并重新上传")
    p.add_argument("--token-file", default=None, help="从本机凭据文件读取 Token（不会写入仓库）")
    p.add_argument("--token-env", default=None, help="指定保存 Token 的环境变量名")
    p.add_argument("--api-url", default=publisher.DEFAULT_API_URL, help=argparse.SUPPRESS)
    p.add_argument("--upload-url", default=None, help=argparse.SUPPRESS)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_publish)

    p = sub.add_parser("lineage", help="跨对话升级血缘：记录、重复簇、当前前沿与递归综合")
    ls = p.add_subparsers(dest="lineage_command", required=True)
    q = ls.add_parser("record", help="追加一个带来源的升级/决定/经验/产物/状态节点")
    q.add_argument("--topic", required=True, help="共享主题，例如 morning-star 或 backup-exam")
    q.add_argument("--project", default="default")
    q.add_argument("--kind", required=True, choices=["upgrade", "decision", "lesson", "artifact", "status"])
    q.add_argument("--title", required=True)
    q.add_argument("--summary", required=True, help="陈述事实与结果；不要写密钥")
    q.add_argument("--status", default="exploring")
    q.add_argument("--actor", required=True, help="来源身份：对话/模型/代理名称")
    q.add_argument("--source", default="", help="来源会话 id 或文件路径，不写秘密")
    q.add_argument("--evidence", action="append", default=[])
    q.add_argument("--parent", action="append", default=[], help="本节点延续/替代的旧节点 id")
    q.add_argument("--borrowed-from", action="append", default=[], help="借鉴的其他节点或主题 id")
    q.add_argument("--tag", action="append", default=[])
    q.add_argument("--json", action="store_true")
    q.set_defaults(func=cmd_lineage)
    q = ls.add_parser("ingest", help="导入 JSON/JSONL 节点卡；不接受合成节点")
    q.add_argument("path")
    q.add_argument("--json", action="store_true")
    q.set_defaults(func=cmd_lineage)
    q = ls.add_parser("status", help="查看各主题当前前沿、阻塞、重复簇与借鉴关系")
    q.add_argument("--topic", default=None)
    q.add_argument("--project", default=None)
    q.add_argument("--json", action="store_true")
    q.set_defaults(func=cmd_lineage)
    q = ls.add_parser("scout", help="按任务关键词查相关前沿节点")
    q.add_argument("query")
    q.add_argument("--limit", type=int, default=6)
    q.add_argument("--json", action="store_true")
    q.set_defaults(func=cmd_lineage)
    q = ls.add_parser("synthesize", help="确定性递归合成，保留父节点与证据账本")
    q.add_argument("--topic", required=True)
    q.add_argument("--project", default="default")
    q.add_argument("--no-write", action="store_true", help="只打印，不落盘")
    q.add_argument("--json", action="store_true")
    q.set_defaults(func=cmd_lineage)

    p = sub.add_parser("persona", help="查看固定人设预设与当前用户的能力层")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_persona)

    p = sub.add_parser("profile", help="查看或更新个人 AI 档案（回复格式/兴趣/约束）")
    ps = p.add_subparsers(dest="profile_command", required=True)
    q = ps.add_parser("show"); q.add_argument("--json", action="store_true"); q.set_defaults(func=cmd_profile)
    q = ps.add_parser("set"); q.add_argument("--json", action="store_true")
    for name in ("--name", "--language", "--reply-style", "--reply-format"):
        q.add_argument(name, dest=name[2:].replace("-", "_"), default=None)
    q.add_argument("--interest", action="append", default=None); q.add_argument("--add-interest", action="append", default=None)
    q.add_argument("--domain", action="append", default=None); q.add_argument("--add-domain", action="append", default=None)
    q.add_argument("--constraint", action="append", default=None); q.add_argument("--add-constraint", action="append", default=None)
    q.add_argument("--clear-interests", action="store_true"); q.add_argument("--clear-constraints", action="store_true")
    q.add_argument("--capability", action="append", default=None); q.add_argument("--add-capability", action="append", default=None)
    q.add_argument("--clear-capabilities", action="store_true")
    q.set_defaults(func=cmd_profile)

    p = sub.add_parser("remember", help="写入/合并一条长期记忆")
    p.add_argument("text")
    p.add_argument("--kind", default="fact", choices=sorted(memory.KINDS))
    p.add_argument("--tag", action="append", default=[])
    p.add_argument("--key", default=None, help="同一 key 的新值会取代旧值，保留历史")
    p.add_argument("--pin", action="store_true")
    p.add_argument("--source", default="user")
    p.add_argument("--confidence", default="user_stated", choices=sorted(memory.CONFIDENCE))
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_remember)

    p = sub.add_parser("recall", help="按需召回记忆、技能、相关历史任务")
    p.add_argument("query", nargs="?", default="")
    p.add_argument("--tag", action="append", default=[])
    p.add_argument("--limit", type=int, default=6)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_recall)

    p = sub.add_parser("start", help="开工：生成 run 并输出跑前查取")
    p.add_argument("title")
    p.add_argument("--goal", default="")
    p.add_argument("--tag", action="append", default=[])
    p.add_argument("--check-cmd", action="append", default=[])
    p.add_argument("--check-file", action="append", default=[])
    p.add_argument("--check", action="append", default=[])
    p.add_argument("--cwd", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_start)

    p = sub.add_parser("verify", help="交付复验：真实执行命令/文件/读回声明")
    p.add_argument("run_id")
    p.add_argument("--add-cmd", action="append", default=[])
    p.add_argument("--add-file", action="append", default=[])
    p.add_argument("--attest", action="append", default=[])
    p.add_argument("--timeout", type=int, default=None)
    p.add_argument("--cwd", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("close", help="关闭 run，写复盘并沉淀记忆/技能")
    p.add_argument("run_id")
    p.add_argument("--summary", required=True)
    p.add_argument("--status", default="completed", choices=["completed", "partial", "blocked"])
    p.add_argument("--problem", action="append", default=[], help="现象|根因|修复，可重复")
    p.add_argument("--lesson", action="append", default=[])
    p.add_argument("--worked", action="append", default=[])
    p.add_argument("--improvement", action="append", default=[])
    p.add_argument("--limit", action="append", default=[])
    p.add_argument("--blocker", default=None)
    p.add_argument("--evidence", action="append", default=[])
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_close)

    p = sub.add_parser("show", help="查看一个 run 的完整记录")
    p.add_argument("run_id"); p.add_argument("--json", action="store_true"); p.set_defaults(func=cmd_show)

    p = sub.add_parser("skill", help="技能候选与已晋升技能")
    ss = p.add_subparsers(dest="skill_command", required=True)
    q = ss.add_parser("propose"); q.add_argument("run_id"); q.add_argument("--name", required=True); q.add_argument("--when-to-use", required=True)
    q.add_argument("--procedure", action="append", required=True); q.add_argument("--verification", required=True)
    q.add_argument("--pitfall", action="append", default=[]); q.add_argument("--tag", action="append", default=[]); q.add_argument("--json", action="store_true")
    q.set_defaults(func=cmd_skill)
    q = ss.add_parser("list"); q.add_argument("--json", action="store_true"); q.set_defaults(func=cmd_skill)
    q = ss.add_parser("show"); q.add_argument("name"); q.add_argument("--json", action="store_true"); q.set_defaults(func=cmd_skill)

    p = sub.add_parser("recommend", help="仅在有具体缺口时：实时检索 GitHub / SkillHub")
    p.add_argument("run_id"); p.add_argument("--gap", required=True); p.add_argument("--query", action="append", default=[])
    p.add_argument("--limit", type=int, default=None); p.add_argument("--source", default="all", choices=["all", "github", "skillhub"]); p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_recommend)

    p = sub.add_parser("queue", help="后台任务队列")
    qs = p.add_subparsers(dest="queue_command", required=True)
    q = qs.add_parser("add"); q.add_argument("title"); q.add_argument("--goal", default=""); q.add_argument("--tag", action="append", default=[])
    q.add_argument("--check-cmd", action="append", default=[]); q.add_argument("--check-file", action="append", default=[])
    q.add_argument("--priority", type=int, default=5); q.add_argument("--due", default=None); q.add_argument("--cwd", default=None); q.add_argument("--json", action="store_true")
    q.set_defaults(func=cmd_queue)
    q = qs.add_parser("list"); q.add_argument("--status", default=None); q.add_argument("--json", action="store_true"); q.set_defaults(func=cmd_queue)

    p = sub.add_parser("worker", help="无人值守执行队列任务")
    p.add_argument("--once", action="store_true"); p.add_argument("--loop", action="store_true"); p.add_argument("--interval", type=int, default=30)
    p.add_argument("--max-tasks", type=int, default=None); p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_worker)

    p = sub.add_parser("patrol", help="巡检：晋升合格候选、标记陈旧 run、写报告")
    p.add_argument("--stale-hours", type=float, default=None); p.add_argument("--json", action="store_true"); p.set_defaults(func=cmd_patrol)

    p = sub.add_parser("status", help="查看 vault 当前状态")
    p.add_argument("--json", action="store_true"); p.set_defaults(func=cmd_status)

    p = sub.add_parser("config", help="查看/修改配置")
    cs = p.add_subparsers(dest="config_command", required=True)
    q = cs.add_parser("show"); q.add_argument("--json", action="store_true"); q.set_defaults(func=cmd_config)
    q = cs.add_parser("set"); q.add_argument("key"); q.add_argument("value"); q.add_argument("--json", action="store_true"); q.set_defaults(func=cmd_config)
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except PaeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
