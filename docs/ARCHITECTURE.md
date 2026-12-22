# 架构与数据流

本文描述 1.1.0 运行时的职责划分。实现全部在 Python 标准库内；没有服务端进程、数据库、浏览器扩展或运行时第三方依赖。入口是安装后的 `pae`（`personal_ai_evolution.cli:main`）或仓库里的 `pae.py`。

## 1. 总览

```text
宿主会话 / 用户 / 系统调度器
              │
              ▼
    CLI  ──► install.py ──► 宿主技能目录 + 工作区规则托管段
     │
     ├──► memory.py ──► 事实记忆、档案、词法召回
     ├──► persona.py ──► 固定预设 + 当前用户能力层（PERSONA.md）
     ├──► engine.py ──► run 状态机、检查、关闭、复盘、技能晋升
     ├──► skills.py ──► 已晋升技能、候选证据、门槛判定
     ├──► lineage.py ─► 跨对话证据节点、重复簇、前沿与确定性合成
     ├──► recommend.py ─► 条件触发的 GitHub / SkillHub 实时查询
     ├──► worker.py ──► queue → 启动非交互代理 → 检查是否真的关闭
     └──► publish.py ─► 本地自检 → GitHub Git Data API → Release 附件
              │
              ▼
    vault/（PAE_HOME）：JSON、JSONL、Markdown、日志与锁步写入
```

CLI 是编排与展示层；领域逻辑不依赖网络。除了用户显式调用 `recommend` 或代理后端自己联网，PAE 的核心路径是本地文件和本地子进程。没有遥测上传。这里的“本地优先”不表示系统会替你加密盘上的记忆。

## 2. 模块职责

| 模块 | 职责 |
|---|---|
| `src/personal_ai_evolution/cli.py` | 参数解析、人类/JSON 输出、调用各模块、返回码与用户可见复验/复盘块 |
| `store.py` | `PAE_HOME` 路径、初始化、原子写 JSON/Markdown、追加 JSONL、默认配置与档案、错误类型 |
| `memory.py` | 记忆写入/合并/取代、置信度与来源、关键词召回、生成 `MEMORY.md` 热索引 |
| `persona.py` | 固定预设「大肥鱼 · 个人总管」；只读当前 vault 的 profile/registry，生成按用户变化的能力层和 `PERSONA.md` |
| `engine.py` | 创建 run、复验状态迁移、关闭、把 outcome/lesson/pitfall 等写入记忆、账本事件、触发晋升 |
| `skills.py` | 候选验证、门槛计数、将合格候选物化为可移植 `SKILL.md`、技能列表与展示 |
| `lineage.py` | 追加跨对话节点、幂等导入、重复簇/前沿计算、递归合成报告；合成只标 `derived`，不独立验证 |
| `recommend.py` | 校验已关闭 run 与真实 gap、查询来源、容错、去重与截断、把结果写到 run 记录 |
| `worker.py` | 持久队列、选到期任务、运行配置的代理、超时/日志、按 run 真实状态判断队列结果 |
| `publish.py` | 收集受管快照、校验版本和制品、通过 GitHub Git Data API 建树/提交/Release，导入附件并保证幂等 |
| `install.py` | 随包资产定位、宿主映射、托管块合并、`--dry-run` 与回退启动器信息 |

打包资产在 `src/personal_ai_evolution/assets/`，优先于仓库根的开发用 `skills/` 与 `templates/`。这保证从 wheel 安装后不依赖原始 checkout。测试检查两份资产不漂移；维护者应修改同源资产并运行测试，而不是只更新已复制到宿主的那一份。

## 3. Vault：唯一持久状态

默认路径是 `~/.pae`，可用 `PAE_HOME` 或全局 `--home` 改到工作目录之外、受控的本地目录。主要布局：

```text
config.json                 阈值、超时、推荐上限、runner 配置
profile.json                显示名、语言、回复风格/格式、兴趣、领域、约束
PERSONA.md                  固定人设预设 + 当前用户动态能力层（由程序生成，勿跨用户复制）
memory/events.jsonl         追加式记忆事件源，保留 superseded 历史
memory/MEMORY.md            从事件生成的可读热索引，不是独立事实源
runs/<run-id>.json          一次任务的召回快照、检查、复验、复盘、推荐
skills/registry.json        已晋升技能注册表
skills/<name>/SKILL.md      可移植、可阅读的晋升技能
skills/_candidates/<name>.json 候选、证据 run、过程与验证
queue/tasks.jsonl           后台任务状态
reports/                    patrol 的 Markdown + JSON 报告
logs/                       worker 的 stdout/stderr 与元数据
ledger.jsonl                追加式审计事件
lineage/nodes.jsonl         跨对话证据节点（追加、有来源身份）
lineage/reports/            按主题生成的血缘 Markdown/JSON 报告
```

run id 含时间与随机后缀，用作文件名前校验格式；不能把未经检查的任意外部字符串直接拼成 vault 路径。JSON 使用同目录临时文件后替换的方式写入；JSONL 通过追加更新。**文件锁与跨进程事务不在当前模型内**：一个 vault 应该交给一个 worker 写入，不要并发启动多个 worker 或同时手工改同一事件文件。Windows 上的杀毒软件/索引器也可能让临时文件替换短暂失败；此时不能仅凭批量测试中的偶发错误断言数据已损坏。

记忆事件有 `active`、`superseded_by` 与 `supersedes`；同 key 新值使旧值失效但历史仍在。自动写入的来源与置信度随证据等级变化：任务完成并验证的经验可标为 `verified`，部分/阻塞结果不能伪装成同等证据。具体格式以 `pae remember --help`、`show --json` 和记忆参考为准。

## 4. Run 状态机

```text
start
  │
  ▼
open ── verify 全部通过 ──► verified ── close completed ──► closed/completed
 ▲                             │
 └──── verify 有失败 ──────────┘
open / verified ── close partial 或 blocked（须给出真实限制/阻塞） ──► closed/partial|blocked
```

- `start` 读取档案、persona（固定预设身份 + 当前用户能力层）、相关记忆、已晋升技能、少量相关历史 run，并把结果作为**当时的快照**存入新 run 的 `recall.persona` / `recall.profile`；后续改档案或记忆不会倒改历史记录。没有命中是正常状态，不补造。
- `verify` 对本次 run 的全部检查真实执行，记录通过/失败、输出摘要、时间与结果。增加检查后，再执行仍覆盖整个集合。失败不会自动删除或放宽门槛。
- `close --status completed` 只接受通过验证的 run。`partial` 必须有 `--limit` 或 `--blocker`，`blocked` 必须有 `--blocker`。关闭是终态，CLI 不提供静默重开或覆盖式重关。
- 关闭时写 outcome，并把用户或代理明确提交的经验、踩坑、判据、改进写入记忆，随后尝试晋升已经够门槛的候选。复盘输出与持久化内容都可从 `show` 和账本核对。
- `ledger.jsonl` 记录任务开始、复验、关闭以及队列等事件，用于回答“这个闭环真的发生过吗”。它是审计轨迹，不是防篡改、防伪造的签名账本。

## 5. 召回、技能与推荐如何隔离

**召回**是本地词法评分：英文/ASCII 词与中日韩文字片段（中文按相邻双字）和条目文本、标签、键匹配，加少量置顶权重；`start` 总是带回置顶规则，命中数量有上限。它可预测、可离线复现，但同义改写、跨语言语义或长上下文综合能力有限。记忆被召回不证明它仍是事实；冲突时以更新的用户指令或现场证据为准并记录修正。

**技能晋升**有独立证据账本。候选存触发条件、至少两步有序 procedure、验证判据、可选 tags/pitfalls，以及不同 run id 的证据集合。默认阈值为 2，同一个 run 重复提交只算一次。只有验证通过且状态 completed 的 run 可贡献证据。达到阈值后生成带 YAML frontmatter 的 `SKILL.md`、更新注册表，并写一条 decision 记忆。它是“从执行证据提炼的工作指南”，没有自动执行代码或沙箱执行能力；晋升后的技能仍需上下文相关才会被召回。

**推荐**是唯一内建的外联路径，且与日常复盘分开：前置条件是 run 已关闭与非空 `gap`。GitHub 调公开 search API，SkillHub 调本机 `skillhub` CLI；每个来源的结果与错误分开记录，合并后按 URL/slug 去重并截断。CLI 不知道怎么服务用户偏好；交给 LLM 展示时还需筛选。**实时源经常返回描述含查询词、实际却无关的技能（实测 `agent memory retrieval` 会命中视频号爆款拆解等付费技能）**；因此输出明确标注为未经质量/安全审核的原始候选，AI 必须核对内容相关性，不相关就丢弃，且不得把“有结果”说成“已验证适用”。错误只是一条记录，不会回退到缓存或虚构结果。用户查询的内容会发给对应服务，所以不要把秘密放进 `gap`、`query`。

## 6. 后台执行边界

队列是一条持久状态序列：待运行 → 运行中 → `done` / `partial` / `blocked` / `needs_attention`。`worker --once` 取一个到期的最高优先任务；`--loop` 按间隔轮询并受任务数上限约束。执行时：

1. 为任务创建 PAE run 并注入跑前召回；
2. 以配置的 `argv`、`prompt_mode`、timeout 启动外部代理，cwd 为任务工作区；
3. 传 `PAE_HOME`、`PAE_RUN_ID`、`PAE_CMD`、`PYTHONPATH`，把输出写日志；
4. 读回 run：只有代理实际验证并关闭，队列才映射到相应结束态；没关闭、超时或无法启动都进入需关注状态，不误报成功，也不自动重试非幂等任务。

worker 是执行器，不是代理的大脑，不赋予新权限。**真正的周期触发**来自用户配置的 cron/systemd/launchd/Windows 计划任务或保持运行的 `--loop`；`patrol` 是另一个巡检命令。仓库模板不是已安装的服务。`recommend` 也不会被 worker/patrol 自动触发成软文或安装动作。

## 7. 通用接入层（模型无关、宿主无关）

默认 `install --host universal`（`generic` 等效）把技能与规则放进工作区自包含目录：`<workspace>/skills/personal-ai-evolution/` 与 `<workspace>/AGENTS.md`。它不绑定模型厂商、不要求某个 SDK 或安全框架；任何能读取文件、执行终端命令的通用助手、渗透测试智能体或自研 Agent loop 都可按同一协议接入。`codex`、`claude`、`openclaw`、`hermes`、`dsh` 只是可选的已知路径预设；不认识的宿主保持 `universal`，或用 `--skills-dir <父目录>` / `--rules-file <文件>` 精确指向。若代理不自动读取工作区规则，可将生成的托管块注入系统提示，并让它能读取 `SKILL.md`。纯对话模型没有文件或终端工具时，只能使用注入的规则，不能声称已运行 CLI、验证或后台任务。

`--dry-run` 只计算并展示目标；写入时复制打包技能并创建/更新规则。规则段由 `<!-- PAE:BEGIN -->` / `<!-- PAE:END -->` 标识，第二次运行仅替换块内，不碰块外用户文本；坏标记报错。模板中的启动器/回退命令占位符在写入前替换为实际信息。后台 `runner.argv` 可调用任意非交互代理 CLI，不需要具名宿主。

这是文件与 CLI 级安装契约。不同模型/宿主是否遵守指令、是否信任已安装技能、是否提供终端或调度器仍由各自决定；没有官方认证或对所有产品行为的保证。渗透测试智能体继续使用宿主已有的目标范围、授权、扫描器与停用条件，PAE 只增加召回、验证、复盘和证据化技能沉淀。

## 8. 预设身份与能力分层

`persona.build_persona(home)` 返回 `identity`（固定共享的「大肥鱼 · 个人总管」名称与卡片标语）、`mode`（未个性化 `base` / 已个性化 `personalized`）、`declared_capabilities`（只来自当前用户 `profile.json` 的 `capabilities`）、`promoted_skills`（只来自当前 vault 注册表中 `status=active` 的已晋升技能）以及 `capabilities.effective`（通用工作方式 + 用户声明 + 已验证技能）。兴趣与常做领域只是用户语境，不会被当成能力。`profile set --capability ...`、`init/install`、`pae persona` 以及技能晋升会刷新 `PERSONA.md`；不同 vault 之间没有共享状态。宿主规则块与核心技能要求代理在回答“你是谁/你会什么”前读取 `pae persona --json`（或仅当前用户的 `PERSONA.md`），并如实区分声明、已验证技能与通用能力。

## 9. 跨对话升级血缘（1.1.0）

`lineage.py` 在 `<vault>/lineage/nodes.jsonl` 追加**声明节点**：`upgrade`、`decision`、`lesson`、`artifact`、`status`（`synthesis` 只由合成器生成）。节点带 `project`、`topic`、`actor`、`source`、`evidence`、`parents` 与 `borrowed_from` 等字段；`actor/source` 是幂等与去重的一部分，同一来源重放不重复写入，不同来源的相同规范化文本保留并归入重复簇。当前前沿是没有被活跃后继 `parent` 引用的活跃叶子；`rejected`/`superseded` 留在历史但不进前沿或综合基础。

`lineage synthesize --topic ...` 是确定性折叠：对排序后的非合成证据计算基础指纹，相同基础重跑复用同一个 `S-...` 节点；新证据出现才生成新的 `derived` 节点与报告。模板只汇总计数与标题，不引入缺失事实，不把作者声明的 `verified` 改写成独立验证，也不自动晋升技能或触发推荐。`start`/`lineage scout` 会把相关活跃前沿带入跑前召回；若另一个对话尚未写入节点，PAE 无法凭空读取它。
