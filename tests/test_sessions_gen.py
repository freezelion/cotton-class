"""排课生成：按需补生成的**六道护栏** + 多时段 + 临时课 + 归档双向断言。

对应任务书 §一.5 / §一.6 / §一.7 与 §三（补生成七护栏逐条用例）。
"""

from datetime import timedelta

from server import db, helpers, sessions_gen


def _create(fam, **overrides):
    payload = {
        "name": "数学班",
        "total_sessions": 30,
        "slots": [{"days": [0, 1, 2, 3, 4, 5, 6], "time": "16:00", "duration": 90}],
        "enrolled_student_ids": fam["member_ids"],
    }
    payload.update(overrides)
    resp = fam["client"].post("/api/classes", json=payload, headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    return resp.json()["class"]


def _rows(family_id, class_id=None):
    """直接读库（白盒断言：护栏是数据层的性质）。"""
    conn = db.connect()
    try:
        if class_id is None:
            return conn.execute(
                "SELECT * FROM class_sessions WHERE family_id = ? ORDER BY plan_date, plan_time",
                (family_id,)).fetchall()
        return conn.execute(
            "SELECT * FROM class_sessions WHERE family_id = ? AND class_id = ? "
            "ORDER BY plan_date, plan_time", (family_id, class_id)).fetchall()
    finally:
        conn.close()


def _iso(day):
    return day.isoformat()


# ── 护栏①：仅 active 班补 ────────────────────────────────
def test_guard_archived_class_is_not_generated(make_family):
    fam = make_family()
    item = _create(fam)
    resp = fam["client"].delete("/api/classes/%d" % item["id"], headers=fam["headers"])
    assert resp.status_code == 200
    today = helpers.today()
    added = sessions_gen.ensure_sessions_range(
        fam["family_id"], item["id"], _iso(today), _iso(today + timedelta(days=7)))
    assert added == 0
    assert _rows(fam["family_id"], item["id"]) == []


# ── 护栏②：跨度 > 400 天 → 裁剪 ──────────────────────────
def test_guard_range_is_clipped_to_400_days(make_family):
    fam = make_family()
    item = _create(fam)
    today = helpers.today()
    ten_years = today + timedelta(days=3650)
    added = sessions_gen.ensure_sessions_range(
        fam["family_id"], item["id"], _iso(today), _iso(ten_years))
    assert added > 0
    rows = _rows(fam["family_id"], item["id"])
    assert rows
    last = max(row["plan_date"] for row in rows)
    # 裁剪到 from + 400 天（**不生成 400 天之后的内容**）
    assert helpers.days_between(today, helpers.parse_date(last)) <= 400
    assert last <= _iso(today + timedelta(days=400))


# ── 护栏③：过去日期一律不写 ──────────────────────────────
def test_guard_past_dates_are_never_written(make_family):
    fam = make_family()
    past = helpers.today() - timedelta(days=30)
    item = _create(fam, start_date=_iso(past))
    added = sessions_gen.ensure_sessions_range(
        fam["family_id"], item["id"], _iso(past), _iso(helpers.today() + timedelta(days=3)))
    assert added > 0
    today_text = _iso(helpers.today())
    rows = _rows(fam["family_id"], item["id"])
    assert rows
    assert all(row["plan_date"] >= today_text for row in rows)


def test_guard_fully_past_range_returns_zero(make_family):
    fam = make_family()
    item = _create(fam)
    past = helpers.today() - timedelta(days=10)
    added = sessions_gen.ensure_sessions_range(
        fam["family_id"], item["id"], _iso(past - timedelta(days=5)),
        _iso(past - timedelta(days=1)))
    assert added == 0
    assert _rows(fam["family_id"], item["id"]) == []


# ── 护栏④：尊重 skip_dates / end_date / start_date ───────
def test_guard_skip_dates_has_no_cell(make_family):
    fam = make_family()
    today = helpers.today()
    skipped = today + timedelta(days=2)
    item = _create(fam, skip_dates=[_iso(skipped)])
    sessions_gen.ensure_sessions_range(
        fam["family_id"], item["id"], _iso(today), _iso(today + timedelta(days=6)))
    dates = [row["plan_date"] for row in _rows(fam["family_id"], item["id"])]
    assert dates
    assert _iso(skipped) not in dates


def test_guard_end_date_stops_generation(make_family):
    fam = make_family()
    today = helpers.today()
    end = today + timedelta(days=3)
    item = _create(fam, end_date=_iso(end))
    sessions_gen.ensure_sessions_range(
        fam["family_id"], item["id"], _iso(today), _iso(today + timedelta(days=30)))
    dates = [row["plan_date"] for row in _rows(fam["family_id"], item["id"])]
    assert dates
    assert max(dates) <= _iso(end)
    assert _iso(end + timedelta(days=1)) not in dates


def test_guard_start_date_limits_generation(make_family):
    fam = make_family()
    today = helpers.today()
    start = today + timedelta(days=5)
    item = _create(fam, start_date=_iso(start))
    sessions_gen.ensure_sessions_range(
        fam["family_id"], item["id"], _iso(today), _iso(today + timedelta(days=10)))
    dates = [row["plan_date"] for row in _rows(fam["family_id"], item["id"])]
    assert dates
    assert min(dates) >= _iso(start)


# ── 护栏⑤：幂等（第二跑新增 0）──────────────────────────
def test_guard_generation_is_idempotent(make_family):
    fam = make_family()
    item = _create(fam)
    today = helpers.today()
    first = sessions_gen.ensure_sessions_range(
        fam["family_id"], item["id"], _iso(today), _iso(today + timedelta(days=7)))
    assert first > 0
    count_after_first = len(_rows(fam["family_id"], item["id"]))
    second = sessions_gen.ensure_sessions_range(
        fam["family_id"], item["id"], _iso(today), _iso(today + timedelta(days=7)))
    assert second == 0
    assert len(_rows(fam["family_id"], item["id"])) == count_after_first


# ── 护栏⑥：同批次 (date, time) 去重 ─────────────────────
def test_guard_same_slot_time_not_duplicated(make_family):
    """两个时段落在同一时刻 → 只留一格（existing 集合含 (date,time)）。"""
    fam = make_family()
    item = _create(fam, slots=[
        {"days": [0, 1, 2, 3, 4, 5, 6], "time": "16:00", "duration": 60},
        {"days": [0, 1, 2, 3, 4, 5, 6], "time": "16:00", "duration": 90},
    ])
    today = helpers.today()
    sessions_gen.ensure_sessions_range(
        fam["family_id"], item["id"], _iso(today), _iso(today + timedelta(days=3)))
    rows = _rows(fam["family_id"], item["id"])
    keys = [(row["plan_date"], row["plan_time"]) for row in rows]
    assert len(keys) == len(set(keys))


# ── 远期月有内容（按需补生成）────────────────────────────
def test_far_future_month_has_content(make_family):
    fam = make_family()
    item = _create(fam)
    target = helpers.today() + timedelta(days=120)
    resp = fam["client"].get(
        "/api/sessions?from=%s&to=%s" % (_iso(target), _iso(target + timedelta(days=6))),
        headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["count"] > 0
    assert body["sessions"][0]["plan_date"] >= _iso(target)


def test_sessions_endpoint_generates_on_demand(make_family):
    fam = make_family()
    item = _create(fam)
    today = helpers.today()
    resp = fam["client"].get(
        "/api/sessions?from=%s&to=%s" % (_iso(today), _iso(today + timedelta(days=2))),
        headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["count"] > 0
    assert len(_rows(fam["family_id"], item["id"])) == resp.json()["count"]


# ── 多时段：同班同日两格共存 ─────────────────────────────
def test_two_slots_same_day_coexist(make_family):
    fam = make_family()
    item = _create(fam, slots=[
        {"days": [0, 1, 2, 3, 4, 5, 6], "time": "16:00", "duration": 60},
        {"days": [0, 1, 2, 3, 4, 5, 6], "time": "18:00", "duration": 60},
    ])
    today = helpers.today()
    sessions_gen.ensure_sessions_range(
        fam["family_id"], item["id"], _iso(today), _iso(today + timedelta(days=1)))
    rows = _rows(fam["family_id"], item["id"])
    same_day = {}
    for row in rows:
        same_day.setdefault(row["plan_date"], []).append(row["plan_time"])
    assert same_day, rows
    for day, times in same_day.items():
        assert sorted(times) == ["16:00", "18:00"]


# ── 临时课（manual）──────────────────────────────────────
def test_manual_session_can_be_created_and_deleted(make_family):
    fam = make_family()
    item = _create(fam)
    today = helpers.today()
    resp = fam["client"].post("/api/sessions", headers=fam["headers"], json={
        "class_id": item["id"], "plan_date": _iso(today),
        "plan_time": "20:00", "note": "临时加课",
        "member_ids": [fam["member_ids"][0]],
    })
    assert resp.status_code == 200, resp.text
    session = resp.json()["session"]
    assert session["source"] == "manual"
    assert session["attended_count"] == 1        # 建课时一并打卡 → 天然计入人次

    # 重复建同一格 → 400
    resp = fam["client"].post("/api/sessions", headers=fam["headers"], json={
        "class_id": item["id"], "plan_date": _iso(today), "plan_time": "20:00",
    })
    assert resp.status_code == 400
    assert resp.json()["code"] == "E_DUPLICATE"

    # 删除 → 连 attendee 行一起删
    resp = fam["client"].delete("/api/sessions/%d" % session["id"],
                                headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    conn = db.connect()
    try:
        left = conn.execute("SELECT COUNT(*) AS n FROM session_attendees WHERE session_id = ?",
                            (session["id"],)).fetchone()["n"]
    finally:
        conn.close()
    assert left == 0


def test_auto_session_cannot_be_deleted(make_family):
    """auto 格子拒绝删除（提示用跳过日）。"""
    fam = make_family()
    item = _create(fam)
    today = helpers.today()
    sessions_gen.ensure_sessions_range(
        fam["family_id"], item["id"], _iso(today), _iso(today + timedelta(days=1)))
    row = _rows(fam["family_id"], item["id"])[0]
    assert row["source"] == "auto"
    resp = fam["client"].delete("/api/sessions/%d" % row["id"], headers=fam["headers"])
    assert resp.status_code == 400, resp.text
    assert resp.json()["code"] == "E_NOT_MANUAL"


def test_manual_session_validates_date_and_time(make_family):
    fam = make_family()
    item = _create(fam)
    resp = fam["client"].post("/api/sessions", headers=fam["headers"], json={
        "class_id": item["id"], "plan_date": "不是日期", "plan_time": "20:00"})
    assert resp.status_code == 400
    assert resp.json()["code"] == "E_BAD_DATE"
    resp = fam["client"].post("/api/sessions", headers=fam["headers"], json={
        "class_id": item["id"], "plan_date": _iso(helpers.today()), "plan_time": "25:00"})
    assert resp.status_code == 400
    assert resp.json()["code"] == "E_BAD_TIME"


# ── 归档双向断言 ─────────────────────────────────────────
def test_archived_class_sessions_history_visible_but_calendar_hidden(make_family):
    """历史查询**含**归档班；排课/日历视图**不含**归档班。"""
    fam = make_family()
    item = _create(fam)
    today = helpers.today()
    sessions_gen.ensure_sessions_range(
        fam["family_id"], item["id"], _iso(today), _iso(today + timedelta(days=3)))
    resp = fam["client"].delete("/api/classes/%d" % item["id"], headers=fam["headers"])
    assert resp.status_code == 200

    # 1) 数据层默认（历史查询）→ 含归档班
    history = sessions_gen.list_sessions(
        fam["family_id"], _iso(today), _iso(today + timedelta(days=3)))
    assert history, "历史查询应包含归档班的课次"

    # 2) 排课 / 日历视图 → 不含归档班
    resp = fam["client"].get(
        "/api/sessions?from=%s&to=%s" % (_iso(today), _iso(today + timedelta(days=3))),
        headers=fam["headers"])
    assert resp.status_code == 200
    assert resp.json()["count"] == 0

    # 3) 显式要归档 → 能查到
    resp = fam["client"].get(
        "/api/sessions?from=%s&to=%s&include_archived=true"
        % (_iso(today), _iso(today + timedelta(days=3))), headers=fam["headers"])
    assert resp.json()["count"] == len(history)


# ── 隔离 ─────────────────────────────────────────────────
def test_sessions_are_family_scoped(make_family):
    a = make_family()
    b = make_family()
    item = _create(a)
    today = helpers.today()
    sessions_gen.ensure_sessions_range(
        a["family_id"], item["id"], _iso(today), _iso(today + timedelta(days=2)))
    resp = b["client"].get(
        "/api/sessions?from=%s&to=%s" % (_iso(today), _iso(today + timedelta(days=2))),
        headers=b["headers"])
    assert resp.status_code == 200
    assert resp.json()["count"] == 0
