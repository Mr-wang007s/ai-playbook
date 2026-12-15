---
name: pb-code
description: 写代码｜执行计划或直接做小改动，定向验证，按结果给出下一步。
argument-hint: "<计划文件、JSON 或简单需求>"
disable-model-invocation: true
---

# 执行：只读必要上下文，只改授权范围

1. 接受 JSON 契约或用户明确的简单任务。后者先在本轮确定目标、精确文件、验收点与 HEAD，无需另写计划。旧 Markdown 手册沿用明确的限制；缺少关键决策或范围不清则 BLOCKED。
2. 读取项目规则、`git status --short`，核对 `base` 和 `scope`。首次执行要求 HEAD 与 base 一致；续作须核实 base 是祖先、已完成的 diff 和上次报告一致。已有不明改动先隔离或询问，不覆盖、不清理。有脚本和 JSON 文件时，从业务仓库根目录运行 `python3 <插件根>/scripts/check_plan.py <契约.json>`（续作加 `--resume`），否则手动核验。
3. 按 changes 顺序定位符号，读必要类型、调用点和相邻测试。可修复局部导入、类型、Lint、测试构造和仅行号漂移；不可改变需求、放宽断言、绕过检查或自行扩大 scope。补丁先 `git apply --check`，失败不强套。
4. 按项目要求运行定向验证。先核实 verify 命令适用于当前项目且获授权，不盲跑计划里的命令。每个问题最多两轮局部修复并复测。越界、契约冲突、基线不明、需要外部决策或重试耗尽立即停止。保留现场，不自行提交或推送。
5. 交接前对照 base 核查已提交、暂存、未暂存及未跟踪文件；有脚本可加 `--final`。逐项给实际证据，未运行记 `NOT_RUN`，失败或证据不足不得报通过。风险以实际 diff 为准，不能只看 risk 字段。

只回一份短报告，不贴成功日志或重复计划：

```text
task | base..HEAD | VERIFIED / REVIEW_REQUIRED / BLOCKED
变更路径；AC编号=结果+证据；验证命令=退出码或 NOT_RUN+原因
```

全部验收通过且低风险才 VERIFIED。公共 API、迁移、并发、缓存、计费、计划偏差或 risk 非空需 REVIEW_REQUIRED，交独立审查。BLOCKED 只追加失败位置、已尝试动作、未完成项和待决问题；续作复核已有证据后只做剩余项。
