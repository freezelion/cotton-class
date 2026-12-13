"""P3-A · 建议引擎 + 路由回归（server/suggestions.py / server/suggest_routes.py）。

前 14 条严格对应任务书 U4 的 14 项；其中第 13 / 14 条各自**同时**断言
「只读不写业务表」与「mark_shown 失败不抛异常」（模块层 + 路由层各一遍），
保证无论按哪种编号理解都覆盖到。第 15~19 条补 U3 四条路由的
登录白名单 / 频控副作用 / 开关读写与跨家庭隔离。

全程临时库（conftest 的 db_env），不打真网络、不碰生产库。
"""
import uuid
from datetime import timedelta

import pytest

from tests.conftest import *  # noqa

from server import db, deps, helpers, suggestions

LIST_PATH = "/api/suggestions"
SHOWN_PATH = "/api/suggestions/shown"
RESPOND_PATH = "/api/suggestions/respond"
SETTINGS_PATH = "/api/suggestions/settings"

TABLES = ("classes", "class_sessions", "session_attendees", "payments",
          "agent_suggestions", "agent_suggestion_weights")


# ── 夹具小工具：直接造数据，避免走 HTTP 引入无关写 ──────────
def _day(offset):
    return (helpers.today() + timedelta(days=offset)).isoformat()


def _add_class(fid, name="数学班", total=10, price=100, end_date=None):
    conn = db.connect()
    try:
        cur = conn.execute(
            "INSERT INTO classes (family_id, name, mode, total_sessions, "
            " price_cny, end_date, enrolled_student_ids) "
            "VALUES (?,?,?,?,?,?,'[]')",
            (str(fid), name, "sessions", total, price, end_date))
        return int(cur.lastrowid)
    finally:
        conn.close()


def _add_sessions(fid, cid, dates):
    ids = []
    conn = db.connect()
    try:
        for day in dates:
            cur = conn.execute(
                "INSERT INTO class_sessions (class_id, family_id, plan_date, plan_time) "
                "VALUES (?,?,?,'10:00')", (cid, str(fid), str(day)))
            ids.append(int(cur.lastrowid))
    finally:
        conn.close()
    return ids


def _attend(fid, sid, member_id):
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO session_attendees (session_id, family_id, member_id) "
            "VALUES (?,?,?)", (sid, str(fid), str(member_id)))
    finally:
        conn.close()


def _shown_rows(fid, kinds, when=None):
    """直接塞今日 shown 记录（绕开 6 小时判据，专测日上限）。"""
    conn = db.connect()
    try:
        with db.transaction(conn):
            for kind in kinds:
                conn.execute(
                    "INSERT INTO agent_suggestions "
                    "(id, family_id, kind, title, status, shown_at, created_at) "
                    "VALUES (?,?,?,?,'shown',?,?)",
                    (uuid.uuid4().hex, str(fid), kind, kind,
                     when or db.now_str(), db.now_str()))
    finally:
        conn.close()


def _set_weights(fid, weight=0.5, enabled=None):
    """初始化四类权重；enabled=None → 沿用默认只开两类。"""
    conn = db.connect()
    try:
        for kind in suggestions.ALL_KINDS:
            on = (kind in suggestions.DEFAULT_ENABLED if enabled is None
                  else kind in enabled)
            conn.execute(
                "INSERT INTO agent_suggestion_weights "
                "(family_id, kind, weight, enabled, updated_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(family_id, kind) DO UPDATE SET "
                " weight = excluded.weight, enabled = excluded.enabled",
                (str(fid), kind, weight, 1 if on else 0, db.now_str()))
    finally:
        conn.close()


def _table_counts():
    conn = db.connect()
    try:
        return {t: conn.execute("SELECT COUNT(*) AS n FROM %s" % t)
                .fetchone()["n"] for t in TABLES}
    finally:
        conn.close()


def _weight_row(fid, kind):
    conn = db.connect()
    try:
        return conn.execute(
            "SELECT * FROM agent_suggestion_weights "
            "WHERE family_id = ? AND kind = ?", (str(fid), kind)).fetchone()
    finally:
        conn.close()


def _suggestion_row(fid, kind):
    conn = db.connect()
    try:
        return conn.execute(
            "SELECT * FROM agent_suggestions "
            "WHERE family_id = ? AND kind = ? "
            "ORDER BY shown_at DESC, created_at DESC LIMIT 1",
            (str(fid), kind)).fetchone()
    finally:
        conn.close()


# ── U4 #1~#4：四类触发器 ────────────────────────────────────
def test_sessions_low_has_concrete_number(make_family):
    """余额 1 节 → 产出建议，title / evidence 都带具体数字。"""
    fam = make_family()
    fid = fam["family_id"]
    cid = _add_class(fid, name="数学班", total=1, price=100)
    _add_sessions(fid, cid, [_day(-1)])
    items = suggestions.collect_triggers(fid)
    low = [i for i in items if i["kind"] == "sessions_low"]
    assert len(low) == 1, items
    assert "只剩 1 节" in low[0]["title"], low[0]
    assert low[0]["evidence"]["remaining"] == 1
    assert low[0]["evidence"]["used"] == 0
    assert low[0]["evidence"]["total_sessions"] == 1


def test_enough_balance_does_not_trigger_sessions_low(make_family):
    """余额 10 节（>2）→ 不产 sessions_low。"""
    fid = make_family()["family_id"]
    cid = _add_class(fid, total=10)
    _add_sessions(fid, cid, [_day(-1)])
    items = suggestions.collect_triggers(fid)
    assert not any(i["kind"] == "sessions_low" for i in items), items


def test_missed_streak_needs_three_consecutive(make_family):
    """连续 3 次无人打卡 → 产出；只有 2 次 → 不产出。"""
    fid = make_family()["family_id"]
    a = _add_class(fid, name="三连班", total=20)
    b = _add_class(fid, name="两连班", total=20)
    _add_sessions(fid, a, [_day(-40), _day(-39), _day(-38)])
    _add_sessions(fid, b, [_day(-40), _day(-39)])
    items = suggestions.collect_triggers(fid)
    streaks = [i for i in items if i["kind"] == "missed_streak"]
    assert len(streaks) == 1, items
    assert streaks[0]["evidence"]["class_id"] == a
    assert streaks[0]["evidence"]["streak"] == 3
    assert len(streaks[0]["evidence"]["session_ids"]) == 3
    assert len(streaks[0]["evidence"]["sessions"]) == 3


def test_week_idle_three_unattended_this_week(make_family):
    """本周已过去的日子里 ≥3 个未打卡课次 → 产出 week_idle。

    ★ 2026-12-14 口径修正：原实现把「周一~周日」整个窗口都算进来 ——
    未来还没上的课次天然无打卡，会被虚报成「没记录」（与 missed_streak 同源 bug，
    线上表现为「美术连着 9 次没人打卡」全是 2027 年）。窗口收窄为 周一~昨天。
    """
    fid = make_family()["family_id"]
    today = helpers.today()
    monday = today - timedelta(days=today.weekday())
    past_days = [(monday + timedelta(days=i)).isoformat() for i in range(7)
                 if (monday + timedelta(days=i)) < today]
    if len(past_days) < 3:
        pytest.skip("今天是周一~周三：本周已过去的天数不足 3（该分支由 "
                    "test_suggestions_future_guard_20261213 覆盖）")
    cid = _add_class(fid, name="本周班", total=20)
    ids = _add_sessions(fid, cid, past_days[:3])
    # 再塞两个未来的课次：新口径下不得计入
    _add_sessions(fid, cid, [(monday + timedelta(days=i)).isoformat()
                             for i in range(7) if (monday + timedelta(days=i)) >= today][:2])
    items = suggestions.collect_triggers(fid)
    idle = [i for i in items if i["kind"] == "week_idle"]
    assert len(idle) == 1, items
    assert idle[0]["evidence"]["count"] == 3
    assert set(idle[0]["evidence"]["session_ids"]) == set(ids)


# ── U4 #5~#8：频控 ──────────────────────────────────────────
def test_same_kind_within_six_hours_is_rejected(make_family):
    """同类 6 小时内第二次 → can_show False。"""
    fid = make_family()["family_id"]
    assert suggestions.mark_shown(fid, "sessions_low") is True
    ok, reason = suggestions.can_show(fid, "sessions_low")
    assert ok is False
    assert "6 小时" in reason, reason


def test_daily_limit_three_rejects_fourth(make_family):
    """今日已 shown 3 条（其它类型）→ 第 4 条被拒。"""
    fid = make_family()["family_id"]
    _set_weights(fid, enabled=tuple(suggestions.ALL_KINDS))
    _shown_rows(fid, ("missed_streak", "sessions_expiring", "week_idle"))
    ok, reason = suggestions.can_show(fid, "sessions_low")
    assert ok is False
    assert "上限 3" in reason, reason


def test_default_only_two_kinds_enabled(make_family):
    """新家庭未初始化权重：只开 sessions_low / missed_streak 两类。"""
    fid = make_family()["family_id"]
    for kind in ("sessions_expiring", "week_idle"):
        ok, reason = suggestions.can_show(fid, kind)
        assert ok is False and "未开启" in reason, (kind, ok, reason)
    ok, reason = suggestions.can_show(fid, "sessions_low")
    assert ok is True, reason


def test_weight_below_min_blocks(make_family):
    """权重 <0.3 → 不出建议（list_suggestions 也过滤掉）。"""
    fid = make_family()["family_id"]
    cid = _add_class(fid, total=1)
    _add_sessions(fid, cid, [_day(-1)])
    _set_weights(fid, weight=0.2)
    ok, reason = suggestions.can_show(fid, "sessions_low")
    assert ok is False and "权重过低" in reason, reason
    assert not any(i["kind"] == "sessions_low"
                   for i in suggestions.list_suggestions(fid))


# ── U4 #9~#11：用户反应与 clamp ─────────────────────────────
def test_respond_dismissed_lowers_score(make_family):
    """dismissed → score -0.15、dismissed_count=1、记 responded_at。"""
    fid = make_family()["family_id"]
    assert suggestions.mark_shown(fid, "sessions_low") is True
    result = suggestions.respond(fid, "sessions_low", "dismissed")
    assert result["ok"] is True
    assert result["dismissed_count"] == 1
    assert result["score"] == pytest.approx(0.35)
    row = _weight_row(fid, "sessions_low")
    assert row["weight"] == pytest.approx(0.35)
    assert row["dismissed_count"] == 1
    shown = _suggestion_row(fid, "sessions_low")
    assert shown["status"] == "dismissed"
    assert shown["responded_at"]


def test_respond_adopted_raises_score(make_family):
    """adopted → score +0.1、adopted_count=1、记 responded_at。"""
    fid = make_family()["family_id"]
    assert suggestions.mark_shown(fid, "sessions_low") is True
    result = suggestions.respond(fid, "sessions_low", "adopted")
    assert result["ok"] is True
    assert result["adopted_count"] == 1
    assert result["score"] == pytest.approx(0.6)
    row = _weight_row(fid, "sessions_low")
    assert row["weight"] == pytest.approx(0.6)
    assert row["adopted_count"] == 1
    shown = _suggestion_row(fid, "sessions_low")
    assert shown["status"] == "adopted"
    assert shown["responded_at"]


def test_score_is_clamped_to_zero_and_one(make_family):
    """score 不越 0~1：0.95 采纳 → 1.0；0.05 忽略 → 0.0。"""
    fid = make_family()["family_id"]
    _set_weights(fid, weight=0.95)
    assert suggestions.respond(fid, "sessions_low", "adopted")["score"] == 1.0
    _set_weights(fid, weight=0.05)
    assert suggestions.respond(fid, "sessions_low", "dismissed")["score"] == 0.0


# ── U4 #12：跨家庭不可见 ────────────────────────────────────
def test_list_suggestions_is_family_scoped(make_family):
    """A 家看不到 B 家的建议（函数层 + 路由层）。"""
    a = make_family()
    b = make_family()
    ca = _add_class(a["family_id"], name="A班", total=1)
    cb = _add_class(b["family_id"], name="B班", total=1)
    _add_sessions(a["family_id"], ca, [_day(-1)])
    _add_sessions(b["family_id"], cb, [_day(-1)])
    ia = suggestions.list_suggestions(a["family_id"])
    ib = suggestions.list_suggestions(b["family_id"])
    assert any(i["evidence"]["class_id"] == ca for i in ia), ia
    assert all(i["evidence"].get("class_id") != ca for i in ib), ib
    assert any(i["evidence"]["class_id"] == cb for i in ib), ib
    resp = b["client"].get(LIST_PATH, headers=b["headers"])
    assert resp.status_code == 200, resp.text
    assert all(i["evidence"].get("class_id") != ca
               for i in resp.json()["items"]), resp.json()


# ── U4 #13 / #14：两条硬约束，每条都同时断言两个性质 ────────
def test_read_only_and_mark_shown_failure_never_raise(make_family):
    """"只读不写表" + "mark_shown 失败不抛异常"（模块层，任务书 #14 + #13）。"""
    fid = make_family()["family_id"]
    cid = _add_class(fid, total=1)
    _add_sessions(fid, cid, [_day(-1), _day(-2), _day(-3)])
    before = _table_counts()
    triggers = suggestions.collect_triggers(fid)
    listed = suggestions.list_suggestions(fid)
    assert triggers and listed
    assert _table_counts() == before, "只读调用前后业务表行数必须一致"

    # 模拟表不存在：mark_shown 吞掉异常返回 False，绝不冒泡。
    conn = db.connect()
    try:
        conn.execute("DROP TABLE agent_suggestions")
    finally:
        conn.close()
    assert suggestions.mark_shown(fid, "sessions_low") is False


def test_shown_failure_no_5xx_and_get_route_does_not_write(make_family):
    """"mark_shown 失败不抛异常" + "只读不写表"（路由层，任务书 #13 + #14）。"""
    fam = make_family()
    fid = fam["family_id"]
    cid = _add_class(fid, total=1)
    _add_sessions(fid, cid, [_day(-1)])
    before = _table_counts()
    resp = fam["client"].get(LIST_PATH, headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert _table_counts() == before, "GET 建议列表前后业务表行数必须一致"

    conn = db.connect()
    try:
        conn.execute("DROP TABLE agent_suggestions")
    finally:
        conn.close()
    resp = fam["client"].post(SHOWN_PATH, json={"kind": "sessions_low"},
                              headers=fam["headers"])
    assert resp.status_code == 200, resp.text   # 无 5xx、无未捕获异常
    assert resp.json()["ok"] is False


# ── U3 路由补充：白名单 / 副作用 / 开关 ─────────────────────
def test_all_four_routes_require_login_and_stay_off_whitelist(client):
    """四条路由都不进公开白名单，未登录一律 401。"""
    for path in (LIST_PATH, SETTINGS_PATH):
        assert path not in deps.PUBLIC_API_PATHS
        assert client.get(path).status_code == 401
    for path in (SHOWN_PATH, RESPOND_PATH, SETTINGS_PATH):
        assert path not in deps.PUBLIC_API_PATHS
        assert client.post(path, json={}).status_code == 401


def test_get_list_honors_limit(make_family):
    """?limit= 生效：limit=1 只回一条。

    ⚠️ 2026-12-11 修正：本测试原用「两个班（同一类型 sessions_low）」造候选，
       期望 limit=2 回 2 条 —— 这与「同类折叠成一条」的新口径冲突。
       本意是验证 **limit 参数生效**，故改为造**两种不同类型**的候选
       （sessions_low + missed_streak），既验证 limit，又与新口径自洽。
    """
    fam = make_family()
    fid = fam["family_id"]
    # 甲班：总课时 1 且已有 1 次打卡 → 余额 0 → 触发 sessions_low
    cid_low = _add_class(fid, name="甲班", total=1)
    sids = _add_sessions(fid, cid_low, [_day(-1)])
    member_ids = fam.get("member_ids") or []
    assert member_ids, "make_family 应返回 member_ids"
    _attend(fid, sids[0], member_ids[0])
    # 乙班：连着 3 次无打卡 → 触发 missed_streak
    cid_miss = _add_class(fid, name="乙班", total=10)
    _add_sessions(fid, cid_miss, [_day(-1), _day(-2), _day(-3)])
    resp = fam["client"].get(LIST_PATH + "?limit=1", headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["limit"] == 1
    assert len(data["items"]) == 1, data
    resp = fam["client"].get(LIST_PATH + "?limit=2", headers=fam["headers"])
    assert len(resp.json()["items"]) == 2, resp.text


def test_shown_route_records_and_counts(make_family):
    """POST /shown 才写 shown 记录 + shown_count，并立刻触发 6 小时频控。"""
    fam = make_family()
    fid = fam["family_id"]
    resp = fam["client"].post(SHOWN_PATH, json={"kind": "sessions_low"},
                              headers=fam["headers"])
    assert resp.status_code == 200 and resp.json()["ok"] is True, resp.text
    assert _weight_row(fid, "sessions_low")["shown_count"] == 1
    assert _suggestion_row(fid, "sessions_low")["status"] == "shown"
    ok, reason = suggestions.can_show(fid, "sessions_low")
    assert ok is False and "6 小时" in reason, reason


def test_respond_route_updates_weight(make_family):
    """POST /respond 走 respond：采纳升权、不 5xx。"""
    fam = make_family()
    resp = fam["client"].post(RESPOND_PATH,
                              json={"kind": "sessions_low", "action": "adopted"},
                              headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True
    assert resp.json()["score"] == pytest.approx(0.6)
    row = _weight_row(fam["family_id"], "sessions_low")
    assert row["adopted_count"] == 1


def test_settings_route_read_write_and_isolation(make_family):
    """GET/POST 开关按家庭隔离；未知 kind → 400；body 里的 family_id 被忽略。"""
    a = make_family()
    b = make_family()

    def _items(client, headers):
        resp = client.get(SETTINGS_PATH, headers=headers)
        assert resp.status_code == 200, resp.text
        return {i["kind"]: i for i in resp.json()["items"]}

    initial = _items(a["client"], a["headers"])
    assert set(initial) == set(suggestions.ALL_KINDS)
    assert initial["sessions_low"]["enabled"] is True
    assert initial["week_idle"]["enabled"] is False

    resp = a["client"].post(SETTINGS_PATH, headers=a["headers"],
                            json={"settings": [{"kind": "week_idle",
                                                "enabled": True, "weight": 0.4}]})
    assert resp.status_code == 200 and resp.json()["ok"] is True, resp.text
    updated = {i["kind"]: i for i in resp.json()["items"]}
    assert updated["week_idle"]["enabled"] is True
    assert updated["week_idle"]["weight"] == pytest.approx(0.4)

    # B 家不受 A 家改动影响；A 家改自己的，B 家 body 伪造 family_id 不生效。
    assert _items(b["client"], b["headers"])["week_idle"]["enabled"] is False
    resp = b["client"].post(SETTINGS_PATH, headers=b["headers"],
                            json={"family_id": a["family_id"],
                                  "kind": "sessions_low", "enabled": False})
    assert resp.status_code == 200, resp.text
    assert _items(a["client"], a["headers"])["sessions_low"]["enabled"] is True
    assert _items(b["client"], b["headers"])["sessions_low"]["enabled"] is False

    bad = a["client"].post(SETTINGS_PATH, headers=a["headers"],
                           json={"kind": "not_a_kind", "enabled": True})
    assert bad.status_code == 400
    assert bad.json()["code"] == "E_SUGGEST_KIND"


def test_same_kind_deduped_to_one(make_family):
    """同类建议只出第一条（2026-12-11 实测修正）。

    原实现按班级逐条出，演示库（从无打卡）一次返回 3 条 missed_streak，
    正好把「每日 ≤3 条」上限吃光，其它类型反而出不来。
    """
    import server.suggestions as sg

    class _FakeConn:
        def execute(self, sql, params=()):
            return self

        def fetchone(self):
            return None

        def fetchall(self):
            return []

        def close(self):
            pass

    items = [
        {"kind": "missed_streak", "title": "A 连着 5 次没人打卡"},
        {"kind": "missed_streak", "title": "B 连着 9 次没人打卡"},
        {"kind": "sessions_low", "title": "C 只剩 1 节了"},
    ]
    orig_triggers = sg.collect_triggers
    orig_can = sg._can_show
    orig_row = sg._weight_row
    orig_val = sg._weight_value
    orig_connect = sg.db.connect
    try:
        sg.collect_triggers = lambda fid: items
        sg._can_show = lambda *a, **k: (True, "ok")
        sg._weight_row = lambda *a, **k: None
        sg._weight_value = lambda *a, **k: 0.5
        sg.db.connect = lambda *a, **k: _FakeConn()
        out = sg.list_suggestions("f1", limit=5)
    finally:
        sg.collect_triggers = orig_triggers
        sg._can_show = orig_can
        sg._weight_row = orig_row
        sg._weight_value = orig_val
        sg.db.connect = orig_connect

    kinds = [x["kind"] for x in out]
    assert kinds.count("missed_streak") == 1, "同类建议应只出一条，实际 %s" % kinds
    assert "sessions_low" in kinds, "不同类应照常出现，实际 %s" % kinds
    first = [x for x in out if x["kind"] == "missed_streak"][0]
    assert first.get("also") == 1, "应折叠提示还有 1 条同类，实际 %s" % first.get("also")
