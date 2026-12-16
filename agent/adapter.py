"""晚风电台 · 编排大脑（Agent adapter），开箱可用的默认实现。

这是"导师要接的 API"的默认落点：一个 OpenAI 兼容的 function-calling 循环。
只依赖 httpx（已在 requirements.txt），不锁任何厂商 SDK：
  - 火山方舟 Ark（原型所用）：ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
  - OpenAI 官方 / 任意兼容网关：同样填 ARK_BASE_URL + ARK_API_KEY + ARK_MODEL 即可

职责边界：
  Agent 只做「读记忆 → 理解氛围 → 调工具编排节目」，不碰播放/状态/流解析。
  工具的真实执行落在 tools/music_radio.py 的 CLI，本文件负责 function-call 循环与回灌。

用法：
  # 命令行：一句话点播/编排
  python -m agent.adapter "今晚有点累，来点温柔的"

  # 带图片感知氛围（Step 6，需模型支持 image 输入）
  python -m agent.adapter "按这个氛围配一期" --image /path/to/photo.jpg

  # 作为模块调用
  from agent.adapter import run
  result = run("想听李宗盛的山丘，讲讲背后故事")
"""
import argparse
import base64
import json
import mimetypes
import os
import subprocess
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
PERSONA = ROOT / 'persona' / 'host-persona.md'
TOOLS_SPEC = ROOT / 'agent' / 'tools-spec.json'
CLI = ROOT / 'tools' / 'music_radio.py'

# 凭证与模型：全部来自 .env（由调用方 load_dotenv 或环境注入），绝不硬编码。
BASE_URL = os.environ.get('ARK_BASE_URL', 'https://ark.cn-beijing.volces.com/api/v3').rstrip('/')
API_KEY = os.environ.get('ARK_API_KEY', '')
MODEL = os.environ.get('ARK_MODEL', 'deepseek-v4.1-flash')
MAX_ROUNDS = int(os.environ.get('AGENT_MAX_ROUNDS', '12'))  # 防止工具调用死循环


def _read_dotenv():
    """轻量读取 .env：只填尚未设置的环境变量，真实环境优先。"""
    env_file = ROOT / '.env'
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


def build_system_prompt():
    """人格 + 记忆骨架 = system prompt。记忆随仓库脱敏，clone 即用。"""
    parts = []
    if PERSONA.exists():
        parts.append(PERSONA.read_text(encoding='utf-8'))
    # 注入公开的记忆骨架（偏好/锚点/电台首页），让 Agent 一上来就"记得"风格。
    memory_dir = ROOT / 'memory'
    for name in ('电台首页.md', '我的听歌偏好.md', '记忆锚点.md'):
        path = memory_dir / name
        if path.exists():
            parts.append('\n\n--- 记忆 / ' + name + ' ---\n' + path.read_text(encoding='utf-8'))
    parts.append(
        '\n\n--- 工作方式 ---\n'
        '你通过工具完成编排。先用 music_search 核对歌曲版本，'
        '再用 music_queue / music_intro 交替编排（主持词与歌曲不能连续堆叠），'
        '最后如需整期节目用 music_show。用户的模糊感受要转译成具体曲目与主持词。'
    )
    return '\n'.join(parts)


def load_tools():
    """把 tools-spec.json 转成 OpenAI function-calling 工具定义。"""
    spec = json.loads(TOOLS_SPEC.read_text(encoding='utf-8'))
    tools = []
    for t in spec['tools']:
        tools.append({
            'type': 'function',
            'function': {
                'name': t['name'],
                'description': t['description'],
                'parameters': t['parameters'],
            },
        })
    return tools, {t['name']: t['cli'] for t in spec['tools']}


def _image_message(path):
    """把本地图片编码成 OpenAI 兼容的 image 消息（Step 6 多模态）。"""
    data = Path(path).read_bytes()
    mime = mimetypes.guess_type(path)[0] or 'image/jpeg'
    b64 = base64.b64encode(data).decode('ascii')
    return {
        'role': 'user',
        'content': [
            {'type': 'text', 'text': '这是此刻的场景，请感知氛围并据此编排一期节目。'},
            {'type': 'image_url', 'image_url': {'url': 'data:%s;base64,%s' % (mime, b64)}},
        ],
    }


def execute_tool(name, arguments, cli_map):
    """执行工具：把参数填进 tools-spec.json 的 cli 模板，subprocess 调用 CLI。"""
    if name not in cli_map:
        return json.dumps({'error': '未知工具 ' + name}, ensure_ascii=False)
    cmd = cli_map[name]
    # 字符串参数用 shlex 引号包裹，避免空格/中文破坏命令。
    import shlex
    for key, value in arguments.items():
        if isinstance(value, bool):
            continue  # flag 型参数在下方统一按 CLI 的 --export 处理
        token = shlex.quote(str(value))
        cmd = cmd.replace('{' + key + '}', token)
    # music_show 的 export=true 时追加 CLI flag；false 不追加。
    if arguments.get('export') is True and '--export' not in cmd:
        cmd += ' --export'
    # 清理未替换的占位符（如 count 缺省、模板里带 {count} 的情况）
    import re
    cmd = re.sub(r'\s+--count\s+\{count\}', '', cmd)
    cmd = re.sub(r'\s*\{[a-z_]+\}', '', cmd)
    try:
        proc = subprocess.run(
            cmd, shell=True, cwd=str(ROOT), capture_output=True, text=True,
            timeout=180, encoding='utf-8', errors='replace',
        )
        out = (proc.stdout or '').strip()
        err = (proc.stderr or '').strip()
        if proc.returncode != 0:
            return json.dumps({'error': err or out or 'CLI 执行失败'}, ensure_ascii=False)
        return out or json.dumps({'ok': True}, ensure_ascii=False)
    except subprocess.TimeoutExpired:
        return json.dumps({'error': '工具执行超时'}, ensure_ascii=False)


def run(user_text, image=None, verbose=True):
    """跑一次完整编排：返回模型最终文本回复。

    流程：system+user → 模型 → 若有 tool_calls 则执行并回灌 → 循环直到纯文本回复。
    """
    _read_dotenv()
    global BASE_URL, API_KEY, MODEL
    BASE_URL = os.environ.get('ARK_BASE_URL', BASE_URL).rstrip('/')
    API_KEY = os.environ.get('ARK_API_KEY', API_KEY)
    MODEL = os.environ.get('ARK_MODEL', MODEL)

    if not API_KEY:
        raise RuntimeError('未配置 ARK_API_KEY。请复制 .env.example 为 .env 并填入模型 API Key。')

    tools, cli_map = load_tools()
    messages = [
        {'role': 'system', 'content': build_system_prompt()},
        {'role': 'user', 'content': user_text},
    ]
    if image:
        messages.append(_image_message(image))

    endpoint = BASE_URL.rstrip('/') + '/chat/completions'
    headers = {'Authorization': 'Bearer ' + API_KEY, 'Content-Type': 'application/json'}

    with httpx.Client(timeout=httpx.Timeout(60, read=180)) as client:
        for round_no in range(1, MAX_ROUNDS + 1):
            payload = {
                'model': MODEL,
                'messages': messages,
                'tools': tools,
                'tool_choice': 'auto',
            }
            resp = client.post(endpoint, headers=headers, json=payload)
            if resp.status_code != 200:
                raise RuntimeError('模型 API 返回 %s: %s' % (resp.status_code, resp.text[:300]))
            msg = resp.json()['choices'][0]['message']
            messages.append(msg)

            calls = msg.get('tool_calls') or []
            if not calls:
                return msg.get('content') or ''

            for call in calls:
                fn = call.get('function', {})
                name = fn.get('name', '')
                try:
                    args = json.loads(fn.get('arguments') or '{}')
                except json.JSONDecodeError:
                    args = {}
                if verbose:
                    print('[round %d] 调用工具 %s %s' % (round_no, name, json.dumps(args, ensure_ascii=False)), file=sys.stderr)
                result = execute_tool(name, args, cli_map)
                messages.append({
                    'role': 'tool',
                    'tool_call_id': call.get('id'),
                    'content': result[:8000],  # 防止过长回灌撑爆上下文
                })

    raise RuntimeError('达到最大工具轮数 %d，已停止以避免死循环。' % MAX_ROUNDS)


def main():
    parser = argparse.ArgumentParser(description='晚风电台 · 用自然语言点歌并编排节目')
    parser.add_argument('request', help='你想听什么，例如：今晚有点累，来点温柔的')
    parser.add_argument('--image', help='可选：一张图片，用于感知当下氛围')
    parser.add_argument('--quiet', action='store_true', help='不打印工具调用过程')
    args = parser.parse_args()
    try:
        reply = run(args.request, image=args.image, verbose=not args.quiet)
        print(reply)
    except Exception as exc:
        print('编排失败：' + str(exc), file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
