# 架构说明

## 全景图

```
┌──────────────────────── 交付层 ────────────────────────┐
│  浏览器 Web 电台        飞书语音(可选)     整期 MP3 导出    │
│  (frontend/)           (channels/)       (music show --export)│
└───────────────┬────────────────────────────────────────┘
                │ 轮询 /api/music · 流 /api/music/stream
┌───────────────▼────────────────────────────────────────┐
│  应用层 · backend/app.py (FastAPI)                        │
│  状态API | TTS | 音频流代理(403刷新) | MV流 | 图片输入校验 │
└───────┬───────────────────────────┬─────────────────────┘
        │                           │
┌───────▼──────────┐      ┌─────────▼──────────────────┐
│ 领域层            │      │ 能力层                       │
│ radio_state 状态机│      │ Agent+模型(agent/)          │
│ manifest 契约     │      │ TTS(edge/豆包)  vision       │
│ persona + memory  │      │ CLI(tools/music_radio.py)    │
└──────────────────┘      └─────────┬──────────────────┘
                                    │ /search  /resolve
                          ┌─────────▼──────────────────┐
                          │ 服务层 · provider (窄接口)   │
                          │ B站搜索 + 流地址解析          │
                          └────────────────────────────┘
```

## 三条让体验"活起来"的设计（实测结论）

### 1. 音频是唯一的节目时钟

`frontend/radio.js` 里，进度以 `audio.currentTime` 为准；后端只负责同步"节目结构"（segment 列表与 revision）。MV 画面若有，被强制静音跟随音频进度。**所以视频流解析失效时，音乐照常播放**——这是"API 过期了还能听歌"的根本原因，也是整套架构最反直觉、最值得在答辩时讲的一点。

### 2. 流地址按请求现解析 + 短缓存 + 403 自动刷新

B站流 URL 是短时效的。`backend/app.py` 的 `_resolve_stream()` 带 120 秒缓存，遇 403/410 用 `refresh=True` 重解析；provider 的 `/resolve` 内部再重试 4 次并校验域名白名单。这一层是对抗"外部依赖过期"的缓冲。

### 3. 状态用文件锁 + 原子替换 + 乐观锁

`tools/radio_state.py` 用 `fcntl.flock` 排他锁，写临时文件后 `fsync + replace` 原子落盘；队列编辑带 revision 冲突检测。CLI 和 Web API 两个独立进程改同一份状态不打架。

## 数据流：一次"点歌 → 播放"

1. 用户说"今晚有点累，来点温柔的" → Agent（system prompt = `persona/`，上下文含 `memory/`）。
2. Agent 读偏好/锚点/最近日记，调 `music_search` 核对候选曲目。
3. Agent 写节目单（开场 speech → 歌 → 串词 → 歌 → 收尾），调 `music_show`。
4. CLI 经 `radio_state.transaction()` 加文件锁写入 `state.json`，revision +1。
5. 前端 2.5s 轮询 `GET /api/music` 感知新节目，按 segment 顺序播放。
6. 播到歌曲段 → `/api/music/prepare` 预解析 → `/api/music/stream` 代理音频流。
7. 听完 → 写 `memory/events/`（事实）+ 听歌日记（意义）+ 更新锚点（召回）。

## 为什么做成"能力"而不是"App"

叙事 Step 7 的产品判断：网页不是重点，功能才是。所以核心被设计成 Agent 可调用的能力（工具契约 + 人格 + 记忆），Web 只是其中一个交付通道。App 会消亡，但"记得你、会讲故事"的能力不会。
