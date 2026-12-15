---
name: pb-code
description: 写代码｜执行计划或直接做小改动，定向验证，按结果给出下一步。
argument-hint: "<任务号、计划文件、JSON 或简单需求> [续作或返工要求]"
disable-model-invocation: true
---

# 执行：只读必要上下文，只改授权范围

1. 首参为任务号（如 `CACHE-1`，匹配 `[A-Z][A-Z0-9]{0,15}-[0-9]{1,8}`）：在仓库根用 `git rev-parse --git-path ai-playbook/<ID>` 定位目录，读 `plan.json` 和已有 `report.md`。缺计划、编号不符则 BLOCKED，不猜最新任务。也接受显式文件、JSON 或旧 Markdown。简单需求就地明确目标、文件、验收点与 HEAD，不另写计划。
2. 读项目规则和 `git status --short -uall`。首次要求工作树干净且 HEAD 等于 base。续作或返工须确认 base 是祖先、实际 diff 与报告一致，仅处理未完成项。已有不明改动不清理、不覆盖；缺证据先问。用 `python3 <插件根>/scripts/check_plan.py --task <ID>`（续作加 `--resume`，外部 JSON 则用路径替代 `--task <ID>`），无脚本或非文件输入手动核对。
3. 按 changes 顺序定位符号，读必要类型、调用点和相邻测试。可修复局部导入、类型、Lint、测试构造和仅行号漂移；不可改变需求、放宽断言、绕过检查或自行扩大 scope。补丁先 `git apply --check`，失败不强套。
4. 按项目要求运行定向验证。先核实 verify 命令适用于当前项目且获授权，不盲跑计划里的命令。每个问题最多两轮局部修复并复测。越界、契约冲突、基线不明、需要外部决策或重试耗尽立即停止。保留现场，不自行提交或推送。
5. 交接前对照 base 核查已提交、暂存、未暂存及未跟踪文件；有脚本可加 `--final`。逐项给实际证据，未运行记 `NOT_RUN`，失败或证据不足不得报通过。风险以实际 diff 为准，不能只看 risk 字段。

按下面格式写短报告，不贴成功日志或重复计划：

```text
task | base、当前 HEAD、工作树是否有变更 | VERIFIED / REVIEW_REQUIRED / BLOCKED
变更路径；AC编号=结果+证据；验证命令=退出码或 NOT_RUN+原因
```

任务号模式核对身份和基线后将报告存同目录 `report.md`（仅更新已确认属于本任务的报告）。聊天只回结果、必要证据和下一步，沿用客户端前缀。无本地交接时直接回短报告，下一步附原计划和报告。

- 验收齐全且低风险：VERIFIED，结束。
- 验收齐全但有公共 API、迁移、并发、缓存、计费、偏差或 risk 非空：REVIEW_REQUIRED → `/pb-review <ID>`。
- 其他：BLOCKED，列失败位置、尝试、未完成项和待决问题。环境问题解决后 `/pb-code <ID> 续作`；决策问题 `/pb-plan <ID> <问题>`。未保存任务不输出虚构 ID。
