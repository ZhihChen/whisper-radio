# 接入指南（导师接 API 看这里）

所有"会过期的外部依赖"都被隔离在少数几个点。改这些点不用动状态机、人格和前端。

## 1. 接你自己的模型（Agent 大脑）

`agent/adapter.py` 是**已实现的默认大脑**：OpenAI 兼容 function-calling 循环，自动读人格+记忆、加载 `tools-spec.json` 的 7 个工具、执行 tool_calls 并回灌。无需写任何代码，只需在 `.env` 配三项：

```bash
ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
ARK_API_KEY=你的key
ARK_MODEL=deepseek-v4.1-flash
python -m agent.adapter "今晚有点累，来点温柔的"
```

要接 LangGraph / OpenAI Agents SDK 等框架时，可直接复用 `adapter.py` 的 `load_tools()`（工具定义）和 `execute_tool()`（CLI 执行）两个函数，替换掉循环部分即可。

原型实测用的是火山方舟 Ark（`ark.cn-beijing.volces.com`），模型 `deepseek-v4.1-flash`（支持文本+图片）。也可用任意支持 function calling 的模型。

## 2. 换曲源

`provider/music_provider.py` 暴露两个契约：

- `GET /search?query=&count=` → `{items:[{bvid,title,artist,duration,sourceUrl}]}`
- `GET /resolve?bvid=` → `{url, headers, sourceUrl}`

换音乐源时实现这两个端点即可，返回结构保持一致，上层不用改。若继续用 B站，安装 `bili` / `bili-stream-url` 并把路径写进 `.env`。

## 3. 换语音（TTS）

默认 Edge TTS（免费）。要换豆包或其他：

- 在 `tools/music_radio.py` 的 `external_tts(text, voice)` 里实现你的服务，返回生成的音频文件名；
- `.env` 设 `MUSIC_RADIO_TTS=your_engine`。

角色卡里 `speech_engine` / `voice` 的原型实测值：豆包 `doubao`，音色 `zh_female_xiaohe_uranus_bigtts`；Edge 用 `zh-CN-XiaoxiaoNeural` 等。

## 4. 多模态（看图片感知氛围）

`POST /api/music/images` 接收 base64 图片，做了格式/尺寸/张数校验（JPEG/PNG/WebP、≤8MB、≤1600px、≤3 张）。把返回的 images 数组放进模型消息即可（需要模型支持 `input: image`，如原型用的 `deepseek-v4.1-flash`）。

## 5. 常见故障

| 现象 | 原因 | 处理 |
|---|---|---|
| 搜不到歌 | B站搜索 CLI 失效/风控 | 换搜索源或更新 bili |
| 歌曲无法播放 502 | 流地址过期/风控 | 已自动刷新；持续失败则换 resolve 实现 |
| 主持词没声音 | TTS 未配置/额度用尽 | 检查 `MUSIC_RADIO_TTS`，Edge 免费兜底 |
| MV 没画面但音乐在播 | 设计如此 | 音频是时钟，视频是装饰，不影响收听 |
| 前端不更新节目 | 轮询未连上 | 检查 `/api/music` 是否 200 |

> 以上"故障→处理"来自真实运行观察，不是理论推测。
