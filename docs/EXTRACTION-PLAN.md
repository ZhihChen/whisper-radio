# 抽取与打包方案（从原型到本开源仓库）

本文记录"怎么把这套系统从线上原型准确、完整地独立出来"。所有结论基于对原型云服务器的只读实测（2026-11-19，服务器地址已脱敏），不是推测。

---

## 0. 先说清一个关键澄清

叙事里讲的是「Pi Agent + mpv + 火山方舟 + 飞书」，但实测发现：

- **本机这套是 Web 电台演进形态**（Step 7 的实现）。服务器上 `grep feishu` 为空、`NO_MPV`，角色卡 persona 明确写"另一台服务器的飞书 music agent 仍独立运行；不要连接、修改或代它发送消息"。
- 也就是说：**飞书版（Step 5）是另一台机的独立项目，mpv（Step 2）是历史版本**。本机能拿到完整源码、可准确抽取的，是 Web 电台这套。
- 因此本仓库以 Web 电台为主干，飞书作为**可选通道接口**（`channels/`），mpv 由浏览器 audio 时钟替代。

这个判断很重要：交作业时讲清"这是一个持续演进的系统，开源的是它当前最完整的形态"，比硬把飞书版凑进来更准确、更有说服力。

---

## 1. 本质定义（抽取的北极星）

**这套系统的本质不是播放器，而是一个"有记忆、会讲故事、能感知氛围的 AI 电台主理人"。**

拆成三层：

| 层 | 内容 | 抽取策略 |
|---|---|---|
| 灵魂层 | persona 人格 + radio 记忆体系 + manifest 节目单契约 | **核心资产，完整保留**（脱敏后） |
| 能力层 | Agent/模型 + 曲源 + TTS + 多模态 + 状态机 | 保留接口，实现可替换 |
| 交付层 | Web 电台 + 飞书语音 + MP3 导出 | 保留主干（Web），其余做可选 |

抽取时的一切取舍，都以"灵魂层一字不改地保住"为第一优先。

---

## 2. 真实成分清单（实测）

启用 music 的真实角色是 `character-40c64d5cf3751623`（名 "Music"，`music: true`）。核心文件：

| 原型文件 | 原型位置 | 规模 | 性质 |
|---|---|---|---|
| `characters.py` | `/opt/piki/characters-source/` | 21.7 KB | 总入口 + 全部 `/music` 路由（强耦合 piki 全局，需重写） |
| `radio_state.py` | `/opt/piki/tools/lib/` | 5.1 KB | 文件锁状态机（**纯标准库，直接搬**） |
| `music_video.py` | `/opt/piki/characters-source/` | 4.0 KB | MV 流代理（概念搬，代码重写） |
| `amoo_music_provider.py` | `/opt/amoo-music/` | 3.4 KB | 曲源/流解析服务（**窄接口，改造后搬**） |
| `piki-music` | `/opt/piki/tools/bin/` | 12.4 KB | Agent 调用的 CLI（**去硬编码后搬**） |
| `radio.js` / `music-video.js` | `/opt/piki/web/static/characters/` | 16.9 / 9.0 KB | 前端主控与 MV 跟随（精简重写） |
| `vision.py` | `/opt/piki/characters-source/` | 2.5 KB | 图片输入校验（**概念搬**） |
| `data/radio/` | 角色数据目录 | 2.4 MB | 记忆体系（**脱敏后作为骨架**） |
| `data/music/manifest.json` | 角色数据目录 | — | 真实节目单（**脱敏后作为示例**） |
| `data/character.json` 的 `persona` | 角色数据目录 | ~2 KB | 灵魂提示词（**脱敏后完整保留**） |

模型接入实测：`/opt/piki/pi-config/models.json` 显示火山方舟 Ark（`ark.cn-beijing.volces.com`，`openai-responses`），模型 `deepseek-v4.1-flash` 等；Agent runtime 是 `pi-agent-runtime`（TypeScript）。speech 引擎为 doubao / edge。

---

## 3. 抽取决策表：搬 / 改 / 重写 / 丢弃

| 原型组件 | 决策 | 本仓库落点 | 原因 |
|---|---|---|---|
| persona 提示词 | **完整保留**（脱敏） | `persona/host-persona.md` | 灵魂，无需改代码 |
| radio 记忆体系 | **结构保留**（脱敏） | `memory/` | 灵魂，私人内容换成示例 |
| manifest 节目单 | **保留契约+示例** | `examples/` | 灵魂，BV 号与主持词可留 |
| `radio_state.py` | **原样搬** | `tools/radio_state.py` | 纯标准库，无依赖 |
| `piki-music` CLI | **改造搬** | `tools/music_radio.py` | 去 `/opt/piki` 硬编码，改环境变量 |
| `amoo_music_provider.py` | **改造搬** | `provider/music_provider.py` | key 环境变量化，路径可配置 |
| `music_video.py` / `radio.js` | **精简重写** | `backend/app.py` / `frontend/` | 去掉 piki 全局耦合，保留三精髓 |
| `vision.py` | **概念搬** | `backend/app.py` 的 `/api/music/images` | 保留校验约束 |
| `characters.py` | **丢弃，重写骨架** | `backend/app.py` | 强耦合 piki host/auth/角色系统，重写更干净 |
| 原生 Pi 会话 / 模型供应 | **接口化** | `agent/` | 会过期，交给你/导师接 |
| 八千代 Live2D 形象 | **搬（已获授权）** | `assets/avatar/yachiyo-kaguya/` | 已获授权，随仓库分发、开箱即用 |
| API Key / provider.key / .qa-auth.json | **绝不搬** | — | 安全红线 |

---

## 4. 必须遵守的两条红线

### 4.1 安全红线（密钥）

实测发现 `models.json` 内含明文 `ark-...` API Key，`/opt/amoo-music/provider.key` 是真实密钥。**这些一律不能进仓库**。本仓库已：

- `.env.example` 用空值占位；
- `.gitignore` 屏蔽 `.env`、`*.key`、`auth.json` 等；
- provider 的 key 改为环境变量读取；
- 推送前用 `git grep -E 'ark-[0-9a-f]|Bearer [A-Za-z0-9]'` 自查。

### 4.2 素材授权

本版本**已默认随仓库附带 ioi 的八千代辉夜姬 Live2D 形象（67MB，`assets/avatar/`）及 4 个渲染库**，clone 后开箱即见形象。**该形象已获授权**，随仓库直接使用，不设关闭开关；授权凭证由项目方留档、不随公开仓库发布，来源溯源见 [`../THIRD-PARTY.md`](../THIRD-PARTY.md)。

- 原型其余 27 个角色未随仓库分发。
- 前端在文件缺失或加载异常时画布保持透明、退回 CSS 占位——这是技术降级，与授权无关。

---

## 5. 可插拔点（1 已实现，2 可选替换）

1. **Agent + 模型 API**（`agent/adapter.py`）：**已实现**的 OpenAI 兼容 function-calling 循环，clone 后只需在 `.env` 填 `ARK_BASE_URL` / `ARK_API_KEY` / `ARK_MODEL` 即可用自然语言编排节目，无需写代码。换厂商零改代码。`python tests/test_adapter_loop.py` 可无 Key 自测循环机制。
2. **曲源实现**（`provider/`）：当前是 B站。若 B站风控导致取流失败，换其他源只需实现 `/search` `/resolve` 两个契约。
3. **TTS**（`tools/music_radio.py` 的 `external_tts()`）：默认 Edge TTS 免费且开箱可用；要更鲜活的声音（如豆包）在此接入。这是**可选增强**，不影响"配凭证即用"。

---

## 6. 验收清单（交作业前逐项确认）

- [ ] `cp .env.example .env`，填入自己的 key，确认 `.env` 未被 git 跟踪
- [ ] `pip install -r requirements.txt`
- [ ] 安装 bili / bili-stream-url / yt-dlp / ffmpeg 并写入 `.env`
- [ ] `python -m provider.music_provider` 启动 provider，`/health` 返回 200
- [ ] `python -m backend.app` 启动后端，浏览器打开 `http://localhost:8000`
- [ ] `python tools/music_radio.py search "理想三旬"` 能返回候选
- [ ] `python tools/music_radio.py show examples/manifest-花粥.json` 能发布节目，前端轮询到并播放
- [ ] `.env` 填入 ARK_BASE_URL / ARK_API_KEY / ARK_MODEL 后，`python -m agent.adapter "今晚有点累，来点温柔的"` 能编排一整期
- [ ] `python tests/test_adapter_loop.py` 通过（无需 Key，验证大脑循环）
- [ ] `git grep` 自查无密钥、无私人日记原文；形象授权与来源记录见 THIRD-PARTY.md
- [ ] README 的叙事与演示截图/录屏配套（交作业展示用）

---

## 7. 证据来源

- 原型云服务器只读实测（SSH + sudo 逐文件读取，含大小校验），2026-11-19；地址已脱敏。
- 拉取的核心源码在 `E:\stepX\research\music-character\source\`（18 个文件）。
- 原型架构报告：`E:\stepX\docs\music-character-architecture-20261119.html`。
- 本仓库为清理、脱敏、重构后的开源版本，未复制任何密钥或私人数据。
