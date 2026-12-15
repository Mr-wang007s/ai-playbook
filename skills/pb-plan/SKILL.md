---
name: pb-plan
description: 强模型规划｜生成供人评审的技术总方案和轻量模型可续跑的执行包，或联动修订已有计划。只规划，不改业务代码。
argument-hint: "<需求或已有方案> | 修订 <计划路径> <变更或阻塞>"
disable-model-invocation: true
---

# 强模型计划，弱模型执行，节省 token

只规划，不实施。更新已有包先看末节。新任务在业务仓库根核实用户范围、项目规则、完整 HEAD 和工作树；已有变更先提示隔离，不清理或提交。沿入口定位关键符号、真实消费方、相邻测试和验证命令。关键产品选择不明先问。

## 一份输入，两个入口

- `PLAN.md` 给人评审。独立讲清现状、范围与非目标、选型及取舍、模块与数据流、接口、风险、验收。实施顺序由卡片生成。按任务规模写，不贴完整补丁。
- `START.md` 给无对话历史的执行者。全局约束放入口，逐卡协议放 WORKER.md。每卡一个可观察结果，明确事实、决定、精确文件、步骤、反例与停止条件。不写“参考前文”“自行设计”或全局替换说明。
- 按[拆解规则](references/decomposition.md)串行拆至少两卡；只有一个实现点时另设真实入口或回归只读卡。按[质量清单](references/task-quality.md)核对总方案与每卡；服从项目测试时机，不取消必需验收。

## 只写一次

从业务仓库根执行 `python3 "<本技能目录>/scripts/pack.py"`（用此 SKILL.md 的真实所在目录）。按[输入示例](references/examples.md)将纯 JSON 一次传给标准输入，避免 shell 插值，不在业务目录写中间文件。脚本只生成文件，不运行验证。

- `task` 短英文名，`base` 完整 SHA，`goal` 一句话，`overview` 按示例填全，`cards` 顺序数组。可选 `rules` 全局约束数组，`contracts` 具名共享文本字典。
- 规划执行单元 `units`：默认每卡独立，仅合并共享大量源码和契约的连续写入卡，每组最多三卡。只读验收单列。每单元一个新上下文，不能依赖上单元的对话。
- 卡字段按示例填写。只读卡 `scope:[]`。`verify` 只列本卡必须运行的单行命令；项目要求延后测试时，写入卡用 `verify:[]` 并写明静态取证方法，另设获准后执行的只读验收卡，不遗漏必验。临时构建产物放在忽略路径或仓库外。

默认 `.playbook/<task>/`；也可 `--out-dir <仓库外目录>`。重名不覆盖，校验失败先解决。成功返回目标、卡数、PLAN.md 评审链接，提示确认后在轻量模型新会话输入 `/pb-code "<START.md 路径>"`。不启动执行。

缺脚本时按[总方案](templates/plan.md)、[入口](templates/start.md)、[执行协议](templates/worker.md)和[任务卡](templates/task.md)模板生成 PLAN.md、START.md、WORKER.md、units.json、tasks/C01.md 起的连续卡、空 receipts/、snapshots/ 和 progress.json（protocol=2、task、base、head=base、current=C01、status=PENDING、attempts=0、lastPassed/blocker/snapshot 均为 null）。末卡下一步为 null。只读时说明无法保存，不虚构路径。

## 修订

先读[修订流程](references/revision.md)。区分局部阻塞和范围变更，核对现场与授权。同步总方案、契约和所有受影响的未完成卡，禁止在 START.md 用覆盖条款保留旧指令。保留基线、进度和历史证据，不重生成整包。
