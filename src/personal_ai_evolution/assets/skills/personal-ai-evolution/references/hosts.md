# Universal integration, optional host presets, and background operation

## Install matrix

**Any model, any assistant, any agent framework.** `pae install --workspace <your-project>` (default `--host universal`; `pae bootstrap` is the legacy alias) copies this skill to `<workspace>/skills/personal-ai-evolution/` and merges a managed block into `<workspace>/AGENTS.md`. There is no vendor runtime dependency: Markdown instructions + Python stdlib CLI. General assistants, coding agents, model-driven security/pentest agents and custom agent loops use the same contract when they can read workspace files and execute the launcher.

The block markers are `<!-- PAE:BEGIN -->` / `<!-- PAE:END -->`; re-running updates only that block and preserves the rest of the file. Named hosts below are **optional directory presets**, not an exhaustive or certified compatibility list.

| Host | Default skill target | Rules file | Notes |
|---|---|---|---|
| **`universal` (default)** / `generic` | `<workspace>/skills/personal-ai-evolution` | `<workspace>/AGENTS.md` | Self-contained, vendor-neutral. Works for any agent that reads the rules block and skill. `universal` and `generic` are equivalents. |
| `codex` | `~/.agents/skills/personal-ai-evolution` | `<workspace>/AGENTS.md` | Agent Skills convention. Verify your Codex version's skill search path; if different, pass `--skills-dir`. |
| `claude` | `~/.claude/skills/personal-ai-evolution` | `<workspace>/CLAUDE.md` | Claude Code loads project instructions from CLAUDE.md. |
| `openclaw` | `~/.openclaw/skills/personal-ai-evolution` | `<workspace>/AGENTS.md` | OpenClaw also supports workspace skills; `--skills-dir <workspace>/skills` is a supported local alternative. |
| `hermes` | `~/.hermes/skills/personal-ai-evolution` | `<workspace>/AGENTS.md` | Hermes installations differ (desktop builds may live under `%LOCALAPPDATA%\hermes`); pass `--skills-dir` to the skills folder your Hermes actually loads. |
| `dsh` | `~/.dsh/skills/personal-ai-evolution` | `<workspace>/AGENTS.md` | This project's local harness uses `~/.dsh/skills`. |

Notes:

- **Unknown host or custom agent:** keep `universal`, or pass `--skills-dir` and `--rules-file` for the paths it actually reads. If it cannot read either Markdown file automatically, inject the generated managed block into its system prompt and expose `SKILL.md` as readable file context. Do not pretend it was loaded if the agent cannot see it.
- `--skills-dir <folder>` chooses the parent folder that will contain `personal-ai-evolution/`; it is not the skill folder itself.
- `--rules-file <path>` overrides the workspace rules file for hosts that read a different file.
- The launcher recorded in the rules block is `pae` if it is already on PATH; otherwise it is the exact `"<python>" "<repo>/pae.py"` command for this checkout. Run `python -m pip install -e <repo>` to get a stable `pae` command.
- After installation, open a new session in the workspace so the host loads the updated rules. The rules block is the bootstrap trigger; this skill is the detailed loop. Preview the planned paths and mode with `--dry-run` before writing if you want to check them first.

## Portable contract for any model or penetration-testing agent

1. **Instructions:** inject `AGENTS.md`'s PAE-managed block (or the equivalent adapter's rules block) into the model/system/developer instructions, and make this `SKILL.md` readable. Plain-language prompts and tool-using agents follow the same mandatory loop: Recall → Act → Verify → Review → Evolve → conditional Recommend.
2. **Tools:** the agent needs filesystem read/write and a shell (or an equivalent tool runner) to execute the CLI closure. A chat-only model can use the rules conversationally but cannot run `pae start/verify/close`; state that limitation. Subagents, browser automation, scanners or other tools are optional host capabilities, never prerequisites invented by this skill.
3. **Security and penetration-testing agents:** use whatever authorized terminal, browser, scanner, exploitation or reporting tools the host already provides. Put scope and stop conditions into the task profile/run constraints and verification commands. PAE stores recall, outcomes, lessons and evidence pointers; it does not ship or invoke a particular offensive stack, grant access, or treat unverified claims as evidence. For each substantive task follow the same real verification gate (command exit, non-empty artifact, or read-back attestation only when execution is impossible).
4. **Background autonomy:** set `runner.argv` to any non-interactive agent CLI that reads the prompt and can call tools; no specific model or host SDK is required.

## Background workers: real 24/7 cadence without pretending

This project supplies a durable queue and runner, but no daemon silently installs itself. Pick the scheduler your host already supports and have it invoke `pae` periodically or keep `pae worker --loop` alive.

1. Configure the agent runner once (`<vault>/config.json`, or `pae config set`):

```json
{
  "runner": {
    "argv": ["<agent-cli>", "<non-interactive flags that read the prompt from stdin>"],
    "prompt_mode": "stdin",
    "timeout_sec": 1800
  }
}
```

`{python}` as `argv[0]` is replaced by the current Python interpreter. `prompt_mode` `stdin` (default) pipes the task prompt; `arg` appends it as the last CLI argument. The runner must be able to read the prompt, use tools and shell out to `pae`; the worker exports `PAE_HOME`, `PAE_RUN_ID`, `PAE_CMD` and `PYTHONPATH`, and sets cwd to the task workspace.

2. Add jobs:

```bash
pae queue add "每周检查过期依赖" --goal "生成可读的依赖报告" --check-file reports/deps.md --cwd /path/to/project --priority 5
```

3. Run once or continuously:

```bash
pae worker --once
pae worker --loop --interval 30 --max-tasks 20
```

The worker creates a PAE run, injects the pre-run recall into the prompt, invokes the runner, then checks whether the run was actually closed. It marks the queue task `done`, `partial`, `blocked` or `needs_attention`; it never labels an unclosed run as done and does not auto-retry a non-idempotent task.

4. Schedule the invocation with the OS or host:

- Linux: use `templates/scheduler/systemd/pae-worker.service` and `pae-patrol.timer`, or `templates/scheduler/cron.example`.
- Windows: `templates/scheduler/windows/Register-PaeWorker.ps1` registers a scheduled task for `pae worker --once` and periodic patrol.
- macOS: `launchd` equivalent, calling `pae worker --once` every N minutes.
- Any host with native heartbeats, scheduled prompts, agent loops or custom schedulers can call the same CLI; the filesystem contract is identical. No named host is required.

5. `pae patrol` is safe to run frequently: it promotes already-qualified candidates, lists stale open runs as attention items, writes a markdown+JSON report, and never invents closures. `pae status` summarizes the vault.

Autonomy limits: background runs are still bounded by the host's permissions, the task's scope, `runner.timeout_sec`, and any stop conditions written in the task. A worker that hits a permission denial or needs a missing credential must record the blocker rather than bypassing it.
