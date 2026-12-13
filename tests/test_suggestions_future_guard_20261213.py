"""2026-12-13 线上 bug 回归：missed_streak / week_idle 把未来课次算成「没打卡」。

用户报：刷新 class.shanbo.fun 今天页，顶部提示「美术连着 9 次没人打卡」，
点开的日期几乎全是 2027 年（自动排课预生成的未来课次），只有一个 2026-12-12。
根因：streak 从最大 plan_date 倒着数，未来课次天然无打卡 → 全部计入。
口径：只有 **已到期**（plan_date < 今天）的课次才允许算「没打卡」。
"""
from datetime import timedelta

from tests.conftest import *  # noqa

from server import db, helpers, suggestions


def _day(offset):
    return (helpers.today() + timedelta(days=offset)).isoformat()


def _add_class(fid, name, total=30):
    conn = db.connect()
    try:
        cur = conn.execute(
            "INSERT INTO classes (family_id, name, mode, total_sessions, "
            " price_cny, end_date, enrolled_student_ids) "
            "VALUES (?,?,?,?,?,?,'[]')",
            (str(fid), name, "sessions", total, 100, None))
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


def _streaks(fid):
    return [i for i in suggestions.collect_triggers(fid) if i["kind"] == "missed_streak"]


def test_future_sessions_never_count_as_missed(make_family):
    """线上场景复刻：3 个过去欠卡 + 6 个 2027 课次 → streak=3 且不含未来日期。"""
    fid = make_family()["family_id"]
    cid = _add_class(fid, "美术")
    _add_sessions(fid, cid, [_day(i) for i in (30, 37, 44, 51, 58, 65)])  # 未来：没上≠没打
    past = [_day(-1), _day(-2), _day(-3)]
    _add_sessions(fid, cid, past)
    items = _streaks(fid)
    assert len(items) == 1, items
    ev = items[0]["evidence"]
    assert ev["streak"] == 3, ev                    # 旧口径会得到 9
    got = [s["plan_date"] for s in ev["sessions"]]
    assert sorted(got, reverse=True) == sorted(past, reverse=True), got
    assert "9" not in items[0]["title"], items[0]["title"]


def test_only_two_past_unattended_with_future_backlog_no_trigger(make_family):
    """过去只欠 2 次、未来排了一堆 → 不该触发（旧口径会数成 5 连）。"""
    fid = make_family()["family_id"]
    cid = _add_class(fid, "书法")
    _add_sessions(fid, cid, (_day(3), _day(10), _day(17)))
    _add_sessions(fid, cid, (_day(-1), _day(-2)))
    assert _streaks(fid) == []


def test_streak_ignores_future_without_breaking(make_family):
    """未来课次夹在中间不中断也不虚增：过去欠 4 连 → 恰为 4。"""
    fid = make_family()["family_id"]
    cid = _add_class(fid, "篮球")
    _add_sessions(fid, cid, (_day(1), _day(2)))          # 夹在中间的未来
    _add_sessions(fid, cid, (_day(-1), _day(-2), _day(-3), _day(-4)))
    items = _streaks(fid)
    assert len(items) == 1, items
    assert items[0]["evidence"]["streak"] == 4, items[0]["evidence"]


def test_week_idle_only_counts_days_already_past(make_family):
    """week_idle 窗口 = 周一~昨天：未来的本周课次不得计入。"""
    today = helpers.today()
    monday = today - timedelta(days=today.weekday())
    week = [monday + timedelta(days=i) for i in range(7)]
    future = [d.isoformat() for d in week if d >= today]
    past_in_week = [d.isoformat() for d in week if d < today]
    fid = make_family()["family_id"]
    cid = _add_class(fid, "本周班")
    _add_sessions(fid, cid, future)                # 未来部分：不算
    _add_sessions(fid, cid, past_in_week[:3])      # 已过去的部分：算
    idle = [i for i in suggestions.collect_triggers(fid) if i["kind"] == "week_idle"]
    if len(past_in_week) >= 3:
        assert len(idle) == 1, idle
        dates = {s["plan_date"] for s in idle[0]["evidence"]["sessions"]}
        assert dates == set(past_in_week[:3]), dates
    else:
        # 今天是周一~周三：已过去不足 3 天，即使未来课次拉满也不该出提醒
        assert idle == [], idle
