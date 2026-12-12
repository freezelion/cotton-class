"""数据层：SQLite 连接、事务、幂等建表。

约定（全局铁律）：
  · 时间一律**本地时间字符串** `YYYY-MM-DD HH:MM:SS`（+08:00 语义）；
    建表默认值用 `datetime('now','localtime')`。
  · JSON 列（slots / skip_dates / default_attendee_ids / enrolled_student_ids）
    存 **TEXT**，读写一律经 `json_loads` / `json_dumps`（None-safe：None→None，
    不是字符串 'null'）。
  · **每张业务表都带 family_id 且建索引**；所有业务查询强制带 family_id。
  · 主键类型：账号/家庭/成员/成员PIN/session/新护栏表（agent_audit_log、
    agent_suggestions）= uuid4 TEXT；幂等键表 = (key, family_id) 复合主键、
    建议权重表 = (family_id, kind) 复合主键；
    业务表（classes/class_sessions/session_attendees/payments/class_slot_skips）
    = INTEGER AUTOINCREMENT。

关于 CHECK 约束：**只在 CREATE TABLE 里写**，不做 ALTER 场景依赖。
角色等枚举值的合法性由业务层归一后再入库（见 auth.py 的 `_normalize_role`）。
"""

import json
import os
import sqlite3
import time
from contextlib import contextmanager

from . import config

# ── 时间 ────────────────────────────────────────────────
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def now_str() -> str:
    """当前本地时间字符串（`YYYY-MM-DD HH:MM:SS`）。"""
    return time.strftime(TIME_FORMAT, time.localtime())


def parse_time(value):
    """把本地时间字符串解析成时间戳；解析不了返回 None。"""
    if not value:
        return None
    try:
        return time.mktime(time.strptime(str(value), TIME_FORMAT))
    except (TypeError, ValueError):
        return None


def to_time_str(timestamp) -> str:
    """时间戳 → 本地时间字符串。"""
    return time.strftime(TIME_FORMAT, time.localtime(timestamp))


# ── JSON 读写（None-safe）────────────────────────────────
def json_loads(raw):
    """TEXT → Python 对象。None/空串 → None；脏值 → None（不抛异常）。"""
    if raw is None:
        return None
    if isinstance(raw, (list, dict)):
        return raw
    text = str(raw).strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def json_dumps(value):
    """Python 对象 → TEXT。None → None（不是 'null'）。"""
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False)


# ── 连接 ────────────────────────────────────────────────
def connect(path=None) -> sqlite3.Connection:
    """开一个连接：WAL + 外键 + Row 行工厂。

    · `journal_mode=WAL`：读写不互相阻塞（家庭平板 + 手机同时打卡）。
    · `foreign_keys=ON`：**默认关闭**，必须显式打开，否则级联删除不生效。
    · `row_factory=sqlite3.Row`：按列名取值，不记下标。
    · `isolation_level=None`：autocommit，写事务由 `transaction()` 显式控制
      （注册要求「全成功或全回滚」，不能靠隐式事务的运气）。
    """
    target = path or config.db_path()
    parent = os.path.dirname(os.path.abspath(target))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(target, timeout=10.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


@contextmanager
def transaction(conn=None):
    """写事务：成功 COMMIT，异常整体 ROLLBACK（不残留半截数据）。"""
    own = conn is None
    conn = conn if conn is not None else connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        if own:
            conn.close()


# ── 建表 ────────────────────────────────────────────────
SCHEMA_SQL = """
-- ── 账号 / 家庭 / 成员 ─────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
    id                  TEXT PRIMARY KEY,               -- uuid4
    phone               TEXT NOT NULL UNIQUE,          -- 手机号 = 账号（一家一号）
    password_hash       TEXT NOT NULL,                 -- pbkdf2$salt$dk
    nickname            TEXT,
    status              TEXT DEFAULT 'active',
    must_change_password INTEGER DEFAULT 0,
    created_at          TEXT DEFAULT (datetime('now','localtime')),
    updated_at          TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS families (
    id              TEXT PRIMARY KEY,                   -- uuid4
    name            TEXT NOT NULL,
    owner_user_id   TEXT NOT NULL,                     -- 注册人 = 管理员
    created_at      TEXT DEFAULT (datetime('now','localtime')),
    FOREIGN KEY (owner_user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS members (
    id              TEXT PRIMARY KEY,                   -- uuid4
    family_id       TEXT NOT NULL,
    name            TEXT NOT NULL,
    relation        TEXT,
    birth_date      TEXT,                              -- YYYY-MM-DD（同时是初始 PIN 的来源）
    role            TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('student','parent')),
    is_owner        INTEGER DEFAULT 0,
    avatar_color    TEXT,
    avatar          TEXT,                              -- 动物头像 emoji（可空，缺省 = 首字头像）
    archived_at     TEXT,
    created_at      TEXT DEFAULT (datetime('now','localtime')),
    FOREIGN KEY (family_id) REFERENCES families(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_members_family ON members(family_id);

-- ── 成员 PIN（生日 PIN）──────────────────────────────────
CREATE TABLE IF NOT EXISTS member_pins (
    member_id     TEXT PRIMARY KEY,                     -- = members.id
    pin_hash      TEXT NOT NULL,                       -- pbkdf2$salt$dk（与密码同一函数）
    is_default    INTEGER DEFAULT 1,                   -- 1 = 还没改过（仍是生日）
    fail_count    INTEGER DEFAULT 0,                   -- 连续失败次数
    locked_until  TEXT,                                -- 锁到几点（本地时间串）
    updated_at    TEXT DEFAULT (datetime('now','localtime')),
    updated_by    TEXT,
    FOREIGN KEY (member_id) REFERENCES members(id) ON DELETE CASCADE
);

-- ── 登录会话 ────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS sessions (
    token         TEXT PRIMARY KEY,                     -- urlsafe 随机串
    user_id       TEXT NOT NULL,
    device        TEXT,
    created_at    TEXT DEFAULT (datetime('now','localtime')),
    expires_at    TEXT,                                -- 本地时间串
    last_seen_at  TEXT DEFAULT (datetime('now','localtime')),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

-- ── 业务表（family_id 必带 + 必建索引）───────────────────
CREATE TABLE IF NOT EXISTS classes (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    family_id            TEXT NOT NULL,
    name                 TEXT NOT NULL,
    institution          TEXT,
    mode                 TEXT NOT NULL DEFAULT 'sessions' CHECK (mode IN ('sessions','unlimited')),
    total_sessions       INTEGER,
    weekday_mask         INTEGER DEFAULT 0,
    start_time           TEXT,
    duration_min         INTEGER,
    slots                TEXT,                         -- JSON 文本
    skip_dates           TEXT,                         -- JSON 文本
    default_attendee_ids TEXT,                         -- JSON 文本
    enrolled_student_ids TEXT NOT NULL DEFAULT '[]',   -- JSON 文本
    price_cny            INTEGER,
    start_date           TEXT,
    end_date             TEXT,
    status               TEXT NOT NULL DEFAULT 'active',
    note                 TEXT,
    created_at           TEXT DEFAULT (datetime('now','localtime')),
    updated_at           TEXT DEFAULT (datetime('now','localtime')),
    FOREIGN KEY (family_id) REFERENCES families(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_classes_family ON classes(family_id);

CREATE TABLE IF NOT EXISTS class_sessions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    class_id     INTEGER NOT NULL,
    family_id    TEXT NOT NULL,
    plan_date    TEXT NOT NULL,                        -- YYYY-MM-DD
    plan_time    TEXT NOT NULL,                        -- HH:MM
    duration_min INTEGER,
    note         TEXT,
    is_modified  INTEGER DEFAULT 0,
    source       TEXT NOT NULL DEFAULT 'auto' CHECK (source IN ('auto','manual')),
    created_at   TEXT DEFAULT (datetime('now','localtime')),
    UNIQUE (class_id, plan_date, plan_time),
    FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_class_sessions_family ON class_sessions(family_id);
CREATE INDEX IF NOT EXISTS idx_class_sessions_family_date ON class_sessions(family_id, plan_date);

CREATE TABLE IF NOT EXISTS session_attendees (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   INTEGER NOT NULL,
    family_id    TEXT NOT NULL,
    member_id    TEXT NOT NULL,                        -- = members.id（uuid4 TEXT）
    attended_at  TEXT DEFAULT (datetime('now','localtime')),
    note         TEXT,
    UNIQUE (session_id, member_id),
    FOREIGN KEY (session_id) REFERENCES class_sessions(id) ON DELETE CASCADE,
    FOREIGN KEY (member_id) REFERENCES members(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_attendees_family ON session_attendees(family_id);
CREATE INDEX IF NOT EXISTS idx_attendees_session ON session_attendees(session_id);
CREATE INDEX IF NOT EXISTS idx_attendees_member ON session_attendees(member_id);

CREATE TABLE IF NOT EXISTS payments (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    class_id       INTEGER NOT NULL,
    family_id      TEXT NOT NULL,
    amount_cny     INTEGER NOT NULL DEFAULT 0,          -- 金额整数元
    paid_at        TEXT NOT NULL,                       -- YYYY-MM-DD
    sessions_added INTEGER,
    valid_from     TEXT,
    valid_until    TEXT,
    note           TEXT,
    created_at     TEXT DEFAULT (datetime('now','localtime')),
    FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_payments_family ON payments(family_id);
CREATE INDEX IF NOT EXISTS idx_payments_class ON payments(class_id);

CREATE TABLE IF NOT EXISTS class_slot_skips (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    class_id    INTEGER NOT NULL,
    family_id   TEXT NOT NULL,
    slot_index  INTEGER,
    plan_date   TEXT NOT NULL,
    reason      TEXT,
    created_at  TEXT DEFAULT (datetime('now','localtime')),
    FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_slot_skips_family ON class_slot_skips(family_id);
CREATE INDEX IF NOT EXISTS idx_slot_skips_class ON class_slot_skips(class_id);

CREATE TABLE IF NOT EXISTS app_settings (
    family_id  TEXT NOT NULL,
    key        TEXT NOT NULL,
    value      TEXT,
    updated_at TEXT DEFAULT (datetime('now','localtime')),
    PRIMARY KEY (family_id, key)
);
CREATE INDEX IF NOT EXISTS idx_app_settings_family ON app_settings(family_id);

CREATE TABLE IF NOT EXISTS ical_subscriptions (
    token      TEXT PRIMARY KEY,
    family_id  TEXT NOT NULL,
    class_scope TEXT,
    name       TEXT,
    revoked_at TEXT,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_ical_family ON ical_subscriptions(family_id);

-- ── AI 护栏（审计只增不改 / 幂等键）───────────────────────
-- AI 动作审计（只增不改）：谁（actor）在什么时候、经哪个渠道、
-- AI 建议了什么（preview）、用户确认后执行了什么（result）、影响几条。
CREATE TABLE IF NOT EXISTS agent_audit_log (
    id            TEXT PRIMARY KEY,          -- uuid4 hex
    family_id     TEXT NOT NULL,
    actor_id      TEXT,                      -- 触发者的 member_id（可空：家庭会话未选人）
    channel       TEXT NOT NULL,             -- 'intent_draft' | 'intent_confirm' | ...
    action        TEXT NOT NULL,             -- 'draft_class' | 'create_class' | ...
    preview_json  TEXT,                      -- AI 建议的草案（脱敏后）
    result_json   TEXT,                      -- 执行结果摘要（脱敏后）
    affected      INTEGER DEFAULT 0,         -- 影响条数
    confirmed     INTEGER DEFAULT 0,         -- 1=用户明确确认过
    created_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_agent_audit_family ON agent_audit_log(family_id, created_at);

-- 幂等键：agent 触发的写操作重试不重复生效
CREATE TABLE IF NOT EXISTS idempotency_keys (
    key           TEXT NOT NULL,
    family_id     TEXT NOT NULL,
    action        TEXT NOT NULL,
    request_hash  TEXT NOT NULL,             -- 请求体 hash（不含 confirm 字段）
    result_json   TEXT,                      -- 首次执行结果（replay 时原样返回）
    created_at    TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    PRIMARY KEY (key, family_id)
);

-- ── 主动建议（事件触发 → 生成 → 展示 → 用户反应 → 权重学习）────
-- 建议是「追加」不是「放行」：任何业务逻辑不得依赖建议存在与否。
CREATE TABLE IF NOT EXISTS agent_suggestions (
    id            TEXT PRIMARY KEY,          -- uuid4 hex
    family_id     TEXT NOT NULL,
    kind          TEXT NOT NULL,             -- 'sessions_low' | 'missed_streak' | ...
    title         TEXT NOT NULL,             -- 一句话（用户直接看到）
    detail        TEXT,                      -- 依据说明（含具体数字）
    evidence_json TEXT,                      -- 触发依据的原始数据（脱敏）
    action_json   TEXT,                      -- 建议的动作描述（前端据此渲染按钮）
    score         REAL NOT NULL DEFAULT 0.5, -- 该类型的用户偏好权重 0~1
    status        TEXT NOT NULL DEFAULT 'shown'
                  CHECK (status IN ('shown','adopted','dismissed','expired')),
    shown_at      TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    responded_at  TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_suggestions_family ON agent_suggestions(family_id, created_at);

-- 每 family 每类型一行；enabled=1 才允许展示（默认全关，由 U2 初始化两行开启）
CREATE TABLE IF NOT EXISTS agent_suggestion_weights (
    family_id       TEXT NOT NULL,
    kind            TEXT NOT NULL,
    weight          REAL NOT NULL DEFAULT 0.5,
    shown_count     INTEGER NOT NULL DEFAULT 0,
    adopted_count   INTEGER NOT NULL DEFAULT 0,
    dismissed_count INTEGER NOT NULL DEFAULT 0,
    enabled         INTEGER NOT NULL DEFAULT 0,  -- 1=开启；默认关闭，保守起见
    updated_at      TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    PRIMARY KEY (family_id, kind)
);

-- 家庭长期记忆（§19.3）：**只存稳定事实**，不存实时数据（课表/打卡/余额永远走工具查）
CREATE TABLE IF NOT EXISTS agent_memory (
    id          TEXT PRIMARY KEY,          -- uuid4 hex
    family_id   TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'fact',   -- fact | preference
    text        TEXT NOT NULL,            -- 一条事实（一行）
    source      TEXT,                     -- 'user_explicit'（用户明说"记住…"）
    created_by  TEXT,                     -- member_id（写入者的 PIN 身份）
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_agent_memory_family ON agent_memory(family_id, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_memory_uniq ON agent_memory(family_id, text);

-- ── 用户级界面偏好（AI 个性化落地处）────────────────────────
-- ⚠️ 只有「用户级」+「设备级」两层，**没有家庭级**（用户 2026-10-11 定）。
-- 按 member_id 存（换人坐这台前就该换视图）；scope='device' 时 device_id 为共用
-- 设备兜底键。本表按成员定位，成员本身已归属唯一家庭，故不另设 family_id 列；
-- 写操作的 family_id 由路由层从服务端上下文传给 agent_guard 审计。
CREATE TABLE IF NOT EXISTS user_ui_prefs (
    member_id     TEXT NOT NULL,          -- 用户级：谁的偏好
    device_id     TEXT,                   -- 设备级兜底（共用设备时用）
    scope         TEXT NOT NULL CHECK (scope IN ('user','device')),
    prefs_json    TEXT NOT NULL,          -- 见 §U2 的字段白名单
    updated_at    TEXT NOT NULL,
    PRIMARY KEY (member_id, scope)
);

-- ── AI 宠物养成（116 / P2：成员级状态 + 互动流水）───────────
-- 与 user_ui_prefs 同一主键口径：每成员一只，scope 只有 user / device 两档。
-- reserved_exchange_json 是 Q3「未来通用货币兑换」的空位：本轮只建字段，
-- 不实现任何换积分动作；棉铃只由 AI 互动产生，只出不进。
CREATE TABLE IF NOT EXISTS ai_pet_state (
    member_id      TEXT NOT NULL,
    pet_id         TEXT NOT NULL DEFAULT 'main',    -- 主角=main；宝宝=独立 pet_id（主键加宽）
    scope          TEXT NOT NULL CHECK (scope IN ('user','device')),
    stage          TEXT NOT NULL DEFAULT 'sprout',  -- ★ CHECK 放开：8+ 级与棉星 N 阶由阶梯表约束
    name           TEXT,                            -- 宠物名（LLM 可起）
    personality    TEXT,                            -- 性格（LLM 随机分配）
    generation     INTEGER NOT NULL DEFAULT 1,      -- 第几代（宝宝 = 2）
    born_at        TEXT,                            -- 出生时间
    hunger_at      TEXT,                            -- 上次进食/互动时间（虚弱/重生判定用）
    shells         INTEGER NOT NULL DEFAULT 0,      -- 棉铃余额
    feed_count     INTEGER NOT NULL DEFAULT 0,      -- 今日已喂次数（按自然日现算后回填）
    last_fed_at    TEXT,
    last_pet_at    TEXT,
    interact_days  INTEGER NOT NULL DEFAULT 0,      -- 成长依据：互动自然日去重数
    reserved_exchange_json TEXT,                    -- Q3 兑换预留（本轮不实现动作）
    updated_at     TEXT NOT NULL,
    PRIMARY KEY (member_id, pet_id, scope)
);

-- 互动流水：算「互动天数」与防刷的唯一真相；只有服务端能写，member_id 不来自请求。
CREATE TABLE IF NOT EXISTS ai_pet_events (
    id          TEXT PRIMARY KEY,        -- uuid4 hex
    member_id   TEXT NOT NULL,
    pet_id      TEXT NOT NULL DEFAULT 'main',  -- 老行/主角统一落到 main
    kind        TEXT NOT NULL CHECK (kind IN
                ('open_chat','confirm','checkin','pet','feed',
                 'birth','rebirth','evolve','buy','evolve_star')),
    amount      INTEGER NOT NULL DEFAULT 0,   -- 棉铃收支（负数=消耗）
    dedup_key   TEXT,                        -- 幂等/去重键（同 key 只计一次）
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_pet_events_member_day
    ON ai_pet_events (member_id, created_at);

-- ── 宠物养成 v2（S0 只建表，不实现商店/繁衍/重生业务）───────────
-- 商品目录：每周轮换靠 active_from / active_to；季节款靠 season_tag。
CREATE TABLE IF NOT EXISTS pet_items (
    id           TEXT PRIMARY KEY,
    kind         TEXT CHECK (kind IN ('char','bg','effect')),
    name         TEXT,
    price        INTEGER,
    rarity       TEXT,
    "desc"       TEXT,
    image        TEXT,
    season_tag   TEXT,
    active_from  TEXT,
    active_to    TEXT,
    created_at   TEXT
);
CREATE INDEX IF NOT EXISTS ix_pet_items_active ON pet_items(active_from, active_to);

-- 已购（family_id 记录归属家庭；同一成员/宠物/商品只买一次）
CREATE TABLE IF NOT EXISTS pet_owned_items (
    id          TEXT PRIMARY KEY,
    family_id   TEXT,
    member_id   TEXT,
    pet_id      TEXT,
    item_id     TEXT,
    price_paid  INTEGER,
    bought_at   TEXT,
    UNIQUE (member_id, pet_id, item_id)
);
CREATE INDEX IF NOT EXISTS ix_pet_owned_member_pet
    ON pet_owned_items(member_id, pet_id);

-- 当前穿戴：每只宠物每槽位一件
CREATE TABLE IF NOT EXISTS pet_equip (
    pet_id       TEXT,
    member_id    TEXT,
    slot         TEXT CHECK (slot IN ('hat','scarf','bg','hand','effect')),
    item_id      TEXT,
    equipped_at  TEXT,
    PRIMARY KEY (member_id, pet_id, slot)
);
CREATE INDEX IF NOT EXISTS ix_pet_equip_member_pet ON pet_equip(member_id, pet_id);

-- 节日表：农历列是必须项（公历/农历双口径）
CREATE TABLE IF NOT EXISTS seasonal_events (
    id          TEXT PRIMARY KEY,
    name        TEXT,
    emoji       TEXT,
    start_date  TEXT,
    end_date    TEXT,
    lunar_start TEXT,
    lunar_end   TEXT,
    item_tag    TEXT,
    active      INTEGER DEFAULT 1
);
CREATE INDEX IF NOT EXISTS ix_seasonal_events_dates
    ON seasonal_events(start_date, end_date);
"""

EXPECTED_TABLES = (
    "users", "families", "members", "member_pins", "sessions",
    "classes", "class_sessions", "session_attendees", "payments",
    "class_slot_skips", "app_settings", "ical_subscriptions",
    "agent_audit_log", "idempotency_keys",
    "agent_suggestions", "agent_suggestion_weights", "user_ui_prefs",
    "ai_pet_state", "ai_pet_events", "agent_memory",
    "pet_items", "pet_owned_items", "pet_equip", "seasonal_events",
)

# ── 幂等加列（老库升级用）──────────────────────────────
# 新列同时写进 SCHEMA_SQL（新库直接有）+ 这里 ALTER（旧库补齐）。
# 判重靠 `PRAGMA table_info`：**列已在就不动**，重复跑不报错、不丢数据。
OPTIONAL_COLUMNS = (
    ("members", "avatar", "TEXT"),       # 动物头像 emoji（可空）
)


def _ensure_columns(conn) -> None:
    """给老库补新列（幂等）：列已存在 → 跳过；不存在 → ALTER 加上。"""
    for table, column, decl in OPTIONAL_COLUMNS:
        rows = conn.execute("PRAGMA table_info(%s)" % table).fetchall()
        if column in {row["name"] for row in rows}:
            continue
        conn.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, column, decl))


def ensure_schema(conn=None) -> None:
    """幂等建表（可连跑任意次，不报错、不改已有表结构）。

    全部语句是 `CREATE TABLE IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS`，
    所以重复执行是安全的；索引名固定，避免重复建索引报错。
    老库缺新列时由 `_ensure_columns` 补齐（同样幂等）。
    """
    own = conn is None
    conn = conn if conn is not None else connect()
    try:
        conn.executescript(SCHEMA_SQL)
        _ensure_columns(conn)
        # ★ S0：CHECK / 主键无法 ALTER，两张宠物老表靠备份+重建迁移（幂等）。
        #   新库建表时已是 v2 结构，这里会直接跳过，不产生多余备份。
        from . import pet_migrate
        pet_migrate.migrate_state_table(conn)
        pet_migrate.migrate_events_table(conn)
    finally:
        if own:
            conn.close()


def table_names(conn=None) -> list:
    """当前库里已有的表名（测试与运维自检用）。"""
    own = conn is None
    conn = conn if conn is not None else connect()
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        return [r["name"] for r in rows]
    finally:
        if own:
            conn.close()
