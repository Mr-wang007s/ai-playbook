# AI Playbook

用 GPT-6.3 Astra 决定**做什么、不能改什么、如何验收**，用 DeepSeek V4.1 Flash 写代码和跑定向检查。通过一份短契约跨会话交接，不必让两个模型各生成一遍完整代码。插件提供显式调用的技能，不替你切换模型、发起 API 请求或自动提交。

## 记两个命令：`/pb-plan` 定方案，`/pb-code` 写代码

支持短名的客户端输入 `/pb-` 查找。Claude Code 使用完整插件名，例如 `/ai-playbook:pb-plan`。按任务选入口，不必把五条命令都跑一遍。

- **小改动**：直接让 Flash `/pb-code 把 README.md 的标题改成 AI Playbook，只改标题`。
- **普通需求**：同一个 Git 工作树里，按下面示例操作。新会话只复制上一轮给出的命令，**不用复制 JSON、源码或聊天记录**。
- **不知道改哪里**：可先让 Flash `/pb-scan 查缓存键生成和读取路径`，只把短索引带到规划会话。

### 例：修缓存问题

1. GPT：`/pb-plan 同版本删除子项后仍读到旧缓存`。保存[精简计划](skills/pb-plan/references/example.md)并返回下一条命令。默认 L2 只定关键决策和反例；L1 适合简单任务，L3 只补关键片段。
2. 切到 Flash：`/pb-code CACHE-1`。读取计划、实施、定向验证，保存短报告。`CACHE-1` 换成实际返回的任务号。
3. 只有报告要求审查或你希望复核时，再切回 GPT：`/pb-review CACHE-1`。通过就结束；需返工时把返回的 `/pb-code CACHE-1 返工：…` 交回 Flash。

交接文件是 `git rev-parse --git-path ai-playbook/CACHE-1` 指向的本地目录下的 `plan.json` 和 `report.md`，不随 Git 推送，也不跨工作树。新任务换号，不猜“最新一个”。只读模式、跨设备、不同工作树或客户端不允许访问该目录时，改传计划文件或 JSON，审查和续作时附上报告；审查者还需能访问实际变更。

### 卡住了怎么办

- `VERIFIED`：低风险且验收通过，不必再调用 GPT。仍遵守业务仓库的必需检查。
- `REVIEW_REQUIRED`：例如缓存、公共契约、并发或计费变更，按上面的第 3 步独立审查。
- `BLOCKED`：缺环境就补齐后 `/pb-code CACHE-1 续作`；需要改变范围或决策就 `/pb-plan CACHE-1 <问题>`，确认增量调整后再续作。
- 审查返回 `INCONCLUSIVE` 时只补缺失的基线或证据；`CHANGES REQUESTED` 按指定项返工，`PASS` 结束。

## 命令速查与旧名迁移

更新后用下列新入口，旧名不再注册，避免命令列表出现两套。已有 JSON 和 Markdown 计划仍可传给 `/pb-code`。

| 用途 | 短名 | Claude Code | 原名 |
| --- | --- | --- | --- |
| 规划 | [`/pb-plan`](skills/pb-plan/SKILL.md) | `/ai-playbook:pb-plan` | `/plan-runbook` |
| 执行 | [`/pb-code`](skills/pb-code/SKILL.md) | `/ai-playbook:pb-code` | `/execute-plan` |
| 审查 | [`/pb-review`](skills/pb-review/SKILL.md) | `/ai-playbook:pb-review` | `/strict-review` |
| 定位 | [`/pb-scan`](skills/pb-scan/SKILL.md) | `/ai-playbook:pb-scan` | `/scout` |
| 沉淀 | [`/pb-learn`](skills/pb-learn/SKILL.md) | `/ai-playbook:pb-learn` | `/distill-skill` |

仅在需要沉淀经验时使用 `/pb-learn`，确认后才写入。全局[规则](rules/global-coding-rules.md)和项目 [AGENTS.md 模板](templates/AGENTS.md.template)是可选参考。

## 可选的本地检查（Python 3 + Git，无第三方依赖）

从**业务仓库根目录**运行，`PLAYBOOK` 指向本插件源码根目录，`PLAN` 指向工作树外的契约文件：

```bash
python3 "$PLAYBOOK/scripts/check_plan.py" --save < "$PLAN" # 可选：校验并新建本地任务，不覆盖
python3 "$PLAYBOOK/scripts/check_plan.py" --task CACHE-1   # 按号读取，也可加 --resume 或 --final
python3 "$PLAYBOOK/scripts/check_plan.py" "$PLAN"           # 首次：基线一致、干净工作树
python3 "$PLAYBOOK/scripts/check_plan.py" "$PLAN" --resume  # 续作：核对祖先与文件范围
python3 "$PLAYBOOK/scripts/check_plan.py" "$PLAN" --final   # 交接：另拒绝空净变更
```

只有 `--save` 会写入本地计划，脚本不运行 `verify`。它检查 Git 可见的路径（含未忽略的新文件、改名两端），不能区分同一文件里的不同作者、检查忽略文件或证明业务正确。`scope: OK` 不是验收通过。缺脚本时按技能手动核验。

## 安装与更新

Claude Code：

```text
/plugin marketplace add Mr-wang007s/ai-playbook
/plugin install ai-playbook@ai-playbook
```

在 `/plugin` 的 Marketplaces 中可开启自动更新；手动更新使用 `claude plugin marketplace update ai-playbook && claude plugin update ai-playbook@ai-playbook`，随后 `/reload-plugins`。Cursor 如支持 Third-Party Imports，可检查导入后的命令列表。

支持 Agent Skills 的其他客户端可用 `npx skills add Mr-wang007s/ai-playbook -g` 安装、`npx skills update -g` 更新。只复制技能目录的安装方式可能不含仓库脚本。

## 维护与评测

插件仓库根目录运行 `python3 -B -m unittest discover -s tests -v`。有 Claude CLI 时另运行 `claude plugin validate .`。[CI](.github/workflows/bump-version.yml) 在 PR 和 main 上执行离线检查；main 上插件内容变化且未手动改版时自动递增 patch。测试覆盖入口、引用和 Git 范围等，不代表模型实测。

参照[评测用例与用量格式](evals/README.md)比较同一批任务。`python3 scripts/usage_report.py < usage.jsonl` 汇总每次通过验收的 GPT 和总 Token，计入失败和返工；不自动读取客户端数据。
