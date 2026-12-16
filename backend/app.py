"""晚风电台 · 后端服务（精简可跑骨架）。

职责：
1. 暴露电台状态 API（前端轮询）
2. 主持词 TTS 合成
3. B站音频流代理（按请求现解析 + 403 自动刷新）
4. MV 视频流代理（静音跟随，可选）
5. 多模态图片输入（氛围感知）

设计要点（来自原型实测）：
- 音频是唯一节目时钟；视频流失败时音乐照常播放。
- 流地址短时效，按请求现解析，遇 403/410 自动刷新重解析。
"""
import asyncio
import json
import os
import re
import sys
from pathlib import Path

import httpx
import anyio
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

sys.path.insert(0, str(Path(__file__).parent.parent / 'tools'))
import radio_state

app = FastAPI(title='晚风电台 Whisper Radio')

ROOT = Path(os.environ.get('MUSIC_RADIO_ROOT', './data/music'))
PROVIDER_URL = os.environ.get('MUSIC_PROVIDER_URL', 'http://127.0.0.1:18896')
PROVIDER_KEY = os.environ.get('MUSIC_PROVIDER_KEY', 'dev-only-change-me')
BV = re.compile(r'BV[0-9A-Za-z]{10}')
_stream_cache = {}  # bvid -> (url, ttl)
_UA = 'Mozilla/5.0'


def _provider_headers():
    return {'Authorization': 'Bearer ' + PROVIDER_KEY}


# ---------- 状态 API ----------

@app.get('/api/music')
def get_music():
    """前端轮询当前节目、队列、播放进度。"""
    return radio_state.read(ROOT)


@app.post('/api/music/edit')
async def edit_music(request: Request):
    """进度上报 / 队列调整（带乐观锁 revision 冲突检测）。"""
    value = await request.json()
    with radio_state.transaction(ROOT) as state:
        radio_state.edit(state, value)
        return {'revision': state['revision'], 'playback': state.get('playback', {})}


@app.get('/api/music/audio/{name}')
def get_audio(name: str):
    """提供已导出的整期 MP3。"""
    if not re.fullmatch(r'[0-9a-f]{32}\.mp3', name):
        raise HTTPException(400, 'invalid audio name')
    target = ROOT / 'audio' / name
    if not target.exists():
        raise HTTPException(404, 'not found')
    return Response(target.read_bytes(), media_type='audio/mpeg')


# ---------- 流解析（按请求现解析 + 短缓存 + 403 刷新） ----------

async def _resolve_stream(bvid: str, refresh: bool = False) -> str:
    """通过独立 provider 解析 B站音频流地址，带 120 秒短缓存。"""
    import time
    if not refresh and bvid in _stream_cache and _stream_cache[bvid][1] > time.time():
        return _stream_cache[bvid][0]
    async with httpx.AsyncClient(timeout=httpx.Timeout(10, read=30)) as client:
        resp = await client.get(
            PROVIDER_URL + '/resolve',
            params={'bvid': bvid}, headers=_provider_headers())
    if resp.status_code != 200:
        raise HTTPException(502, 'MUSIC_STREAM_UNAVAILABLE')
    data = resp.json()
    _stream_cache[bvid] = (data['url'], time.time() + 120)
    return data['url']


@app.post('/api/music/prepare')
async def prepare(request: Request):
    """预解析当前歌曲流地址，供前端提前建连。"""
    value = await request.json()
    bvid = value.get('bvid', '')
    if not BV.fullmatch(bvid):
        raise HTTPException(400, 'invalid bvid')
    url = await _resolve_stream(bvid)
    return {'url': f'/api/music/stream?bvid={bvid}', 'source': 'bilibili'}


@app.get('/api/music/stream')
async def stream(request: Request, bvid: str = ''):
    """B站音频流代理：转发字节，带 Range 支持与 403/410 自动刷新。"""
    if not BV.fullmatch(bvid):
        raise HTTPException(400, 'invalid bvid')
    client = httpx.AsyncClient(timeout=httpx.Timeout(30, read=90), follow_redirects=True)
    upstream = None

    async def close():
        with anyio.CancelScope(shield=True):
            if upstream is not None:
                await upstream.aclose()
            await client.aclose()

    try:
        url = await _resolve_stream(bvid)
        headers = {'User-Agent': _UA, 'Referer': 'https://www.bilibili.com/', 'Accept-Encoding': 'identity'}
        if request.headers.get('range'):
            headers['Range'] = request.headers['range']
        upstream = await client.send(client.build_request('GET', url, headers=headers), stream=True)
        if upstream.status_code in (403, 410):
            await upstream.aclose()
            url = await _resolve_stream(bvid, refresh=True)
            upstream = await client.send(client.build_request('GET', url, headers=headers), stream=True)
        if upstream.status_code == 416:
            out = {'Accept-Ranges': 'bytes'}
            if 'content-range' in upstream.headers:
                out['Content-Range'] = upstream.headers['content-range']
            await close()
            return Response(status_code=416, headers=out)
        if upstream.status_code not in (200, 206):
            raise ValueError('audio source unavailable')
        out = {'Accept-Ranges': 'bytes', 'Cache-Control': 'no-store', 'Content-Type': 'audio/mp4'}
        for key in ('content-length', 'content-range'):
            if key in upstream.headers:
                out[key] = upstream.headers[key]
    except BaseException as error:
        await close()
        if isinstance(error, asyncio.CancelledError):
            raise
        raise HTTPException(502, '音频暂时无法连接') from None

    async def relay():
        try:
            async for chunk in upstream.aiter_raw(128 * 1024):
                yield chunk
        finally:
            await close()

    return StreamingResponse(relay(), status_code=upstream.status_code, headers=out, media_type='audio/mp4')


# ---------- 多模态：图片感知氛围（Step 6） ----------

@app.post('/api/music/images')
async def images(request: Request):
    """接收图片（base64）供多模态模型理解氛围。

    原型做了严格约束：格式 JPEG/PNG/WebP、单张≤8MB、≤1600px、一次≤3 张。
    这里保留校验骨架，实际转发给模型在 agent adapter 里完成。
    """
    import base64
    import io
    from PIL import Image, ImageOps
    value = await request.json()
    records = value.get('images', [])
    if len(records) > 3:
        raise HTTPException(400, '一次最多发送 3 张照片')
    result = []
    for rec in records:
        try:
            raw = base64.b64decode(rec['data'])
            picture = Image.open(io.BytesIO(raw))
            picture.load()
            normalized = ImageOps.exif_transpose(picture).convert('RGB')
            normalized.thumbnail((1600, 1600))
            buffer = io.BytesIO()
            normalized.save(buffer, format='JPEG', quality=86)
        except Exception:
            raise HTTPException(400, '照片文件无效')
        result.append({'type': 'image', 'data': base64.b64encode(buffer.getvalue()).decode(), 'mimeType': 'image/jpeg'})
    return {'images': result, 'note': '交给支持图片输入的多模态模型处理'}


# ---------- 形象资源配置（默认八千代，可关闭） ----------

REPO_ROOT = Path(__file__).parent.parent
AVATAR_DIR = REPO_ROOT / 'assets' / 'avatar' / 'yachiyo-kaguya'


@app.get('/api/avatar')
def get_avatar():
    """返回默认形象配置，供前端加载 Live2D 渲染。

    资产随仓库分发（开箱即用）；授权边界见 THIRD-PARTY.md。
    enabled=false 或未安装资产时，前端自动降级为 CSS 占位形象。
    """
    model_json = AVATAR_DIR / 'model' / 'model3.json'
    enabled = model_json.exists() and os.environ.get('MUSIC_RADIO_AVATAR', '1') != '0'
    if not enabled:
        return {'enabled': False, 'reason': 'avatar disabled or assets not installed'}
    return {
        'enabled': True,
        'name': '八千代辉夜姬',
        'type': 'live2d',
        'asset': {
            'url': '/assets/avatar/yachiyo-kaguya/model/model3.json',
            # 渲染器据此把口型参数映射到 Cubism 模型；八千代的 model3.json
            # 里 LipSync 组为空，故显式指定标准参数名。
            'mouthIds': ['ParamMouthOpenY'],
            'motions': {'Idle': 1, 'Greet': 1, 'ReactError': 1},
            'expressions': ['tear_drop', 'narrow_eyes', 'tears', 'smile'],
        },
        'libs': ['/assets/avatar/yachiyo-kaguya/libs/pixi.min.js',
                 '/assets/avatar/yachiyo-kaguya/libs/live2dcubismcore.min.js',
                 '/assets/avatar/yachiyo-kaguya/libs/live2d.min.js',
                 '/assets/avatar/yachiyo-kaguya/libs/index.min.js'],
        'renderer': '/assets/avatar/yachiyo-kaguya/live2d-view.js',
        'thumbnail': '/assets/avatar/yachiyo-kaguya/thumbnail.png',
    }


# ---------- 前端静态资源 ----------
# 注意挂载顺序：先挂 /assets（更具体），再挂 /（前端 SPA），否则会被根路径吞掉。
if (REPO_ROOT / 'assets').exists():
    app.mount('/assets', StaticFiles(directory=str(REPO_ROOT / 'assets')), name='assets')

app.mount('/', StaticFiles(directory=str(REPO_ROOT / 'frontend'), html=True), name='frontend')


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='0.0.0.0', port=int(os.environ.get('PORT', '8000')))
