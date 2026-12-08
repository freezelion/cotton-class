"""本地起服务。

    python run.py                 # http://127.0.0.1:8300
    COTTON_PORT=9000 python run.py # 换端口
    COTTON_DB=/tmp/cotton.db python run.py

（自部署最简形态：pip install -r requirements.txt && python run.py）
"""

import uvicorn

from server import config

if __name__ == "__main__":
    uvicorn.run("server.app:app", host=config.host(), port=config.port(),
                log_level="info")
