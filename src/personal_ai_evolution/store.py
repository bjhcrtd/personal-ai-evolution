"""Filesystem store and shared utilities (stdlib only)."""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path

DEFAULT_CONFIG = {
    "schema_version": 1,
    "skill_promotion_threshold": 2,
    "stale_run_hours": 24,
    "verify_timeout_sec": 120,
    "recommend_limit": 3,
    "runner": {"argv": [], "prompt_mode": "stdin", "timeout_sec": 1800},
    "skillhub_command": [],
}

DEFAULT_PROFILE = {
    "schema_version": 1,
    "display_name": "",
    "language": "auto",
    "reply_style": "结论先行、简洁、直接执行；重要结果给证据。",
    "reply_format": "",
    "interests": [],
    "domains": [],
    "constraints": [
        "不编造已完成事项、测试结果、记忆或链接；未知就说明。",
        "任务前先查记忆，完成后验证并复盘。",
        "仅在确有复用价值时写技能，仅在确有真实缺口时推荐外部资源。",
    ],
    "capabilities": [],
    "updated_at": "",
}

STOPWORDS = {
    "the", "and", "for", "with", "this", "that", "from", "into", "are", "was", "were",
    "you", "your", "can", "will", "not", "but", "use", "using", "have", "has", "its",
    "的", "了", "和", "与", "是", "在", "把", "将", "为", "对", "及", "或", "一个", "这个",
}


class PaeError(Exception):
    """User-facing validation or configuration error."""


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def clip(text: str, limit: int = 4000) -> str:
    text = text if isinstance(text, str) else str(text)
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)] + "…"


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def atomic_write_text(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        # On Windows an antivirus/indexer or a concurrent reader can briefly
        # hold the destination open, making os.replace fail with WinError 5/32.
        # The temp file is complete, so a bounded retry is safe and idempotent.
        last_error = None
        for attempt in range(20):
            try:
                os.replace(tmp, path)
                last_error = None
                break
            except PermissionError as exc:
                last_error = exc
                time.sleep(0.02 * min(attempt + 1, 10))
        if last_error is not None:
            raise PaeError(f"无法原子写入 {path}（文件被短暂占用，已重试 20 次）：{last_error}") from last_error
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_json(path: Path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PaeError(f"无法读取 JSON {path}: {exc}") from exc


def save_json(path: Path, data) -> None:
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def append_jsonl(path: Path, obj) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(obj, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list:
    path = Path(path)
    if not path.exists():
        return []
    rows = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise PaeError(f"{path} 第 {number} 行损坏: {exc}") from exc
    return rows


def write_jsonl(path: Path, rows: list) -> None:
    atomic_write_text(path, "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))


def json_line(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


def clean_list(values) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        values = [values]
    result = []
    for value in values:
        text = str(value).strip()
        if text and text not in result:
            result.append(text)
    return result


def normalize_tags(tags) -> list[str]:
    return list(dict.fromkeys(tag.strip().lower() for tag in clean_list(tags)))


def tokenize(text: str) -> set[str]:
    text = (text or "").lower()
    tokens = set()
    for word in re.findall(r"[a-z0-9_]+", text):
        if len(word) >= 2 and word not in STOPWORDS:
            tokens.add(word)
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(run) == 1:
            tokens.add(run)
            continue
        for i in range(len(run) - 1):
            token = run[i : i + 2]
            if token not in STOPWORDS:
                tokens.add(token)
        if len(run) <= 4:
            tokens.add(run)
    return tokens


def score_tokens(query_tokens: set[str], text: str) -> float:
    if not query_tokens:
        return 0.0
    overlap = len(query_tokens & tokenize(text))
    return overlap / len(query_tokens)


class Paths:
    """All runtime state lives below one vault directory."""

    def __init__(self, home):
        self.home = Path(home).expanduser().resolve()

    @property
    def config(self) -> Path:
        return self.home / "config.json"

    @property
    def profile(self) -> Path:
        return self.home / "profile.json"

    @property
    def persona(self) -> Path:
        return self.home / "PERSONA.md"

    @property
    def memory_events(self) -> Path:
        return self.home / "memory" / "events.jsonl"

    @property
    def memory_index(self) -> Path:
        return self.home / "memory" / "MEMORY.md"

    @property
    def registry(self) -> Path:
        return self.home / "skills" / "registry.json"

    @property
    def candidates(self) -> Path:
        return self.home / "skills" / "_candidates"

    @property
    def runs(self) -> Path:
        return self.home / "runs"

    @property
    def queue(self) -> Path:
        return self.home / "queue" / "tasks.jsonl"

    @property
    def reports(self) -> Path:
        return self.home / "reports"

    @property
    def logs(self) -> Path:
        return self.home / "logs"

    @property
    def ledger(self) -> Path:
        return self.home / "ledger.jsonl"

    def ensure(self) -> "Paths":
        for directory in (self.home, self.memory_dir, self.runs, self.skills_dir, self.candidates,
                          self.queue_dir, self.reports, self.logs, self.home / "memory" / "daily"):
            directory.mkdir(parents=True, exist_ok=True)
        return self

    @property
    def memory_dir(self) -> Path:
        return self.home / "memory"

    @property
    def skills_dir(self) -> Path:
        return self.home / "skills"

    @property
    def queue_dir(self) -> Path:
        return self.home / "queue"

    def run_file(self, run_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", run_id or ""):
            raise PaeError("非法 run id")
        return self.runs / f"{run_id}.json"


def as_paths(home) -> Paths:
    return home if isinstance(home, Paths) else Paths(home)


def load_config(home) -> dict:
    p = as_paths(home)
    config = json.loads(json.dumps(DEFAULT_CONFIG))
    loaded = load_json(p.config, {}) or {}
    for key, value in loaded.items():
        if isinstance(value, dict) and isinstance(config.get(key), dict):
            config[key].update(value)
        else:
            config[key] = value
    return config


def save_config(home, config: dict) -> None:
    save_json(as_paths(home).config, config)


def load_profile(home) -> dict:
    p = as_paths(home)
    profile = dict(DEFAULT_PROFILE)
    loaded = load_json(p.profile, {}) or {}
    profile.update(loaded)
    return profile


def save_profile(home, profile: dict) -> None:
    profile["updated_at"] = now_iso()
    save_json(as_paths(home).profile, profile)


def set_config_value(home, key: str, value) -> dict:
    p = as_paths(home).ensure()
    config = load_config(p)
    parts = key.split(".")
    if not parts or any(not part for part in parts):
        raise PaeError("配置键不能为空")
    node = config
    for part in parts[:-1]:
        if not isinstance(node.get(part), dict):
            node[part] = {}
        node = node[part]
    node[parts[-1]] = value
    save_config(p, config)
    return config


def init_home(home, profile_fields: dict | None = None) -> Paths:
    p = as_paths(home).ensure()
    if not p.config.exists():
        config = json.loads(json.dumps(DEFAULT_CONFIG))
        config["created_at"] = now_iso()
        save_config(p, config)
    else:
        config = load_config(p)
        save_config(p, config)
    if not p.profile.exists():
        profile = dict(DEFAULT_PROFILE)
        apply_profile_fields(profile, profile_fields or {})
        save_profile(p, profile)
    elif profile_fields:
        profile = load_profile(p)
        apply_profile_fields(profile, profile_fields)
        save_profile(p, profile)
    if not p.registry.exists():
        save_json(p.registry, {"schema_version": 1, "updated_at": now_iso(), "skills": []})
    for path in (p.memory_events, p.ledger, p.queue):
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text("", encoding="utf-8")
    from . import memory as memory_mod  # local import avoids a cycle at module load

    memory_mod.render_memory_md(p)
    from . import persona as persona_mod

    persona_mod.render_persona_md(p)
    return p


def apply_profile_fields(profile: dict, fields: dict) -> dict:
    allowed = {"display_name", "language", "reply_style", "reply_format", "interests", "domains", "constraints", "capabilities"}
    for key, value in (fields or {}).items():
        if key not in allowed or value is None:
            continue
        if key in {"interests", "domains", "constraints", "capabilities"}:
            profile[key] = clean_list(value)
        else:
            profile[key] = str(value).strip()
    return profile


def update_profile(home, fields: dict) -> dict:
    p = as_paths(home).ensure()
    profile = load_profile(p)
    apply_profile_fields(profile, fields)
    save_profile(p, profile)
    from . import persona as persona_mod

    persona_mod.render_persona_md(p)
    return profile


def append_ledger(home, event: str, **fields) -> None:
    p = as_paths(home)
    append_jsonl(p.ledger, {"ts": now_iso(), "event": event, **fields})
