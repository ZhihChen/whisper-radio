"""曲源与流解析服务（窄接口）。

只做两件事：/search 搜歌、/resolve 取流地址。无 agent / chat / tts / 下载。
刻意做成独立服务，是为了把"最容易过期的外部依赖"隔离在单一实现里——
换曲源时只改这个文件，不动状态机、Agent 提示词和前端。

脱敏改造自原型 amoo_music_provider.py：
- 密钥从环境变量读取，不再读 /opt/... 的固定文件
- B站 CLI 路径从环境变量配置
"""
import asyncio
import hmac
import html
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Header, HTTPException

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

# 鉴权 key：从环境变量指定的文件读取；未配置时用随机值（仅本地开发）
_key_file = os.environ.get('MUSIC_PROVIDER_KEY_FILE')
if _key_file and Path(_key_file).exists():
    KEY = Path(_key_file).read_text().strip()
else:
    KEY = os.environ.get('MUSIC_PROVIDER_KEY', 'dev-only-change-me')

BILI = os.environ.get('MUSIC_RADIO_BILI', 'bili')
BILI_STREAM = os.environ.get('MUSIC_RADIO_BILI_STREAM', 'bili-stream-url')
BV = re.compile(r'BV[0-9A-Za-z]{10}\Z')
semaphore = asyncio.Semaphore(3)


def authenticate(authorization):
    if not hmac.compare_digest(str(authorization or ''), 'Bearer ' + KEY):
        raise HTTPException(401, 'MUSIC_AUTH_REQUIRED')


async def run(*args):
    async with semaphore:
        child = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, _ = await asyncio.wait_for(child.communicate(), timeout=8)
        except BaseException:
            if child.returncode is None:
                child.kill()
            await child.wait()
            raise
        if child.returncode:
            raise HTTPException(502, 'MUSIC_SOURCE_UNAVAILABLE')
        return out.decode('utf8')


@app.get('/health')
def health():
    return {'service': 'whisper-radio-provider', 'model': False, 'tts': False}


@app.get('/search')
async def search(query: str, count: int = 5, authorization: str = Header(default='')):
    authenticate(authorization)
    if not 1 <= len(query.strip()) <= 160 or not 1 <= count <= 10:
        raise HTTPException(400, 'INVALID_MUSIC_QUERY')
    try:
        raw = json.loads(await run(BILI, 'search', query, '--type', 'video', '--json', '-n', str(count)))
        if not raw.get('ok'):
            raise HTTPException(502, 'MUSIC_SEARCH_FAILED')
        clean = lambda x: html.unescape(re.sub('<[^>]*>', '', str(x or ''))).strip()[:250]
        return {'items': [{
            'bvid': b,
            'title': clean(x.get('title')),
            'artist': clean(x.get('author') or (x.get('owner') or {}).get('name')),
            'duration': x.get('duration'),
            'sourceUrl': 'https://www.bilibili.com/video/' + b,
        } for x in raw.get('data', []) if BV.fullmatch(b := str(x.get('bvid') or x.get('id') or ''))]}
    except asyncio.TimeoutError:
        raise HTTPException(504, 'MUSIC_SEARCH_TIMEOUT') from None


@app.get('/resolve')
async def resolve(bvid: str, authorization: str = Header(default='')):
    authenticate(authorization)
    if not BV.fullmatch(bvid):
        raise HTTPException(400, 'INVALID_MUSIC_BVID')
    # 流地址域名白名单：只放行 B站 CDN，防止被当成任意 URL 跳转代理
    ok_hosts = ('.bilivideo.com', '.bilivideo.cn', '.akamaized.net', '.mountaintoys.cn')
    last = 'MUSIC_STREAM_HOST_INVALID'
    for _ in range(4):
        try:
            value = (await run(BILI_STREAM, bvid)).strip().splitlines()[-1]
        except asyncio.TimeoutError:
            last = 'MUSIC_RESOLVE_TIMEOUT'
            continue
        except HTTPException:
            last = 'MUSIC_SOURCE_UNAVAILABLE'
            continue
        u = urlsplit(value)
        if u.scheme == 'https' and (u.hostname or '').endswith(ok_hosts):
            return {
                'url': value,
                'headers': {'Referer': 'https://www.bilibili.com/', 'User-Agent': 'Mozilla/5.0'},
                'sourceUrl': 'https://www.bilibili.com/video/' + bvid,
            }
        last = 'MUSIC_STREAM_HOST_INVALID'
    raise HTTPException(502, last)
