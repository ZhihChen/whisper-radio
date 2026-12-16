# 节目单示例（manifest）

这里展示这套系统的灵魂：**把"主持词"和"歌曲"当作同一种队列曲目交替编排**。

## 文件

- [`manifest-花粥.json`](manifest-花粥.json) — 一期完整节目：5 段主持词 + 5 首歌，取自真实运行中的节目单（无私人信息）。

## 节目单契约

```json
{
  "title": "标题",
  "segments": [
    { "type": "speech",   "text": "主持词，1~1500 字", "voice": "可选，TTS 声音" },
    { "type": "bilibili", "query": "BV 号或准确曲名" }
  ]
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `title` | string | 本期标题 |
| `segments` | array | 1~20 段，两种类型交替 |
| `type` | `speech` / `bilibili` | 主持词 / 歌曲 |
| `text` | string | `speech` 的主持词正文 |
| `query` | string | `bilibili` 的 BV 号或搜索关键词 |

## 规则

1. **严格交错**：`speech → bilibili → speech → bilibili → … → speech`。开场、串词、收尾都是主持词，不批量塞歌。
2. **主持词要有具体理由**：用此刻、此人、此歌、此记忆形成具体表达，杜绝欢迎词与逐曲报幕。
3. **歌曲是引用不是文件**：播放时按 `query` 现解析流地址，不落盘。
4. **总时长上限 90 分钟 / 单个节目导出 90MB**（见 `tools/`）。

运行方式见 [`docs/INTEGRATION.md`](../docs/INTEGRATION.md)。
