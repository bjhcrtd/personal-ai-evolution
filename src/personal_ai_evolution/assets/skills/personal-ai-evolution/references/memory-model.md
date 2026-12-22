# Memory, skills and recommendations

## Vault layout (`PAE_HOME`, default `~/.pae`)

```
config.json                 settings (promotion threshold, runner, timeouts)
profile.json                user-owned profile: reply format, language, interests, constraints
memory/events.jsonl         append-only durable memory events (source of truth)
memory/MEMORY.md            generated hot index (readable without the CLI)
runs/<run-id>.json          immutable-after-close task record, including pre-run recall
skills/<name>/SKILL.md      promoted, portable skills
skills/_candidates/<name>.json   candidate evidence and proposed procedure
skills/registry.json        promoted skill index
queue/tasks.jsonl           durable background jobs
reports/                    patrol reports
logs/                       worker stdout/stderr logs
ledger.jsonl                append-only audit trail
```

The default is per-user and machine-local. The user may choose another vault with `--home` or `PAE_HOME`, for example one inside a synced workspace. Do not put the vault inside a public repository by default; memory may contain personal preferences.

## Memory kinds and when to use them

| Kind | Meaning | Example |
|---|---|---|
| `fact` | stable verified fact about user's environment/project | “项目后端使用 FastAPI” |
| `preference` | how the user wants the AI to work | “回复先给结论，再列证据” |
| `decision` | a choice that should stay decided until revised | “API 版本升级采用渐进式迁移” |
| `lesson` | reusable insight from doing the task | “先写可执行的复验命令再写报告” |
| `criterion` | a check/standard to apply next time | “发布前必须确认 README 的安装命令可复制执行” |
| `pitfall` | observed failure + cause + fix | “构建失败：锁文件过期；先重生成锁文件” |
| `outcome` | what a run delivered (auto-written on close) | “任务 X completed：交付了 Y” |

Guidelines:

- One atomic fact per entry. Include enough context to be useful without the original chat (“在 Windows PowerShell 下 …”, not “它失败了”).
- `pae remember` merges identical active entries of the same kind and increments `seen_count`. With `--key`, a new value supersedes the old one: the old event gets `active=false` and `superseded_by=new_id`, while the new event keeps `supersedes=old_id`. History is never destroyed by normal writes.
- `pinned` memories are always shown at pre-run recall and should be reserved for rules that must never be forgotten.
- `confidence` is one of `user_stated`, `verified`, `inferred`. Do not promote a guess to verified; the auto-written lesson/pitfall from a completed verified run is `verified`, from partial/blocked runs it is `inferred`.
- Secrets (passwords, API keys, tokens, cookies, private keys, one-time codes) must never be stored. Store a pointer to the user's secret manager instead.
- Conflicts with newer user instructions or live evidence are resolved by the newer instruction/evidence; record the correction so old memory does not keep winning.

## Retrieval

`recall_memories` combines ASCII word tokens and CJK character bigrams, scores overlap against text/tags/key, and adds a small pinned bonus. `always_pinned=True` is used at `start` so standing rules appear even when the query matches nothing. `recall_skills` matches against name, description and tags. Each hit increments `use_count`, giving frequently useful memories/skills a mild tie-breaker. Matching is lexical on purpose: it is deterministic, local and cheap; it does not call an embedding service or send memory to a third party.

## Skill promotion

A skill candidate stores: trigger (`when_to_use`), at least two ordered procedure steps, verification criterion, optional pitfalls and tags, and the list of distinct verified completed run IDs that proposed it. The default threshold is two runs. A completed run can contribute many different skills, but the same run counted twice never increases evidence.

When evidence reaches the threshold, `propose_skill` or `patrol` writes `<vault>/skills/<name>/SKILL.md` with YAML frontmatter (`name` and `description` only), method steps, verification, pitfalls, evidence run IDs, and maintenance guidance. The registry entry is updated and a `decision` memory records the promotion. Skills are matched on future `start` calls and injected into the recall block.

What is **not** a skill: a summary of one task, an answer that only applies once, a speculation, a secret, a personal preference (use profile/memory), or a duplicate of an existing promoted skill. A single run can leave a useful candidate; that is not a promotion and must be reported as pending evidence.

## Recommendation gate

Recommendations are not part of every review. They require: (1) a closed run, (2) a non-empty concrete `gap`, and (3) live results. `recommend_for_run` queries GitHub Search (`api.github.com/search/repositories`) and/or the installed `skillhub` CLI, deduplicates by source+URL/slug, caps at `recommend_limit` (default 3), stores the query/gap/items/errors and the profile interests used for relevance in the run. Network/CLI errors are recorded per source and never replaced with guessed results.

Presentation: GitHub items include `full_name`, real `html_url`, description and star count from the API; SkillHub items include canonical slug, version if present, and an install command derived from `publicSlug`/`namespace`. The assistant should still judge relevance and may present fewer items or none. If there is no gap, no recommendation block should appear.
