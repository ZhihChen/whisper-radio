"""adapter 端到端自测：用本地 mock 端点验证 function-calling 循环。

不需要真实 API Key，也不联网。模拟模型返回 tool_calls → adapter 执行工具 →
回灌结果 → 模型返回最终文本。验证的是"循环机制"本身能否正确跑通。
"""
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

received = {'prompts': 0, 'tool_results_seen': []}


class MockHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get('Content-Length', 0))
        body = json.loads(self.rfile.read(length))
        msgs = body['messages']
        # 第 1 次请求：模型要求调用 music_status
        if received['prompts'] == 0:
            assert body['model'] and 'tools' in body and len(body['tools']) == 7
            reply = {
                'choices': [{'message': {
                    'role': 'assistant', 'content': None,
                    'tool_calls': [{'id': 'call_1', 'type': 'function', 'function': {
                        'name': 'music_status', 'arguments': '{}'}}],
                }}]
            }
        else:
            # 第 2 次请求：确认工具结果已回灌，然后给最终答复
            tool_msgs = [m for m in msgs if m.get('role') == 'tool']
            received['tool_results_seen'] = [m.get('content', '') for m in tool_msgs]
            reply = {'choices': [{'message': {'role': 'assistant', 'content': '已为你编排好节目'}}]}
        received['prompts'] += 1
        data = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def main():
    server = HTTPServer(('127.0.0.1', 0), MockHandler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    os.environ['ARK_BASE_URL'] = 'http://127.0.0.1:%d/v1' % port
    os.environ['ARK_API_KEY'] = 'mock-key-for-test'
    os.environ['ARK_MODEL'] = 'mock-model'
    os.environ['MUSIC_RADIO_ROOT'] = str(ROOT / 'data' / 'test-music')

    from agent.adapter import run
    answer = run('来点温柔的', verbose=False)
    server.shutdown()

    assert answer == '已为你编排好节目', answer
    assert received['prompts'] == 2, received['prompts']
    tool_results = received['tool_results_seen']
    assert tool_results and 'revision' in tool_results[0], tool_results
    print('PASS: function-calling 循环跑通（2 轮），工具结果已正确回灌')
    print('  工具返回样例:', tool_results[0][:120])


if __name__ == '__main__':
    main()
