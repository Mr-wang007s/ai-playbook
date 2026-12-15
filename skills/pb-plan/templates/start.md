# $task · $goal

总方案见 $review。仅评审时不改文件或进度；用户明确授权实施后才执行以下流程。基线 `$base`。

## 全局约束
遵守用户授权和仓库规则。当前卡必须可直接执行，不从总方案或其他卡推导写权限。若路径、契约或验收互相矛盾，停下交给规划者修订，不自行替换或选边。
$rules

## 取卡
1. 读同目录 `progress.json`，核对 task、base、HEAD 和 `git status --short -uall`。首次须基线一致且工作树干净。`current` 为 null 且状态为 PASS 即结束。
2. 只取 `tasks/<current>.md` 和本卡必读契约，不必读总方案或所有历史卡。核对编号与上次交接。若本卡已存在 PASS 收据，优先用该收据核对 HEAD、snapshot、逐项证据及下一卡；一致才补写进度，不重复实施。
3. 其他续作核对进度里的 head 和 snapshot。若现场漂移、进度矛盾或归属不明，停下确认，不覆盖。FAIL 或 BLOCKED 时先确认问题已解决。前置事实不符即阻塞，不自行改方案。

snapshot 记录 `git diff --cached --binary` 和 `git diff --binary` 分别经 `git hash-object --stdin` 的摘要，以及未跟踪路径与各自 `git hash-object -- <路径>` 的结果。工作树干净记 null。

## 实施与交接
1. 写状态 RUNNING。按锚点读必要源码，依次实施，不重规划、不越界、不擅自提交、推送或调用外部服务。对照本卡前后的实际变化核查范围；只读卡无业务改动，写入卡无有效变化先停查。
2. 按权限对照每项 AC 验证。失败只局部修复，累计最多两轮，每轮更新 attempts。禁删测试、放宽断言。缺授权或必要验证未运行记 NOT_RUN，状态 BLOCKED；耗尽修复次数记 FAIL。
3. 先保存 `receipts/<current>.json`，再更新进度。收据记录 card、status、head、changed、proof（逐 AC 的真实短证据）、verify（命令及退出码或 NOT_RUN 原因）、snapshot、blocker、next（未通过填本卡）。只写本卡，不能覆盖已通过的收据。
4. 仅全部验收通过才 PASS：lastPassed 设本卡，current 设卡尾指定编号，状态 PENDING；末卡 current=null，状态 PASS。重置 attempts 和 blocker。否则 current 不变，记录失败原因和待决问题并停。两种情况均更新 head、snapshot。只在用户授权的卡段内继续，默认一张。

只回编号、结果、短证据和下一步。不要复述计划或粘贴完整日志。
