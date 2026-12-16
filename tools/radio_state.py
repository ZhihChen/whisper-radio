"""One locked, atomic radio state shared by the CLI and owner APIs."""
import contextlib
import json
import math
import os
import time
import uuid
from pathlib import Path

# 文件锁跨平台：Linux 生产环境用 fcntl.flock；Windows 本地开发无 fcntl，
# 退化为 msvcrt 文件锁（同为进程级互斥），两者都不提供则退化为无锁（仅单机演示用）。
try:
    import fcntl
    def _lock(lock):
        fcntl.flock(lock, fcntl.LOCK_EX)
    def _unlock(lock):
        fcntl.flock(lock, fcntl.LOCK_UN)
except ImportError:
    try:
        import msvcrt
        def _lock(lock):
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        def _unlock(lock):
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
    except ImportError:
        def _lock(lock):
            pass
        def _unlock(lock):
            pass


class Conflict(ValueError):
    pass


def program(title, segments, identifier=None):
    return {'id': identifier or uuid.uuid4().hex, 'title': str(title)[:100],
            'segments': [{**s, 'id': s.get('id') or uuid.uuid4().hex} for s in segments],
            'created': time.time()}


def normalize(state):
    state.setdefault('revision', 0)
    if 'program' not in state:
        # The archive stays intact. Its segment metadata can be played separately.
        shows = [a for a in state.get('audio', []) if a.get('type') == 'show' and a.get('segments')]
        if shows:
            latest = shows[-1]
            segments = [{**s, 'id': latest['id'] + '-' + str(i)} for i, s in enumerate(latest['segments'])]
            state['program'] = program(latest.get('title', '私人电台'), segments, latest['id'])
        else:
            tracks = ([state['current']] if state.get('current') else []) + state.get('queue', [])
            state['program'] = program('私人电台', [{**s, 'type': 'bilibili'} for s in tracks]) if tracks else None
    state.setdefault('playback', {})
    return state


@contextlib.contextmanager
def transaction(root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    with (root / 'state.lock').open('a+') as lock:
        _lock(lock)
        target = root / 'state.json'
        before = json.loads(target.read_text()) if target.exists() else {'current': None, 'queue': [], 'history': [], 'audio': []}
        original = json.dumps(before, ensure_ascii=False, sort_keys=True)
        state = normalize(before)
        # Include normalization in the committed state on every mutating call.
        try:
            yield state
            if json.dumps(state, ensure_ascii=False, sort_keys=True) != original or not target.exists():
                temp = root / ('.state-' + uuid.uuid4().hex + '.tmp')
                try:
                    with temp.open('w') as out:
                        json.dump(state, out, ensure_ascii=False, indent=2)
                        out.flush()
                        os.fsync(out.fileno())
                    temp.replace(target)
                finally:
                    temp.unlink(missing_ok=True)
        finally:
            _unlock(lock)


def read(root):
    with transaction(root) as state:
        return json.loads(json.dumps(state))


def publish(state, value):
    state['program'] = value
    state['revision'] += 1
    state['playback'] = {}


def edit(state, value):
    current = state.get('program')
    if not current or value.get('program') != current['id']:
        raise Conflict('节目已经更新，请刷新队列后重试')
    segments = current['segments']
    ids = [s['id'] for s in segments]
    action = value.get('action')
    if action == 'progress':
        segment = value.get('segment')
        if segment not in ids:
            raise Conflict('这一段已经不在节目里')
        position = float(value.get('position', 0))
        # Concert/festival recordings can run beyond 90 minutes.
        if not math.isfinite(position) or not 0 <= position <= 86400:
            raise ValueError('播放进度无效')
        status = value.get('status', 'paused')
        if status not in ('paused', 'playing', 'ended'):
            raise ValueError('播放状态无效')
        updated = min(float(value.get('updated', time.time())), time.time() + 30)
        if not math.isfinite(updated):
            raise ValueError('播放时间无效')
        if updated < state.get('playback', {}).get('updated', 0):
            return state
        state['playback'] = {'program': current['id'], 'segment': segment,
                             'position': position, 'status': status, 'updated': updated}
    elif action in ('order', 'remove'):
        if value.get('revision') != state['revision']:
            raise Conflict('队列已被更新，请重试')
        active = state.get('playback', {}).get('segment')
        boundary = ids.index(active) + 1 if active in ids else 0
        if action == 'order':
            order = value.get('order')
            if not isinstance(order, list) or len(order) != len(ids) or len(set(order)) != len(ids) or set(order) != set(ids):
                raise ValueError('队列顺序无效')
            if order[:boundary] != ids[:boundary]:
                raise Conflict('只能调整当前段之后的待播顺序')
            by_id = {s['id']: s for s in segments}
            current['segments'] = [by_id[i] for i in order]
        else:
            segment = value.get('segment')
            if segment not in ids[boundary:]:
                raise Conflict('只能移除待播段')
            current['segments'] = [s for s in segments if s['id'] != segment]
        state['revision'] += 1
    else:
        raise ValueError('队列操作无效')
    return state
