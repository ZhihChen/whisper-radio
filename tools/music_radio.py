#!/usr/bin/env python3
"""晚风电台 CLI — Agent 实际调用的工具。

脱敏改造自原型 piki-music：去掉所有 /opt/piki 硬编码，改为环境变量配置。
所有持久化输出都留在当前角色的 data 目录下。

子命令：search / play / queue / intro / show / status / stop
"""
import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import radio_state

# ---- 全部通过环境变量配置，不再硬编码任何机器路径 ----
ROOT = Path(os.environ.get('MUSIC_RADIO_ROOT', './data/music'))  # 状态与音频落点
BILI = os.environ.get('MUSIC_RADIO_BILI', 'bili')                # B站搜索/取流 CLI
YTDLP = os.environ.get('MUSIC_RADIO_YTDLP', 'yt-dlp')           # 音频下载
FFMPEG = os.environ.get('MUSIC_RADIO_FFMPEG', 'ffmpeg')
FFPROBE = os.environ.get('MUSIC_RADIO_FFPROBE', 'ffprobe')
TTS_ENGINE = os.environ.get('MUSIC_RADIO_TTS', 'edge')          # edge | 外部实现

BV = re.compile(r'^BV[0-9A-Za-z]{10}$')
URL = re.compile(r'^https://www\.bilibili\.com/video/(BV[0-9A-Za-z]{10})(?:[/?#].*)?$')
AUDIO = ROOT / 'audio'


def run(args, timeout=90):
    """执行命令并统一处理错误。"""
    result = subprocess.run(args, text=True, capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f'{Path(args[0]).name}: {(result.stderr or result.stdout)[-1000:]}')
    return result.stdout.strip()


def now():
    """返回真实北京时间（UTC+8）。

    记忆体系强调：不要凭感觉说"深夜/晚上"，先看一眼钟。
    """
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')


def search(query, count=5):
    """搜索 B站候选歌曲，先核对版本。返回结构统一的曲目列表。"""
    count = max(1, min(int(count), 20))
    payload = json.loads(run([BILI, 'search', query, '--type', 'video', '--json', '-n', str(count)], 50))
    if not payload.get('ok'):
        raise RuntimeError(str(payload.get('error', {}).get('message', 'Bilibili search failed')))
    items = []
    for raw in payload.get('data', []):
        bvid = str(raw.get('bvid') or raw.get('id') or '')
        if not BV.fullmatch(bvid):
            continue
        items.append({
            'title': html.unescape(re.sub(r'<[^>]*>', '', str(raw.get('title') or query))).strip(),
            'artist': html.unescape(re.sub(r'<[^>]*>', '', str(raw.get('author') or (raw.get('owner') or {}).get('name') or ''))),
            'bvid': bvid,
            'url': f'https://www.bilibili.com/video/{bvid}',
            'duration': raw.get('duration'),
        })
    return items


def resolve(query):
    """把 BV 号 / B站链接 / 关键词解析成统一曲目对象。"""
    query = query.strip()
    match = URL.fullmatch(query)
    if match:
        query = match.group(1)
    if BV.fullmatch(query):
        item = {'title': query, 'bvid': query, 'url': f'https://www.bilibili.com/video/{query}'}
        try:
            payload = json.loads(run([BILI, 'video', query, '--json'], 40))
            details = (payload.get('data') or {}).get('video') or {}
            if payload.get('ok') and isinstance(details, dict):
                item['title'] = html.unescape(re.sub(r'<[^>]*>', '', str(details.get('title') or query))).strip()
        except Exception:
            pass
        return item
    items = search(query)
    if not items:
        raise RuntimeError(f'没有找到歌曲：{query}')
    return items[0]


def track(query, queued):
    """登记当前歌曲（play）或下一首（queue）。"""
    item = {**resolve(query), 'id': uuid.uuid4().hex, 'at': now()}
    with radio_state.transaction(ROOT) as state:
        segment = {**item, 'type': 'bilibili'}
        if queued and state.get('program'):
            if len(state['program']['segments']) >= 100:
                raise ValueError('队列最多 100 段，请先整理队列')
            state['program']['segments'].append(segment)
            state['queue'] = (state.get('queue') or []) + [item]
            state['revision'] += 1
        else:
            radio_state.publish(state, radio_state.program(item['title'], [segment]))
            state['current'] = item
            state['queue'] = []
        state['history'] = (state.get('history') or [])[-99:] + [item]
    return item


def speech(text, voice='zh-CN-XiaoxiaoNeural'):
    """用 Edge TTS 合成主持词。可通过 TTS_ENGINE 换成外部实现。"""
    if not text.strip() or len(text) > 1500:
        raise ValueError('主持词需要 1 到 1500 字')
    if TTS_ENGINE != 'edge':
        return external_tts(text, voice)
    if voice not in {'zh-CN-XiaoxiaoNeural', 'zh-CN-XiaoyiNeural', 'zh-CN-YunxiNeural'}:
        raise ValueError('声音尚未接入')
    AUDIO.mkdir(parents=True, exist_ok=True)
    name = uuid.uuid4().hex + '.mp3'
    target = AUDIO / name
    run([sys.executable, '-m', 'edge_tts', '--voice', voice, '--text', text, '--write-media', str(target)], 180)
    return name


def external_tts(text, voice):
    """TODO(接你自己的 TTS)：实现后返回音频文件名。

    导师接 API 的位置之一。可接豆包 / OpenAI TTS / 任意语音服务。
    """
    raise NotImplementedError('请实现 external_tts()，或在 .env 设置 MUSIC_RADIO_TTS=edge')


def intro(text, voice):
    """合成独立主持片段，作为一段 speech 排进队列。"""
    if not text.strip() or len(text) > 1500:
        raise ValueError('主持词需要 1 到 1500 字')
    entry = {'id': uuid.uuid4().hex, 'type': 'speech', 'title': '电台主持', 'text': text, 'at': now()}
    with radio_state.transaction(ROOT) as state:
        if state.get('program'):
            if len(state['program']['segments']) >= 100:
                raise ValueError('队列最多 100 段')
            state['program']['segments'].append(entry)
            state['revision'] += 1
        else:
            radio_state.publish(state, radio_state.program('私人电台', [entry]))
    return entry


def duration(file):
    return float(run([FFPROBE, '-v', 'error', '-show_entries', 'format=duration',
                      '-of', 'default=noprint_wrappers=1:nokey=1', str(file)], 30))


def download(item, target):
    """下载歌曲音频：yt-dlp 优先，B站 CLI 兜底。"""
    bvid = item['bvid']
    template = str(target) + '.%(ext)s'
    try:
        run([YTDLP, '--no-playlist', '-x', '--audio-format', 'mp3', '--audio-quality', '5',
             '--add-header', 'Referer:https://www.bilibili.com/', '-o', template, item['url']], 420)
        for file in target.parent.glob(target.name + '.*'):
            if file.suffix.lower() == '.mp3':
                return file
    except Exception:
        pass
    folder = target.parent / (target.name + '-bili')
    folder.mkdir()
    run([BILI, 'audio', bvid, '--no-split', '-o', str(folder)], 420)
    files = [p for p in folder.rglob('*') if p.is_file() and p.suffix.lower() in {'.mp3', '.m4a', '.webm', '.opus', '.ogg'}]
    if not files:
        raise RuntimeError(f'无法提取歌曲音频：{item["url"]}')
    return files[0]


def show(manifest_path, export=False):
    """发布一档节目。export=True 时另导出整期 MP3。"""
    manifest_path = Path(manifest_path).resolve()
    if not manifest_path.is_file():
        raise ValueError('节目单文件不存在')
    manifest = json.loads(manifest_path.read_text())
    segments = manifest.get('segments')
    if not isinstance(segments, list) or not 1 <= len(segments) <= 20:
        raise ValueError('节目须有 1 到 20 段')

    if not export:
        prepared = []
        for index, segment in enumerate(segments):
            if segment.get('type') == 'speech':
                text = str(segment.get('text') or '').strip()
                if not text or len(text) > 1500:
                    raise ValueError(f'第 {index + 1} 段主持词需要 1 到 1500 字')
                prepared.append({'type': 'speech', 'title': str(segment.get('title') or '主持')[:100], 'text': text})
            elif segment.get('type') == 'bilibili':
                prepared.append({'type': 'bilibili', **resolve(str(segment.get('query') or segment.get('bvid') or ''))})
            else:
                raise ValueError(f'不支持第 {index + 1} 段类型')
        value = radio_state.program(manifest.get('title') or '私人电台', prepared)
        with radio_state.transaction(ROOT) as state:
            radio_state.publish(state, value)
            tracks = [s for s in value['segments'] if s['type'] == 'bilibili']
            state['current'] = tracks[0] if tracks else None
            state['queue'] = tracks[1:]
        return value

    work = ROOT / 'tmp' / uuid.uuid4().hex
    work.mkdir(parents=True, mode=0o700)
    prepared = []
    try:
        wavs = []
        for index, segment in enumerate(segments):
            stem = work / f'{index:02d}'
            kind = segment.get('type')
            if kind == 'speech':
                source = work / f'{index:02d}.mp3'
                text = str(segment.get('text') or '').strip()
                generated = AUDIO / speech(text, segment.get('voice') or 'zh-CN-XiaoxiaoNeural')
                shutil.move(generated, source)
                meta = {'type': 'speech', 'text': text}
            elif kind == 'bilibili':
                item = resolve(str(segment.get('query') or ''))
                source = download(item, stem)
                meta = {'type': 'bilibili', **item}
            else:
                raise ValueError(f'不支持第 {index + 1} 段类型：{kind}')
            wav = work / f'{index:02d}.wav'
            run([FFMPEG, '-y', '-v', 'error', '-i', str(source), '-vn', '-ar', '44100',
                 '-ac', '2', '-c:a', 'pcm_s16le', str(wav)], 420)
            meta['seconds'] = round(duration(wav))
            prepared.append(meta)
            wavs.append(wav)
        if sum(item['seconds'] for item in prepared) > 5400:
            raise ValueError('节目总长度超过 90 分钟')

        playlist = work / 'list.txt'
        playlist.write_text(''.join(f"file '{file}'\n" for file in wavs))
        joined = work / 'joined.wav'
        run([FFMPEG, '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', str(playlist),
             '-c', 'copy', str(joined)], 900)
        AUDIO.mkdir(parents=True, exist_ok=True)
        name = uuid.uuid4().hex + '.mp3'
        output = AUDIO / name
        run([FFMPEG, '-y', '-v', 'error', '-i', str(joined), '-c:a', 'libmp3lame',
             '-b:a', '96k', str(output)], 900)
        if output.stat().st_size > 90 * 1024 * 1024:
            output.unlink(missing_ok=True)
            raise ValueError('节目音频超过 90 MB')
        entry = {'id': name[:-4], 'type': 'show', 'title': str(manifest.get('title') or '私人电台')[:100],
                 'file': name, 'segments': prepared, 'seconds': round(duration(output)), 'at': now()}
        with radio_state.transaction(ROOT) as state:
            state['audio'] = (state.get('audio') or [])[-19:] + [entry]
        return entry
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description='晚风电台：只操作当前角色的 data/music。')
    sub = parser.add_subparsers(dest='command', required=True)
    q = sub.add_parser('search', help='搜索 B站候选歌曲；先核对版本')
    q.add_argument('query'); q.add_argument('--count', type=int, default=5)
    for name in ('play', 'queue'):
        q = sub.add_parser(name, help='登记当前歌曲或下一首，返回可播放链接')
        q.add_argument('query')
    sub.add_parser('status', help='当前曲目、队列和最近音频')
    sub.add_parser('stop', help='清理逻辑队列；已打开的网页须在页面暂停')
    q = sub.add_parser('intro', help='合成主持词，出现在页面播放器')
    q.add_argument('text'); q.add_argument('--voice', default='zh-CN-XiaoxiaoNeural')
    q = sub.add_parser('show', help='发布有序分段节目；主持词 + 歌曲流式播放')
    q.add_argument('manifest')
    q.add_argument('--export', action='store_true', help='另导出整期 Edge 配音 MP3，不替换分段节目')
    args = parser.parse_args()

    if args.command == 'search': result = search(args.query, args.count)
    elif args.command == 'play': result = track(args.query, False)
    elif args.command == 'queue': result = track(args.query, True)
    elif args.command == 'status': result = read_state()
    elif args.command == 'stop':
        with radio_state.transaction(ROOT) as result:
            result['current'] = None; result['queue'] = []; radio_state.publish(result, None)
    elif args.command == 'intro': result = intro(args.text, args.voice)
    else: result = show(args.manifest, args.export)
    print(json.dumps(result, ensure_ascii=False))


def read_state():
    return radio_state.read(ROOT)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
