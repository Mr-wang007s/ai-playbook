# AI Playbook

只提供一个技能 [`/pb-plan`](skills/pb-plan/SKILL.md)。强模型先读真实代码，生成一份可独立评审的 `PLAN.md` 和一套从 `START.md` 开始执行的任务卡。执行端不需要安装插件或 Python，只需要 Git 和业务项目自己的工具。

## 规划、评审、交接

1. 在干净的业务仓库里，用强模型输入 `/pb-plan 修复同版本删除子项后仍读到旧缓存的问题`。Claude Code 使用 `/ai-playbook:pb-plan`。
2. 打开返回的 `.playbook/fix-cache/PLAN.md`，先看方案、取舍、影响范围和验收，再按任务索引抽查具体实现。需要改动时直接说 `/pb-plan 修订 .playbook/fix-cache/ 同时覆盖批量读取入口`。
3. 确认后，在同一工作树新开轻量模型会话，输入：**读取 `.playbook/fix-cache/START.md`，执行当前卡，遇到阻塞就停。** 不用复制讨论、JSON 或源码。

要连续执行可把“当前卡”换成“全部任务”。中断后仍用同一个入口。插件不负责切换模型、发起 API 请求、自动跑测试或提交代码。

## 生成什么

每次新建计划都生成 `.playbook/<task>/`，至少两张可独立验收的卡。只有一个实现点时，将实现和独立回归验收分卡。例如：

```text
.playbook/fix-cache/
├── PLAN.md            总方案、风险、验收与任务索引
├── START.md           执行入口和全局约束
├── progress.json      基线、当前卡和现场摘要
├── tasks/
│   ├── C01.md         实现新键及其单测
│   └── C02.md         接入读写并验证真实路径
├── contracts/         仅长且复用的契约才单独生成
└── receipts/          执行者写入逐卡证据，初始为空
```

[总方案模板](skills/pb-plan/templates/plan.md)用于回答“为什么这样改、影响谁、怎么验收”，索引直接从任务卡生成。每卡只承担一个可观察结果，分开写前置事实、读写位置、已定方案、步骤、验收和停止条件。短契约直接放进对应卡；超过 240 个字符且被多卡引用的契约才单独保存。执行者不需要加载总方案或所有历史卡。

## 如何续跑和审查

- 执行者只读入口、进度、当前卡和它明确引用的契约。先写收据，再更新进度；只有 PASS 才前进。必要验证未获授权时记录 NOT_RUN 并停止。项目测试时机和用户授权始终优先。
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

该检查不写进度、不运行卡内命令，也不能判断技术方案是否正确。旧词检查只覆盖 START.md、未完成卡及其引用的契约，不要求改写已完成的历史记录。

旧版的执行、审查、定位和沉淀命令不再注册。旧版 `plan.json` 仍可按文件交接，[check_plan.py](scripts/check_plan.py) 保留旧格式的保存和校验，不用于新执行包。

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
