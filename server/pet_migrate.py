"""宠物表迁移（117 v2 / S0）：重建表放开 CHECK + 主键加宽。

SQLite 不支持 ALTER TABLE 改 CHECK / 主键，所以两张老表都必须走
「备份 → 新表 → 搬数据 → 校验行数 → 换名」。

对外入口（均可单独调用、幂等）：
    migrate_state_table(conn)   ai_pet_state：主键 (member_id, pet_id, scope)，
                                补 name/personality/generation/born_at/hunger_at，
                                放开 stage CHECK。
    migrate_events_table(conn)  ai_pet_events：补 pet_id，放开 kind CHECK
                                （新增 birth/rebirth/evolve/buy/evolve_star；
                                uncheckin 仍用「负数 checkin + undo:」表达冲正）。

纪律：
  · 迁移前必须 `conn.backup()` 热备到同目录 backup/（文件名带时间戳）；
    备份失败 ⇒ 抛错，一张表都不动。
  · 行数必须原样搬过去，少一行就回滚；已经是新结构则直接跳过（不再备份）。
  · 不 import server.db（避免循环 import），只用标准库 sqlite3。
"""
from datetime import datetime
import os
import sqlite3

STATE_TABLE = "ai_pet_state"
EVENTS_TABLE = "ai_pet_events"
_TMP_STATE = "ai_pet_state__migrate_new"
_TMP_EVENTS = "ai_pet_events__migrate_new"

# 这些列齐了就认为 state 表已经是 v2 结构（无需再迁移）
STATE_NEW_COLUMNS = frozenset({
    "pet_id", "name", "personality", "generation", "born_at", "hunger_at",
})

_STATE_TEMPLATE = """
CREATE TABLE {table} (
    member_id      TEXT NOT NULL,
    pet_id         TEXT NOT NULL DEFAULT 'main',
    scope          TEXT NOT NULL CHECK (scope IN ('user','device')),
    stage          TEXT NOT NULL DEFAULT 'sprout',
    name           TEXT,
    personality    TEXT,
    generation     INTEGER NOT NULL DEFAULT 1,
    born_at        TEXT,
    hunger_at      TEXT,
    shells         INTEGER NOT NULL DEFAULT 0,
    feed_count     INTEGER NOT NULL DEFAULT 0,
    last_fed_at    TEXT,
    last_pet_at    TEXT,
    interact_days  INTEGER NOT NULL DEFAULT 0,
    reserved_exchange_json TEXT,
    updated_at     TEXT NOT NULL,
    PRIMARY KEY (member_id, pet_id, scope)
)
"""

_EVENTS_TEMPLATE = """
CREATE TABLE {table} (
    id          TEXT PRIMARY KEY,
    member_id   TEXT NOT NULL,
    pet_id      TEXT NOT NULL DEFAULT 'main',
    kind        TEXT NOT NULL CHECK (kind IN
                ('open_chat','confirm','checkin','pet','feed',
                 'birth','rebirth','evolve','buy','evolve_star')),
    amount      INTEGER NOT NULL DEFAULT 0,
    dedup_key   TEXT,
    created_at  TEXT NOT NULL
)
"""

_STATE_COLUMNS = (
    "member_id", "pet_id", "scope", "stage", "name", "personality",
    "generation", "born_at", "hunger_at", "shells", "feed_count",
    "last_fed_at", "last_pet_at", "interact_days", "reserved_exchange_json",
    "updated_at",
)
_EVENT_COLUMNS = (
    "id", "member_id", "pet_id", "kind", "amount", "dedup_key", "created_at",
)


def _columns(conn, table):
    """现有列名集合（用下标取值，兼容没有 Row 工厂的裸连接）。"""
    return {row[1] for row in conn.execute("PRAGMA table_info(%s)" % table)}


def _db_path(conn):
    try:
        row = conn.execute("PRAGMA database_list").fetchone()
    except Exception:
        return None
    return row[2] if row and len(row) > 2 else None


def _backup(conn, tag):
    """迁移前热备；失败原样抛错（调用方据此拒绝迁移）。返回备份文件路径。"""
    path = _db_path(conn)
    if not path:
        raise RuntimeError("无法定位数据库文件，拒绝无备份迁移: %s" % tag)
    directory = os.path.join(os.path.dirname(os.path.abspath(path)), "backup")
    os.makedirs(directory, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S_%f")
    dest_path = os.path.join(directory, "%s-%s.db" % (tag, stamp))
    dest = sqlite3.connect(dest_path)
    try:
        conn.backup(dest)
    except Exception:
        dest.close()
        if os.path.exists(dest_path):
            os.remove(dest_path)
        raise
    dest.close()
    # 自检：备份必须真能打开、确实是库（quick_check 返回 'ok'）
    check = sqlite3.connect(dest_path)
    try:
        if check.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("备份完整性自检失败: %s" % dest_path)
    finally:
        check.close()
    return dest_path


def _expr(cols, name, default):
    """源表有该列就搬原值，没有就用默认值补（兼容更老的残缺库）。"""
    return name if name in cols else default


def _state_select(cols):
    return [
        _expr(cols, "member_id", "'unknown'"),
        _expr(cols, "pet_id", "'main'"),
        _expr(cols, "scope", "'user'"),
        _expr(cols, "stage", "'sprout'"),
        _expr(cols, "name", "NULL"),
        _expr(cols, "personality", "NULL"),
        _expr(cols, "generation", "1"),
        _expr(cols, "born_at", "NULL"),
        _expr(cols, "hunger_at", "NULL"),
        _expr(cols, "shells", "0"),
        _expr(cols, "feed_count", "0"),
        _expr(cols, "last_fed_at", "NULL"),
        _expr(cols, "last_pet_at", "NULL"),
        _expr(cols, "interact_days", "0"),
        _expr(cols, "reserved_exchange_json", "NULL"),
        _expr(cols, "updated_at", "datetime('now','localtime')"),
    ]


def _event_select(cols):
    return [
        _expr(cols, "id", "lower(hex(randomblob(16)))"),
        _expr(cols, "member_id", "'unknown'"),
        _expr(cols, "pet_id", "'main'"),
        _expr(cols, "kind", "'open_chat'"),
        _expr(cols, "amount", "0"),
        _expr(cols, "dedup_key", "NULL"),
        _expr(cols, "created_at", "datetime('now','localtime')"),
    ]


def _rebuild(conn, table, tmp, template, columns, select):
    """通用重建：备份 → 建新表 → 搬数据 → 校验行数 → 换名。"""
    backup_path = _backup(conn, table)
    own_tx = not conn.in_transaction
    if own_tx:
        conn.execute("BEGIN IMMEDIATE")
    try:
        before = conn.execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0]
        conn.execute("DROP TABLE IF EXISTS %s" % tmp)
        conn.execute(template.format(table=tmp))
        conn.execute(
            "INSERT INTO %s (%s) SELECT %s FROM %s" % (
                tmp, ", ".join(columns), ", ".join(select), table))
        after = conn.execute("SELECT COUNT(*) FROM %s" % tmp).fetchone()[0]
        if after != before:
            raise RuntimeError("%s 迁移行数不一致 old=%s new=%s" % (table, before, after))
        conn.execute("DROP TABLE %s" % table)
        conn.execute("ALTER TABLE %s RENAME TO %s" % (tmp, table))
        if own_tx:
            conn.execute("COMMIT")
    except Exception:
        if own_tx:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
        raise
    return {"skipped": False, "before": before, "after": after, "backup": backup_path}


def migrate_state_table(conn):
    """ai_pet_state 升级；已是新结构则跳过。返回迁移结果 dict。"""
    cols = _columns(conn, STATE_TABLE)
    if not cols:
        return {"skipped": True, "before": 0, "after": 0, "backup": None}
    if STATE_NEW_COLUMNS <= cols:
        before = conn.execute("SELECT COUNT(*) FROM %s" % STATE_TABLE).fetchone()[0]
        return {"skipped": True, "before": before, "after": before, "backup": None}
    return _rebuild(conn, STATE_TABLE, _TMP_STATE, _STATE_TEMPLATE,
                    _STATE_COLUMNS, _state_select(cols))


def migrate_events_table(conn):
    """ai_pet_events 升级；kind CHECK 已含 birth 且有 pet_id 则跳过。"""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
        (EVENTS_TABLE,)).fetchone()
    if not row or not row[0]:
        return {"skipped": True, "before": 0, "after": 0, "backup": None}
    cols = _columns(conn, EVENTS_TABLE)
    if "pet_id" in cols and "'birth'" in row[0]:
        before = conn.execute("SELECT COUNT(*) FROM %s" % EVENTS_TABLE).fetchone()[0]
        return {"skipped": True, "before": before, "after": before, "backup": None}
    result = _rebuild(conn, EVENTS_TABLE, _TMP_EVENTS, _EVENTS_TEMPLATE,
                      _EVENT_COLUMNS, _event_select(cols))
    # 重建会连带删掉旧索引，补回来（老库新库索引名一致，重复建不报错）
    conn.execute(
        "CREATE INDEX IF NOT EXISTS ix_pet_events_member_day "
        "ON ai_pet_events (member_id, created_at)")
    return result
