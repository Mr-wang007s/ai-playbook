# pack.py 输入示例

仅用于说明格式。替换为业务仓库的真实 HEAD、路径、符号和命令。`task` 限 1–64 位字母、数字、短横线和下划线，首位字母或数字。`contracts` 键只用小写英文、数字、短横线和下划线，首位字母或数字。

`overview` 是给评审者的技术方案，不是任务卡拼接。`context` 是非空字符串，其余七项均为非空字符串数组。复杂功能按实际模块补充状态转换、目录迁移、兼容边界、外部依赖和分阶段联调，不堆砌无关章节。总方案不应要求读者再打开任务卡才能理解关键决定。执行者需要的约束必须同时落到卡或契约，不能只写在总方案中。

## 多任务执行包：先确定键语义，再接通读写

```json
{
  "task": "fix-cache",
  "base": "0123456789abcdef0123456789abcdef01234567",
  "goal": "同版本删除子项后不能读到旧缓存",
  "overview": {
    "context": "src/store.ts 的 loadItems、saveItems 只按版本生成键。删除子项不改变版本，读路径因而返回删除前的集合。",
    "scope": ["仅修正子项缓存的键生成和读写接入，顺序不同但内容相同仍须命中。"],
    "non_goals": ["不迁移历史缓存，不改变其他使用 buildKey 的业务。"],
    "decisions": ["使用带命名空间的版本与 ID 列表组合键。只在删除时清缓存会漏掉其他写入路径，简单拼接则可能碰撞。"],
    "flow": ["写入：saveItems 取有效 ID → buildItemKey 复制并排序 → 序列化后写入。", "读取：loadItems 用相同规则查找；缺失走原 miss 路径，不回退旧键。"],
    "interfaces": ["src/key.ts 新增 buildItemKey(version, ids)，保留重复 ID；store 的公开签名不变。"],
    "risks": ["新键上线会短暂降低命中率。若调用方拿不到完整 ID，停止接入并确认数据来源，不能使用部分 ID。"],
    "validation": ["同一版本先写 [a,b]，再读 [a] 必须 miss，读 [b,a] 必须命中。", "验证空列表、重复值和含分隔符的 ID 不碰撞，调用方输入不变。"]
  },
  "rules": ["保留其他调用方的旧键函数，不清空已有存储"],
  "contracts": {
    "item-key": "目标接口：src/key.ts 导出 buildItemKey(version: string, ids: readonly string[]): string；顺序无关，保留重复 ID。"
  },
  "cards": [
    {
      "goal": "新增无歧义的子项键",
      "before": "src/key.ts 只有按 version 生成旧键的 buildKey。",
      "read": ["src/key.ts:buildKey", "test/key.test.ts:buildKey"],
      "scope": ["src/key.ts", "test/key.test.ts"],
      "use": ["item-key"],
      "decisions": ["新键为 'items:v2:' + JSON.stringify([version, [...ids].sort()])"],
      "steps": ["新增 buildItemKey，保留 buildKey", "补空列表、重复值与分隔符回归"],
      "acceptance": {
        "AC1": "同版本 ['a','b'] 与 ['b','a'] 同键且调用后原数组不变",
        "AC2": "['a','b']、['a,b']、['a','a','b']、[] 四键互异"
      },
      "verify": ["pnpm exec vitest run test/key.test.ts"],
      "stop": "已有其他写入方占用 items:v2: 前缀时停止"
    },
    {
      "goal": "读写接入同一把键并验证实际缓存路径",
      "before": "C01 已验收 buildItemKey。loadItems 和 saveItems 仍使用旧键。",
      "read": ["src/key.ts:buildItemKey", "src/store.ts:loadItems/saveItems", "test/store.test.ts:roundtrip"],
      "scope": ["src/store.ts", "test/store.test.ts"],
      "use": ["item-key"],
      "decisions": ["读写均传当前有效子项 ID，不回退到旧键，公开签名不变"],
      "steps": ["替换读写两处键生成调用", "通过 saveItems 写入再调用 loadItems，使用真实键函数"],
      "acceptance": {
        "AC1": "v1 先写 [a,b]，再按 [a] 读为 miss，即使旧版键有值也不返回",
        "AC2": "同一存储按 [b,a] 读取仍为 hit"
      },
      "verify": ["pnpm exec vitest run test/key.test.ts test/store.test.ts"],
      "stop": "任一入口拿不到完整有效 ID 或必须修改公开签名时停止"
    }
  ]
}
```

`cards` 至少两项。脚本按数组顺序编号，从每卡单行 `goal` 生成总方案索引，插入下一卡和共享契约，不要手工重复生成。只在 `use` 中引用必需的契约。卡片 `scope` 是精确文件路径（含测试），不是 `overview.scope` 的产品范围；不能用目录、通配符、花括号展开或附带注释。独立只读验收卡用空数组。

`verify` 是本卡的必验清单，不是建议命令列表。每条命令占一行，按执行顺序填写。上例假设允许逐卡运行测试；若项目只允许在交付前统一验证，则前两卡改用 `verify:[]`，把静态证据（符号、输入输出、测试断言位置）写入 AC，另加只读卡汇总必验命令。没有授权时停在验收卡，不能把静态通过当成实测。跨单元的动态产物须在生产卡明确要交接的字段，在紧接的消费卡明确核对方式。

可选顶层 `units` 原样保存为 `units.json`，省略时每卡一个单元。例如四张卡中第二、三张共享大量实现上下文，可传 `"units": [["C01"], ["C02", "C03"], ["C04"]]`。每组 1–3 卡，展平后必须与卡链完全相同，不允许遗漏、重复或乱序；只读卡必须独立。`progress.json.current` 唯一决定下次从哪张卡开始，不另存容易失同步的单元指针。
