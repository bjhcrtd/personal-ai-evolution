# 真实演示：先失败，再通过

这是一段 **2026-12-20 12:58（Asia/Shanghai）在 Windows / Python 3.14.8 上实际运行**的 CLI 记录，不是模拟输出，也没有调用任何大模型或联网推荐。它运行于版本号升至 1.0.0 之前的代码快照；版本与最终回归证据见 [验证记录](../docs/VERIFICATION.md)。

为便于阅读，以下把重复的 `python pae.py --home ../pae-doc-demo-vault` 规范写成 `pae`，仅调整空行/展示顺序；`start --json` 的大对象只保留关键部分并明确标注节选，其余关键输出保留。vault 与工作区是仓库所在目录下的一次性 `pae-doc-demo-vault`、`pae-doc-demo-work`，不是用户真实 `~/.pae`。

> 说明：本记录保留当时的真实输出，其中 `init` 建议的 `--host codex` 是历史版本；当前默认已改为模型/宿主无关的 `--host universal`，31 项最终回归见 [验证记录](../docs/VERIFICATION.md)。

## 1. 初始化与记住一条工作偏好

```console
$ python pae.py --home ../pae-doc-demo-vault init
Personal AI Evolution 记忆库已就绪：D:\流程凌驾级规则\pae-doc-demo-vault
配置文件：D:\流程凌驾级规则\pae-doc-demo-vault\config.json
个人档案：D:\流程凌驾级规则\pae-doc-demo-vault\profile.json
下一步：python pae.py --home "D:\流程凌驾级规则\pae-doc-demo-vault" install --host codex --workspace <你的工作区>
[exit 0]

$ pae remember "交付前先运行可复现的验收命令，再写完成结论。" --kind preference --pin --tag release
已写入长期记忆：[preference] 交付前先运行可复现的验收命令，再写完成结论。 (M-3f5fd834 pinned)
[exit 0]
```

引导语里的安装命令只是建议，本次演示没有实际修改任何外部宿主目录。记忆带有来源/置信度等字段；ID、时间戳与随机后缀每次运行会不同。

## 2. 开工，并把验收条件写进 run

```bash
pae start "写发布说明" --goal "README 能按步骤复现安装与复验" --tag docs \
  --check-file release-note.txt --cwd ../pae-doc-demo-work --json
```

真实返回中可核对的部分（省略了其他档案/记录字段，保留结构与值）：

```json
{
  "schema_version": 1,
  "id": "20261220-125837-90d6ae",
  "title": "写发布说明",
  "goal": "README 能按步骤复现安装与复验",
  "tags": ["docs"],
  "state": "open",
  "status": null,
  "cwd": "D:\\流程凌驾级规则\\pae-doc-demo-work",
  "checks": [{"type": "file", "value": "release-note.txt"}],
  "recall": {
    "profile": {"display_name": "", "language": "auto"},
    "memories": [{
      "id": "M-3f5fd834",
      "kind": "preference",
      "text": "交付前先运行可复现的验收命令，再写完成结论。",
      "pinned": true,
      "confidence": "user_stated"
    }],
    "skills": [],
    "related_runs": []
  },
  "verification": {"passed": false, "checks": [], "verified_at": null},
  "review": null,
  "recommendations": []
}
```

`id` 是本次 run；下文用该实际 ID。开工即把置顶偏好带进召回快照。这里是文件检查，不是事实断言：它只验收普通文件存在且非空。

## 3. 第一次复验：文件没写，确实失败

直接运行 `pae --home ../pae-doc-demo-vault verify 20261220-125837-90d6ae`：

```text
━━━ 交付复验 ━━━
Run: 20261220-125837-90d6ae  结果: FAIL ❌
[FAIL] file: release-note.txt
  detail: file check failed: [WinError 2] 系统找不到指定的文件。: 'D:\\流程凌驾级规则\\pae-doc-demo-work\\release-note.txt'
尚有复验未通过；修复后重新 verify，不要宣称完成。
[exit 1]
```

这一步没有写文件；失败被真实记录。接下来才写出演示交付物：

```bash
printf "release-note.txt: verified deliverable\n" > ../pae-doc-demo-work/release-note.txt
```

## 4. 同一 run 重跑：通过后才允许 completed

```console
$ pae verify 20261220-125837-90d6ae
━━━ 交付复验 ━━━
Run: 20261220-125837-90d6ae  结果: PASS ✅
[PASS] file: release-note.txt
  detail: file exists and is non-empty
下一步：pae close 20261220-125837-90d6ae --status completed --summary "<实际交付>"
[exit 0]
```

注意：这不是 PAE 自动改文件，也不证明文字内容质量高；是执行者先修正未满足的条件，再重新做相同的验收。

## 5. 关闭、复盘、写入记忆

```bash
pae close 20261220-125837-90d6ae --status completed \
  --summary "完成发布说明，并用文件检查验证交付物存在。" \
  --lesson "先执行文件检查，再生成交付物，最后重跑验收。" \
  --problem "首次验证失败|交付文件尚未生成|写出文件后重跑验证" \
  --evidence "release-note.txt" \
  --improvement "将验收命令与交付物一起提交复核"
```

```text
━━━ 复盘与自进化 ━━━
结论: completed  Run: 20261220-125837-90d6ae
交付与复盘: 完成发布说明，并用文件检查验证交付物存在。
⚠️ 问题：首次验证失败
   根因：交付文件尚未生成
   修复：写出文件后重跑验证
✅ 已沉淀经验：先执行文件检查，再生成交付物，最后重跑验收。
🔁 改进动作：将验收命令与交付物一起提交复核
证据：release-note.txt
✅ 记忆库：写入/合并 4 条（outcome/lesson/pitfall/improvement）。
🧩 技能：本次无技能晋升。如已提出候选，请用 `pae skill propose` 补写并在达到门槛后自动晋升；如无可复用流程则如实说明“本次不写技能”。
[exit 0]
```

`--problem` 的三个字段以 ASCII `|` 分隔。第一次临时演示时误用了全角 `｜`，输出把它显示为待查/待验证；清理演示目录后以正确分隔符重新跑，上面是修正后的真实输出。这也提醒我们：工具的展示是程序解析结果，不能用摘要里“完成”二字倒推根因已经查清。

## 6. 只提出候选，不把一次成功吹成技能

```console
$ pae skill propose 20261220-125837-90d6ae --name verify-before-claim --when-to-use "准备声明交付完成时" --procedure "确认交付物落盘" --procedure "运行验收并保存结果" --verification "存在实际验收结果"
🧩 技能候选已保存：`verify-before-claim`（证据 1/2，尚未晋升）
达到门槛后可自动晋升；届时 AI 必须在复盘里明确告诉用户。
[exit 0]
```

这是本次唯一候选：资格合格且经过验证完成，但只有一条 run 的证据，因此没有已晋升技能，也没有调用 `patrol` 强行晋升。

## 7. 下一轮可按需召回沉淀结果

```console
$ pae recall "验收命令"
记忆召回（验收命令）
记忆：
  - [preference] 交付前先运行可复现的验收命令，再写完成结论。 (M-3f5fd834 pinned)
  - [criterion] 将验收命令与交付物一起提交复核 (M-8855346e)
  - [lesson] 先执行文件检查，再生成交付物，最后重跑验收。 (M-0d35bf5a)
技能：无命中
[exit 0]
```

这些 ID 来自该次实际持久化结果；自动派生记忆的具体类型/ID 由程序生成。没有出现推荐块，因为本次没有真实的未满足能力缺口，也没有用第三方查询来凑演示。`outcome` 等剩余记录可从 `pae --home ../pae-doc-demo-vault show 20261220-125837-90d6ae` 查看；示例目录不是交付的运行数据，日志只是验证证据，不应复制到用户真实 vault。
