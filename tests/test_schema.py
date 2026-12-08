"""建表层测试：幂等、索引、唯一约束、PRAGMA、JSON 助手。"""

import sqlite3

import pytest

from server import db


def test_ensure_schema_is_idempotent(db_env):
    """连跑 3 次不报错（幂等）。"""
    for _ in range(3):
        db.ensure_schema()
    tables = db.table_names()
    for name in db.EXPECTED_TABLES:
        assert name in tables, name


def test_ensure_schema_keeps_data(db_env):
    """重复建表不能把已有数据弄丢。"""
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO users (id, phone, password_hash, nickname) VALUES (?,?,?,?)",
            ("u1", "13800000001", "pbkdf2$aa$bb", "保留我"))
    finally:
        conn.close()
    db.ensure_schema()
    db.ensure_schema()
    conn = db.connect()
    try:
        row = conn.execute("SELECT nickname FROM users WHERE id='u1'").fetchone()
    finally:
        conn.close()
    assert row["nickname"] == "保留我"


def test_pragmas(db_env):
    """WAL + 外键打开 + Row 行工厂。"""
    conn = db.connect()
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        row = conn.execute("SELECT 1 AS x").fetchone()
        assert row["x"] == 1
        assert isinstance(row, sqlite3.Row)
    finally:
        conn.close()


BUSINESS_TABLES = ("members", "classes", "class_sessions", "session_attendees",
                    "payments", "class_slot_skips", "app_settings", "ical_subscriptions")


@pytest.mark.parametrize("table", BUSINESS_TABLES)
def test_business_table_has_family_id_index(db_env, table):
    """每张业务表都有 family_id 且建了索引。"""
    conn = db.connect()
    try:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(%s)" % table)}
        assert "family_id" in cols, table
        indexed = False
        for idx in conn.execute("PRAGMA index_list(%s)" % table).fetchall():
            info = [r["name"] for r in conn.execute("PRAGMA index_info(%s)" % idx["name"])]
            if "family_id" in info:
                indexed = True
                break
        assert indexed, "%s 缺 family_id 索引" % table
    finally:
        conn.close()


def test_class_sessions_has_family_date_index(db_env):
    """class_sessions 额外要 (family_id, plan_date) 索引。"""
    conn = db.connect()
    try:
        found = False
        for idx in conn.execute("PRAGMA index_list(class_sessions)").fetchall():
            info = [r["name"] for r in conn.execute("PRAGMA index_info(%s)" % idx["name"])]
            if "family_id" in info and "plan_date" in info:
                found = True
        assert found
    finally:
        conn.close()


def test_pk_types(db_env):
    """主键类型：账号/家庭/成员/PIN/session = TEXT；业务表 = INTEGER。"""
    conn = db.connect()
    try:
        for table in ("users", "families", "members", "member_pins", "sessions"):
            pk = [r for r in conn.execute("PRAGMA table_info(%s)" % table)
                  if r["pk"] == 1]
            assert pk, table
            assert pk[0]["type"].upper() == "TEXT", table
        for table in ("classes", "class_sessions", "session_attendees", "payments",
                      "class_slot_skips"):
            pk = [r for r in conn.execute("PRAGMA table_info(%s)" % table)
                  if r["pk"] == 1]
            assert pk, table
            assert pk[0]["type"].upper() == "INTEGER", table
    finally:
        conn.close()


def test_unique_constraints(db_env):
    """class_sessions / session_attendees / app_settings 的唯一约束生效。"""
    conn = db.connect()
    try:
        conn.execute("INSERT INTO users (id, phone, password_hash) VALUES ('u','13900000000','x')")
        conn.execute("INSERT INTO families (id, name, owner_user_id) VALUES ('f','家','u')")
        conn.execute(
            "INSERT INTO members (id, family_id, name, role) VALUES ('m','f','娃','student')")
        conn.execute(
            "INSERT INTO classes (id, family_id, name) VALUES (1,'f','班')")
        conn.execute(
            "INSERT INTO class_sessions (class_id, family_id, plan_date, plan_time) "
            "VALUES (1,'f','2026-01-05','10:00')")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO class_sessions (class_id, family_id, plan_date, plan_time) "
                "VALUES (1,'f','2026-01-05','10:00')")
        conn.execute(
            "INSERT INTO session_attendees (session_id, family_id, member_id) VALUES (1,'f','m')")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO session_attendees (session_id, family_id, member_id) "
                "VALUES (1,'f','m')")
        conn.execute("INSERT INTO app_settings (family_id, key, value) VALUES ('f','k','v')")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO app_settings (family_id, key, value) VALUES ('f','k','v2')")
    finally:
        conn.close()


def test_json_helpers_are_none_safe():
    """JSON 列读写：None → None（不是字符串 'null'）。"""
    assert db.json_loads(None) is None
    assert db.json_loads("") is None
    assert db.json_loads("null") is None
    assert db.json_loads("[]") == []
    assert db.json_loads('{"a": 1}') == {"a": 1}
    assert db.json_loads("{坏掉的") is None
    assert db.json_dumps(None) is None
    assert db.json_dumps([]) == "[]"
    assert db.json_dumps({"a": 1}) == '{"a": 1}'


def test_transaction_rolls_back_on_error(db_env):
    """写事务异常整体回滚（不残留半截数据）。"""
    with pytest.raises(RuntimeError):
        with db.transaction() as conn:
            conn.execute(
                "INSERT INTO users (id, phone, password_hash) VALUES ('u9','13700000000','x')")
            raise RuntimeError("boom")
    conn = db.connect()
    try:
        n = conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
    finally:
        conn.close()
    assert n == 0
