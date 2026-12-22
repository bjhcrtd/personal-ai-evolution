"""Durable, inspectable, model-agnostic memory events."""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from .store import (
    PaeError, as_paths, atomic_write_text, clean_list, clip, load_json, new_id, normalize_tags,
    now_iso, read_jsonl, save_json, score_tokens, tokenize, write_jsonl,
)

KINDS = {"fact", "preference", "decision", "lesson", "criterion", "pitfall", "outcome"}
CONFIDENCE = {"user_stated", "verified", "inferred"}


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def load_memories(home) -> list[dict]:
    return read_jsonl(as_paths(home).memory_events)


def save_memories(home, events: list[dict]) -> None:
    write_jsonl(as_paths(home).memory_events, events)


def add_memory(
    home,
    kind: str,
    text: str,
    tags=None,
    key: str | None = None,
    source: str = "agent",
    confidence: str = "verified",
    pinned: bool = False,
    run_id: str | None = None,
) -> tuple[dict, bool]:
    p = as_paths(home).ensure()
    kind = (kind or "").strip().lower()
    if kind not in KINDS:
        raise PaeError(f"未知记忆类型: {kind}; 可选: {', '.join(sorted(KINDS))}")
    text = normalize_text(text)
    if not text:
        raise PaeError("记忆内容不能为空")
    if confidence not in CONFIDENCE:
        raise PaeError(f"未知置信度: {confidence}")
    tags = normalize_tags(tags)
    key = (key or "").strip() or None
    events = load_memories(p)
    supersedes = None
    for event in events:
        if not event.get("active", True) or event.get("kind") != kind:
            continue
        same = (event.get("key") == key) if key else (normalize_text(event.get("text", "")) == text)
        if not same:
            continue
        if key and normalize_text(event.get("text", "")) != text:
            # Same semantic slot with changed content: history stays, old value is superseded.
            event["active"] = False
            event["updated_at"] = now_iso()
            supersedes = event.get("id")
            continue
        event["seen_count"] = int(event.get("seen_count", 1)) + 1
        event["last_seen_at"] = now_iso()
        event["tags"] = normalize_tags(event.get("tags", []) + tags)
        if run_id and run_id not in event.setdefault("run_ids", []):
            event["run_ids"].append(run_id)
        if pinned:
            event["pinned"] = True
        save_memories(p, events)
        render_memory_md(p)
        return event, False
    event = {
        "id": new_id("M"),
        "kind": kind,
        "text": text,
        "key": key,
        "supersedes": supersedes,
        "tags": tags,
        "source": {"actor": source, "run_id": run_id},
        "confidence": confidence,
        "pinned": bool(pinned),
        "active": True,
        "seen_count": 1,
        "use_count": 0,
        "created_at": now_iso(),
        "last_seen_at": now_iso(),
        "last_used_at": None,
        "run_ids": [run_id] if run_id else [],
    }
    if supersedes:
        for old in events:
            if old.get("id") == supersedes:
                old["superseded_by"] = event["id"]
                break
    events.append(event)
    save_memories(p, events)
    render_memory_md(p)
    return event, True


def _public(event: dict) -> dict:
    return {k: v for k, v in event.items() if k != "_score"}


def recall_memories(home, query: str, tags=None, limit: int = 6, always_pinned: bool = False) -> list[dict]:
    p = as_paths(home)
    events = load_memories(p)
    query_tokens = tokenize(" ".join([query or "", " ".join(clean_list(tags))]))
    selected = []
    for event in events:
        if not event.get("active", True):
            continue
        haystack = " ".join([event.get("text", ""), " ".join(event.get("tags", [])), event.get("key") or ""])
        score = score_tokens(query_tokens, haystack)
        pinned = bool(event.get("pinned"))
        eligible = score > 0 or (always_pinned and pinned)
        if not eligible:
            continue
        if query_tokens and score == 0 and not pinned:
            continue
        ranked = score + (0.15 if pinned else 0.0)
        selected.append((ranked, event))
    selected.sort(key=lambda item: (item[0], bool(item[1].get("pinned")), item[1].get("use_count", 0), item[1].get("last_seen_at", "")), reverse=True)
    chosen = [event for _, event in selected[: max(1, int(limit))]]
    if chosen:
        stamp = now_iso()
        for event in events:
            if event.get("id") in {c.get("id") for c in chosen}:
                event["use_count"] = int(event.get("use_count", 0)) + 1
                event["last_used_at"] = stamp
        save_memories(p, events)
        scores = {event.get("id"): round(score, 3) for score, event in selected[: max(1, int(limit))]}
        for event in chosen:
            event["_score"] = scores.get(event.get("id"), 0.0)
    return chosen


def memory_stats(home) -> dict:
    events = load_memories(home)
    active = [e for e in events if e.get("active", True)]
    return {"total": len(events), "active": len(active), "pinned": sum(1 for e in active if e.get("pinned")), "kinds": dict(Counter(e.get("kind") for e in active))}


def format_memory(event: dict) -> str:
    bits = [f"[{event.get('kind')}] {event.get('text')}", f"({event.get('id')}"]
    if event.get("key"):
        bits.append(f"key={event.get('key')}")
    bits.append("pinned" if event.get("pinned") else "")
    return " ".join(bits).rstrip() + ")"


def render_memory_md(home) -> Path:
    p = as_paths(home)
    if not p.home.exists():
        return p.memory_index
    events = load_memories(p)
    active = [e for e in events if e.get("active", True)]
    pinned = [e for e in active if e.get("pinned")]
    recent = sorted(active, key=lambda e: e.get("last_seen_at", ""), reverse=True)
    profile = load_json(p.profile, {}) or {}
    registry = load_json(p.registry, {}) or {}
    skills = [s for s in registry.get("skills", []) if s.get("status", "active") == "active"]
    lines = [
        "# Personal Memory (Hot Index)",
        "",
        f"> Generated: {now_iso()}. Source of truth: `memory/events.jsonl`; do not edit this index by hand.",
        "> Privacy: durable notes only; never store passwords, API keys, tokens, or private keys here.",
        "",
        "## Profile",
        f"- Name: {profile.get('display_name') or '(not set)'}",
        f"- Language: {profile.get('language') or 'auto'}",
        f"- Reply style: {profile.get('reply_style') or '(not set)'}",
        f"- Reply format: {profile.get('reply_format') or '(not set)'}",
        f"- Interests: {', '.join(profile.get('interests', [])) or '(none)'}",
        f"- Domains: {', '.join(profile.get('domains', [])) or '(none)'}",
        "### Declared capabilities",
    ]
    lines += [f"- {item}" for item in profile.get("capabilities", [])] or ["- (none)"]
    lines += [
        "### Standing constraints",
    ]
    lines += [f"- {item}" for item in profile.get("constraints", [])] or ["- (none)"]
    lines += ["", f"## Pinned memories ({len(pinned)})"]
    lines += [f"- {format_memory(e)}" for e in pinned[:30]] or ["- (none)"]
    lines += ["", f"## Recent durable memories ({len(active)} active, showing up to 60)"]
    lines += [f"- {format_memory(e)}" for e in recent[:60]] or ["- (none)"]
    lines += ["", f"## Promoted skills ({len(skills)})"]
    lines += [f"- `{s.get('name')}` — {s.get('description', '')}" for s in skills] or ["- (none yet)"]
    lines.append("")
    atomic_write_text(p.memory_index, "\n".join(lines))
    return p.memory_index
