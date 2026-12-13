#!/usr/bin/env bash
# 棉花·辅导班管理 —— 部署脚本
# 原则（用户拍板 2026-12-09）：**部署源 = 本机**，VPS 直接收本机代码；
#   GitHub 只做「同步更新」，与部署解耦 —— 推不上去也能部署，推成功也不自动部署。
# 用法: ./deploy/deploy_vps.sh [init|deploy|sync]
#   init   首次：本机代码 → VPS + systemd + 证书 + nginx + 演示数据（幂等）
#   deploy 常规：本机代码 → VPS → 重启 → 读回验证
#   sync   仅把本机 main 推到 GitHub（独立动作，不影响部署）
#
# 纪律（照 deploy_health.sh）：
#   · 数据库是用户资产 —— **绝不**从本机/仓库覆盖 VPS 的 cotton.db
#   · 不碰存量 nginx default.conf（只新增 cotton-class.conf）
#   · 每步读回验证，rc≠0 立即停
set -euo pipefail

# ★ 2026-12-13 安全审计处置项 #2：源站 IP/SSH 用户名属于内部信息，不写进公开仓库。
#   部署目标从仓库外 ~/.cotton-class/deploy.env 读取（600），或显式 export VPS=... 覆盖。
#   没有配置就明确报错，而不是回退到某个写死的地址。
DEPLOY_ENV_FILE="${COTTON_DEPLOY_ENV:-$HOME/.cotton-class/deploy.env}"
if [ -f "$DEPLOY_ENV_FILE" ]; then
  # shellcheck disable=SC1090
  . "$DEPLOY_ENV_FILE"
fi
: "${VPS:?请先配置部署目标：在 ~/.cotton-class/deploy.env 写 VPS=user@host（或 export VPS=...）}"
DOMAIN="${DOMAIN:-class.shanbo.fun}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
APP=/home/ubuntu/cotton/app
DATA=/home/ubuntu/cotton/data
STATIC=/home/ubuntu/cotton/static-h5
VENV=/home/ubuntu/cotton/.venv
GATEWAY=172.18.0.1
PORT=8300
MODE="${1:-deploy}"

# ★ 2026-12-11：ASR（语音转写）配置 —— **放在仓库外**。
#   理由：cotton-class 是公开开源仓库，ASR 的内网地址与密钥绝不能进 git。
#   本机文件默认 ~/.cotton-class/asr.env（可用 COTTON_ASR_ENV_FILE 覆盖），
#   部署时 scp 到 VPS 的 /etc/cotton-class/asr.env（600），systemd 用
#   EnvironmentFile=- 引用（前面的 - 表示文件不存在时不报错）。
#   没有这个文件 = 不启用 ASR（前端自动走静默降级，功能不受影响）。
ASR_ENV_FILE="${COTTON_ASR_ENV_FILE:-$HOME/.cotton-class/asr.env}"
ASR_ENV_REMOTE=/etc/cotton-class/asr.env
# ★ 2026-12-11：意图理解 LLM 配置（OpenAI 兼容）。规则层优先，只有规则解析不出/带图片才调它。
LLM_ENV_FILE="${COTTON_LLM_ENV_FILE:-$HOME/.cotton-class/llm.env}"
LLM_ENV_REMOTE=/etc/cotton-class/llm.env

step(){ echo; echo "===== $* ====="; }
sshv(){ ssh "$VPS" "$@"; }

# ── sync：仅同步 GitHub，与部署解耦 ──────────────────────
if [ "$MODE" = "sync" ]; then
  step "同步本机 main → GitHub（不影响 VPS）"
  git -C "$REPO" push origin main && echo "✅ 同步完成" || echo "⚠️ GitHub 同步失败（网络），不影响已部署的 VPS"
  exit 0
fi

step "0/6 本机前置检查"
[ -f "$REPO/server/app.py" ] || { echo "找不到 server/app.py（REPO=$REPO）"; exit 1; }
[ -f "$REPO/run.py" ] || { echo "找不到 run.py"; exit 1; }
echo "本机 HEAD = $(git -C "$REPO" rev-parse --short HEAD)"
# 演示账号一致性（唯一真相 demo_account.json ↔ 前端 utils/demo.js）
if [ -f "$REPO/scripts/check_demo_account.py" ]; then
  python3 "$REPO/scripts/check_demo_account.py" || { echo "❌ 演示账号定义不一致，终止部署"; exit 1; }
fi

step "1/6 本机代码 → VPS（rsync；VPS 数据库绝不覆盖）"
sshv "mkdir -p $APP $DATA $STATIC"
# 只推源码文本；排除 git/venv/db/构建产物/缓存 —— data 目录整棵不碰
rsync -az --delete \
  --exclude '.git/' --exclude '.venv/' --exclude 'node_modules/' \
  --exclude '*.db' --exclude '*.db-wal' --exclude '*.db-shm' \
  --exclude '__pycache__/' --exclude '.pytest_cache/' \
  --exclude 'apps/web/dist/' --exclude 'cotton-class-taskbooks/' \
  "$REPO/" "$VPS:$APP/"
sshv "test -f $APP/server/app.py && echo code_ok"

step "2/6 前端构建产物同步（本地 build:h5 → VPS）"
[ -d "$REPO/apps/web/dist/build/h5" ] || { echo "先跑 npm run build:h5"; exit 1; }
rsync -az --delete "$REPO/apps/web/dist/build/h5/" "$VPS:$STATIC/"
sshv "test -f $STATIC/index.html && echo static_ok"

step "3/6 Python 依赖"
if ! sshv "[ -x $VENV/bin/python ]"; then sshv "python3 -m venv $VENV"; fi
# ⚠️ 自检必须覆盖【全部】运行期依赖：漏一个就等于部署出一个起不来的服务。
#    （2026-12-11 实测：python-multipart 漏了 —— FastAPI 收文件必需，
#      缺它时服务启动即 ImportError，但本机有、线上没有，只靠肉眼看不出来。）
sshv "$VENV/bin/pip install -q -r $APP/requirements.txt && $VENV/bin/python -c 'import fastapi,uvicorn,multipart;print(\"deps_ok\")'"

step "4/6 systemd 单元（仅 init 写入；每次重启）"
# ★ ASR 配置（可选）：本机有 ~/.cotton-class/asr.env 就推到 VPS（600）。
#   没有 = 不启用 ASR（静默降级，不影响其它功能）。
if [ -f "$ASR_ENV_FILE" ]; then
  sshv "sudo mkdir -p \$(dirname $ASR_ENV_REMOTE) && sudo install -m 600 /dev/null $ASR_ENV_REMOTE"
  scp -q "$ASR_ENV_FILE" "$VPS:/tmp/cotton-asr.env"
  sshv "sudo install -m 600 /tmp/cotton-asr.env $ASR_ENV_REMOTE && rm -f /tmp/cotton-asr.env"
  echo "asr_env_ok（$(grep -cE '^COTTON_ASR_' "$ASR_ENV_FILE") 项，值不打印）"
else
  echo "未找到 $ASR_ENV_FILE → 不启用 ASR（静默降级）"
fi
# LLM（意图理解）配置：同样仓库外、同样 600、同样不进 git
if [ -f "$LLM_ENV_FILE" ]; then
  sshv "sudo mkdir -p \$(dirname $LLM_ENV_REMOTE) && sudo install -m 600 /dev/null $LLM_ENV_REMOTE"
  scp -q "$LLM_ENV_FILE" "$VPS:/tmp/cotton-llm.env"
  sshv "sudo install -m 600 /tmp/cotton-llm.env $LLM_ENV_REMOTE && rm -f /tmp/cotton-llm.env"
  echo "llm_env_ok（$(grep -cE '^COTTON_LLM_' "$LLM_ENV_FILE") 项，值不打印）"
else
  echo "未找到 $LLM_ENV_FILE → 不启用 LLM（意图只走规则层）"
fi
if [ "$MODE" = "init" ]; then
  UNIT="cat > /etc/systemd/system/cotton-class.service <<'EOF'
[Unit]
Description=Cotton Class (family tutoring hours)
After=network-online.target
[Service]
User=ubuntu
WorkingDirectory=$APP
Environment=COTTON_HOST=0.0.0.0
Environment=COTTON_PORT=$PORT
Environment=COTTON_DB=$DATA/cotton.db
Environment=COTTON_STATIC=$STATIC
Environment=COTTON_REG_RATE_PER_HOUR=5
Environment=COTTON_TRUST_PROXY=1
EnvironmentFile=-$ASR_ENV_REMOTE
EnvironmentFile=-$LLM_ENV_REMOTE
ExecStart=$VENV/bin/python run.py
Restart=always
RestartSec=5
[Install]
WantedBy=multi-user.target
EOF"
  sshv "sudo bash -c '$UNIT'"
  sshv "sudo systemctl daemon-reload && sudo systemctl enable cotton-class"
fi
sshv "sudo systemctl restart cotton-class && sleep 2 && systemctl is-active cotton-class"
sshv "curl -sf http://127.0.0.1:$PORT/api/health >/dev/null && echo health_ok"

step "5/6 nginx + 证书（仅 init）"
if [ "$MODE" = "init" ]; then
  CONF80="cat > /etc/nginx/conf.d/cotton-class.conf <<'EOF'
server {
    listen 80;
    server_name $DOMAIN;
    location /.well-known/acme-challenge/ { root /usr/share/myshare; }
    location / { return 301 https://\$host\$request_uri; }
}
EOF"
  sshv "sudo bash -c '$CONF80'"
  sshv "sudo docker exec nginx nginx -t && sudo docker exec nginx nginx -s reload"
  sshv "sudo certbot certonly --webroot -w /home/ubuntu/myshare -d $DOMAIN --cert-name $DOMAIN --key-type ecdsa --non-interactive --agree-tos"
  sshv "sudo /etc/letsencrypt/renewal-hooks/deploy/sync-all-nginx-certs.sh"
  CONF="cat > /etc/nginx/conf.d/cotton-class.conf <<'EOF'
server {
    listen 80;
    server_name $DOMAIN;
    location /.well-known/acme-challenge/ { root /usr/share/myshare; }
    location / { return 301 https://\$host\$request_uri; }
}
server {
    listen 443 ssl;
    server_name $DOMAIN;
    ssl_certificate /etc/nginx/ssl/${DOMAIN}_bundle.pem;
    ssl_certificate_key /etc/nginx/ssl/${DOMAIN}.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    client_max_body_size 8m;
    include /etc/nginx/conf.d/noindex.inc;
    location / {
        proxy_pass http://$GATEWAY:$PORT/;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }
}
EOF"
  CONF_B64=$(printf '%s' "$CONF" | base64 | tr -d '\n')
  sshv "echo $CONF_B64 | base64 -d | sudo tee /etc/nginx/conf.d/cotton-class.conf >/dev/null"
  sshv "sudo docker exec nginx nginx -t && sudo docker exec nginx nginx -s reload"
fi

step "6/6 公网读回验证（真实 https）"
curl -sf "https://$DOMAIN/api/health"
echo
curl -s -o /dev/null -w "首页=%{http_code} MIME=%{content_type}\n" "https://$DOMAIN/"

if [ "$MODE" = "init" ]; then
  step "7/7 演示数据（幂等）"
  sshv "cd $APP && ../.venv/bin/python scripts/seed_demo.py http://127.0.0.1:$PORT | tail -4"
fi
echo; echo "✅ 部署完成（源=本机）：https://$DOMAIN"
