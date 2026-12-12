"""P2 宠物养成回归：建表 / 情绪 / 阶段 / 给铃去重 / 喂养上限 / 越权 / 故障兜底。

全程临时库由 conftest 的 db_env 提供；纯规则用显式 now 注入，不打真网络、不调模型。
新增条目一律不写生产库，测试结束即随临时目录销毁。
"""
import time
import uuid

from tests.conftest import *  # noqa

from server import db, pet


def _insert_event(conn, member, kind, created_at, amount=0, dedup_key=None):
    conn.execute(
        "INSERT INTO ai_pet_events (id, member_id, kind, amount, dedup_key, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (uuid.uuid4().hex, member, kind, amount, dedup_key, created_at),
    )


def _seed_shadows(conn, member, shells):
    """直接给状态行灌棉铃（只用于构造边界，业务不给「买铃」入口）。"""
    conn.execute(
        "INSERT INTO ai_pet_state "
        "(member_id, pet_id, scope, stage, shells, feed_count, interact_days, updated_at) "
        "VALUES (?, 'main', 'user', 'sprout', ?, 0, 0, ?) "
        "ON CONFLICT(member_id, pet_id, scope) DO UPDATE SET shells = excluded.shells",
        (member, shells, db.now_str()),
    )


def _day_offset(now, days, hour=12):
    """以 now 为基准，往前 days 个自然日的当天中午时间戳。"""
    return time.mktime(time.strptime(
        time.strftime("%Y-%m-%d", time.localtime(now - days * 86400)) + " %02d:00:00" % hour,
        "%Y-%m-%d %H:%M:%S"))


# ── 1. 建表 / 隔离守卫 ─────────────────────────────────
def test_pet_tables_registered(db_env):
    """两张新表既要真建出来，也要进 EXPECTED_TABLES（隔离守卫真源）。"""
    tables = db.table_names()
    assert "ai_pet_state" in tables
    assert "ai_pet_events" in tables
    assert "ai_pet_state" in db.EXPECTED_TABLES
    assert "ai_pet_events" in db.EXPECTED_TABLES


def test_pet_state_reserved_exchange_column_exists(db_env):
    """Q3 兑换只留字段、不实现动作：字段必须在，且默认空。"""
    conn = db.connect()
    try:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(ai_pet_state)")}
        assert "reserved_exchange_json" in cols
    finally:
        conn.close()


# ── 2. 阶段阈值 ────────────────────────────────────────
def test_stage_thresholds(db_env):
    """v2 友好化门槛（设计稿 §9.5.1）：0/2/5/10/18/30/45/60+30*(N-1)。"""
    assert pet.stage_of(0) == "sprout"
    assert pet.stage_of(1) == "sprout"
    assert pet.stage_of(2) == "puff"
    assert pet.stage_of(4) == "puff"
    assert pet.stage_of(5) == "ball"
    assert pet.stage_of(10) == "cloud"
    assert pet.stage_of(30) == "candy"
    assert pet.stage_of(45) == "royal"
    assert pet.stage_of(60) == "star1"
    assert pet.stage_of(90) == "star2"


# ── 3. 互动天数按自然日去重 ────────────────────────────
def test_interact_days_count_distinct_calendar_days(db_env):
    """同一天 3 种互动只 +1 天；换一天再 +1。"""
    now = time.time()
    today = db.to_time_str(now)[:10]
    yesterday = db.to_time_str(now - 86400)[:10]
    conn = db.connect()
    try:
        with db.transaction(conn):
            for kind in ("open_chat", "confirm", "checkin", "pet"):
                _insert_event(conn, "m-days", kind, today + " 10:00:00")
            _insert_event(conn, "m-days", "feed", yesterday + " 10:00:00")
        assert pet.count_interact_days(conn, "m-days") == 2
        assert pet.state_data(conn, "m-days", now)["interact_days"] == 2
    finally:
        conn.close()


# ── 4. 无记录 → 默认状态（故障不可见） ─────────────────
def test_state_without_record_returns_defaults(db_env):
    conn = db.connect()
    try:
        state = pet.state_data(conn, "member-no-record")
        assert state["stage"] == "sprout"
        assert state["shells"] == 0
        assert state["can_feed"] is False
        assert state["interact_days"] == 0
    finally:
        conn.close()


# ── 5. 情绪优先级（现算，不落库） ──────────────────────
def test_mood_priority(db_env):
    """celebrate > happy > sleepy > hungry > smile。"""
    now = time.time()
    today = db.to_time_str(now)[:10]
    conn = db.connect()
    try:
        with db.transaction(conn):
            _insert_event(conn, "m-celebrate", "confirm", db.to_time_str(now - 60))
            _insert_event(conn, "m-happy", "checkin", today + " 10:00:00")
        assert pet.mood_of(conn, "m-celebrate", now) == "celebrate"
        # happy：把 now 挪到白天，避免被 sleepy 抢先
        daytime = time.mktime(time.strptime(today + " 12:00:00", "%Y-%m-%d %H:%M:%S"))
        assert pet.mood_of(conn, "m-happy", daytime) == "happy"
        assert pet.mood_of(conn, "m-no-event", daytime) == "smile"
        night = time.mktime(time.strptime(today + " 23:30:00", "%Y-%m-%d %H:%M:%S"))
        assert pet.mood_of(conn, "m-no-event", night) == "sleepy"
        # hungry：无今日互动、白天、距上次 feed > 24h
        old_feed = db.to_time_str(daytime - 25 * 3600)
        with db.transaction(conn):
            _insert_event(conn, "m-hungry", "feed", old_feed, amount=-5)
        assert pet.mood_of(conn, "m-hungry", daytime) == "hungry"
    finally:
        conn.close()


# ── 6. 给铃去重：同一 dedup_key 连打 5 次只给一次铃 ──────
def test_same_dedup_key_counts_once(db_env):
    """同一 6 小时窗口连摸 5 次：**铃只给 1 次**（不刷铃）。

    ★ 2026-12-13 事件行数从 1 变成 5：现在每次抚摸都写一行事件（amount=0），
      这样服务端情绪能感知「刚被摸过」（surprise）。
      不变的契约：① 铃只给一次 ② 互动**次数**按 dedup 去重后仍是 1。
      事件行数变多 = 时间线更完整，不是刷铃。
    """
    now = time.time()
    conn = db.connect()
    try:
        for _ in range(5):
            result = pet.perform_action(conn, "fam", "m-pet", "pet", now=now)
        assert result["gained"] == 0            # 后 4 次是回放，不再给铃
        state = pet.state_data(conn, "m-pet", now)
        assert state["shells"] == 1             # ★ 铃只给一次（真契约）
        assert state["today_interactions"] == 1  # ★ 互动次数按 dedup 去重后仍是 1
        rows = conn.execute(
            "SELECT COUNT(*) AS n FROM ai_pet_events "
            "WHERE member_id = 'm-pet' AND kind = 'pet' AND amount > 0").fetchone()
        assert rows["n"] == 1                   # ★ 给铃的行只有 1 条
        allrows = conn.execute(
            "SELECT COUNT(*) AS n FROM ai_pet_events "
            "WHERE member_id = 'm-pet' AND kind = 'pet'").fetchone()
        assert allrows["n"] == 5                # 时间线：5 次触摸都有行
    finally:
        conn.close()


# ── 7. 喂养铃不足：不扣铃、不记负数、可喂=false ────────
def test_feed_without_shells_is_rejected(db_env):
    conn = db.connect()
    try:
        result = pet.perform_action(conn, "fam", "m-poor", "feed")
        assert result["gained"] == 0
        assert result["can_feed"] is False
        assert result["shells"] == 0
        rows = conn.execute(
            "SELECT COUNT(*) AS n FROM ai_pet_events "
            "WHERE member_id = 'm-poor' AND kind = 'feed'").fetchone()
        assert rows["n"] == 0
    finally:
        conn.close()


# ── 8. 喂养每日上限：第 3 次被拒 ───────────────────────
def test_feed_daily_limit_rejects_third(db_env):
    conn = db.connect()
    try:
        with db.transaction(conn):
            _seed_shadows(conn, "m-rich", 20)
        first = pet.perform_action(conn, "fam", "m-rich", "feed", dedup_key="feed-1")
        second = pet.perform_action(conn, "fam", "m-rich", "feed", dedup_key="feed-2")
        third = pet.perform_action(conn, "fam", "m-rich", "feed", dedup_key="feed-3")
        assert first["gained"] == -5 and second["gained"] == -5
        assert third["gained"] == 0 and third["can_feed"] is False
        assert third["shells"] == 10
    finally:
        conn.close()


# ── 9. 跨阈值 stage_changed ────────────────────────────
def test_stage_changed_when_crossing_threshold(db_env):
    """跨门槛实测：第 5 天进 ball、第 10 天进 cloud（新门槛）。"""
    now = time.time()
    conn = db.connect()
    try:
        with db.transaction(conn):
            for i in range(1, 5):  # 前 4 个自然日 → puff
                _insert_event(conn, "m-grow", "checkin", db.to_time_str(_day_offset(now, i)))
        day5 = _day_offset(now, 5)
        ball = pet.perform_action(conn, "fam", "m-grow", "checkin",
                                  dedup_key="c5", now=day5)
        assert ball["stage_changed"] is True
        assert ball["stage"] == "ball"
        with db.transaction(conn):
            for i in range(6, 10):  # 补到第 9 天
                _insert_event(conn, "m-grow", "checkin", db.to_time_str(_day_offset(now, i)))
        day10 = _day_offset(now, 10)
        cloud = pet.perform_action(conn, "fam", "m-grow", "checkin",
                                   dedup_key="c10", now=day10)
        assert cloud["stage_changed"] is True
        assert cloud["stage"] == "cloud"
    finally:
        conn.close()


# ── 10. 路由：无身份一律 401，不许带数据 ────────────────
def test_pet_routes_require_login(client):
    for resp in (
        client.get("/api/pet/state"),
        client.post("/api/pet/action", json={"kind": "pet"}),
        client.get("/api/pet/events", params={"days": 7}),
    ):
        assert resp.status_code in (401, 403)
        assert "shells" not in resp.text
        assert "stage" not in resp.text


# ── 11. 越权：两套家庭凭据读数互不相同 ─────────────────
def test_cross_family_state_is_isolated(client, make_family):
    """两个家庭各有自己的 member；读数必须不同（不是断言对方为 0）。"""
    family_a = make_family(names=("甲家娃",))
    family_b = make_family(names=("乙家娃",))
    conn = db.connect()
    try:
        # 服务端只认本家庭 owner 成员（注册时自动补的「我」），请求体传谁都不算
        owner_a = conn.execute(
            "SELECT id FROM members WHERE family_id = ? AND is_owner = 1 LIMIT 1",
            (family_a["family_id"],)).fetchone()["id"]
        owner_b = conn.execute(
            "SELECT id FROM members WHERE family_id = ? AND is_owner = 1 LIMIT 1",
            (family_b["family_id"],)).fetchone()["id"]
        with db.transaction(conn):
            # 甲家：7 个自然日 + 8 铃；乙家：1 天 + 0 铃
            now = time.time()
            for i in range(7):
                _insert_event(conn, owner_a, "checkin",
                              db.to_time_str(_day_offset(now, i)))
            _seed_shadows(conn, owner_a, 8)
            _insert_event(conn, owner_b, "checkin", db.now_str())
    finally:
        conn.close()

    state_a = client.get("/api/pet/state",
                         headers=family_a["headers"]).json()["data"]
    state_b = client.get("/api/pet/state",
                         headers=family_b["headers"]).json()["data"]
    assert state_a["stage"] != state_b["stage"]
    assert state_a["shells"] != state_b["shells"]
    assert state_a["shells"] == 8 and state_a["stage"] == "ball"
    assert state_b["shells"] == 0 and state_b["stage"] == "sprout"
    # 请求体里塞别人的 member_id 也拿不到对方状态
    forged = client.post("/api/pet/action",
                         json={"kind": "pet", "member_id": family_a["member_ids"][0]},
                         headers=family_b["headers"]).json()["data"]
    assert forged["shells"] == state_b["shells"] or forged["shells"] == 1


# ── 12. 主动交互上报：open_chat / confirm / checkin ─────
def test_interaction_reporting_via_action(client, register, login):
    register()
    headers = auth_headers(login())
    first = client.post("/api/pet/action", json={"kind": "open_chat"},
                        headers=headers).json()["data"]
    second = client.post("/api/pet/action", json={"kind": "open_chat"},
                         headers=headers).json()["data"]
    assert first["gained"] == 1 and second["gained"] == 0
    confirm = client.post("/api/pet/action",
                          json={"kind": "confirm", "dedup_key": "draft-key-1"},
                          headers=headers).json()["data"]
    assert confirm["gained"] == 1
    again = client.post("/api/pet/action",
                        json={"kind": "confirm", "dedup_key": "draft-key-1"},
                        headers=headers).json()["data"]
    assert again["gained"] == 0
    gains = []
    for _ in range(4):
        gains.append(client.post("/api/pet/action", json={"kind": "checkin"},
                                 headers=headers).json()["data"]["gained"])
    assert gains == [1, 1, 1, 0]


# ── 13. 事件端点：字段白名单 + 天数钳制 ────────────────
def test_events_endpoint_shape(client, register, login):
    register()
    headers = auth_headers(login())
    client.post("/api/pet/action", json={"kind": "open_chat"}, headers=headers)
    items = client.get("/api/pet/events", params={"days": 2},
                       headers=headers).json()["data"]["items"]
    assert len(items) == 1
    assert set(items[0]) == {"kind", "amount", "created_at"}
    # 超上限不报错、按 90 天处理（字节面上仍是一次成功空/非空返回）
    resp = client.get("/api/pet/events", params={"days": 999}, headers=headers)
    assert resp.status_code == 200 and resp.json()["ok"] is True


# ── 14. 故障不可见：内部函数抛异常也不出 5xx ───────────
def test_route_swallows_internal_exception(monkeypatch, client, register, login):
    register()
    headers = auth_headers(login())

    def boom(*args, **kwargs):
        raise RuntimeError("注入的故障")

    monkeypatch.setattr(pet, "state_data", boom)
    resp = client.get("/api/pet/state", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["data"] == pet.default_state()

    monkeypatch.setattr(pet, "perform_action", boom)
    resp = client.post("/api/pet/action", json={"kind": "feed"}, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["data"] == pet.default_state()


# ── ★ 2026-12-12 用户反馈：「我取消打卡居然没有减棉铃」──────────────
def _act(client, headers, kind):
    return client.post("/api/pet/action", json={"kind": kind}, headers=headers).json()["data"]


def _shells(client, headers):
    return client.get("/api/pet/state", headers=headers).json()["data"]["shells"]


def test_uncheckin_returns_the_bell(client, register, login):
    """打卡给 1 铃，取消打卡必须退回 1 铃（净变化 = 0）。"""
    register()
    headers = auth_headers(login())
    assert _act(client, headers, "checkin")["gained"] == 1
    mid = _shells(client, headers)
    assert _act(client, headers, "uncheckin")["gained"] == -1
    assert _shells(client, headers) == mid - 1


def test_uncheckin_twice_only_reverses_once(client, register, login):
    """退过就不能再退（没有可冲正的行时不再扣第二次）。"""
    register(); headers = auth_headers(login())
    _act(client, headers, "checkin")
    assert _act(client, headers, "uncheckin")["gained"] == -1
    assert _act(client, headers, "uncheckin")["gained"] == 0


def test_uncheckin_without_checkin_is_silent(client, register, login):
    """从没打过卡就点取消 ⇒ 不扣成负数、不写流水。"""
    register(); headers = auth_headers(login())
    assert _act(client, headers, "uncheckin")["gained"] == 0
    assert _shells(client, headers) == 0


def test_recheckin_after_cancel_still_earns(client, register, login):
    """★ 取消后再打一次必须还能拿铃（槽位编号不能复用，否则幂等闸门会吞掉）。"""
    register(); headers = auth_headers(login())
    assert _act(client, headers, "checkin")["gained"] == 1
    assert _act(client, headers, "uncheckin")["gained"] == -1
    assert _act(client, headers, "checkin")["gained"] == 1


def test_cancel_frees_the_daily_slot(client, register, login):
    """上限按**净得数**算：打 3 次退 1 次 ⇒ 还能再打 1 次；刷打刷撤拿不到第 4 颗。"""
    register(); headers = auth_headers(login())
    gains = [_act(client, headers, "checkin")["gained"] for _ in range(4)]
    assert gains == [1, 1, 1, 0]
    _act(client, headers, "uncheckin")
    assert _act(client, headers, "checkin")["gained"] == 1
    assert _act(client, headers, "checkin")["gained"] == 0
