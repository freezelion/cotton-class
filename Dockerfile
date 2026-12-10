# 多阶段构建：前端在镜像里编译，用户本机不需要 node。
#
# 为什么不让用户自己先 build:h5：
#   那样「docker compose up 一键部署」就是假的 —— 容器起来只有 API、没有页面。
#   多阶段让镜像自带 H5，单端口同时出 API + 页面（靠 COTTON_STATIC）。

# ── Stage 1: 前端（uni-app H5）────────────────────────────────
# ⚠️ node 必须 ≥22.12：@dcloudio/vite-plugin-uni 声明 engines.node >=22.12.0。
#    用 node:20 时构建只是打 EBADENGINE 警告、这次侥幸编过，但属于随时会炸的地基。
FROM node:22-alpine AS web

WORKDIR /web

# 先只复制清单，命中 Docker 层缓存（依赖没变就不重装）
COPY apps/web/package.json ./package.json
RUN npm install --no-audit --no-fund

COPY apps/web/ ./
RUN npm run build:h5


# ── Stage 2: 后端 + 静态托管 ──────────────────────────────────
FROM python:3.11-slim

WORKDIR /app
# ⚠️ COTTON_HOST 必须显式设 0.0.0.0：代码默认绑 127.0.0.1，在容器里只监听回环，
#    端口映射的流量走 eth0 进来 ⇒ 外面 curl 直接 Empty reply（"部署成功但打不开"）。
ENV PYTHONUNBUFFERED=1 \
    COTTON_HOST=0.0.0.0 \
    COTTON_DB=/data/cotton.db \
    COTTON_STATIC=/app/static \
    TZ=Asia/Shanghai

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY server/ ./server/
COPY run.py ./run.py
COPY scripts/ ./scripts/
# 演示家庭复原的账号唯一真相（scripts/reset_demo.py 运行时要读）
COPY demo_account.json ./demo_account.json

# 前端产物 → /app/static（server/app.py 读 COTTON_STATIC 挂到 / 兜底）
COPY --from=web /web/dist/build/h5 ./static

VOLUME /data
EXPOSE 8300
CMD ["python", "run.py"]
