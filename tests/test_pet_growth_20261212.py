"""117 v2 / S1 成长值回归：今日互动次数、阶段进度字段、跨天归零。

沿用 conftest 的 db_env 临时库；只用显式 now 注入 + 直接插流水，不碰生产库。
"""
import time
import uuid

from tests.conftest import *  # noqa

from server import db, pet


def _insert_event(conn, member, kind, created_at, amount=0, dedup_key=None):
    conn.execute(
        "INSERT INTO ai_pet_events (id, member_id, pet_id, kind, amount, dedup_key, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (uuid.uuid4().hex, member, "main", kind, amount, dedup_key, created_at),
    )


def _day_offset(now, days):
    """以 now 为基准往前 days 个自然日的中午。"""
    return db.to_time_str(now - days * 86400)[:10] + " 12:00:00"


def test_today_interactions_counts_events_and_skips_undo(db_env):
    """3 条当日互动 = 3；再加 1 条 undo: 冲正行不计入。"""
    now = time.time()
    today = db.to_time_str(now)[:10]
    conn = db.connect()
    try:
        with db.transaction(conn):
            for kind in ("open_chat", "confirm", "pet"):
                _insert_event(conn, "m-growth-today", kind, today + " 10:00:00")
            _insert_event(conn, "m-growth-today", "checkin", today + " 11:00:00",
                          amount=-1, dedup_key="undo:checkin:test")
        state = pet.state_data(conn, "m-growth-today", now)
        assert state["today_interactions"] == 3
        assert state["interact_days"] == 1   # 同一天仍只算 1 天（成长口径不变）
    finally:
        conn.close()


def test_state_data_exposes_stage_progress_with_valid_percent(db_env):
    """state_data 新增 stage_progress，八字段齐全且 percent 在 0–100。"""
    now = time.time()
    conn = db.connect()
    try:
        with db.transaction(conn):
            for i in range(12):                 # 12 个自然日 → cloud（门槛 10，下一档 18）
                _insert_event(conn, "m-growth-progress", "checkin", _day_offset(now, i))
        state = pet.state_data(conn, "m-growth-progress", now)
        progress = state["stage_progress"]
        assert set(progress) == {
            "stage", "stage_name", "days", "next_stage", "next_stage_name",
            "next_threshold", "days_left", "percent",
        }
        assert progress["stage"] == "cloud"
        assert progress["stage_name"] == "棉云"
        assert progress["days"] == 12
        assert progress["next_threshold"] == 18
        assert 0 <= progress["percent"] <= 100
        # 故障兜底也带同结构字段
        assert set(pet.default_state()["stage_progress"]) == set(progress)
    finally:
        conn.close()


def test_today_interactions_resets_on_new_day(db_env):
    """昨天 1 条 + 今天 1 条 ⇒ 今日互动次数 = 1（不是 2）。"""
    now = time.time()
    yesterday = db.to_time_str(now - 86400)[:10]
    today = db.to_time_str(now)[:10]
    conn = db.connect()
    try:
        with db.transaction(conn):
            _insert_event(conn, "m-growth-crossday", "checkin", yesterday + " 10:00:00")
            _insert_event(conn, "m-growth-crossday", "feed", today + " 10:00:00", amount=-5)
        state = pet.state_data(conn, "m-growth-crossday", now)
        assert state["today_interactions"] == 1
        assert state["interact_days"] == 2
    finally:
        conn.close()
