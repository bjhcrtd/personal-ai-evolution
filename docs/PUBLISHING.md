# 1.1.1 发布手册（跨对话升级血缘 + 发布完整性修复）

本文是维护者可执行的发布门禁与操作手册，不代替实际测试报告。**公开可见状态以 GitHub 仓库页面、commit、tag、Release 与 Actions 的实际结果为准**，不能把本地绿灯写成已发布。

## 1. 当前门禁状态

- **本地**：1.1.0 引入跨对话升级血缘（`lineage record/status/scout/ingest/synthesize`、`start` 召回前沿）与一键发布器；1.1.1 修复了 `pae publish` 自动重建产物后 `dist/SHA256SUMS.txt` 未同步、以及重复发布时可能上传旧版本资产的问题。最终测试数、打包、安装与 SHA-256 以 [验证记录](VERIFICATION.md) 实际结果为准。
- **远端发布状态**：公开仓库 `https://github.com/bjhcrtd/personal-ai-evolution` 的首次完整发布已于 2026-12-22 完成，Release `v1.1.0` 与 Actions 测试通过；但首次发布发现自动重建后本地校验清单陈旧，因此 1.1.0 由 1.1.1 补丁版取代。最终远端 commit、Release `v1.1.1`、下载复核与 Actions 结果见本文第 8 节及 [验证记录](VERIFICATION.md)。
- **本机安装实测（2026-12-22）**：`pip install --user --no-deps -e .` 后 `pae --version` 输出当前源码版本；`pae init` 建立个人 vault，`pae install --host dsh` 将 6 个技能文件装入宿主技能目录并把 PAE 托管块合并进规则文件。安装不注册定时任务、不自动调用外部服务。
- **无法在本地替代的远端事实**：GitHub 仓库是否公开可见、默认分支、Actions 运行结果、Release 与 PyPI 状态必须以实际页面/API 为准。`pae publish` 成功退出只代表 GitHub API 接受了对应请求，不代表远端 CI 已通过。
- **PyPI**：未核对包名归属、`twine check`、TestPyPI 或正式索引上传；仓库的 GitHub Actions 工作流只负责测试，不代表自动发布到 PyPI。

## 2. 版本、元数据与变更确认

1. 版本来源是 `src/personal_ai_evolution/__init__.py` 的 `__version__`；运行 `python pae.py --version` 核对入口，本轮固定为 `1.1.1`。
2. 更新 README、验证记录和本手册；不要保留已解决的失败为现状。若记录失败关闭，附最终命令、环境与结果。
3. 确保 `src/personal_ai_evolution/assets/` 的打包技能、模板与根目录 `skills/`、`templates/` 同步；资产漂移测试会失败，不要在宿主目录手工修技能后假设安装包拿到修改。
4. `pyproject.toml` 声明 MIT、Python `>=3.10`、运行时零第三方依赖、`pae` console script；不添加未验证的项目 URL。
5. 明确变更范围与兼容性，由维护者审核 diff。仓库规则要求创建 commit、打 tag、push 都需要维护者明确授权；不要擅自提交或推送。

## 3. 自动门禁与本地打包

在干净 checkout、可获取构建后端（仅构建时需要 `setuptools>=80`）的环境：

```powershell
python -m pip install --upgrade pip build twine
$env:PYTHONPATH = 'src'
python -X utf8 -m unittest discover -s tests -v
python -X utf8 scripts/release_check.py --require-assets
python -m build
python -m twine check dist/*
```

`scripts/release_check.py` 是标准库自检：检查元数据与指南文件，把仓库复制到临时目录，构建 wheel/sdist，核对 wheel 的入口、许可证、模块与打包资产，在一次性虚拟环境离线安装 wheel 并运行已安装的 `pae` 与 bootstrap。退出码 `0` 是通过，`1` 是缺陷，其它是非通过状态，不得写成通过。

构建产物位于 `dist/`：

- `personal_ai_evolution-1.1.1-py3-none-any.whl`
- `personal_ai_evolution-1.1.1.tar.gz`

不要把 `.pae`、临时日志、私密 vault、Token 或本机规则配置打进制品。

## 4. 一键发布到 GitHub（推荐）

`pae publish` 使用纯标准库调用 GitHub REST API，**不依赖本机 `gh auth login`，也不调用 `git push`**。它把当前项目文件通过 Git Data API 提交并创建 Release；适合本机已有源码、但不想折腾 GitHub CLI 的情况。

### 4.1 创建 Token 与最小权限

1. 登录 GitHub → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** → Generate new token。
2. Resource owner 选自己，Repository access 可先选仅目标仓库或 All repositories（首次自动建仓库需要相应创建权限）。
3. **Account permissions 保持只读即可**，不需要改星标/关注等账户写权限。
4. **Repository permissions** 至少：
   - `Contents: Read and write`（提交文件、创建分支/Release）。
   - `Workflows: Read and write`（本仓库包含 `.github/workflows/tests.yml`；缺它 GitHub 会拒绝更新工作流文件）。
   - `Metadata: Read` 通常随上述权限自动包含。
   - 若要由本工具上传 Release 附件，确认 Token 对目标仓库有 Contents 写权限；若手动上传资产，可只读 Token 跳过附件。
5. 若用经典 Token，需要 `repo`（私有仓库）与 `workflow` scope；不建议给 `admin:org`、`delete_repo` 等无关权限。GitHub CLI 已登录的凭据可能与细粒度 Token 权限不同，发布器不会读取 `~/.config/gh/hosts.yml`。

### 4.2 提供 Token（三选一）

```powershell
# 仅当前会话生效；不要把真实 Token 写进命令历史、README 或仓库文件
$env:PAE_GITHUB_TOKEN = '<YOUR_FINE_GRAINED_PAT>'
python pae.py publish --repo <ACCOUNT>/personal-ai-evolution --token-env PAE_GITHUB_TOKEN --dry-run
```

也可使用 `GITHUB_TOKEN` 或 `GH_TOKEN` 环境变量；或用 `--token-file <PRIVATE_PATH>` / `PAE_GITHUB_TOKEN_FILE` 指向**仓库之外**、仅当前用户可读的临时凭据文件。文件可以是单行原始 Token，也可以是 `GITHUB_TOKEN=<TOKEN>` / `token: <TOKEN>` 这样的键值对；解析器不会把 Token 打到日志或写入仓库。发布完成后可删除该文件并按需撤销/轮换 Token。

### 4.3 预览与正式发布

```powershell
# 预览：不联网、不需要 Token，只列出将要上传/跳过哪些文件、是否会产生提交
python pae.py publish --repo <ACCOUNT>/personal-ai-evolution --dry-run

# 已存在仓库的版本发布：提交完整快照、创建 v1.1.1 Release 并上传附件
python pae.py publish --repo <ACCOUNT>/personal-ai-evolution --tag v1.1.1

# 更新已有仓库（幂等：文件未变不产生新提交；重名 Release 附件默认跳过）
python pae.py publish --repo <ACCOUNT>/personal-ai-evolution
```

常用参数：

| 参数 | 作用 |
|---|---|
| `--repo OWNER/NAME` | 目标仓库；省略时从 `pyproject.toml` 的 `[project.urls]` 推断（需真实 URL） |
| `--branch main` | 默认分支，默认 `main` |
| `--tag v1.1.1` | 发布 tag 与 Release 名称；省略时自动取 `v<项目版本>`（本轮为 `v1.1.1`） |
| `--title` / `--notes` / `--notes-file` | Release 标题与说明；不传时自动生成含版本、测试摘要和附件的说明 |
| `--private` | 新建仓库设为私有（默认公开） |
| `--skip-check` | 跳过 `release_check.py` 自检（不建议） |
| `--skip-release` | 只提交代码，不创建 Release/tag |
| `--skip-assets` | 不上传 dist 附件（Release 仍创建） |
| `--replace-assets` | 删除 Release 上同名旧附件后上传新文件；默认同名跳过 |
| `--dist-dir DIR` | 指定待上传制品的目录，默认项目 `dist/` |
| `--message TEXT` | 自定义提交信息 |
| `--dry-run` | 只做本地收集与预览 |
| `--json` | 机器可读输出，便于自动化；`--dry-run` 也可配对使用 |

行为细节：

- **仓库创建**：只在 `GET /user` 对应当前 Token 所有者账号下创建；不会创建组织仓库。若目标仓库已存在且为空或就是本项目，可正常推送；若是别人已有的非空仓库，本工具用完整快照树覆盖远端目录，**不要对陌生仓库使用**。
- **快照范围**：文件列表来自 `git ls-files --cached --others --exclude-standard`，因此遵守 `.gitignore`，包含已跟踪与未忽略的新文件，不依赖本机是否已 commit。Token、`.pae`、临时目录不能出现在提交中。
- **提交**：每个文件走 Git Data API 建 blob，生成完整 tree；远端无分支时创建初始 commit 并建 `refs/heads/main`；已有分支时以远端 head 为父提交，文件树未变则复用现有提交。
- **Release 与附件**：创建 tag 指向最终 commit，并上传 `dist/` 中的 `.whl` 与 `.tar.gz`（存在时）。附件上传失败会报错并说明代码提交与 Release 已存在，修正权限后可安全重跑；已成功上传的同名附件默认跳过，不重复上传。GitHub 附件 API 上传到 `uploads.github.com`；企业 GitHub 需要 `--api-url` 与 `--upload-url`。
- **不做什么**：不验证远端 Actions 是否通过，不发布到 PyPI，不修改仓库分支保护/Pages/Secrets。远端 CI 状态仍需另行查看 Actions 页面。

### 4.4 常见失败

| 现象 | 处理 |
|---|---|
| `403` 提示权限不足 | 细粒度 Token 加 `Contents: Read and write`；更新 `.github/workflows/` 还需 `Workflows: Read and write` |
| `404` 关于仓库/分支 | 核对 `OWNER/NAME`、Token 可访问该仓库、默认分支名；首次创建与后续发布使用同一账号 |
| `401 Bad credentials` | Token 过期/复制错误；重新生成，不要写入仓库 |
| 附件上传报错 | 提交与 Release 可能已成功；确认权限后原命令重跑（幂等），或手工上传 dist 文件 |
| Release 附件需要覆盖 | 加 `--replace-assets`；注意这是删除 Release 资产后重传，不是删除仓库 |

### 4.5 手工替代流程（无 API Token 时）

1. 在 GitHub 网页创建空仓库 `personal-ai-evolution`（不要初始化 README）。
2. 本地登录并推送（`<ACCOUNT>` 换为用户名）：

   ```powershell
   gh auth login
   git add .
   git commit -m "Release v1.1.1: Personal AI Evolution"
   git remote add origin https://github.com/<ACCOUNT>/personal-ai-evolution.git
   git push -u origin main
   ```

3. 在 Actions 页面确认测试通过后打 tag 并创建 Release，或用 GitHub 网页/`gh release create v1.1.1 dist/personal_ai_evolution-1.1.1-py3-none-any.whl dist/personal_ai_evolution-1.1.1.tar.gz --title "v1.1.1" --notes-file <NOTES>`。
4. 打开仓库首页核对文件、License、README；打开 Releases 核对附件，下载一个 wheel 在全新环境验证 `pae --version`。

## 5. 发布后核对清单

- [ ] 仓库页面公开可见（或按需私有），默认分支与本地 `main` 一致。
- [ ] 初版 commit 包含 `README.md`、`LICENSE`、`src/`、`skills/`、`templates/`、`tests/`、`.github/workflows/tests.yml`，不含 `dist/` 之外的构建垃圾、`.pae`、Token、个人 vault。
- [ ] GitHub Actions 实际运行结果已查看，不把工作流文件存在当成已通过。
- [ ] Release `v1.1.1` 已创建，wheel/sdist 已上传且 SHA-256 与 `dist/SHA256SUMS.txt` 一致。
- [ ] 从 Release 附件或公开克隆在全新环境运行 `python pae.py --version` 与至少一次 `init → start → verify → close` 烟雾测试；记录实际方式与结果。
- [ ] 记录已知限制：真实模型服从性未验证、调度器模板未在本机注册、推荐依赖外部实时服务、非官方宿主适配不暗示官方背书。
- [ ] 未完成的 PyPI 或自动发布项保持未勾选；不把本地候选写成“已公开发布”。

## 6. PyPI 发布（另行授权，不在 pae publish 范围）

- 首选 PyPI Trusted Publishing（GitHub Actions OIDC）：由维护者创建项目、绑定仓库/工作流/环境与人工批准；`id-token: write` 只放实际发布 job，测试 job 保持最小权限。仓库目前不含已经验证的自动发布 workflow。
- 上传前运行 `twine check`；建议先 TestPyPI 并在干净环境验证。正式上传需确认目标 index、版本与制品。PyPI 同版本号不可覆盖重传。
- 发布后从公共 index 安装 1.1.1 到新虚拟环境，核对 `pae --version`、来源为 `files.pythonhosted.org` 的 wheel 元数据与本地一致。

## 7. 回滚与撤回

- **尚未推送前的缺陷**：停止后续上传，保留日志与制品证据，修复后在本地重新跑全部门禁。
- **GitHub 提交/Release**：不要用强推或删 tag 改写已公开历史；新建修复提交或打新的补丁 tag，Release 标记 pre-release 或更新说明指向最后可用版本。已推送的 API 快照如需撤回，应人工审核并新提交修正。
- **PyPI**：用 yank 隐藏问题版本（不会撤回已下载副本），立即发布 PATCH；文档固定到已核验版本。
- **技能安装**：升级前保留技能目录与规则文件备份；`install --dry-run` 可先看目标。没有自动事务 undo/卸载，按 OS/宿主手工恢复并检查规则标记。
- **状态数据**：回退软件不自动回滚 vault schema；升级前备份整个 vault，不用旧代码盲目覆盖新数据。

## 8. 发布记录

实际仓库 URL、commit SHA、Release URL、Actions 结果与本机验证时间必须由执行者在发布后填入；未执行的行保持“未执行”。

### 8.1 首次发布 v1.1.0（2026-12-22，历史）

| 项 | 实际结果 |
|---|---|
| 仓库 URL | https://github.com/bjhcrtd/personal-ai-evolution （public；MIT） |
| 默认分支 | `main` |
| 发布 commit | `f105806a9031e08c4042eda056b0741f3e8d5c50`（`release: personal-ai-evolution v1.1.0`；tree `c3c9acf8ef6f0efa1f18dc83f7d9f3bfff588495`，62 个文件） |
| Release / tag | `v1.1.0` → 上述 commit：https://github.com/bjhcrtd/personal-ai-evolution/releases/tag/v1.1.0 ；上传 wheel `98517 bytes`（SHA-256 `81e1ae4eb158b13487026853787a465b30cfc2ed5b7bf9cb524faee4221cb35f`）与 sdist `107154 bytes`（SHA-256 `3cdddcb9426db948ae90f17b5f1e9e043dcb6cf960ba1d8bb54793cb7141ca20`） |
| Actions 运行 | run `51069564387` 与 `51069561725`：Tests，Python 3.10 / 3.12 / 3.13 全部通过：https://github.com/bjhcrtd/personal-ai-evolution/actions/runs/51069564387 |
| 发布后下载复核 | 从 Release 下载两件并计算 SHA-256，与上述远端字节一致、与本地重建后的 `dist` 文件一致 |
| 已知问题 | 本地 `dist/SHA256SUMS.txt` 仍是较早构建的哈希（自动自检重建后未刷新），因此不把 v1.1.0 的本地清单当作可信校验源；改为发布 v1.1.1 修复发布器，不重写已经公开的 tag 或附件 |

### 8.2 补丁发布 v1.1.1（2026-12-23）

本地 51/51 测试通过，`release_check --require-assets --out-dir dist` 返回 PASS、0 warning；本地产物 wheel `99067 bytes`（SHA-256 `10dff4d79ee59aad60b5334eba551da51c13767fceb4e0822e4bad6d29953468`）、sdist `108222 bytes`（SHA-256 `9bf4cc1c3f326945214c5b89bd535f4b323d20b40e8203a09ba7d1cf877c8a34`），与自动生成的 `dist/SHA256SUMS.txt` 一致。远端发布后在此回填 commit、Release、Actions 与下载复核结果。
