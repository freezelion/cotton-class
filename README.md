# 棉花 · 辅导班管理

> 一家人一个账号，选人定操作 —— 给有孩子的家庭用的轻量课时管理工具。
> 免费 · 开源(Apache-2.0) · 免部署（官方实例可直接注册使用）· 微信小程序 + 可安装的网页。

![班级卡：果汁瓶余额与共享池](docs/images/班级卡.png)

## 为什么做这个

市面上课时管理几乎都是**机构教务系统**（重型、面向老师）。棉花反过来：从**家长视角**出发——
家里几个孩子的课、谁在上、还剩几节、今天有没有课。数据模型来自一个家庭半年真实使用打磨出的规则：
共享课时池、多时段排课、两级参与人、余额现算、按需补生成、归档不删历史。

- 🧒 **孩子看得懂**：动物头像选「我是谁」，生日就是初始 PIN，果汁瓶看剩余课时
- 👨‍👩‍👧 **一家人一号**：手机+密码注册一次，全家成员一屏录入，各自用生日 PIN 操作
- 📅 **不用记**：日历月/周视图 + 可订阅 iCal 到手机日历
- 🔓 **开源可自查**：无隐藏逻辑，单 SQLite 文件，随时导出自己的数据
- 🧩 **双端**：uni-app 单码编译微信小程序与 H5（PWA 可添加到主屏）

## 立即体验（免部署）

官方实例：<https://class.shanbo.fun>（以实际部署为准）
演示账号：`13800138008` / `demo-123456`（虚构数据，可随时重置）

## 自己部署（Docker）

```bash
git clone <repo-url> cotton-class && cd cotton-class
docker compose -f deploy/docker-compose.yml up -d --build
# 前端静态资源：npm run build:h5 后设置环境变量 COTTON_STATIC 指向 dist/build/h5，
# 单容器同端口出页面；生产环境在前面挂 Caddy/Nginx 做 HTTPS（见 deploy/Caddyfile.example）
```

不用 Docker 也可以：

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
COTTON_DB=./cotton.db .venv/bin/python run.py          # API :8300
cd apps/web && npm install && npm run dev:h5           # 前端 :5173
```

前端双端构建：`npm run build:h5`（网页/PWA）、`npm run build:mp-weixin`（微信小程序）。

## 功能一览

| 模块 | 说明 |
|---|---|
| 家庭账号 | 手机+密码注册；注册时全家成员一次录入；生日即 PIN（可改）；30 天滑动会话 |
| 选操作人 | 大动物头像 + PIN 键盘（云朵按钮）；个人票 5 分钟复用，连续 5 次错锁 5 分钟 |
| 班级 | 总课时池 / 不限次两种模式；可多时段；两人以上共用同一池（标 ⇄）；单价现算 |
| 排课 | 星期 chips 选课、按需补生成未来格子、跳过指定日期、归档班级不排新课 |
| 打卡 | 三级默认参加人、人次唯一防重、昨天补打；彩纸庆祝动画（遵循 reduced-motion） |
| 日历 | 月/周视图、临时课虚线、课次状态弹窗、iCal 订阅（中文标题兼容） |
| 数据 | JSON 导出；SQLite 单文件；余额/单价永远现算不落库 |

## 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `COTTON_HOST` | `127.0.0.1` | 监听地址 |
| `COTTON_PORT` | `8300` | 监听端口 |
| `COTTON_DB` | `./cotton.db` | SQLite 文件路径 |
| `COTTON_STATIC` | 空 | 前端 H5 构建产物目录；设置后单端口同时出 API + 页面 |
| `COTTON_REG_RATE_PER_HOUR` | `0`（关闭） | 同 IP 每小时注册上限；官方托管实例设 5 |
| `COTTON_SESSION_DAYS` | `30` | 登录态有效期 |
| `COTTON_SLIDE_RENEW_DAYS` | `30` | 滑动续期后的新有效期 |
| `COTTON_SLIDE_THRESHOLD_DAYS` | `7` | 剩余不足这么多天才续期 |
| `COTTON_PIN_TOKEN_TTL` | `300` | 个人视图票 TTL（秒） |
| `COTTON_PIN_FAIL_LIMIT` | `5` | 连错几次锁 |
| `COTTON_PIN_LOCK_MINUTES` | `5` | 锁多久 |

## 目录

```
server/   后端（FastAPI：app / auth / pins / classes / sessions_gen / attendance / payments / settings / ical）
apps/web/ uni-app 前端（H5/PWA + 微信小程序单码双端）
tests/    pytest 用例（142 条）
tools/    发布前脱敏门
scripts/  演示数据种子
deploy/   Docker Compose + 反代示例
docs/     架构说明
```

## 安全与隐私

**定位是普通级别**：账号是家庭内部共享标识，不是高敏感隐私系统。凭据用 PBKDF2-SHA256（20 万次），
PIN 同样只存哈希，所有业务查询强制按家庭隔离（fail-closed）。无短信找回（v1），
忘记密码由家庭 owner 在已登录设备上重置。详见 [SECURITY.md](SECURITY.md)。

儿童生日是敏感个人信息：官方实例提供账号注销入口；自部署数据只在你自己的机器上。

## 开发

```bash
.venv/bin/python -m pytest -q                 # 142 测试
.venv/bin/python tools/sanitize_check.py      # 发布前脱敏门（真实人名/号段/内网信息）
```

接线纪律：所有新查询必须带 `family_id`；余额现算；文案语义不可破坏。见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## License

Apache-2.0 —— 见 [LICENSE](LICENSE)。官方托管实例是项目方提供的便利服务，不是开源许可的一部分。
