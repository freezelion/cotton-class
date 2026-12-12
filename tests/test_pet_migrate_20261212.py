"""117 v2 / S0 数据模型迁移回归（2026-12-12）。

覆盖：新库四张表 + 白名单 / 老库 state 迁移（行数不丢、幂等、CHECK 放开）/
备份文件真实生成 / 阶段阶梯边界 / 进度百分比 / events kind CHECK / 全链路 ensure_schema。

所有库都是 tmp_path 临时库；不碰生产库、不改 API 形状。
"""
import glob
import os
import sqlite3
import uuid

import pytest

from server import db, pet, pet_migrate, pet_stages

# ── 老库 schema（基线 8aa435a 的形状，stage/kind 都带 3/5 值 CHECK）──
OLD_STATE_SQL = """
CREATE TABLE ai_pet_state (
    member_id      TEXT NOT NULL,
    scope          TEXT NOT NULL CHECK (scope IN ('user','device')),
    stage          TEXT NOT NULL DEFAULT 'sprout'
                   CHECK (stage IN ('sprout','puff','ball')),
    shells         INTEGER NOT NULL DEFAULT 0,
    feed_count     INTEGER NOT NULL DEFAULT 0,
    last_fed_at    TEXT,
    last_pet_at    TEXT,
    interact_days  INTEGER NOT NULL DEFAULT 0,
    reserved_exchange_json TEXT,
    updated_at     TEXT NOT NULL,
    PRIMARY KEY (member_id, scope)
)
"""

OLD_EVENTS_SQL = """
CREATE TABLE ai_pet_events (
    id          TEXT PRIMARY KEY,
    member_id   TEXT NOT NULL,
    kind        TEXT NOT NULL CHECK (kind IN ('open_chat','confirm','checkin','pet','feed')),
    amount      INTEGER NOT NULL DEFAULT 0,
    dedup_key   TEXT,
    created_at  TEXT NOT NULL
)
"""

NEW_TABLES = ("pet_items", "pet_owned_items", "pet_equip", "seasonal_events")
NEW_INDEXES = ("ix_pet_items_active", "ix_pet_owned_member_pet",
               "ix_pet_equip_member_pet", "ix_seasonal_events_dates")


def _old_db(tmp_path, monkeypatch):
    """造一个老 schema 临时库：3 行 state（三种 stage）+ 3 行 events。"""
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(path))
    try:
        conn.execute(OLD_STATE_SQL)
        conn.execute(OLD_EVENTS_SQL)
        for i, stage in enumerate(("sprout", "puff", "ball")):
            conn.execute(
                "INSERT INTO ai_pet_state "
                "(member_id, scope, stage, shells, feed_count, interact_days, updated_at) "
                "VALUES (?, 'user', ?, ?, 0, ?, ?)",
                ("m%d" % i, stage, i * 5, i, db.now_str()))
        for i, kind in enumerate(("open_chat", "checkin", "feed")):
            conn.execute(
                "INSERT INTO ai_pet_events "
                "(id, member_id, kind, amount, dedup_key, created_at) "
                "VALUES (?, ?, ?, 0, NULL, ?)",
                (uuid.uuid4().hex, "m0", kind, db.now_str()))
        conn.commit()
    finally:
        conn.close()
    monkeypatch.setenv("COTTON_DB", str(path))
    return path


# ── 1. 新库直接建表 ──────────────────────────────────────
def test_new_db_has_four_tables_and_whitelist(db_env):
    tables = set(db.table_names())
    for name in NEW_TABLES:
        assert name in tables, name
        assert name in db.EXPECTED_TABLES, name
    conn = db.connect()
    try:
        names = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index'")}
        assert set(NEW_INDEXES) <= names, names
        pk = [row[1] for row in conn.execute("PRAGMA table_info(ai_pet_state)")
              if row[5]]
        assert pk == ["member_id", "pet_id", "scope"]
        cols = {row[1] for row in conn.execute("PRAGMA table_info(ai_pet_events)")}
        assert "pet_id" in cols
    finally:
        conn.close()


# ── 2. 老库 state 迁移：行数一致 / 值保留 / 默认值 / 幂等 ──
def test_legacy_state_migration_keeps_rows_and_is_idempotent(tmp_path, monkeypatch):
    path = _old_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(str(path))
    try:
        before = conn.execute("SELECT COUNT(*) FROM ai_pet_state").fetchone()[0]
        result = pet_migrate.migrate_state_table(conn)
        after = conn.execute("SELECT COUNT(*) FROM ai_pet_state").fetchone()[0]
        print("HERMES_MIGRATE_ROWS old=%d new=%d" % (before, after))
        assert result["skipped"] is False and result["before"] == before
        assert after == before == 3

        cols = {row[1] for row in conn.execute("PRAGMA table_info(ai_pet_state)")}
        assert {"pet_id", "name", "personality", "generation", "born_at",
                "hunger_at"} <= cols
        rows = conn.execute(
            "SELECT member_id, pet_id, scope, stage, generation FROM ai_pet_state "
            "ORDER BY member_id").fetchall()
        assert [r[1] for r in rows] == ["main", "main", "main"]
        assert [r[2] for r in rows] == ["user", "user", "user"]
        assert [r[3] for r in rows] == ["sprout", "puff", "ball"]
        assert [r[4] for r in rows] == [1, 1, 1]
        assert [r[0] for r in conn.execute(
            "SELECT name FROM ai_pet_state WHERE member_id='m0'")] == [None]

        # 再跑一次：不报错、不备份、行数不变
        again = pet_migrate.migrate_state_table(conn)
        assert again["skipped"] is True
        assert conn.execute("SELECT COUNT(*) FROM ai_pet_state").fetchone()[0] == 3

        # stage CHECK 已放开：棉星阶能直接写进去
        conn.execute(
            "INSERT INTO ai_pet_state "
            "(member_id, pet_id, scope, stage, updated_at) "
            "VALUES ('m-star', 'main', 'user', 'star3', ?)", (db.now_str(),))
        assert conn.execute(
            "SELECT stage FROM ai_pet_state WHERE member_id='m-star'"
        ).fetchone()[0] == "star3"
    finally:
        conn.close()


# ── 3. 备份文件真的生成且可打开 ──────────────────────────
def test_backup_file_created_and_readable(tmp_path, monkeypatch):
    path = _old_db(tmp_path, monkeypatch)
    before = sqlite3.connect(str(path)).execute(
        "SELECT COUNT(*) FROM ai_pet_state").fetchone()[0]
    conn = sqlite3.connect(str(path))
    try:
        pet_migrate.migrate_state_table(conn)
    finally:
        conn.close()
    files = sorted(glob.glob(os.path.join(os.path.dirname(str(path)),
                                          "backup", "*.db")))
    assert files, "迁移前必须生成备份文件"
    check = sqlite3.connect(files[0])
    try:
        # 备份是「迁移前」的快照：老表仍在，行数 = 迁移前行数
        assert check.execute("SELECT COUNT(*) FROM ai_pet_state").fetchone()[0] == before
        cols = {row[1] for row in check.execute("PRAGMA table_info(ai_pet_state)")}
        assert "pet_id" not in cols
    finally:
        check.close()


# ── 4. 阶段阶梯边界 ──────────────────────────────────────
def test_stage_of_days_boundaries():
    cases = {
        0: "sprout", 1: "sprout",
        2: "puff", 4: "puff",
        5: "ball", 9: "ball",
        10: "cloud", 17: "cloud",
        18: "fluff", 29: "fluff",
        30: "candy", 44: "candy",
        45: "royal", 59: "royal",
        60: "star1", 89: "star1",
        90: "star2", 119: "star2",
        120: "star3",
    }
    for days, key in cases.items():
        assert pet_stages.stage_of_days(days) == key, days
        assert pet.stage_of(days) == key, days


# ── 5. 进度百分比单调 + 还差天数正确 ─────────────────────
def test_stage_progress_monotonic_and_remaining():
    def progress(days):
        return pet_stages.stage_progress(days)

    assert progress(0)["progress"] == 0.0
    for group in ([0, 1], [2, 3, 4], [5, 6, 7, 8, 9], [60, 65, 70, 89]):
        values = [progress(d)["progress"] for d in group]
        assert values == sorted(values), group
    for days in (0, 2, 5, 10, 18, 30, 45, 60, 90, 95):
        info = progress(days)
        assert 0.0 <= info["progress"] <= 100.0
        assert info["days"] == days
        assert info["remaining"] == max(0, info["next_at"] - days)
    star = progress(65)
    assert star["key"] == "star1" and star["next_key"] == "star2"
    assert star["remaining"] == 25
    assert progress(95)["remaining"] == 25  # 95 → star2(90)，下一档 120


# ── 6. events kind CHECK 放开（uncheckin 仍非法）─────────
def test_events_kind_check_accepts_new_kinds(db_env):
    conn = db.connect()
    try:
        for kind in ("birth", "rebirth", "evolve", "buy", "evolve_star"):
            conn.execute(
                "INSERT INTO ai_pet_events "
                "(id, member_id, pet_id, kind, amount, dedup_key, created_at) "
                "VALUES (?,?,?,?,0,NULL,?)",
                (uuid.uuid4().hex, "m", "main", kind, db.now_str()))
        # uncheckin 不加回 CHECK：冲正仍是「负数 checkin + undo:<原key>」
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO ai_pet_events "
                "(id, member_id, pet_id, kind, amount, created_at) "
                "VALUES (?,?,?,?,0,?)",
                (uuid.uuid4().hex, "m", "main", "uncheckin", db.now_str()))
    finally:
        conn.close()


def test_legacy_events_migration_adds_pet_id_and_opens_check(tmp_path, monkeypatch):
    path = _old_db(tmp_path, monkeypatch)
    conn = sqlite3.connect(str(path))
    try:
        pet_migrate.migrate_events_table(conn)
        cols = {row[1] for row in conn.execute("PRAGMA table_info(ai_pet_events)")}
        assert "pet_id" in cols
        assert [r[0] for r in conn.execute("SELECT pet_id FROM ai_pet_events")] == [
            "main", "main", "main"]
        conn.execute(
            "INSERT INTO ai_pet_events "
            "(id, member_id, pet_id, kind, amount, created_at) "
            "VALUES (?,?,?,?,0,?)",
            (uuid.uuid4().hex, "m9", "baby-1", "birth", db.now_str()))
        assert conn.execute("SELECT COUNT(*) FROM ai_pet_events").fetchone()[0] == 4
        # 幂等
        again = pet_migrate.migrate_events_table(conn)
        assert again["skipped"] is True
    finally:
        conn.close()


# ── 7. ensure_schema 全链路：老库一次升级到位 ─────────────
def test_ensure_schema_upgrades_legacy_db(tmp_path, monkeypatch):
    path = _old_db(tmp_path, monkeypatch)
    db.ensure_schema()
    conn = db.connect()
    try:
        tables = set(db.table_names())
        assert set(NEW_TABLES) <= tables
        rows = conn.execute(
            "SELECT pet_id, stage FROM ai_pet_state ORDER BY member_id").fetchall()
        assert [r[0] for r in rows] == ["main", "main", "main"]
        assert [r[1] for r in rows] == ["sprout", "puff", "ball"]
        assert [r[0] for r in conn.execute("SELECT pet_id FROM ai_pet_events")] == [
            "main", "main", "main"]
        # 升级后仍能正常走业务层（老前端口径不变）
        assert pet.state_data(conn, "m0")["shells"] == 0
    finally:
        conn.close()
