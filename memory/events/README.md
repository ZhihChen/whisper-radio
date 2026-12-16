# events

这里保存电台运行的原始事实事件，按天写 JSONL：`YYYY-MM-DD.jsonl`。

事件用于未来还原事实，不替代听歌日记。事实进 `events/`，意义进日记，未来召回进锚点。

## 事件类型

推荐事件类型（可按需扩展）：

- `user_intent` — 用户意图
- `memory_wakeup` — 记忆唤醒
- `curation_brief` — 策展简报
- `bili_search` — 曲源搜索
- `track_selected` — 选曲
- `host_line` — 主持词
- `playback_queued` — 入队
- `user_feedback` — 用户反馈
- `memory_consolidation` — 记忆巩固
- `failure` — 失败事件

## 单条格式示例

```json
{"type": "track_selected", "at": "2026-10-10T15:22:08+08:00", "bvid": "BV1h9pu6qEuJ", "title": "知我", "reason": "IP 专辑片尾曲，用户认可的那一首"}
```

> 脱敏说明：真实事件文件不入库，此处仅展示结构。
