# Agent 层

这是整个系统的"大脑"位置，也是**导师接 API 的主战场**。

## 设计原则

Agent 不关心播放、状态、流解析怎么做——它只做一件事：**读记忆 → 理解氛围 → 用工具编排一档有故事的节目**。所有能力通过 [`tools-spec.json`](tools-spec.json) 定义的工具暴露。

## 三个组成部分

1. **人格** — [`../persona/host-persona.md`](../persona/host-persona.md)：系统提示词，定义"电台主理人"是谁、怎么说话。这是灵魂，直接用即可。
2. **工具契约** — [`tools-spec.json`](tools-spec.json)：7 个工具（search/play/queue/intro/show/status/stop），标准 function-calling 格式，兼容大多数 Agent 框架。
3. **模型接入** — [`adapter.py`](adapter.py)（**已实现，开箱可用**）：把上面两者接到你选的模型 API。

## 接入你自己的模型（只需配凭证，无需写代码）

`adapter.py` 是默认可用的 OpenAI 兼容 function-calling 循环，只依赖 `httpx`：

```bash
# 1. 在 .env 填三项凭证（复制自 .env.example）
ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/v3   # 或任意 OpenAI 兼容端点
ARK_API_KEY=你的key
ARK_MODEL=deepseek-v4.1-flash                             # 需支持 function calling

# 2. 一句话编排节目
python -m agent.adapter "今晚有点累，来点温柔的"

# 3. 带图片感知氛围（模型需支持 image 输入）
python -m agent.adapter "按这个氛围配一期" --image /path/to/photo.jpg
```

它自动完成：读 `host-persona.md` + `memory/` 作 system prompt → 加载 `tools-spec.json` 的 7 个工具 → 调模型 → 执行 `tool_calls`（转给 CLI）→ 回灌结果 → 输出最终编排。含最大轮数保护，避免死循环。

**换厂商零改代码**：火山方舟 / OpenAI / 任意兼容网关，只改 `.env` 三个变量。要换成别的 Agent 框架（LangGraph 等）也可：`load_tools()` 与 `execute_tool()` 可直接复用。

### 自测（无需 Key、不联网）

```bash
python tests/test_adapter_loop.py   # mock 端点验证 function-calling 循环
```

原生原型的接入方式（供参考）：火山方舟 Ark Agent Plan，`api: openai-responses`，模型 `deepseek-v4.1-flash`（支持文本+图片），配一个极简 Pi Agent runtime。**这些是会过期的外部依赖，所以本仓库只保留接口，不锁定具体厂商。**

## 一次完整调用链

```
用户："今晚有点累，来点温柔的"
  → Agent 读 persona + memory/（偏好、锚点、最近日记）
  → music_search 核对候选曲目
  → 写节目单 manifest.json（开场 speech → 歌 → 串词 speech → 歌 → 收尾 speech）
  → music_show manifest.json
  → 前端轮询到新节目，开始按音频时钟播放
  → 听完写 events/ + 听歌日记（事实进 events，意义进日记，召回进锚点）
```
