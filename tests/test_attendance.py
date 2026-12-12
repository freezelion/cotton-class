"""打卡（attendance）：**按人次**记账 + 幂等 + 三级默认参加人 + 全量替换。

对应任务书 §一.4 / §一.8 与 §三（人次、超额夹 0、幂等）。
"""

from datetime import timedelta

from server import helpers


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


def _first_session(fam, class_id, time_text="16:00"):
    """拿某班今天某时刻的课次（先触发补生成）。"""
    today = helpers.today()
    resp = fam["client"].get(
        "/api/sessions?from=%s&to=%s&class_id=%d"
        % (today.isoformat(), (today + timedelta(days=1)).isoformat(), class_id),
        headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    for session in resp.json()["sessions"]:
        if session["plan_time"] == time_text:
            return session
    raise AssertionError("找不到 %s 的课次" % time_text)


def _used(fam, class_id):
    resp = fam["client"].get("/api/classes/%d" % class_id, headers=fam["headers"])
    assert resp.status_code == 200
    return resp.json()["class"]["used_sessions"]


# ── 人次 ──────────────────────────────────────────────────
def test_two_members_same_slot_count_two_person_times(make_family):
    fam = make_family()
    item = _create(fam)
    session = _first_session(fam, item["id"])
    for member_id in fam["member_ids"]:
        resp = fam["client"].post(
            "/api/sessions/%d/attendees/%s" % (session["id"], member_id),
            json={}, headers=fam["headers"])
        assert resp.status_code == 200, resp.text
    assert _used(fam, item["id"]) == 2
    resp = fam["client"].get("/api/classes/%d" % item["id"], headers=fam["headers"])
    body = resp.json()["class"]
    assert body["remaining"]["sessions_used"] == 2
    assert body["remaining"]["sessions_left"] == 28


def test_repeated_checkin_is_idempotent(make_family):
    fam = make_family()
    item = _create(fam)
    session = _first_session(fam, item["id"])
    member_id = fam["member_ids"][0]
    for _ in range(3):
        resp = fam["client"].post(
            "/api/sessions/%d/attendees/%s" % (session["id"], member_id),
            json={}, headers=fam["headers"])
        assert resp.status_code == 200, resp.text
    assert _used(fam, item["id"]) == 1


def test_over_quota_clamps_left_to_zero(make_family):
    """超额打卡：used > total，left 夹 0（不报错、不出现负数）。"""
    fam = make_family()
    item = _create(fam, total_sessions=1)
    session = _first_session(fam, item["id"])
    for member_id in fam["member_ids"]:
        resp = fam["client"].post(
            "/api/sessions/%d/attendees/%s" % (session["id"], member_id),
            json={}, headers=fam["headers"])
        assert resp.status_code == 200, resp.text
    assert _used(fam, item["id"]) == 2
    body = fam["client"].get("/api/classes/%d" % item["id"],
                             headers=fam["headers"]).json()["class"]
    assert body["used_sessions"] == 2
    assert body["remaining"]["sessions_left"] == 0
    assert body["remaining"]["warning"] == "expired"


def test_remove_attendance_decrements_person_times(make_family):
    fam = make_family()
    item = _create(fam)
    session = _first_session(fam, item["id"])
    member_id = fam["member_ids"][0]
    fam["client"].post("/api/sessions/%d/attendees/%s" % (session["id"], member_id),
                       json={}, headers=fam["headers"])
    assert _used(fam, item["id"]) == 1
    resp = fam["client"].delete("/api/sessions/%d/attendees/%s" % (session["id"], member_id),
                                headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert _used(fam, item["id"]) == 0


def test_put_attendees_replaces_whole_list(make_family):
    """PUT 全量替换：先清后加。"""
    fam = make_family()
    item = _create(fam)
    session = _first_session(fam, item["id"])
    first, second = fam["member_ids"]
    fam["client"].post("/api/sessions/%d/attendees/%s" % (session["id"], first),
                       json={}, headers=fam["headers"])
    resp = fam["client"].put("/api/sessions/%d/attendees" % session["id"],
                             json={"member_ids": [second]}, headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    session_body = resp.json()["session"]
    assert session_body["attended_count"] == 1
    assert [a["member_id"] for a in session_body["attendees"]] == [second]
    assert _used(fam, item["id"]) == 1


def test_checkin_rejects_non_enrolled_member(make_family):
    fam = make_family()
    item = _create(fam)
    session = _first_session(fam, item["id"])
    other = make_family()
    resp = fam["client"].post(
        "/api/sessions/%d/attendees/%s" % (session["id"], other["member_ids"][0]),
        json={}, headers=fam["headers"])
    assert resp.status_code == 400, resp.text
    assert resp.json()["code"] == "E_NOT_ENROLLED"


def test_checkin_on_other_family_session_is_404(make_family):
    a = make_family()
    b = make_family()
    item = _create(a)
    session = _first_session(a, item["id"])
    resp = b["client"].post(
        "/api/sessions/%d/attendees/%s" % (session["id"], b["member_ids"][0]),
        json={}, headers=b["headers"])
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "E_SESSION_NOT_FOUND"


# ── 三级回落：时段级 > 班级级 > 全部 enrolled ─────────────
def test_slot_level_default_attendees(make_family):
    """时段级默认人：20:00 → 甲，20:30 → 乙。"""
    fam = make_family()
    item = _create(fam, slots=[
        {"days": [0, 1, 2, 3, 4, 5, 6], "time": "20:00", "duration": 60,
         "default_attendee_ids": [fam["members"]["甲"]]},
        {"days": [0, 1, 2, 3, 4, 5, 6], "time": "20:30", "duration": 60,
         "default_attendee_ids": [fam["members"]["乙"]]},
    ])
    early = _first_session(fam, item["id"], "20:00")
    late = _first_session(fam, item["id"], "20:30")
    assert early["default_attendee_ids"] == [fam["members"]["甲"]]
    assert late["default_attendee_ids"] == [fam["members"]["乙"]]

    resp = fam["client"].get("/api/sessions/%d/attendees/default" % early["id"],
                              headers=fam["headers"])
    assert resp.status_code == 200
    assert resp.json()["member_ids"] == [fam["members"]["甲"]]
    resp = fam["client"].get("/api/sessions/%d/attendees/default" % late["id"],
                              headers=fam["headers"])
    assert resp.json()["member_ids"] == [fam["members"]["乙"]]


def test_class_level_default_attendees_fallback(make_family):
    """没有时段级默认人 → 回落班级级。"""
    fam = make_family()
    item = _create(fam, default_attendee_ids=[fam["members"]["甲"]])
    session = _first_session(fam, item["id"])
    assert session["default_attendee_ids"] == [fam["members"]["甲"]]


def test_enrolled_fallback_is_last_resort(make_family):
    """两级都没有 → 回落全部 enrolled。"""
    fam = make_family()
    item = _create(fam)
    session = _first_session(fam, item["id"])
    assert session["default_attendee_ids"] == fam["member_ids"]


# ── ★ 2026-12-12 反馈 #6：临时课可以不在现有班级里 ────────────
def test_oneoff_session_creates_unscheduled_class(make_family):
    """带 class_name 建课 ⇒ 自动建一个 weekday_mask=0（不排课）的班 + 一节 manual 课。"""
    f = make_family()
    client, headers, member_id = f["client"], f["headers"], f["member_ids"][0]

    out = client.post("/api/sessions", headers=headers, json={
        "class_name": "临时数学辅导",
        "plan_date": "2026-12-12", "plan_time": "19:00",
        "duration_min": 60, "member_ids": [member_id],
    }).json()
    assert out.get("ok"), out
    session = out["session"]
    assert "临时数学辅导" in session["class_name"]
    assert session["source"] == "manual"

    cls = client.get("/api/classes/%s" % session["class_id"], headers=headers).json()["class"]
    assert cls["weekday_mask"] == 0          # 不排课 ⇒ 不会每周自动生出课
    assert cls["mode"] == "unlimited"
    assert member_id in cls["enrolled_student_ids"]


def test_oneoff_requires_member_or_class(make_family):
    """既没 class_id 也没 class_name ⇒ 仍报 E_NO_CLASS（向前兼容）。"""
    f = make_family()
    out = f["client"].post("/api/sessions", headers=f["headers"], json={
        "plan_date": "2026-12-12", "plan_time": "19:00"}).json()
    assert out.get("code") == "E_NO_CLASS"
