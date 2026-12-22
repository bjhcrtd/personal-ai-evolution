# Protocol reference

## State machine

```
open ──(verify: all checks pass)──▶ verified ──(close completed)──▶ closed/completed
  ▲                                     │
  └────────(verify: any check fails)────┘
open / verified ──(close partial|blocked with real evidence)──▶ closed/partial|blocked
```

- A run is created by `pae start`, which snapshots the pre-run recall (profile, memory hits, skill hits, related runs) so later edits cannot rewrite history.
- `pae verify` runs every registered check against the run's `cwd` (or `--cwd`). A failed check leaves the run `open`; a passing re-run moves it to `verified`. Re-running replaces the verification snapshot with the latest honest result.
- `pae close --status completed` is accepted only from a passing verification. `partial` requires `--limit` or `--blocker`; `blocked` requires `--blocker`. Closed runs are immutable through the CLI.
- Every transition appends to `<vault>/ledger.jsonl`: `run.started`, `run.verified`, `run.closed`, plus queue/worker events. This is the audit trail for “did the loop actually run?”.

## Core commands

| Goal | Command |
|---|---|
| initialize | `pae init` |
| profile | `pae profile show` / `pae profile set --reply-format "<format>" --add-interest "<interest>"` |
| remember | `pae remember "<text>" --kind preference --pin --tag style` |
| search memory only | `pae recall "<query>" [--tag <tag>]` |
| open task | `pae start "<title>" --goal "<acceptance>" --tag <domain> --check-cmd "<cmd>"` |
| add/run checks | `pae verify <run-id> [--add-cmd "<cmd>"] [--add-file <path>] [--attest "<read-back>"]` |
| close | `pae close <run-id> --status completed --summary "<delivery>" --lesson "<lesson>" --problem "<phenomenon|cause|fix>"` |
| inspect | `pae show <run-id>` / `pae show <run-id> --json` |
| skill candidate | `pae skill propose <run-id> --name <slug> --when-to-use "<when>" --procedure "<step>" --procedure "<step>" --verification "<check>"` |
| skills | `pae skill list` / `pae skill show <name>` |
| recommendation | `pae recommend <run-id> --gap "<gap>" --query "<query>" [--source all|github|skillhub]` |
| queue | `pae queue add "<title>" --goal "<goal>" --check-file result.txt --cwd "<dir>"` / `pae queue list` |
| run queue | `pae worker --once` or `pae worker --loop --interval 30 --max-tasks N` |
| patrol | `pae patrol` |
| status | `pae status` |
| config | `pae config show` / `pae config set skill_promotion_threshold 2` |

All commands accept `--home <vault>` before the subcommand (or the `PAE_HOME` environment variable). JSON output is available on most commands with `--json`; text output is for humans.

## Verification checks

- `cmd`: runs through the shell with the run's cwd and a timeout (`verify_timeout_sec`, default 120s). Store exit code plus stdout/stderr tails in the run. Use non-interactive commands.
- `file`: relative paths resolve from the run cwd; passes only when the target exists, is a regular file, and is non-empty.
- `attest`: an explicit read-back statement of at least 8 characters, for deliverables that cannot be executed (advice, prose, a design review). Use only after actually comparing the result with the user's acceptance criteria. It is a weaker check and is visible as an attestation in the run.

Never delete or weaken a failing check to make a run pass. If a check itself is wrong, record that as a problem and replace it with one that actually tests the requirement.

## Exit codes

`0` success; `1` verification ran but failed; `2` validation/configuration error (missing run, close without verification, bad arguments); `130` interrupted.

## Reliability rules

- If `pae start` gets no memory/skill hits, that is normal; proceed without inventing context. Pinned memories always appear when relevant or when the query is empty.
- If the process is interrupted mid-run, the open run remains on disk. Resume it with `pae show`, finish, verify, close; or close as partial/blocked with evidence. `pae patrol` surfaces stale open runs; it never fabricates a close.
- If a wrapper around `pae.py` reports a sandbox or approval denial, report that outcome to the user and continue any work that is still permitted. Never try to bypass the host's permission boundaries.
- `pae worker` marks a task `needs_attention` when the agent exits without closing its run, times out, or the runner cannot start. It never automatically retries a non-idempotent task.
- Keep secrets out of all vault files. Redact sensitive values in command output before sharing a run.

## Mandatory user-visible blocks

Use the markers from the main skill exactly: `━━━ 跑前查取 ━━━`, `━━━ 交付复验 ━━━`, `━━━ 复盘与自进化 ━━━`, and (only on a concrete gap) `━━━ 条件推荐 ━━━`.

The review block must surface real problems with `⚠️`, persisted memory/lessons with `✅`, and skill state with `🧩` (promoted name, candidate x/y, or “本次不写技能” + reason). This is where the user learns what changed in their AI's durable memory.
