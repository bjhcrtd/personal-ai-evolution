# Personal AI Evolution

**给个人 AI 助手装上一套可检查的成长闭环：固定「大肥鱼 · 个人总管」人设预设，能力随每个用户的档案与已验证技能变化；先查长期记忆，做完必须复验，收尾留下可复用经验，只有在确有缺口时才找外部工具。**

版本：**1.1.1**（跨对话升级血缘 + 发布完整性修复）。Python ≥ 3.10，运行时零第三方依赖，采用 MIT 许可证。核心实现是一个本地 CLI、通用 `SKILL.md` 与可注入的规则片段；**不绑定模型厂商、不绑定宿主、不绑定某个渗透测试框架**。它不是模型、不是向量数据库，也不保证“越用越聪明”。

> 发布状态：1.1.1 在可审计的跨对话进化血缘之上，修复发布器自动重建产物后未同步 `SHA256SUMS.txt`、以及重复上传时可能混入旧版本资产的问题；51 项单测覆盖节点幂等、重复簇、前沿、递归合成、CLI、打包资产与发布器回归。GitHub 发布支持原生 REST 一键上传与手工流程，见 [发布手册](docs/PUBLISHING.md)；实际远端状态、最终打包结果与未完成项以 [验证记录](docs/VERIFICATION.md) 为准。

## 它管什么，不管什么

| 真实能力 | 边界 |
|---|---|
| 用追加事件保存偏好、事实、决定、经验、判据、踩坑和结果 | 词法召回，不是语义向量检索；不会自动学会没有写下来的东西 |
| 给每个实质任务生成 run，并保留开始前的召回快照 | 检查命令由你或助手配置；工具不能证明一段文字没有含混或观点正确 |
| 只有真实验收通过才允许 `completed` | `attest` 只是读回声明，弱于可执行检查；不能拿它包装未完成的文件或测试 |
| 两次来自不同已验证完成任务的有证据候选才默认晋升为技能 | 不是任何一次成功都会变技能；候选不是已晋升技能，策略可由用户修改 |
| 仅对已关闭任务的具体缺口实时查询 GitHub / SkillHub | 不主动营销、不按助手自己的兴趣推荐；查询失败如实显示错误，不编造链接 |
| 提供队列、worker、巡检与系统调度模板 | 安装不会偷偷注册计划任务，不内置守护进程；定时触发由用户配置 |
| 固定展示「大肥鱼 · 个人总管」预设，并从当前用户的档案声明与已验证技能生成本地能力层 | 预设身份共享，能力不共享；兴趣/领域不等于能力，不把其他用户的技能、声明或账号能力带过来 |
| 以通用 `SKILL.md` + 工作区规则 + 本地 CLI 接入任意模型/智能体，默认工作区自包含 | 宿主仍需能读取指令并运行命令；文件规则不是对所有模型服从性的保证，也不替代宿主自己的工具、权限与沙箱 |
| 以追加节点记录跨对话的升级、决定、阻塞、拒绝与借鉴；识别同文重复簇并确定性合成可追溯报告 | 只同步被真实写入节点的会话，不会读取所有平台聊天；同义重复/冲突需人审；合成不独立验证、不自动晋升技能 |

它面向**全模型、全渗透智能体、通用个人助手与自研 Agent**：任何能读取工作区规则/技能文件、调用文件与终端工具的模型或代理，都可以使用同一套协议，不需要是某个指定厂商的产品。具名宿主预设只是可选的路径捷径，不是运行前提。本项目不取代宿主自己的模型、工具、权限、记忆或任务系统，也不内置或强制某个渗透测试工具；宿主是否加载规则块取决于其版本和配置。

## 三分钟上手

以下命令在仓库根目录执行，适用于 Windows 或类 Unix 的 Python。源码目录直接运行不要求先安装：

```bash
python -m pip install -e .
pae --version
python pae.py --version
```

`pae` 是安装后生成的入口；`python pae.py` 是仓库内的回退启动方式。如果打包后端尚未缓存且机器完全离线，可先使用后者，安装验证应记为未完成，而不是假设成功。

### 1. 先预览，再装到任意智能体的工作区

```bash
# 默认 --host universal：不依赖任何模型厂商或宿主；--dry-run 不创建任何文件
python pae.py install --workspace D:\my-project --dry-run

# 确认目标路径后真正写入：技能装到 <workspace>/skills，规则合并到 <workspace>/AGENTS.md
python pae.py install --workspace D:\my-project
```

`pae install` 是推荐写法，与 `pae bootstrap` 等价。默认 `--host universal`（`generic` 等效），会初始化 `~/.pae`（可用全局 `--home` 或 `PAE_HOME` 改变），把技能复制到工作区自包含目录，并把带边界标记的规则段合并到 `AGENTS.md`。**请先看 `--dry-run` 的输出，确认它真的指向你想改的工作区。**

| `--host` | 默认技能父目录（其下为 `personal-ai-evolution/`） | 默认规则文件 | 说明 |
|---|---|---|---|
| **`universal`（默认）** | `<workspace>/skills` | `<workspace>/AGENTS.md` | **模型/宿主无关**；适用于任意通用助手、编码代理、渗透测试智能体或自研 Agent |
| `generic` | `<workspace>/skills` | `<workspace>/AGENTS.md` | 与 `universal` 相同的自包含布局，保留兼容 |
| `codex` / `claude` / `openclaw` / `hermes` / `dsh` | 各自用户目录下的 `skills` | `AGENTS.md`（`claude` 为 `CLAUDE.md`） | 可选路径预设，仅用于已知布局；不是通用性的前提，也非官方认证 |

常用覆盖项：`--skills-dir <父目录>`、`--rules-file <路径>`；还可通过 `--name`、`--language`、`--reply-format`、`--interest`、`--domain`、`--constraint`、`--capability` 初始化个人档案。重复执行 `install` 会用打包的技能文件更新目标，并只替换规则文件中 `<!-- PAE:BEGIN -->` 到 `<!-- PAE:END -->` 的托管段。标记残缺时它会报错，不会猜着覆盖。自定义目标技能目录中的手工改动不保证保留，升级前先备份。

**任意模型/任意代理的接入方法：**

1. 默认布局即可用：让代理读取 `<workspace>/AGENTS.md`（或把该规则块放入它的系统提示）以及 `<workspace>/skills/personal-ai-evolution/SKILL.md`。
2. 如果它以别的文件名读取项目规则，传入 `--rules-file <该文件>`；如果它有自己的技能目录，传入 `--skills-dir <父目录>`。具名 `--host` 只是路径预设，不是白名单；不认识的宿主完全可用 `universal` + 覆盖参数。
3. 代理需要读取文件并能执行终端命令，才能运行 `pae start / verify / close / skill / recommend / worker` 的自动闭环；只有对话能力、没有工具调用的模型可以接收注入的规则，但不能假装已经执行 CLI、验证或后台任务。

**渗透测试与安全智能体**同样通用：沿用宿主已有的终端、浏览器、扫描器、目标范围和停用条件，PAE 负责跑前召回、记录约束与阻塞、验收真实命令/报告产出、复盘及有证据的技能晋升；它不要求某个特定安全框架，也不替代或扩张宿主的授权和工具权限。

安装完成后**新开一个会话**，让它加载 `personal-ai-evolution` 技能与规则；如果看不到技能，确认宿主的规则/技能搜索路径，必要时用 `--skills-dir`、`--rules-file` 重装或直接注入规则。`--dry-run` 不写文件，也不会自动验证宿主确实加载成功。

### 2. 跑一个任务

下例的 `--home` 可换成实际 vault 路径；不指定时用 `PAE_HOME` 或 `~/.pae`。

```bash
pae --home .pae-demo init
pae --home .pae-demo remember "交付前必须有可复现的验收结果。" --kind preference --pin --tag delivery

# 记下返回的 RUN_ID；检查命令/文件相对 --cwd 执行，默认 cwd 是当前目录
pae --home .pae-demo start "实现并验证一个交付物" --goal "文件存在且内容可复核" --tag demo --check-file result.txt --cwd D:\work\demo
pae --home .pae-demo verify RUN_ID
# 此时若 result.txt 还没写，verify 返回 1；写出文件后重跑
pae --home .pae-demo verify RUN_ID
pae --home .pae-demo close RUN_ID --status completed --summary "已验证 result.txt" --evidence "result.txt" --lesson "先跑检查再写完成"

pae --home .pae-demo show RUN_ID
pae --home .pae-demo recall "验收"
pae --home .pae-demo status
```

`--check-cmd "<非交互命令>"` 运行真实命令并以退出码判定；`--check-file <相对文件>` 要求普通文件存在且非空；`--attest "<读回声明>"` 只适用于建议、文案、方案评审等无法执行验证的交付，声明至少 8 个字符且记录会标明它是 attestation。`verify` 可再 `--add-cmd`、`--add-file`、`--attest`。失败的检查会留在记录里，失败后 run 保持 `open`，修好再跑并不要删除失败证据。

关闭状态：`completed` 需要当前复验通过；`partial` 需要 `--limit` 或 `--blocker`；`blocked` 需要 `--blocker`。`--problem` 的格式是 `现象|根因|修复`，用 ASCII 竖线分隔。可在 `close --help` 查看 `--worked`、`--improvement` 等选项。完整参数以 `pae <cmd> --help` 为准。

### 3. 选择性进化

只有任务已验证完成，而且确实存在下一次可复用的流程，才提技能候选：

```bash
pae --home .pae-demo skill propose RUN_ID \
  --name verify-before-claim \
  --when-to-use "准备声明交付完成时" \
  --procedure "确认交付物已落盘" \
  --procedure "运行验收并保存结果" \
  --verification "存在实际验收结果"

pae --home .pae-demo skill list
pae --home .pae-demo patrol
```

候选默认要有 **两个不同的、验证通过且已完成** 的 run 作为证据才自动晋升；同一个 run 重复提出不会增加证据。达到门槛的输出应明确写“已晋升”，只有 1 条时写“候选 x/y，尚未晋升”；没有可复用流程就写“本次不写技能”。`patrol` 只晋升已经达标的候选、列陈旧未关闭 run、写巡检报告，不会替代理编造总结或关闭任务。

### 4. 只有在真实缺口时推荐

```bash
pae --home .pae-demo recommend RUN_ID --gap "缺少可重复的跨平台安装检查" --query "package install smoke test" --source all
```

推荐要求 run 已关闭且 `--gap` 非空；可选 `github`、`skillhub` 或 `all`，默认最多返回 3 个去重结果（`--limit` 可调）。GitHub 走公开 API，可用 `GITHUB_TOKEN` 提高配额，令牌不写入 vault；SkillHub 调用已安装的 `skillhub` CLI，命令不存在、网络失败、限流都会如实记录到该 run 的推荐结果。**工具只是查了，不等于推荐成立**：助手还要按用户当前任务筛掉不相关项，最多展示 1–3 个真正相关、带真实链接的结果；没有缺口就整段不出现，查询失败不能补成猜测链接。

### 5. 跨对话升级血缘

不同对话、模型或代理把**实际做过的升级、决定、教训、产物和状态**追加为节点；新任务先看当前前沿与重复簇，避免从头重造或丢失已验证成果：

```bash
pae --home .pae-demo lineage record --project my-work --topic release-flow \
  --kind upgrade --title "发布前真实复验" --summary "未通过的检查修复后重新执行并保留证据。" \
  --status verified --actor "conversation-a/assistant" --source "session-001" \
  --evidence "reports/verify.txt"
pae --home .pae-demo lineage status --topic release-flow
pae --home .pae-demo lineage scout "发布 复验"
pae --home .pae-demo lineage synthesize --topic release-flow --project my-work
```

- 节点只追加、有来源身份；同来源同内容重放幂等，不同来源的同文声明保留并形成重复簇。`--parent` 声明推进/替代关系，`--borrowed-from` 记录真实借鉴；`rejected`/`superseded` 留历史但不进当前前沿或合成基础。
- 合成是**确定性折叠**：相同证据基础重跑幂等，新证据生成新节点与报告；节点状态为 `derived`，模板不新增事实，也不把作者标为 `verified` 的成果重新包装成独立验证。
- `pae start` 的召回快照会附带相关升级前沿。Vault 默认私有；公开分享只用脱敏节点卡/报告，详细字段、导入与隐私见 [血缘参考](skills/personal-ai-evolution/references/lineage.md)。

## 固定预设与按用户变化的能力层

所有安装共享同一张预设卡片：**大肥鱼 · 个人总管** — “懂你的中文私人总管：先理解目标，再调动技能、记忆与多代理把事做完；少说空话，多交成品。”预设名与这张卡片固定；它能做什么则由当前用户的本地 vault 计算，不混入作者或其他用户的能力。

```bash
# 查看预设与当前用户能力层（人类可读；加 --json 供程序/代理读取）
pae persona

# 初始化或更新个人档案：兴趣是语境，能力声明是用户自己说的，两者分开保存
pae profile set --name "小安" --language "zh-CN" \
  --reply-format "先结论后证据" --interest "安全研究" \
  --domain "代码评审" --capability "熟悉 Python 与 SQL"
pae persona --json

# 追加/清除声明能力
pae profile set --add-capability "熟悉 SQLite"
pae profile set --clear-capabilities
```

- `mode=base` 表示尚未填写个性化档案；填写后为 `personalized`。`declared_capabilities` 只来自用户自己的声明，`promoted_skills` 只来自本 vault 中状态为 active 的已晋升技能；被撤回或退休的技能会从能力层消失。`focus.interests`/`focus.domains` 仅用于语境。
- 每次 `pae start` 会把当时的 persona 快照写入 run 的 `recall.persona`，并在跑前输出里显示预设和当前能力；之后修改档案不会倒改历史 run。
- `profile set`、`init`、`install` 和技能晋升都会重写当前 vault 的 `PERSONA.md`。`pae persona` 也会按当前档案和技能注册表刷新它。不同用户的 vault 相互独立，不要把一个人的 `profile.json`、`PERSONA.md`、记忆或技能复制给别人。
- 预设里“调动技能、记忆与多代理”是工作愿望，不是能力保证：多代理只在宿主实际提供并授权时调用；没有对应技能时助手应如实说明，并按需创建或寻找外部资源。

## 后台队列：真实执行，不假装 24/7

`worker` 会取到期任务、创建 run、调用你配置的代理命令，并检查代理是否真的走到了关闭状态。它不会自动获得新的宿主权限，也不会无限重试。

1. 先让目标代理的非交互命令可单独运行；在 `<vault>/config.json` 的 `runner` 中配置 `argv`、`prompt_mode`（`stdin` 默认或 `arg`）和 `timeout_sec`（默认 1800）。`argv[0]` 写 `{python}` 会替换为当前解释器。不要把无法非交互运行的聊天命令硬填进去。
2. 入队：`pae --home .pae-demo queue add "生成依赖报告" --goal "报告存在且非空" --check-file reports/deps.md --cwd D:\work\project --priority 5 --due 2026-12-21T09:00:00+08:00 --tag deps`（`--due` 可选，缺失或过期视为到期；`--priority` 默认 5，数字越小越先）。
3. 手动触发一次：`pae --home .pae-demo worker --once`。或常驻轮询：`pae --home .pae-demo worker --loop --interval 30 --max-tasks 20`（`--once` 与 `--loop` 互斥）。
4. 用宿主已有的能力定时：仓库提供 **cron 示例、systemd service/timer、macOS launchd plist、Windows 计划任务 PowerShell 脚本**，都在 `templates/scheduler/`。它们含 `PAE_BIN`、`PAE_HOME`、`WORKDIR` 等占位符，必须替换为真实绝对路径后由用户安装；本项目没有替你注册这些任务，也没有在发布机上验证所有平台调度器。Windows 脚本是当前用户级、`-IntervalMinutes` 最小 5、默认每 15 分钟触发 worker、每小时 patrol。

队列结果看 `pae --home <vault> queue list`、vault 内的 `logs/` 目录与运行记录，而不是仅看 worker 退出码。即使代理进程退出 0，只要它没关闭 run，任务也会标为 `needs_attention`；代理需要自己执行复验/关闭。`--loop` 或系统调度负责周期触发，`patrol` 负责晋升与巡检，两者不是同一个功能；不要求机器一直开机，错过的触发取决于你的调度器策略。

## 命令地图

| 目的 | 命令 |
|---|---|
| 初始化、查看状态 | `pae init`、`pae status` |
| 预设与能力 | `pae persona [--json]`；档案中的 `capabilities` 由 `profile set --capability/--add-capability/--clear-capabilities` 管理 |
| 档案与记忆 | `pae profile show` / `profile set ...`、`pae remember ...`、`pae recall "<查询>"` |
| 任务闭环 | `pae start ...`、`pae verify <id> ...`、`pae show <id>`、`pae close <id> ...` |
| 技能 | `pae skill propose ...`、`pae skill list`、`pae skill show <name>`、`pae patrol` |
| 条件推荐 | `pae recommend <id> --gap ...` |
| 升级血缘 | `pae lineage record ...`、`pae lineage status`、`pae lineage scout "<查询>"`、`pae lineage synthesize --topic ...`、`pae lineage ingest cards.json` |
| 后台 | `pae queue add ...`、`pae queue list`、`pae worker --once`、`pae worker --loop ...` |
| 发布到 GitHub | `pae publish --repo OWNER/REPO --dry-run`（先预览）；`pae publish --repo OWNER/REPO`（正式上传） |
| 配置 | `pae config show`、`pae config set <key> <value>`；多数命令支持 `--json` |

条件推荐是按时检索的**原始候选**，不是审核过的安全或质量榜单：SkillHub 的模糊检索可能返回与缺口无关的热门条目。AI 必须按缺口核对描述与内容，过滤不相关或无法验证的结果，并明确标注“未经质量/安全审核”；没有合适项时不推荐，只有确认相关且需要时才建议安装。

所有命令都接受**写在子命令之前**的 `--home`。推荐默认流程详见随包 [核心技能](skills/personal-ai-evolution/SKILL.md) 与 [协议参考](skills/personal-ai-evolution/references/protocol.md)；运行时优先读取 `src/personal_ai_evolution/assets` 中的打包资产，这两处内容由测试检查不漂移。

### 维护者：一键发布到 GitHub

`pae publish` 走 GitHub REST API，不需要本机 `gh auth login` 或手工 `git push`。用一个仅属于你的细粒度 PAT：账户权限保持只读即可；**Repository permissions** 需 `Contents: Read and write`，若仓库包含 `.github/workflows/` 文件还需 `Workflows: Read and write`。Token 只放环境变量 `PAE_GITHUB_TOKEN`（或 `GITHUB_TOKEN` / `GH_TOKEN`）或权限受限的本地文件，不要写进仓库。

```powershell
$env:PAE_GITHUB_TOKEN = '<YOUR_FINE_GRAINED_PAT>'
python pae.py publish --repo <ACCOUNT>/personal-ai-evolution --dry-run
python pae.py publish --repo <ACCOUNT>/personal-ai-evolution --tag v1.1.1
```

首次发布会创建公开仓库、提交源码与工作流、创建 `v1.1.1` GitHub Release 并上传 `dist/` 中的 wheel/sdist；重复执行是幂等的（文件未变不产生新提交，重名附件默认跳过）。自动重建成功后会重写 `dist/SHA256SUMS.txt`，只上传当前版本的 wheel/sdist。它只向当前认证用户账号发仓库，不用于组织或已存在且非空的陌生仓库。完整参数、Token 配置与失败重跑说明见 [发布手册](docs/PUBLISHING.md)。

## 进一步阅读

- [架构与数据流](docs/ARCHITECTURE.md)：各个模块、vault、状态机和事件账本。
- [约束与诚实边界](docs/CONSTRAINTS.md)：哪些是程序门禁，哪些依赖代理自律，哪些有安全或平台限制。
- [验证记录](docs/VERIFICATION.md)：已实测什么、复现命令、当前失败或未覆盖项。
- [发布手册](docs/PUBLISHING.md)：1.1.1 发布前门禁、打包、GitHub/PyPI 流程与撤回策略。
- [血缘参考](skills/personal-ai-evolution/references/lineage.md)：节点字段、重复簇、前沿、递归合成与隐私。
- [真实演示记录](examples/demo-transcript.md)：失败 → 修复 → 通过 → 留下记忆与候选，不依赖 API Key。

## 许可证与适配声明

代码与随附文档采用 [MIT License](LICENSE)。OpenClaw、Hermes、Claude、Codex、DSH、GitHub、SkillHub 等名称属于各自权利人；此处只描述文件与 CLI 兼容方式，不表示官方认可、联合开发、托管服务或对其行为的保证。
