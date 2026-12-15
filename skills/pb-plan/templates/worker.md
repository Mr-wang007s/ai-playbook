# 单元执行者

先读 START.md 的全局约束。只在授权的同一工作树执行派发清单，逐卡取用，不能递归调度、跨单元、重规划、擅自提交、推送或调用外部服务。仓库规则和用户授权优先，执行授权不等于测试授权。

## 每卡开始
1. 读 `progress.json`，核对 task、base、head、HEAD、current、lastPassed 及现场。首次须工作树干净。每卡开始前用调度者提供的 `python3 "<脚本>" "<包目录>"` 复核快照与剩余清单。仅 READY 或经核实已解除阻塞且获授权的原 BLOCKED 首卡可继续。只读当前卡、指定契约和锚点源码，核对前置事实与卡尾 next。
2. 若已有本卡 PASS 收据，禁止重做。仅在确认无在途执行者、逐项证据、HEAD、现场和 next 均吻合后手动补进度。其他 RUNNING、状态冲突、文件漂移或归属不明都停下确认，不能覆盖。FAIL 交回规划者。
3. 正常取卡后先写 RUNNING。按卡内精确路径实施，对照本卡前后实际变化核查范围；只读卡无业务改动，写入卡无有效变化先停查。按权限逐 AC 验收。失败只局部修复，累计最多两轮，每轮更新 attempts。禁止删测试或放宽断言。

## 每卡交接
1. 先保存现场快照，再写 `receipts/<current>.json`，最后更新 `progress.json`。收据字段：card、status、head、changed（本卡路径数组）、proof（以 AC 编号为键、短证据字符串为值的对象）、verify（命令和退出码或人工证据、NOT_RUN 原因）、snapshot、blocker、next。不能覆盖 PASS 收据。
2. 仅全部必需验收通过才写 PASS，next 为卡尾编号或 null；进度 lastPassed 更新为本卡，current=next，状态 PENDING（末卡 PASS），重置 attempts=0、blocker=null。仅当下一卡仍在派发清单中才继续。
3. 缺授权或必要验证未运行记 NOT_RUN / BLOCKED，修复耗尽记 FAIL；next 和 current 保留本卡，保留 lastPassed、attempts，写清 blocker，立即结束。两种结果均同步 head 和 snapshot。

## 快照
业务仓库根执行 `python3 "<脚本>" "<包目录>" --save-snapshot C01`（替换为当前卡），将输出的 snapshot 值原样写入收据和进度。无须把文件清单返回对话。

仅回卡号、结果、下一卡和阻塞原因，限 150 字；不贴源码、日志或逐项证据。
