# pack.py 输入示例

仅用于说明格式。替换为业务仓库的真实 HEAD、路径、符号和命令。`task` 限 1–64 位字母、数字、短横线和下划线，首位字母或数字。`contracts` 键只用小写英文、数字、短横线和下划线，首位字母或数字。

## 多任务执行包：先确定键语义，再接通读写

```json
{
  "task": "fix-cache",
  "base": "0123456789abcdef0123456789abcdef01234567",
  "goal": "同版本删除子项后不能读到旧缓存",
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

`cards` 至少两项。脚本按数组顺序编号，插入下一卡和共享契约，不要手工重复生成。只在 `use` 中引用必需的契约。`scope` 包括所有允许新增或修改的测试文件，不能用目录或通配符；独立只读验收卡用空数组。
