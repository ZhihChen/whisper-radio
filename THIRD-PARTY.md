# 第三方组件与授权说明

> 本文件记录各组件的来源与授权状态。自研代码见 `LICENSE`；第三方形象资源的授权由项目方持有，凭证留档但不随公开仓库分发。

## 本仓库自研部分

- 自研代码（CLI、状态机、后端骨架、前端、人格与记忆结构）采用 Apache-2.0，见 [`LICENSE`](LICENSE)。
- 人格提示词、记忆体系、节目单示例改编自原型（私人电台），已做脱敏处理。

## 角色美术资源

默认形象采用原型 ioi 中的「八千代辉夜姬」（Live2D），已随仓库分发，clone 后开箱即显示。

| 项 | 内容 |
|---|---|
| 模型 ID | `l2d-c4301ce8d41d979ec04c`（八千代辉夜姬） |
| 来源（溯源记录） | 原型的 `assets/l2d-c4301ce8d41d979ec04c/`；原始出处见原型 `asset-import-report.json`：`githubxm/matelife/角色外观!yachiyo-kaguya` 与 `N.E.K.O/live2d!yachiyo-kaguya` |
| 随附文件 | `moc3` + 2 张纹理 PNG + physics/exp/motion JSON（共 67MB） |
| 渲染依赖 | `pixi.min.js`、`live2d.min.js`、`live2dcubismcore.min.js`、`index.min.js`（pixi-live2d-display + Live2D Cubism Core） |

**授权状态：已获授权。** 项目方已取得该形象的使用与随本仓库再分发的授权，因此默认形象随仓库分发、不设关闭开关；授权凭证由项目方留档，不随公开仓库发布。如需核验，请联系项目维护者。此处的来源记录仅用于溯源与署名，不构成对授权范围的描述。

原型其余 27 个 VRM + Live2D 角色**未随仓库分发**。前端在文件缺失或加载异常时画布保持透明、退回 CSS 占位，这是技术降级，与授权无关。

## 第三方软件依赖

| 组件 | 用途 | 许可 |
|---|---|---|
| FastAPI / uvicorn / httpx | 后端与流代理 | BSD / MIT |
| Pillow | 图片处理 | HPND |
| edge-tts | 免费语音合成 | 见其仓库 |
| yt-dlp | 音频提取 | GPL-3.0（注意：以外部工具调用，不随仓库分发二进制） |
| ffmpeg | 音频转码 | LGPL/GPL（按构建版本，外部工具） |
| bili / bili-stream-url | B站搜索与取流 | 第三方 CLI，遵守其许可与 B站服务条款 |

## 数据源

- 曲源使用 Bilibili。请遵守其服务条款；课程作业演示用途需注明。
- 流地址按请求现解析、带域名白名单，仅用于播放，不做缓存分发。

## 脱敏声明

- 真实听歌日记、私人事件、API Key、provider key、测试凭据均不入库。
- [`memory/`](memory/) 与 [`examples/`](examples/) 中为脱敏后的结构与风格示例。
