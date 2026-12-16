"""允许 python -m provider 启动曲源服务。"""
import uvicorn
from .music_provider import app

if __name__ == '__main__':
    uvicorn.run(app, host='127.0.0.1', port=18896)
