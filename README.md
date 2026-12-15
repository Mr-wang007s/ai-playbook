# AI Playbook

用 GPT-6.3 Astra 决定**做什么、不能改什么、如何验收**，用 DeepSeek V4.1 Flash 写代码和跑定向检查。通过一份短契约跨会话交接，不必让两个模型各生成一遍完整代码。插件提供显式调用的技能，不替你切换模型、发起 API 请求或自动提交。

## 最短使用路径

**普通需求**：手动选择模型，在同一业务仓库的两个新会话中分别输入：

```text
GPT-6.3 Astra
/ai-playbook:plan-runbook 同版本删除子项后仍读到旧缓存。只输出 L2 JSON 契约。

DeepSeek V4.1 Flash
/ai-playbook:execute-plan 按下面的契约实现并定向验证，只回短报告。<粘贴 JSON>
```

也可将 JSON 保存在工作树外，第二步传文件路径。不要带上完整历史、成功日志或重复的源码。规划时已有方案就直接压缩，不再多开一轮讨论。参见[契约示例](skills/plan-runbook/references/runbook-template.md)。

- **简单局部改动**：直接让 Flash `/ai-playbook:execute-plan 将 <文件> 中的 <旧文案> 改成 <新文案>，只改这一处`。不必先生成计划。
- **跨模块且入口未知**：先让 Flash [`/scout`](skills/scout/SKILL.md) 返回带位置的只读索引，交给 GPT 重点复核。已知位置就跳过。
- **精度**：[`/plan-runbook`](skills/plan-runbook/SKILL.md) 的 L1 只定目标和边界，L2 默认指定符号、算法和反例，L3 仅对关键难点补片段或补丁。旧 Markdown 手册仍可交给 [`/execute-plan`](skills/execute-plan/SKILL.md)，但脚本只检查 JSON。

## 看执行报告决定下一步

- `VERIFIED`：低风险且验收通过。仍遵守业务仓库的必需审查与测试要求。
- `REVIEW_REQUIRED`：如缓存、公共契约、并发、迁移、计费等。让 GPT `/ai-playbook:strict-review 按契约 base 审到当前工作树，含已提交修改`，附契约和短报告。审查者直接读取 diff，不必再粘贴代码。
- `BLOCKED`：范围不够、需要决策或同一问题两轮修复未果。只把失败位置、尝试、未完成项和待决问题交给 GPT；保留原契约，仅替换确认过的字段。续作时给 Flash 更新后的契约和上次报告，先核对实际变更。

[`/strict-review`](skills/strict-review/SKILL.md) 返回 `PASS`、`CHANGES REQUESTED` 或 `INCONCLUSIVE`。已提交的功能分支应提供目标分支或精确基线；空范围不能判通过。需要沉淀经验时，再用 [`/distill-skill`](skills/distill-skill/SKILL.md) 去重并预览，确认后写入。全局[规则](rules/global-coding-rules.md)和项目 [AGENTS.md 模板](templates/AGENTS.md.template)是可选参考。

## 可选的本地检查（Python 3 + Git，无第三方依赖）

从**业务仓库根目录**运行，`PLAYBOOK` 指向本插件源码根目录，`PLAN` 指向工作树外的契约文件：

```bash
python3 "$PLAYBOOK/scripts/check_plan.py" "$PLAN"           # 首次：基线一致、干净工作树
python3 "$PLAYBOOK/scripts/check_plan.py" "$PLAN" --resume  # 续作：核对祖先与文件范围
python3 "$PLAYBOOK/scripts/check_plan.py" "$PLAN" --final   # 交接：另拒绝空净变更
```

脚本只读，不运行 `verify`。它检查 Git 可见的路径（含未忽略的新文件、改名两端），不能区分同一文件里的不同作者、检查忽略文件或证明业务正确。`scope: OK` 不是验收通过。缺脚本时按技能手动核验。

## 安装与更新

Claude Code：

```text
/plugin marketplace add Mr-wang007s/ai-playbook
/plugin install ai-playbook@ai-playbook
```

在 `/plugin` 的 Marketplaces 中可开启自动更新；手动更新使用 `claude plugin marketplace update ai-playbook && claude plugin update ai-playbook@ai-playbook`，随后 `/reload-plugins`。Cursor 如支持 Third-Party Imports，可检查导入后的命令列表。

支持 Agent Skills 的其他客户端可用 `npx skills add Mr-wang007s/ai-playbook -g` 安装、`npx skills update -g` 更新，按客户端用 `/plan-runbook` 等短名。只复制技能目录的安装方式可能不含仓库脚本。

## 维护与评测

插件仓库根目录运行 `python3 -B -m unittest discover -s tests -v`。有 Claude CLI 时另运行 `claude plugin validate .`。[CI](.github/workflows/bump-version.yml) 在 PR 和 main 上执行离线检查；main 上插件内容变化且未手动改版时自动递增 patch。测试覆盖入口、引用和 Git 范围等，不代表模型实测。

参照[评测用例与用量格式](evals/README.md)比较同一批任务。`python3 scripts/usage_report.py < usage.jsonl` 汇总每次通过验收的 GPT 和总 Token，计入失败和返工；不自动读取客户端数据。
