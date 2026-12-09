#!/usr/bin/env bash
# 棉花·辅导班管理 —— 本地维护 + GitHub 为源 → VPS 部署脚本
# 用法: ./deploy/deploy_vps.sh [init|deploy]
#   init   首次：建目录/systemd/nginx/证书/演示数据（幂等，可重跑）
#   deploy 常规：拉 GitHub 最新代码 → 同步前端构建 → 重启 → 读回验证
#
# 纪律（照 deploy_health.sh）：
#   · 代码源 = GitHub origin/main；本地工作区必须干净
#   · 数据库是用户资产 —— **绝不**从本地/仓库覆盖 VPS 的 cotton.db
#   · 不碰存量 nginx default.conf（只新增 class.shanbo.fun.conf）
#   · 每步读回验证，rc≠0 立即停
set -euo pipefail

VPS="${VPS:-ubuntu@81.70.221.162}"
DOMAIN="${DOMAIN:-class.shanbo.fun}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
APP=/home/ubuntu/cotton/app
DATA=/home/ubuntu/cotton/data
STATIC=/home/ubuntu/cotton/static-h5
VENV=/home/ubuntu/cotton/.venv
GATEWAY=172.18.0.1
PORT=8300
MODE="${1:-deploy}"

step(){ echo; echo "===== $* ====="; }
sshv(){ ssh "$VPS" "$@"; }

step "0/6 本地前置检查"
[ -z "$(git -C "$REPO" status --porcelain)" ] || { echo "本地工作区不干净，先 commit"; exit 1; }
git -C "$REPO" fetch origin 2>/dev/null || echo "⚠️ fetch 暂时失败（网络），沿用本地已知的 origin/main 引用"
LOCAL=$(git -C "$REPO" rev-parse HEAD); REMOTE=$(git -C "$REPO" rev-parse origin/main)
[ "$LOCAL" = "$REMOTE" ] || { echo "本地 HEAD ≠ origin/main，先 push/pull"; exit 1; }
echo "origin/main = ${REMOTE:0:8}"

step "1/6 VPS 拉代码（GitHub 为唯一源）"
if [ "$MODE" = "init" ]; then
  sshv "mkdir -p $APP $DATA $STATIC"
  if sshv "[ -d $APP/.git ]"; then sshv "git -C $APP fetch --all && git -C $APP reset --hard origin/main";
  else sshv "git clone -q https://github.com/freezelion/cotton-class.git $APP"; fi
  # 清掉早期 rsync 直接散落在 ~/cotton 的源码副本（只删这几个已知文件，不碰 data/static）
  sshv "rm -rf /home/ubuntu/cotton/server /home/ubuntu/cotton/scripts /home/ubuntu/cotton/run.py /home/ubuntu/cotton/requirements.txt"
else
  sshv "git -C $APP fetch --all && git -C $APP reset --hard origin/main"
fi
sshv "[ -f $APP/server/app.py ] && git -C $APP rev-parse --short HEAD"

step "2/6 前端构建产物同步（本地 uni-app build:h5 → VPS）"
[ -d "$REPO/apps/web/dist/build/h5" ] || { echo "先跑 npm run build:h5"; exit 1; }
rsync -az --delete "$REPO/apps/web/dist/build/h5/" "$VPS:$STATIC/"
sshv "ls $STATIC/index.html && echo static_ok"

step "3/6 Python 依赖"
if ! sshv "[ -x $VENV/bin/python ]"; then sshv "python3 -m venv $VENV"; fi
sshv "$VENV/bin/pip install -q -r $APP/requirements.txt && $VENV/bin/python -c 'import fastapi,uvicorn;print(\"deps_ok\")'"

step "4/6 systemd 单元（仅 init 写入；每次重启）"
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
sshv "curl -sf http://127.0.0.1:$PORT/api/health"

step "5/6 nginx + 证书（仅 init）"
if [ "$MODE" = "init" ]; then
  # ① 先只放 80 段（ACME challenge 可达），签发证书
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
  # ② 通用 hook（sync-all-nginx-certs.sh）会把 live/ 下所有证书同步到 /etc/nginx/ssl/
  sshv "sudo /etc/letsencrypt/renewal-hooks/deploy/sync-all-nginx-certs.sh"
  # ③ 写完整 443 段（proxy_pass 走 geo-network 网关 172.18.0.1，与存量 server 块同款）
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
  sshv "sudo bash -c '$CONF'"
  sshv "sudo docker exec nginx nginx -t && sudo docker exec nginx nginx -s reload"
fi

step "6/6 公网读回验证（真实 https，不是本地 curl）"
curl -sf "https://$DOMAIN/api/health"
echo
curl -s -o /dev/null -w "首页=%{http_code} MIME=%{content_type}\n" "https://$DOMAIN/"

if [ "$MODE" = "init" ]; then
  step "7/7 演示数据（幂等：已注册则跳过）"
  sshv "cd $APP && ../.venv/bin/python scripts/seed_demo.py http://127.0.0.1:$PORT | tail -4"
fi
echo; echo "✅ 部署完成：$DOMAIN"
