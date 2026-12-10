"""PUT /api/sessions/{session_id}：哨兵语义 + 跨家庭 404 + 归档拒绝 + is_modified。

每个用例都独立建库（conftest 的 make_family），并且用**直读库**断言「真落库」，
不做「接口回显即通过」的假绿。
"""

from datetime import timedelta

from server import db, helpers, sessions_gen


def _create_class(fam, **overrides):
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


def _make_session(fam, day_offset=1, time="10:00", note=None):
    cls = _create_class(fam)
    day = helpers.today() + timedelta(days=day_offset)
    resp = fam["client"].post("/api/sessions", headers=fam["headers"], json={
        "class_id": cls["id"], "plan_date": day.isoformat(),
        "plan_time": time, "note": note,
    })
    assert resp.status_code == 200, resp.text
    return resp.json()["session"]


def _row(session_id):
    conn = db.connect()
    try:
        return conn.execute(
            "SELECT * FROM class_sessions WHERE id = ?", (session_id,)).fetchone()
    finally:
        conn.close()


def _put(fam, session_id, payload):
    return fam["client"].put("/api/sessions/%d" % session_id,
                             headers=fam["headers"], json=payload)


# ── 改时间 / 改日期 ────────────────────────────────────────
def test_update_plan_time(make_family):
    fam = make_family()
    session = _make_session(fam)
    resp = _put(fam, session["id"], {"plan_time": "19:45"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["session"]["plan_time"] == "19:45"
    assert body["session"]["plan_date"] == session["plan_date"]   # 不传 = 保持
    assert _row(session["id"])["plan_time"] == "19:45"            # 真落库


def test_update_plan_date(make_family):
    fam = make_family()
    session = _make_session(fam)
    new_day = (helpers.parse_date(session["plan_date"]) + timedelta(days=3)).isoformat()
    resp = _put(fam, session["id"], {"plan_date": new_day})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["session"]["plan_date"] == new_day
    assert body["session"]["plan_time"] == session["plan_time"]   # 不传 = 保持
    row = _row(session["id"])
    assert row["plan_date"] == new_day
    assert sessions_gen.get_session(fam["family_id"], session["id"])["plan_date"] == new_day


# ── 归属：跨家庭 404（不泄露存在性）───────────────────────
def test_cross_family_update_returns_404(make_family):
    a = make_family()
    b = make_family()
    session = _make_session(a)
    before = _row(session["id"])["plan_time"]
    resp = _put(b, session["id"], {"plan_time": "21:00"})
    assert resp.status_code == 404
    assert resp.json()["code"] == "E_SESSION_NOT_FOUND"
    assert _row(session["id"])["plan_time"] == before               # 别的家庭改不动


# ── 非法值 400 ────────────────────────────────────────────
def test_illegal_time_returns_400(make_family):
    fam = make_family()
    session = _make_session(fam)
    before = _row(session["id"])["plan_time"]
    resp = _put(fam, session["id"], {"plan_time": "25:00"})
    assert resp.status_code == 400
    assert resp.json()["code"] == "E_BAD_TIME"
    assert _row(session["id"])["plan_time"] == before


def test_illegal_date_returns_400(make_family):
    fam = make_family()
    session = _make_session(fam)
    resp = _put(fam, session["id"], {"plan_date": "不是日期"})
    assert resp.status_code == 400
    assert resp.json()["code"] == "E_BAD_DATE"


def test_null_plan_date_returns_400(make_family):
    """日期 / 时间不允许清空：显式 null → 400。"""
    fam = make_family()
    session = _make_session(fam)
    before = _row(session["id"])["plan_date"]
    resp = _put(fam, session["id"], {"plan_date": None})
    assert resp.status_code == 400
    assert resp.json()["code"] == "E_BAD_DATE"
    resp = _put(fam, session["id"], {"plan_time": None})
    assert resp.status_code == 400
    assert resp.json()["code"] == "E_BAD_TIME"
    assert _row(session["id"])["plan_date"] == before


def test_duration_min_must_be_positive(make_family):
    fam = make_family()
    session = _make_session(fam)
    before = _row(session["id"])["duration_min"]
    resp = _put(fam, session["id"], {"duration_min": 0})
    assert resp.status_code == 400
    assert resp.json()["code"] == "E_BAD_DURATION"
    assert _row(session["id"])["duration_min"] == before
    resp = _put(fam, session["id"], {"duration_min": 45})
    assert resp.status_code == 200, resp.text
    assert _row(session["id"])["duration_min"] == 45


# ── is_modified ───────────────────────────────────────────
def test_is_modified_set_to_1(make_family):
    fam = make_family()
    session = _make_session(fam)
    assert _row(session["id"])["is_modified"] == 0
    resp = _put(fam, session["id"], {"note": "调到晚上"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["session"]["is_modified"] is True
    assert _row(session["id"])["is_modified"] == 1


# ── 归档班拒绝 ────────────────────────────────────────────
def test_archived_class_session_rejected(make_family):
    fam = make_family()
    session = _make_session(fam)
    resp = fam["client"].delete("/api/classes/%d" % session["class_id"],
                                headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    before = _row(session["id"])["plan_time"]
    resp = _put(fam, session["id"], {"plan_time": "20:00"})
    assert resp.status_code == 400
    assert resp.json()["code"] == "E_CLASS_ARCHIVED"
    assert _row(session["id"])["plan_time"] == before


# ── 哨兵语义：不传保持 / 显式 null 清空 ────────────────────
def test_note_can_be_cleared_and_unset_fields_kept(make_family):
    fam = make_family()
    session = _make_session(fam, note="原备注")
    resp = _put(fam, session["id"], {"plan_time": "18:00"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["session"]["note"] == "原备注"              # 不传 note = 保持
    resp = _put(fam, session["id"], {"note": None})
    assert resp.status_code == 200, resp.text
    assert resp.json()["session"]["note"] is None                  # 显式 null = 清空
    assert resp.json()["session"]["plan_time"] == "18:00"          # 不传时间 = 保持


# ── attendee_ids 走已有 set_attendees 逻辑 ─────────────────
def test_attendee_ids_replaces_attendees(make_family):
    fam = make_family(names=("哥哥", "弟弟"))
    session = _make_session(fam)
    member_id = fam["member_ids"][0]
    resp = _put(fam, session["id"], {"attendee_ids": [member_id]})
    assert resp.status_code == 200, resp.text
    assert [a["member_id"] for a in resp.json()["session"]["attendees"]] == [member_id]

    # 非本班成员 → 400（沿用 set_attendees 的归属校验）
    other = make_family()
    resp = _put(fam, session["id"], {"attendee_ids": [other["member_ids"][0]]})
    assert resp.status_code == 400
    assert resp.json()["code"] == "E_NOT_ENROLLED"
