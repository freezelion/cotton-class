# 架构（S0 后端地基 + S1 课时核心）

## 分层图

```
                    ┌───────────────────────────────────────┐
   HTTP 请求 ─────▶ │ app.py  路由 + 鉴权闸门（中间件）     │
                    │   · fail-closed：/api/* 除白名单外     │
                    │     一律要登录态，否则 401              │
                    │   · 白名单写死：/api/health            │
                    │     /api/register /api/login          │
                    └───────────────┬───────────────────────┘
                                    │
        ┌───────────────────────────┼───────────────────────────┐
        ▼                           ▼                           ▼
┌───────────────┐        ┌──────────────────┐        ┌──────────────────┐
│ auth.py       │        │ pins.py          │        │ deps.py          │
│ 注册/登录/登出 │        │ 生日 PIN + 视图票 │        │ 登录态 → 家庭上下文│
│ 单事务建号    │        │ 锁/弱 PIN/改 PIN  │        │ current_family() │
└───────┬───────┘        └────────┬─────────┘        └────────┬─────────┘
        │                         │                           │
        └────────────┬────────────┴───────────────────────────┘
                     ▼
        ┌──────────────────┐        ┌──────────────────┐
        │ security.py      │        │ db.py            │
        │ PBKDF2-SHA256    │        │ WAL/外键/Row     │
        │ 200000 迭代      │        │ ensure_schema()  │
        │ pbkdf2$salt$dk   │        │ 幂等建表         │
        └──────────────────┘        └────────┬─────────┘
                                            ▼
                                     SQLite（单文件）
```

规则：
- 业务查询**强制带 `family_id`**；每张业务表都有 `family_id` 索引。
- 时间一律**本地时间字符串** `YYYY-MM-DD HH:MM:SS`（+08:00 语义）。
- JSON 列存 TEXT，读写经 `db.json_loads` / `db.json_dumps`（None-safe）。
  ⚠️ **JSON 列必须先解析再用**（`helpers.id_list` / `helpers.json_list` 是唯一入口；
  直接对原始字符串求 `len` 是本项目历史事故）。
- 金额整数元；余额现算不落库。
- **列表函数禁 N+1**：聚合一律批量 `GROUP BY`（见 `classes._used_counts` /
  `_payment_summaries`、`payments.payment_summaries`）。

## S1 课时核心分层（新增模块）

```
   /api/classes*  /api/sessions*  /api/payments*  /api/settings  /api/ical*
        │                │                │               │            │
        ▼                ▼                ▼               ▼            ▼
┌───────────────┐  ┌───────────────┐  ┌───────────┐  ┌──────────┐  ┌──────────┐
│ classes.py    │  │ sessions_gen  │  │ payments  │  │ settings │  │ ical.py  │
│ 班级 CRUD     │  │ .py 补生成    │  │ .py 多笔  │  │ .py      │  │ .ics     │
│ slots/派生指标│  │ 六道护栏/临时课│  │ 缴费汇总  │  │ 复合键   │  │ 能力 URL │
└───────┬───────┘  └───────┬───────┘  └─────┬─────┘  └────┬─────┘  └────┬─────┘
        │                  │                │             │             │
        └──────────────────┴────────────────┴─────────────┴─────────────┘
                                    ▼
                    ┌───────────────────────────────┐
                    │ attendance.py（人次打卡）      │
                    │ helpers.py（JSON/时间/哨兵）   │
                    │ deps.current_family() 鉴权     │
                    └───────────────────────────────┘
```

鉴权：S1 新增端点**全部**挂 `current_family` 依赖（fail-closed）。
唯一例外是 `GET /ical/{token}.ics` —— 它是**能力 URL**（日历 App 免登录）；
若请求带**别的家庭**的登录态，一律 404（跨家庭拿不到数据）。

## S1 课时核心语义

| 主题 | 口径 | 落在哪 |
| --- | --- | --- |
| 余额 | 现算：`used` / `sessions_left` / `quota_text`（不限） | `classes.compute_remaining` |
| 共享池 | `shared = len(解析后的 enrolled_student_ids) > 1`；合计分 `total_sessions_left`（专属）/ `shared_left`（共享），**两口径不相加** | `classes.member_balance` |
| 多时段 | `slots=[{days:[weekday 0-6], time:"HH:MM", duration, default_attendee_ids}]`；空则回落 `weekday_mask + start_time`；**改 slots 同步重算 weekday_mask** | `helpers.effective_slots` |
| 默认参加人 | 三级回落：时段级 > 班级级 > 全部 enrolled | `sessions_gen.resolve_default_attendees` |
| 按需补生成 | 六道护栏：仅 active / 跨度裁 400 天 / 过去不写 / 尊重 skip_dates+end_date / `INSERT OR IGNORE` 幂等 / 同批 `(date,time)` 去重 | `sessions_gen.ensure_sessions_range` |
| 软删除 | `status='archived'`；历史查询**默认含归档**，排课/日历视图 `include_archived=False` | `classes.archive_class` / `sessions_gen.list_sessions` |
| 临时课 | `source='manual'` 走同一张 session 表（天然计人次）；只允许删 manual；auto 拒绝删除（提示用跳过日） | `sessions_gen.create_manual_session` / `delete_manual_session` |
| 部分更新 | `_UNSET` 哨兵：**不传 = 保持**，显式 `null` = 清空；必填字段空串 → 400 | `helpers.UNSET` / `classes.update_class` |
| 缴费 | 多笔**追加**流水不覆盖；`payment_summary={total_amount,payment_count,latest_payment}` | `payments.py` |
| 派生指标 | None-safe：单价缺任一 → None（前端整块不渲染）；已投入/剩余价值链式依赖单价；`freq_per_week` 按星期**去重**；除零 → None 不 500 | `classes.compute_metrics` |
| 设置 | `(family_id, key)` 复合主键；按默认值类型强转；脏值回落默认；只接受白名单 key | `settings.py` |
| iCal | `GET /ical/{token}.ics` 免登录（token=uuid4，撤销=软删）；`DTSTART;TZID=Asia/Shanghai` 6 位时间；文件名 latin-1 安全化 + `filename*=UTF-8''`；只订阅**未来未打卡**格子 | `ical.py` |

## API 端点表（S2 前端契约）

```
POST   /api/register | /api/login | /api/logout | GET /api/me | GET /api/health
POST   /api/pin/verify | POST /api/pins/{member_id}/set | GET /api/pins/{member_id}/status

GET    /api/classes?include_archived&member_id
POST   /api/classes
GET    /api/classes/{id}
PUT    /api/classes/{id}          ← 哨兵语义（不传=保持 / null=清空）
DELETE /api/classes/{id}          ← 归档（软删）

GET    /api/sessions?from&to&class_id&member_id&include_archived   ← 按 range 补生成
POST   /api/sessions              ← 临时课（source=manual）
DELETE /api/sessions/{id}         ← 只允许删 manual
POST   /api/sessions/{id}/attendees/{member_id}    ← 打卡（幂等）
DELETE /api/sessions/{id}/attendees/{member_id}    ← 取消打卡
PUT    /api/sessions/{id}/attendees                ← 全量替换 {member_ids:[]}
GET    /api/sessions/{id}/attendees/default        ← 应到成员（三级回落）

GET    /api/classes/{id}/payments
POST   /api/classes/{id}/payments    ← 追加一笔
GET    /api/payments?class_id

GET    /api/settings
POST   /api/settings                ← 白名单 key

POST   /api/ical/subscriptions
GET    /api/ical/subscriptions
GET    /api/ical/subscriptions/{token}
DELETE /api/ical/subscriptions/{token}   ← 撤销（软删）
GET    /ical/{token}.ics             ← 免登录订阅源（能力 URL）

GET    /api/members/{id}/balance     ← 专属/共享两口径余额（S2 学员卡用）
```

## 身份三层模型

| 层 | 手段 | 产出 | 生命周期 |
| --- | --- | --- | --- |
| **L1 账号层** | 手机号 + 密码登录 | **定家庭**（一个账号 = 一个家庭） | session 30 天；剩余 < 7 天自动续到 30 天 |
| **L2 成员层** | 成员档案（无独立账号） | 成员是谁（姓名/关系/生日/角色） | 长期；归档只是软删 |
| **L3 操作层** | 选「我是谁」+ 本人 PIN | **个人视图票** `pin_token` | TTL 300 秒，**可重复使用** |

一句话：**登录定家庭，选人定操作。**

- 注册人 = owner（管理员）：可改任何人的 PIN、查任何成员的 PIN 状态。
- **持票人即操作人**（PIN ≈ 身份）：带着某成员的有效票（`X-Pin-Token` 或 body
  `pin_token`）时，只能改**这个成员自己**的 PIN；改别人的 PIN 必须是 owner 身份
  （不带票 = 家庭账号 = owner）。
- 默认 PIN = 生日 MMDD；命中弱 PIN 黑名单 → 退 YYMMDD；连错 5 次锁 5 分钟
  （锁定期内**正确 PIN 也拒** 423）。
- PIN ≈ 身份，不是权限：验过 PIN = 你现在就是这个人。
