<div align="center">

# 棉花 · 辅导班管理

**一家一个账号 · 安排课程与点名 · 记录出勤和剩余课时**

[![在线体验](https://img.shields.io/badge/%E5%9C%A8%E7%BA%BF%E4%BD%93%E9%AA%8C-class.shanbo.fun-1F7A6B?style=for-the-badge&logo=google-chrome&logoColor=white)](https://class.shanbo.fun)
[![License](https://img.shields.io/badge/license-Apache--2.0-1F7A6B?style=for-the-badge)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.9%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![uni-app](https://img.shields.io/badge/uni--app-H5%20%2B%20%E5%BE%AE%E4%BF%A1%E5%B0%8F%E7%A8%8B%E5%BA%8F-2B2B2B?style=for-the-badge&logo=vue.js&logoColor=white)](https://uniapp.dcloud.net.cn/)
[![可访问性](https://img.shields.io/badge/a11y-axe--core%200%20violation-1F7A6B?style=for-the-badge)](https://github.com/dequelabs/axe-core)
[![Star](https://img.shields.io/github/stars/freezelion/cotton-class?style=social)](https://github.com/freezelion/cotton-class/stargazers)
[![Fork](https://img.shields.io/github/forks/freezelion/cotton-class?style=social)](https://github.com/freezelion/cotton-class/network/members)

**[在线体验](https://class.shanbo.fun) · [部署指南](#-自己部署) · [贡献指南](CONTRIBUTING.md) · [提 Issue](https://github.com/freezelion/cotton-class/issues)**

</div>

![棉花 · 辅导班管理 —— 今天 / 日历 / 班级 / 我的 四个页面](docs/images/banner.png)

---

## 这是给谁做的

家里有几个孩子在上辅导班、美术课、游泳课……机构的教务系统太重，也不站在家长视角。
棉花只解决家里那几件事：

- **今天有几节课？** —— 打开就知道，不用翻群消息
- **这节课谁上的？** —— 每个人的课分开记
- **还剩几节？** —— 果汁瓶一眼看完，快见底会提醒
- **临时加一节？** —— 补录一下就行，不用改整张课表

## 特点

| | |
|---|---|
| 🧒 **孩子看得懂** | 动物头像选「我是谁」，生日就是初始 PIN，果汁瓶看剩余课时 |
| 👨‍👩‍👧 **一家一个账号** | 手机+密码注册一次，全家成员一次录入，各自用生日 PIN 操作 |
| ⇄ **共享课时池** | 两个孩子同上一门课 = 共用一个池；也可以**每个时段不同人**（1 对 1 课） |
| 📅 **不用记** | 日历月/周视图 + iCal 订阅到手机日历 + 临时课 |
| 🔓 **开源可自查** | 无隐藏逻辑，单个 SQLite 文件，随时导出自己的数据 |
| 🧩 **双端** | uni-app 单码编译：H5（可添加到手机主屏）+ 微信小程序 |
| ♿ **无障碍** | axe-core WCAG 2.1 AA **0 违规**；允许页面缩放；命中区 ≥44px |
| 🐍 **零外部依赖** | 一个 SQLite 文件就是全部数据，备份 = 复制文件 |

## ✨ 在线体验（免部署，30 秒看到东西）

**[→ class.shanbo.fun](https://class.shanbo.fun)**

- 点「**🎈 一键体验演示**」直接进，无需注册 —— 里面是虚构家庭「棉花家（演示）」的完整示例数据
- 也可以自己注册：手机号 + 密码，注册时**一次录入全家**，其余成员自动分配生日 PIN（可改）
- 想试「新增成员 / 建课 / 打卡 / 反馈」的全套流程，就在演示账号里随便点（演示数据每天凌晨自动复原）

> 演示账号：`13800138008` / `demo-123456`
> 官方实例是项目方提供的便利服务，**不是开源许可的一部分** —— 数据始终在你自己的服务器上。

## 🚀 一键部署

### 方式一：Docker（推荐，一条命令）

```bash
git clone https://github.com/freezelion/cotton-class.git
cd cotton-class

# 前端在镜像里编译（多阶段构建），本机不需要装 node
docker compose -f deploy/docker-compose.yml up -d --build

# 打开看看
open http://127.0.0.1:8300          # 页面与 API 同端口
```

首次构建要在容器里装前端依赖（538 个包，实测约 50 秒）并编译 H5（实测约 5 秒），
加上 Python 依赖与拉基础镜像，**整体几分钟**；之后改代码重build 命中层缓存，几十秒。

镜像里只跑 Python，前端产物是构建期拷进来的（`COTTON_STATIC=/app/static`），
所以单容器单端口同时出 API + 页面 —— 不需要另起 web 服务。

生产环境建议前面挂一层 HTTPS 反代，示例见 [`deploy/Caddyfile.example`](deploy/Caddyfile.example)
（compose 默认只绑 `127.0.0.1:8300`，就是为了让反代挡在前面）。

> **全新部署是空库** —— 注册即用，但没有演示数据。
> 想要官方实例同款样板（虚构家庭 + 3 个班级 + 6 周课次），灌一份：
> ```bash
> docker compose -f deploy/docker-compose.yml exec cotton \
>   python scripts/seed_demo.py http://127.0.0.1:8300
> ```
> 演示家庭可随手改、随手复原：`... exec cotton python scripts/reset_demo.py`。

### 方式二：直接跑（无需 Docker）

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
COTTON_DB=./data/cotton.db .venv/bin/python run.py        # API :8300

# 前端（另开一个终端）
cd apps/web && npm install && npm run dev:h5             # :5173
```

前端双端构建：`npm run build:h5`（网页/PWA）、`npm run build:mp-weixin`（微信小程序）。

### 微信小程序

```bash
cd apps/web && npm run build:mp-weixin
# 用微信开发者工具导入 dist/build/mp-weixin
```

小程序需在 `apps/web/src/manifest.json` 里填你自己的 AppID。

API 地址走**构建期环境变量**（不要改源码）——小程序没有 Cookie，必须用绝对地址 + Bearer：

```bash
cd apps/web
echo 'VITE_API_BASE=https://你的域名' > .env.local   # 该文件已被 git 忽略
npm run build:mp-weixin
```

域名必须是 **HTTPS**，且已在微信公众平台「开发设置 → 服务器域名」里加进 request 合法域名。

## ✨ 功能一览

| 模块 | 说明 |
|---|---|
| 家庭账号 | 手机+密码注册；注册时全家成员一次录入；生日即 PIN（可改）；30 天滑动会话 |
| 选操作人 | 大动物头像 + PIN 键盘；个人票 5 分钟复用，连错 5 次锁 5 分钟 |
| 成员 | 头像可选可改、关系、生日、角色；归档不删历史 |
| 班级 | 总课时池 / 不限次两种模式；多时段；**每时段可单独指定上课的人**；有效期（结束日期）；单价现算 |
| 排课 | 星期多选、按需补生成未来格子、跳过指定日期、归档班级不排新课 |
| 打卡 | 三级默认参加人（时段级 > 班级级 > 全部）、**人次**扣减、昨天补打；彩纸庆祝（遵循 reduced-motion） |
| 临时课 | 今天页 / 班级页都能补录；课次可改时间、时长、日期 |
| 日历 | 月/周视图、临时课虚线、课次状态弹窗、iCal 订阅（中文标题兼容） |
| 反馈 | 提交建议 + 看「大家的反馈」（公开列表，联系方式永不公开，输出自动脱敏） |
| 数据 | JSON 导出；SQLite 单文件；余额/单价永远现算不落库 |

## 🧱 数据模型（为什么这样设计）

规则来自一个家庭半年真实使用打磨出来的，不是拍脑袋：

- **余额永远现算**：`used = COUNT(session_attendees JOIN class_sessions)` —— 按**人次**，两人同上各扣一节
- **共享 vs 专属分开算**，不相加
- **三级默认参加人**：时段级 > 班级级 > 全部 enrolled
- **归档不删历史**：课次与打卡记录永久保留
- **多时段 + 每时段独立成员**：支持「哥哥 20:00、弟弟 19:30」这种 1 对 1 课

## 🔧 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `COTTON_HOST` | `127.0.0.1` | 监听地址 |
| `COTTON_PORT` | `8300` | 监听端口 |
| `COTTON_DB` | `./cotton.db` | SQLite 文件路径 |
| `COTTON_STATIC` | 空 | 前端 H5 构建产物目录；设置后单端口同时出 API + 页面 |
| `COTTON_REG_RATE_PER_HOUR` | `0`（关闭） | 同 IP 每小时注册上限；公开实例建议设 5 |
| `COTTON_SESSION_DAYS` | `30` | 登录态有效期 |
| `COTTON_SLIDE_RENEW_DAYS` | `30` | 滑动续期后的新有效期 |
| `COTTON_SLIDE_THRESHOLD_DAYS` | `7` | 剩余不足这么多天才续期 |
| `COTTON_PIN_TOKEN_TTL` | `300` | 个人视图票 TTL（秒） |
| `COTTON_PIN_FAIL_LIMIT` | `5` | 连错几次锁 |
| `COTTON_PIN_LOCK_MINUTES` | `5` | 锁多久 |
| `COTTON_DEMO_FAMILY` | `棉花家（演示）` | 演示家庭名；改了要同步 `demo_account.json` |
| `COTTON_ASR_URL` | 空 | 语音转写（ASR）服务根地址，OpenAI 兼容口径，例如 `http://<host>:8000/v1`；留空则语音静默降级，点「🎙 说话」不报错、打字照常 |
| `COTTON_ASR_KEY` | 空 | ASR 服务的 Bearer 密钥；留空则不发 `Authorization` 头。只放后端，绝不下发前端 |
| `COTTON_ASR_MODEL` | `Qwen3-ASR-0.6B-MLX-4bit` | ASR 模型名，随音频以 `model` 字段上传 |

### 🎙 启用语音转写（可选）

转写服务要**另跑一个 OpenAI 兼容的 ASR**（如 oMLX 的 `Qwen3-ASR-0.6B`、faster-whisper server），
把三个变量喂给后端即可：

```bash
# ① 服务端自备一个 ASR（示例：oMLX / vLLM 的 OpenAI 兼容端点）
#    确认它有 Qwen3-ASR-0.6B-MLX-4bit 之类的模型，并能用 Bearer 鉴权

# ② 写配置到【仓库外】的文件（别放进 git —— 里面有内网地址和密钥）
mkdir -p ~/.cotton-class && cat > ~/.cotton-class/asr.env <<'EOF'
COTTON_ASR_URL=http://<你的ASR>:8000/v1
COTTON_ASR_KEY=<你的密钥>
COTTON_ASR_MODEL=Qwen3-ASR-0.6B-MLX-4bit
EOF
chmod 600 ~/.cotton-class/asr.env

# ③ 部署（脚本会把它装到 VPS 的 /etc/cotton-class/asr.env，600 权限，
#    systemd 用 EnvironmentFile 引用；文件不存在 = 不启用，语音静默降级）
./deploy/deploy_vps.sh deploy
```

**没配 ASR 也不会坏**：录音按钮照常可点，转写返回空并静默回填，其它功能不受影响。
用 Docker 部署时直接把三个变量写进 `docker-compose.yml` 的 `environment:` 即可。

中文数字也会被解析 —— 「上午十点」「六十分钟」能正确变成 `10:00` / `60` 分钟。

## 📁 目录

```
server/     后端（FastAPI：app / auth / pins / classes / sessions_gen / attendance / payments / settings / ical / feedback）
apps/web/   uni-app 前端（H5/PWA + 微信小程序单码双端）
tests/      pytest 用例（328 条）
tools/      质量门禁（脱敏 / 设计审计 / 对比度 / 可访问性 / 类名语义）
scripts/    演示数据种子、演示家庭复原、反馈状态管理
deploy/     Docker Compose + 反代示例
docs/       架构说明与截图
```

## 🛡️ 安全与隐私

**定位是普通级别**：账号是家庭内部共享标识，不是高敏感隐私系统。

- 凭据用 PBKDF2-SHA256（20 万次），PIN 同样只存哈希
- 所有业务查询强制按家庭隔离（fail-closed），跨家庭一律 404
- 公开端点只有 4 个，白名单写死在代码里且有测试锁住
- 反馈列表**任何情况下不公开联系方式**，输出时正则脱敏（邮箱/手机号/长数字）
- 无短信找回（v1）：忘记密码由家庭 owner 在已登录设备上重置

儿童生日是敏感个人信息：官方实例提供账号注销入口；自部署数据只在你自己的机器上。
详见 [SECURITY.md](SECURITY.md)。

## 🧪 开发与质量门禁

```bash
.venv/bin/python -m pytest -q                  # 328 条回归
.venv/bin/python tools/sanitize_check.py       # 发布前脱敏门（真实人名/号段/内网信息）
cd apps/web
node tools/check-class-names.mjs               # 类名语义唯一
node tools/contrast-check.mjs                 # 对比度（真实配对，0 不达标）
node tools/design-audit.mjs                   # 设计系统体检（野生色 / 字阶 / 命中区）
node tools/a11y-check.mjs                      # axe-core + 多视口回归
```

接线纪律：所有新查询必须带 `family_id`；余额现算；文案语义不可破坏。
见 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [AGENTS.md](AGENTS.md)。

## ❓ 常见问题

**Q：和机构教务系统有什么区别？**
A：那个是给老师排 200 个学生用的重型系统。棉花是给家里几个孩子用的，一个手机号就是全部。

**Q：数据安全吗？**
A：自部署的话数据就是一个 SQLite 文件在你机器上，备份 = 复制文件。没有服务器就没有数据泄露面。

**Q：一定要全家都注册吗？**
A：不用。一家一个账号，注册时把成员都录进去，每个人用生日 PIN 区分身份。

**Q：能给孩子自己用吗？**
A：可以。选「我是谁」输入生日就是 TA 的身份；档案自己看不见别人的（除非你是家长）。

**Q：为什么叫「棉花」？**
A：孩子喜欢棉花糖。logo 是只棉花羊。

## 📄 License

[Apache-2.0](LICENSE) —— 允许商用与闭源衍生，唯一要求是保留版权声明与变更说明。

官方托管实例是项目方提供的便利服务，不构成对官方许可的背书。

## 👥 贡献

欢迎提 Issue 与 PR，尤其这几类：新的排课规则（转班/试听/请假）、更好的家长端交互、翻译、
以及任何「让家长少点一下」的想法。详见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## ⭐ Star 支持

如果这个项目帮到了你，欢迎点个 Star —— 这是对独立维护开源项目最直接的鼓励。
