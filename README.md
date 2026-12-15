# AI Playbook

用强模型 [`/pb-plan`](skills/pb-plan/SKILL.md) 生成可评审的技术方案，再在轻量模型新会话用 [`/pb-code`](skills/pb-code/SKILL.md) 执行。每个执行单元分配一个全新本地子 Agent，共享工作树、串行交接。主对话只调度，不搬运源码、长日志或历史对话。

## 规划、评审、交接

1. 在干净的业务仓库里，用强模型输入 `/pb-plan 修复同版本删除子项后仍读到旧缓存的问题`。Claude Code 使用 `/ai-playbook:pb-plan`。
2. 打开返回的 `.playbook/fix-cache/PLAN.md`，先看方案、取舍、影响范围和验收，再按任务索引抽查具体实现。需要改动时直接说 `/pb-plan 修订 .playbook/fix-cache/ 同时覆盖批量读取入口`。
3. 确认后，在同一工作树新开轻量模型会话，输入 **`/pb-code .playbook/fix-cache/`**。Claude Code 使用 `/ai-playbook:pb-code .playbook/fix-cache/`。自动执行所有剩余单元，遇阻即停。

## 执行与恢复

`/pb-code` 只接收执行包目录或 `START.md` 路径。每个单元结束后核对从首卡至当前的 PASS 收据、下一卡、HEAD 和工作树快照，一致才启动下一个子 Agent。

例如 `units.json` 为 `[["C01","C02"],["C03"]]`：第一个子 Agent 在同一上下文完成两张相关实现卡，逐卡交接；第二个子 Agent 独立验收 C03。若 C02 缺权限，立即停止，不启动 C03。解除阻塞后只派发 C02，不重做 C01。全部通过后再次调用直接返回 PASS。

阻塞解除后，再次输入同一条命令。确认原问题已解决且授权齐全后，从未完成的卡继续。重复调用不会自动授权测试、提交或推送，也不会接管 RUNNING 或重试 FAIL。

需要 Python 3、Git 和支持独立上下文、同一工作树写入的本地子 Agent 的客户端。缺少条件时停止。不要并行启动多个调度者。模型由客户端选择；独立上下文限制主会话增长，不保证总 Token 减少。

## 生成什么

每次新建计划都生成 `.playbook/<task>/`，至少两张可独立验收的卡。只有一个实现点时，将实现和独立回归验收分卡。例如：

```text
.playbook/fix-cache/
├── PLAN.md            总方案、风险、验收与任务索引
├── START.md           执行入口和全局约束
├── WORKER.md          单元内逐卡实施和交接协议
├── units.json         有序分组，例如 [["C01"], ["C02"]]
├── progress.json      基线、当前卡和快照引用
├── snapshots/         现场快照，初始为空
├── tasks/
│   ├── C01.md         实现新键及其单测
│   └── C02.md         接入读写并验证真实路径
├── contracts/         仅长且复用的契约才单独生成
└── receipts/          执行者写入逐卡证据，初始为空
```

[总方案模板](skills/pb-plan/templates/plan.md)用于回答“为什么这样改、影响谁、怎么验收”，索引直接从任务卡生成。每卡只承担一个可观察结果，分开写前置事实、读写位置、已定方案、步骤、验收和停止条件。短契约直接放进对应卡；超过 240 个字符且被多卡引用的契约才单独保存。执行者不需要加载总方案或所有历史卡。

卡是验收边界，单元是上下文边界。默认每卡独立；强模型可把高度共享源码与契约的连续写入卡合为一组，最多三张。只读验收独立。每卡仍有独立写入范围、收据和进度。只有 `progress.json.current` 决定恢复位置，按卡尾 next 衔接，不按文件名排序。旧执行包没有单元和 WORKER 时按原协议逐卡派发，保留内联快照，无需重新规划。

## 如何审查

- 新包由脚本领取当前卡、比较前后文件指纹、生成收据和推进进度。写入卡无实际变化、修改卡外文件、只读卡产生改动、缺少 AC 证据或必验命令未全部报零退出码，都不能通过。只检查 Git 可见的最终差异，不追踪临时或忽略文件；不要暂存改动。验收未获授权时记录 NOT_RUN 和 BLOCKED。
- 子 Agent 只需提供验收证据和结果。若下一卡需要运行时才知道的事实（如实际构建标识），可附最多 240 字的交接信息，由下一卡领取时取回。设计决定仍写在卡片或契约中。
- 环境恢复后从原入口继续。设计冲突时交给强模型：`/pb-plan 修订 .playbook/fix-cache/ C02 的调用方没有完整 ID`。按[修订流程](skills/pb-plan/references/revision.md)同步总方案、契约、所有受影响的未完成卡和最终验收。不能只在入口写“以下规则覆盖原卡”。保留基线、进度和历史收据。
- 文件是协作约定，不是强制隔离，也不能证明模型自报真实。涉及公共接口、缓存、并发或数据迁移等风险时，另开独立会话或使用 IDE 审查：`对照执行包验收标准和基线到当前的实际改动，核对测试覆盖与遗漏，给出卡号和具体证据。`

## 规划端细节

技能自带 [pack.py](skills/pb-plan/scripts/pack.py)，用 Python 3 标准库和 Git 将[结构化输入](skills/pb-plan/references/examples.md)渲染为文件。只把验证命令作为文本。需要手动生成时，在业务仓库根执行，输入放在仓库外：

```bash
python3 "$PLAYBOOK/skills/pb-plan/scripts/pack.py" < /path/to/plan.json
```

`PLAYBOOK` 是插件仓库根目录。新建输入必须包含 `overview`，旧输入按示例补齐；已生成的执行包仍可使用原入口，修订时再补总方案。脚本检查 HEAD、工作树、卡片格式和契约引用，不覆盖同名任务。新建 `.playbook/` 时在其内部放置 `.gitignore`，不修改业务项目的忽略规则。客户端无法访问忽略文件时可加 `--out-dir /path/outside/repo`。计划可能包含项目细节，按源码同等要求保管。

修订后可只读核对索引、下一卡、进度衔接、路径格式和契约链接。例如模块迁移后，用可重复的 `--retired` 搜索仍在使用的旧指令：

```bash
python3 "$PLAYBOOK/skills/pb-plan/scripts/pack.py" --check .playbook/fix-cache --retired 'src/old-cache/'
```

该检查不写进度、不运行卡内命令，也不能判断技术方案是否正确。旧词检查只覆盖 START.md、WORKER.md、未完成卡及其引用的契约，不要求改写已完成的历史记录。

[`dispatch.py`](skills/pb-code/scripts/dispatch.py) 的调度查询只读。新包（`protocol: 2`）的领取与交接由执行者按 WORKER.md 调用脚本完成。脚本不启动模型、不运行卡内命令，退出码和验收证据来自执行者。收据、进度分别原子替换；若两次写入间中断，先确认原执行者已退出，核对收据、快照与卡尾再修复进度，不能直接重跑。已有包按包内旧协议继续，不自动迁移。早期单文件 `plan.json` 仍用 [check_plan.py](scripts/check_plan.py) 保存和校验。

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
