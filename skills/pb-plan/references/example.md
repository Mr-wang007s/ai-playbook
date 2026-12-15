# 一次交接示例

示例来自虚构的业务仓库。交付时用真实 SHA、符号和命令替换示例；写 `.json` 时不含代码围栏。本地保存后只需 `/pb-code CACHE-1`；不能共享本地目录时传 JSON。

```json
{
  "task": "CACHE-1",
  "base": "0123456789abcdef0123456789abcdef01234567",
  "level": "L2",
  "goal": "同版本删除子项后缓存不得命中旧值",
  "scope": ["src/key.ts", "test/key.test.ts"],
  "changes": ["buildKey 保留 version，加入排序后的有效子项 ID 副本；不改公共签名", "补同版本删除和乱序反例"],
  "acceptance": {
    "AC1": "版本不变，删除唯一子项后 key 改变",
    "AC2": "仅重排时 key 不变，输入数组不被修改"
  },
  "verify": ["pnpm exec vitest run test/key.test.ts"],
  "risk": ["缓存键语义变化"]
}
```

局部返工示例（不是第二份契约）：`{"task":"CACHE-1","changes":["保留重复 ID，仅排序副本，不去重","补重复 ID 回归用例"]}`。经确认后整体替换同名字段，保留原基线；重新核验受影响的验收项。
