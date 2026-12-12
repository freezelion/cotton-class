# -*- coding: utf-8 -*-
"""扩展表情触发条件（117 v2 / 2026-12-13）

新增 4 档 mood 的判定都必须有真实触发条件（不是随机换脸）：
  surprise  刚被摸（90 秒内）
  wink      今日互动 ≥3 次
  curious   今日没互动但 30 分钟内开过聊天
  angry     连续 ≥2 天没有任何照顾
"""
import time

from server import db, pet


def _insert_event(conn, member_id, kind, created_at, amount=0, pet_id="main"):
    with db.transaction(conn):
        conn.execute(
            "INSERT INTO ai_pet_events "
            "(id, member_id, pet_id, kind, amount, dedup_key, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            ("e-%s-%s-%s" % (member_id, kind, created_at), member_id, pet_id,
             kind, amount, "dk-%s-%s-%s" % (member_id, kind, created_at), created_at),
        )


def _day_at(base_ts, day_offset, hh=12, mm=0):
    """相对 base 的第 N 天 hh:mm 时间戳。"""
    day = time.localtime(base_ts)
    t = time.mktime((day.tm_year, day.tm_mon, day.tm_mday + day_offset, hh, mm, 0, 0, 0, -1))
    return t


def test_mood_surprise_right_after_petting(db_env):
    """刚被摸 ⇒ surprise（不是 happy）。"""
    now = time.time()
    conn = db.connect()
    try:
        _insert_event(conn, "m-surprise", "pet", db.to_time_str(now - 10))
        assert pet.mood_of(conn, "m-surprise", now) == "surprise"
        # 超过 90 秒窗 ⇒ 落回普通口径（今天有互动 ⇒ happy）
        assert pet.mood_of(conn, "m-surprise", now + 120) == "happy"
    finally:
        conn.close()


def test_pet_action_writes_event_even_when_shells_dedup(db_env):
    """★ 抚摸在 6 小时窗内不给铃，但**每次都写事件** ⇒ 情绪能变 surprise。

    这是 2026-12-13 线上实测发现的问题：原来 replay 时整条事件不写，
    摸完服务端情绪还是老的，用户看不到「摸过了」。
    """
    now = time.time()
    conn = db.connect()
    try:
        pet.perform_action(conn, "fam", "m-pet2", "pet", now=now)
        assert pet.mood_of(conn, "m-pet2", now) == "surprise"
        # 同一窗口再摸：铃不给（shells 仍 1），但事件照写 ⇒ 情绪仍是 surprise
        pet.perform_action(conn, "fam", "m-pet2", "pet", now=now + 60)
        state = pet.state_data(conn, "m-pet2", now + 60)
        assert state["shells"] == 1
        assert state["today_interactions"] == 1     # 次数按 dedup 去重
        assert pet.mood_of(conn, "m-pet2", now + 60) == "surprise"
    finally:
        conn.close()


def test_mood_wink_after_three_interactions_today(db_env):
    """今日互动 ≥3 次 ⇒ wink；只有 1 次 ⇒ happy。"""
    now = time.time()
    today = db.to_time_str(now)[:10]
    conn = db.connect()
    try:
        _insert_event(conn, "m-wink1", "checkin", today + " 09:00:00")
        assert pet.mood_of(conn, "m-wink1", now) == "happy"
        with db.transaction(conn):
            for i in range(3):
                conn.execute(
                    "INSERT INTO ai_pet_events "
                    "(id, member_id, pet_id, kind, amount, dedup_key, created_at) "
                    "VALUES (?,?,?,?,?,?,?)",
                    ("m-wink2-%d" % i, "m-wink2", "main", "checkin", 1,
                     "dk-m-wink2-%d" % i, today + " 10:0%d:00" % i),
                )
        assert pet.mood_of(conn, "m-wink2", now) == "wink"
    finally:
        conn.close()


def test_mood_curious_when_opened_chat_but_no_interaction(db_env):
    """开了聊天窗口但没互动 ⇒ curious。"""
    now = time.time()
    today = db.to_time_str(now)[:10]
    daytime = time.mktime(time.strptime(today + " 12:00:00", "%Y-%m-%d %H:%M:%S"))
    conn = db.connect()
    try:
        # 只有 open_chat（打开聊天窗口），没有实质互动 ⇒ curious
        _insert_event(conn, "m-curious", "open_chat", db.to_time_str(daytime - 300))
        assert pet.mood_of(conn, "m-curious", daytime) == "curious"
        # 超过 30 分钟窗 ⇒ 落回 happy（今天来过）
        assert pet.mood_of(conn, "m-curious", daytime + 40 * 60) == "happy"
    finally:
        conn.close()


def test_mood_angry_after_two_days_without_care(db_env):
    """连续 2 天没照顾 ⇒ angry（不是 hungry：从未喂过也不算饿）。"""
    now = time.time()
    today = db.to_time_str(now)[:10]
    daytime = time.mktime(time.strptime(today + " 12:00:00", "%Y-%m-%d %H:%M:%S"))
    conn = db.connect()
    try:
        # 2 天前照顾过一次，之后再没来
        _insert_event(conn, "m-angry", "pet", db.to_time_str(daytime - 2 * 86400 - 3600))
        assert pet.mood_of(conn, "m-angry", daytime) == "angry"
        # 只隔 1 天 ⇒ 不是 angry
        _insert_event(conn, "m-angry1", "pet", db.to_time_str(daytime - 86400 - 3600))
        assert pet.mood_of(conn, "m-angry1", daytime) != "angry"
    finally:
        conn.close()


def test_mood_new_levels_never_break_smile_fallback(db_env):
    """没有任何事件 ⇒ 仍是 smile（老口径不破）。"""
    now = time.time()
    today = db.to_time_str(now)[:10]
    daytime = time.mktime(time.strptime(today + " 12:00:00", "%Y-%m-%d %H:%M:%S"))
    conn = db.connect()
    try:
        assert pet.mood_of(conn, "m-none", daytime) == "smile"
    finally:
        conn.close()


def test_all_new_moods_have_assets_or_fallback(db_env):
    """4 个新 mood 都必须在前端有形象（否则会裂图/空白）。"""
    import re
    from pathlib import Path
    js = Path(__file__).resolve().parents[1] / "apps" / "web" / "src" / "utils" / "pet-care.js"
    text = js.read_text(encoding="utf-8")
    for mood in ("wink", "surprise", "curious", "angry"):
        assert re.search(r"^\s*%s:" % mood, text, re.M), \
            "MOOD_IMAGE 缺 %s ⇒ 阶段形象会空白" % mood
