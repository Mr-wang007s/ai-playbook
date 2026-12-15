---
name: pb-plan
description: 强模型规划｜固定生成轻量模型可逐卡执行、验收和续跑的本地多任务执行包，或修订阻塞卡。只规划，不改业务代码。
argument-hint: "<需求或已有方案> | 修订 <计划路径> <阻塞问题>"
disable-model-invocation: true
---

# 强模型计划，弱模型执行，节省 token

输出给不了解对话的新会话，不实施计划。收到“修订”先看末节。新任务在业务仓库根核实用户范围、项目规则、完整 HEAD 和工作树状态；已有变更先提示隔离，不清理或提交。沿入口找到决定方案的符号、真实消费方、相邻测试和验证命令，不重复全仓扫描。关键产品选择不明先问。

## 每次新建都生成多任务执行包

- 至少两张可独立验收的卡，按依赖串行。只有一个实现点时，另设一张只读卡验证真实入口或回归边界，不用空步骤凑数。明确接口、数据流、边界和反例；仅对易错算法或状态转换给短伪代码。不输出完整补丁。拆分准则见[任务拆解](references/decomposition.md)。
- 分清已存在的事实、本卡要实现的决策和可观察结果。禁止“参考前文”“自行设计”。按[质量清单](references/task-quality.md)自查一次；验证服从项目测试时机，不能擅自取消必需验收。

## 只写一次

从业务仓库根执行 `python3 "<本技能目录>/scripts/pack.py"`（用此 SKILL.md 的真实所在目录）。按[输入示例](references/examples.md)将纯 JSON 一次传给标准输入，避免 shell 插值，不在业务目录写中间文件。脚本只生成文件，不运行验证。

- `task` 用短英文名如 `fix-cache`，`base` 完整 SHA，`goal` 一句话，`cards` 为顺序数组。可选 `rules` 全局约束数组，`contracts` 具名共享文本字典。
- 每卡 `goal`、`before`、`stop` 为字符串；`read`、`scope`、`decisions`、`steps`、`verify` 为字符串数组；`acceptance` 是 AC1、AC2…到具体断言的对象；可选 `use` 列契约名。只读卡 `scope:[]`，无命令时 `verify:[]` 并写明人工取证方法。

默认保存到 `.playbook/<task>/`；不适合时用 `--out-dir <仓库外目录>`。重名不覆盖，校验失败先解决。成功只回目标、卡数和指向 START.md 的新会话提示，不再贴计划。执行端不需要插件。

缺脚本时按[入口](templates/start.md)和[任务卡](templates/task.md)模板在新目录生成 START.md、tasks/C01.md 起的连续卡、空 receipts/ 和 progress.json（task、base、head=base、current=C01、status=PENDING、attempts=0、lastPassed/blocker/snapshot 均为 null）。末卡下一步为 null。只读模式说明无法保存，保留同一多任务结构，不虚构路径或降级为单篇方案。

## 修订

只读 START.md、progress.json、当前卡、相关收据与契约，核对现场。仅修订受阻的未完成项；改变授权范围、共享契约或已完成结果须先确认。保留基线、编号、历史证据和进度，不重生成整包、不标通过。给出从原入口继续的提示。
