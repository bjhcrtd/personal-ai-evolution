# 验证记录

## 1.1.0 · 跨对话升级血缘（2026-12-22，Asia/Shanghai）

**结论**：本地全量 **50/50 单元测试通过**（`Ran 50 tests in 24.638s — OK`，退出码 0）；`python scripts/release_check.py --require-assets` 返回 **PASS，0 warning**：临时副本真实构建 `personal_ai_evolution-1.1.0-py3-none-any.whl` 与 `personal_ai_evolution-1.1.0.tar.gz`，离线安装 wheel 到一次性 venv，安装后的 `pae --version` 输出 `pae 1.1.0`，`bootstrap --host generic` 能落盘技能与规则。发布门禁已把 `lineage.py` 和 15 个资产纳入包检查。实际远端 commit / Release / Actions 状态在发布后以 GitHub API 与页面为准，不以本地绿灯代替。

**远端发布状态（2026-12-22 16:26–16:33 +08:00 只读核对）**：GitHub 公开仓库 `https://github.com/bjhcrtd/personal-ai-evolution` 已存在，默认分支 `main`，但只有初始提交 `958d9d5e4fdfdf537e21bf4a32bfda2c0639f6f3`（`Initial commit`）；Releases=0、Tags=0、Actions runs=0，远端尚未包含 1.1.0。随后实际执行 `pae publish --repo bjhcrtd/personal-ai-evolution --tag v1.1.0` 返回退出码 2：`GitHub API 403: Resource not accessible by personal access token`（发生在 `POST /repos/…/git/blobs`）。首次写入即被拒绝，未出现部分上传；阻塞原因是当前本机令牌缺少目标仓库的 Contents 写权限，不是代码或打包失败。换用具备 `Contents: Read and write` 与 `Workflows: Read and write` 的令牌后重跑原命令即可继续，详细步骤见 [发布手册](PUBLISHING.md)。

**本机安装实测（2026-12-22）**：`python -m pip install --user --no-deps -e .` 安装成功，`pae --version` 输出 `pae 1.1.0`；`pae init` 创建个人 vault；`pae install --host dsh --skills-dir <宿主技能目录> --rules-file <宿主规则文件>` 成功复制 6 个技能文件，并在规则文件中写入唯一 PAE:BEGIN/END 托管块；`pae status --json` 返回版本 1.1.0、初始 0 条记忆/技能候选/任务。安装不会偷偷注册定时任务，也不代表任何后台模型已被调用。

| 检查 | 实际结果 |
|---|---|
| CLI / 源码 / 元数据 | `pae 1.1.0`；`__version__ == 1.1.0`；动态版本，Python ≥ 3.10，MIT，零运行时依赖 |
| 单元测试 | `PYTHONPATH=src python -X utf8 -m unittest discover -s tests -v` → **Ran 50 tests in 24.638s — OK**；新增 `tests/test_lineage.py` 13 项 |
| 新增验收面 | 同源幂等、跨来源重复簇、不同内容不误报、parent 前沿、rejected 后继不遮蔽父节点、显式借鉴、scout、合成幂等/派生状态、新证据新 fold、拒绝不入合成基础、导入拒 synthesis、非法 kind/status、CLI record/start/synthesize |
| 发布检查 | `python scripts/release_check.py --require-assets` → RESULT PASS，0 warning；15 个资产均打包；wheel 元数据 1.1.0；隔离安装离线成功；安装后控制台入口可运行 |
| 本地产物 | 轮子 `98517 bytes`，SHA-256 `8714bf90efeb4014be6dc747602d405867c3b29d357c6bd38b710130e0aff605`；sdist `107102 bytes`，SHA-256 `fd1731c945fdd0c21f451f8e20328c4e990d89a0d7b89977fd88c5119a217983`（以 `dist/SHA256SUMS.txt` 为准） |
| 语义边界 | 做的是可追溯证据编排与确定性模板折叠，不是模型训练、全平台聊天监听或独立真值验证；同义改写重复与真实冲突仍需人审 |

本轮发现了旧验证文档/README 仍标 1.0.0 的漂移，已在 1.1.0 包重建前同步；打包资产同步后全量测试保持 50/50。发布前仍需真实 GitHub 状态确认；远端 CI 与 PyPI 未作为本结论的一部分。

---

下面保留 **1.0.0 历史验证归档**，不当作 1.1.0 的测试数或哈希依据。

**结论（2026-12-21 18:27，Asia/Shanghai）**：当前工作副本 **37/37 单元测试通过**；`release_check.py --require-assets` 为 **PASS，0 warning**，在临时副本中实际构建 wheel 与 sdist，并完成隔离安装和已安装入口烟测。版本为 `pae 1.0.0`；默认安装为模型/宿主无关的 `--host universal`；新增纯标准库 GitHub API 发布器 `pae publish`。这是本地发布候选加真实 GitHub 发布的验证结果；远端实际状态以仓库页面、Release 与 Actions 为准。

## 1. 环境与样本

| 项 | 实际值 |
|---|---|
| 工作目录 | `D:\流程凌驾级规则\personal-ai-evolution`（Windows，非干净容器） |
| Python | 3.14.8（`C:\Users\WIN11\AppData\Local\Python\pythoncore-3.14-64\python.exe`） |
| CLI 版本 | `python pae.py --version` → `pae 1.0.0`；源码 `__version__` → `1.0.0` |
| 运行时依赖 | 包元数据无 `Requires-Dist`；运行时只用标准库 |
| 构建工具 | 构建时安装 `build 1.6.1`，其隔离环境获取 `setuptools 84.2.1`；它们不是运行时依赖 |
| 预设 | 固定「大肥鱼 · 个人总管」卡片；能力层只读当前 vault 的档案声明和 active 技能 |

## 2. 最终自动验证

### 单元测试

```powershell
$env:PYTHONPATH='src'
python -X utf8 -m unittest discover -s tests -v
```

结果：**Ran 37 tests in 58.497s — OK，退出码 0**。

- `tests/test_core.py`：记忆合并/取代/召回，任务门禁与账本，两次验证通过才晋升、同 run 不重复计证据，离线推荐解析与条件，worker 假代理闭环、巡检、CLI 生命周期。
- `tests/test_install.py`：默认安装为 `universal`（不传 `--host` 即写入 `<workspace>/skills/personal-ai-evolution` 与 `AGENTS.md`，且规则不含特定模型/宿主假设），安装别名与幂等合并、保留用户规则、坏标记拒绝、`--dry-run` 不创建文件、打包资产无漂移。
- `tests/test_persona.py`：固定预设卡片在独立 vault 间共享，但声明能力、兴趣、晋升技能不串用户；晋升后进入本人能力层，retired 技能被排除；CLI 更新能力、run 保存当时快照、未初始化时明确报错。
- `tests/test_recommend_live_shapes.py`：真实 SkillHub 字典命名空间、GitHub 满页不饿死 SkillHub、单源失败由另一源补位。
- `tests/test_publish.py`：内存模拟 GitHub API，覆盖首次建仓/完整快照/Release/附件上传、幂等重跑跳过相同树与重名资产、改动文件生成子提交、403 权限错误提示且不泄露 Token、dry-run 不联网不需 Token、Token 文件与环境变量解析。

`tests/fake_agent.py` 是本地假代理：读任务提示、写出 cwd 中 `result.txt`、执行 verify/close/skill propose。这些测试验证工具链和状态机，不是多模型能力或生产收益基准。

### 发布自检与制品

```powershell
python -X utf8 scripts/release_check.py --require-assets
```

结果：**RESULT: PASS — wheel built, inspected, installed offline and `pae` runs（0 warning），退出码 0**。

- 静态约定：包名 `personal-ai-evolution`、动态版本 1.0.0、Python `>=3.10`、MIT、入口 `pae = personal_ai_evolution.cli:main`、运行时依赖为空、assets glob 存在。
- 在临时复制的仓库中实际运行 `python -m build`，构建 `personal_ai_evolution-1.0.0-py3-none-any.whl` 与 `personal_ai_evolution-1.0.0.tar.gz`；sdist 含 pyproject、README、LICENSE、源码和 14 个包资产。
- wheel 顶层只有包与 dist-info；`METADATA` 名称/版本/许可证/Python 声明正确，LICENSE 位于 dist-info，入口声明正确；**14 个资产全部**在 wheel 中。
- 创建一次性虚拟环境，以 `--no-index --no-deps` 离线安装 wheel；生成 `Scripts/pae.exe`；安装后的 `pae --version` 输出 `pae 1.0.0`；导入路径解析到该 venv 的 `site-packages` 而非源码 checkout。
- `pae install --help` 可用；隔离环境下 `pae bootstrap --host generic` 从 venv 中的打包资产复制技能并写了带标记的 `AGENTS.md`。脚本这一项实际用的是 `bootstrap` 入口并单独探测别名帮助；见 [真实演示](../examples/demo-transcript.md) 与 CLI 帮助作补充。

`dist/` 中本次手工构建制品（SHA-256）：

```text
fb615429485d7b2ebbbd211bed470a20aa2b8be1a2ac4aabd47febbe7df07ca1  personal_ai_evolution-1.0.0-py3-none-any.whl  85588 bytes
5875ba2640b7e674f6cab013a3816ed0bb94d61b607126d5e8ab850cc77e9cda  personal_ai_evolution-1.0.0.tar.gz  92320 bytes
```

未运行 `twine check`，未单独从 sdist 解包安装，也未上传 PyPI/TestPyPI。

### 实际 CLI 生命周期演示

在仓库之外的一次性目录运行，2026-12-20 12:58，见 [examples/demo-transcript.md](../examples/demo-transcript.md)。真实验证结果：文件不存在时 `verify` 返回 1；写入文件后同一 run 重跑返回 0；`close completed` 成功并沉淀记忆；同一 run 提出技能候选只显示证据 **1/2，尚未晋升**。这次运行早于 1.0.0、人设能力层和 `universal` 默认安装，因此不充当版本号或新字段验证；功能由最终 31 项单测/自检交叉印证。

### 真实推荐最终实跑（2026-12-20 14:36）

在仓库外的全新临时 vault 运行 1.0.0 源码：`init → start → verify --attest → close completed → recommend --gap ... --query "agent security audit" --source all --limit 4`。run 为 `20261220-143628-07d123`：`verify` 后为 `verified/passed=True`，关闭后为 `closed/completed`。GitHub 本次返回 `HTTP Error 403: rate limit exceeded`，系统保留错误记录并由 SkillHub 返回 4 条；前两条标题是 Agent Security Audit 类技能，后两条却为“育儿专家”“防骗大师”。这证明来源隔离和原始候选标记生效，也直接证明检索结果**没有语义质量保证**：AI 必须丢弃无关条目、只推荐与缺口相符且实际核验过的项目，不能把退出码 0 说成推荐准确率。

## 3. 验证中发现并已关闭的问题

- **版本不一致**：早期实测 `pae --version` 与源码仍为 `0.1.0`。主线同步到 `1.0.0`，最终源码、CLI 和 wheel 元数据均已核对。
- **新增安装测试 KeyError**：一轮 23 测试中读 `profile["name"]` 出错；主线修复后该测试通过。profile JSON 的显示名字段是 `display_name`。
- **Windows 原子替换**：一轮测试第二次写 `MEMORY.md` 时出现 `[WinError 5] 拒绝访问`。主线为原子写加入 fsync 与 WinError 5/32 有界重试；最终测试全绿。这里是单机一次验证，不构成所有文件系统/杀软组合下绝不失败的保证。
- **模板占位符/别名**：最终 `pae --help` 同时列出 `install` 与 `bootstrap`，`install` 帮助可用，自检确认安装后资产来自包。
- **推荐返回形状**：实跑发现 SkillHub `namespace` 是对象而非字符串；已兼容对象与旧字符串形状并加回归测试，安装命令优先取对象 `handle`，不从 `name` 编造。
- **打包资产漂移（1.0.0 最终轮）**：加人设预设后，源码 `SKILL.md`/`openai.yaml`/规则模板已更新，但用 PowerShell `Copy-Item -Recurse` 直接覆盖 assets 形成嵌套目录，旧资产未替换；全量测试为 29/30，失败项为 `test_packaged_assets_are_the_source_and_have_no_drift`。删除 assets 下旧 `skills`、`templates` 后从根目录重新完整复制，资产清单恢复为 14 个文件；随后 30/30、重建 wheel/sdist、发布自检 0 warning。未把中间红测当作通过。
- **通用性收口（12-21 12:20）**：发现安装默认仍偏向单一生态（`codex`）。改为默认 `--host universal`（`generic` 同布局），模型/宿主无关的工作区自包含；具名宿主降为可选路径预设，任意代理可用 `--skills-dir` / `--rules-file` 或规则注入。同步核心 `SKILL.md`、规则片段、README、ARCHITECTURE、CONSTRAINTS、hosts 说明与 14 个打包资产（哈希逐一比对一致）；新增默认通用安装回归。最终 31/31、重建 wheel/sdist、`release_check.py --require-assets` PASS（0 warning）。
- **新增一键发布（12-21 18:27）**：新增 `pae publish` 纯标准库 GitHub API 发布器及 6 项测试，覆盖建仓、完整快照提交、幂等、Release/附件、权限错误与 Token 解析；同步 README、发布手册和 release_check 模块清单。全量 37/37、release_check PASS（0 warning），根目录重新构建 wheel/sdist，确认 wheel 含 `publish.py`（32 个条目）。

## 4. 未覆盖与不能据此推断的事项

| 未验证/限制 | 诚实说明 |
|---|---|
| sdist、twine、TestPyPI、正式 PyPI | sdist 已构建并核对内容，但未单独解包安装、未做 `twine check`、未上传 |
| GitHub 远端 CI | 仓库有测试 workflow 配置，不代表本次已有远端运行、全绿状态或自动发布 |
| 真实模型/宿主加载 | 默认 `universal` 布局与隔离安装已实测，但未在每个模型、每个渗透测试智能体或外部 Codex/Claude/OpenClaw/Hermes/DSH 新会话上逐一验证读取与遵守规则；打包资产烟测只证明文件来自 wheel、安装后路径正确 |
| 真实模型代理 | 单测/演示未调用 LLM CLI，无真实模型质量、成本、时延或长期自进化效果数据；worker 由假代理与单测验证协议 |
| 常驻调度 | 没有实际注册 Windows 计划任务/cron/systemd/launchd；模板为配置素材，不能写成已经在这些系统运行 |
| 跨平台 | 实跑来自 Windows 3.14.8；Python ≥3.10 是声明范围，CI 中 3.10/3.12/3.13 是待运行矩阵；macOS/Linux 运行证据不包含在本记录 |
| 实时推荐质量 | 独立 QA 与最终实跑已验证 GitHub/SkillHub 合法安装命令、双源均衡与单源失败补位；不保证持续可用或语义相关性。SkillHub 可返回不相关热门技能，输出已标注原始候选，需 AI 按缺口筛选 |
| 预设能力层 | 单测验证 vault 隔离、active/retired 过滤与 run 快照；“AI 真的会按预设调用多代理/技能”取决于宿主和模型，文件规则不是外部模型服从性的证明；共享预设名称不代表共享账号、记忆或能力 |
| 并发/锁定 | 无多进程写锁；Windows 重试已修，不建议多 worker 共写同一 vault，未做压力测试 |

## 5. 交付前复核清单

- [x] README 推荐 `pae install`（兼容别名 `bootstrap`），默认 `universal` 自包含布局；具名宿主仅作可选路径预设，覆盖参数、`--dry-run` 与规则块合并均有实现/帮助依据。
- [x] 核心闭环、三种检查、关闭条件、真实后台边界、条件推荐和六大非目标在文档中明示。
- [x] 当前最终版本 1.0.0；31/31 单测与 `release_check.py --require-assets` PASS（0 warning）；14 个源码/打包资产无漂移且哈希一致，dist 已重建。
- [x] 固定预设「大肥鱼 · 个人总管」与按用户能力层已写入运行时、规则模板、技能、README 与专项测试；能力不跨用户继承。
- [x] 演示与推荐实跑记录保留真实失败、修复、通过及限制，不把退出码 0 当作回答质量。
- [x] 对外发布状态只按实际 GitHub 页面与发布结果填写；未验证的真实宿主、真实 LLM worker、OS 调度注册、PyPI 等覆盖缺口明示。

复现者应按 [发布手册](PUBLISHING.md) 在最终 checkout 上运行门禁并保存日志。任何后续代码、文档或打包资产改动都可能使本页结果过期，以最新实测为准。
