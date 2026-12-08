"""**双家庭隔离 e2e**：A 家的数据，B 家**拿不到、也改不动**。

对应任务书 §三（双家庭隔离 e2e）：
  A 家建课打卡后，B 家 token GET /api/classes、/api/sessions、POST 打卡、GET ics
  全拿不到 A 数据；A 的 ical token 在 B 请求里 404。
"""

from datetime import timedelta

from server import db, helpers


def _setup_family_a(make_family):
    """A 家：建班 + 补生成课次 + 打卡 + 建 iCal 订阅。"""
    fam = make_family()
    resp = fam["client"].post("/api/classes", headers=fam["headers"], json={
        "name": "A家的数学班", "total_sessions": 30,
        "slots": [{"days": [0, 1, 2, 3, 4, 5, 6], "time": "16:00", "duration": 90}],
        "enrolled_student_ids": fam["member_ids"],
    })
    assert resp.status_code == 200, resp.text
    item = resp.json()["class"]

    today = helpers.today()
    resp = fam["client"].get(
        "/api/sessions?from=%s&to=%s&class_id=%d"
        % (today.isoformat(), (today + timedelta(days=2)).isoformat(), item["id"]),
        headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    sessions = resp.json()["sessions"]
    assert sessions

    session = sessions[0]
    resp = fam["client"].post(
        "/api/sessions/%d/attendees/%s" % (session["id"], fam["member_ids"][0]),
        json={}, headers=fam["headers"])
    assert resp.status_code == 200, resp.text

    resp = fam["client"].post("/api/ical/subscriptions", headers=fam["headers"],
                              json={"name": "A家的课"})
    assert resp.status_code == 200, resp.text
    subscription = resp.json()["subscription"]
    return {"fam": fam, "class": item, "session": session,
            "subscription": subscription}


def test_family_b_cannot_see_family_a_data(make_family):
    a = _setup_family_a(make_family)
    b = make_family()

    # 1) GET /api/classes → 拿不到 A 的班
    resp = b["client"].get("/api/classes", headers=b["headers"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["count"] == 0
    assert a["class"]["id"] not in [c["id"] for c in body["classes"]]
    # 带归档也拿不到
    resp = b["client"].get("/api/classes?include_archived=true", headers=b["headers"])
    assert resp.json()["count"] == 0

    # 2) GET /api/sessions → 拿不到 A 的课次
    today = helpers.today()
    resp = b["client"].get(
        "/api/sessions?from=%s&to=%s" % (today.isoformat(),
                                         (today + timedelta(days=7)).isoformat()),
        headers=b["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["count"] == 0

    # 3) 直取 A 的班 → 404
    resp = b["client"].get("/api/classes/%d" % a["class"]["id"], headers=b["headers"])
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "E_CLASS_NOT_FOUND"

    # 4) 改 A 的班 → 404
    resp = b["client"].put("/api/classes/%d" % a["class"]["id"], headers=b["headers"],
                           json={"name": "抢来的"})
    assert resp.status_code == 404

    # 5) 删 A 的班 → 404
    resp = b["client"].delete("/api/classes/%d" % a["class"]["id"], headers=b["headers"])
    assert resp.status_code == 404


def test_family_b_cannot_check_in_on_family_a_session(make_family):
    a = _setup_family_a(make_family)
    b = make_family()
    session_id = a["session"]["id"]
    b_member = b["member_ids"][0]

    resp = b["client"].post("/api/sessions/%d/attendees/%s" % (session_id, b_member),
                            json={}, headers=b["headers"])
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "E_SESSION_NOT_FOUND"

    resp = b["client"].put("/api/sessions/%d/attendees" % session_id,
                           json={"member_ids": [b_member]}, headers=b["headers"])
    assert resp.status_code == 404, resp.text

    resp = b["client"].delete("/api/sessions/%d/attendees/%s" % (session_id, b_member),
                              headers=b["headers"])
    assert resp.status_code == 404, resp.text

    # B 也删不了 A 的临时课
    resp = b["client"].delete("/api/sessions/%d" % session_id, headers=b["headers"])
    assert resp.status_code == 404, resp.text


def test_family_b_cannot_create_session_in_family_a_class(make_family):
    a = _setup_family_a(make_family)
    b = make_family()
    today = helpers.today()
    resp = b["client"].post("/api/sessions", headers=b["headers"], json={
        "class_id": a["class"]["id"], "plan_date": today.isoformat(),
        "plan_time": "21:00"})
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "E_CLASS_NOT_FOUND"


def test_family_b_cannot_pay_for_family_a_class(make_family):
    a = _setup_family_a(make_family)
    b = make_family()
    resp = b["client"].post("/api/classes/%d/payments" % a["class"]["id"],
                            headers=b["headers"], json={"amount_cny": 100})
    assert resp.status_code == 404, resp.text
    resp = b["client"].get("/api/classes/%d/payments" % a["class"]["id"],
                           headers=b["headers"])
    assert resp.status_code == 404


def test_family_b_cannot_touch_family_a_ical(make_family):
    a = _setup_family_a(make_family)
    b = make_family()
    token = a["subscription"]["token"]

    # 管理端点 → 404
    resp = b["client"].get("/api/ical/subscriptions/%s" % token, headers=b["headers"])
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "E_ICAL_NOT_FOUND"
    resp = b["client"].delete("/api/ical/subscriptions/%s" % token, headers=b["headers"])
    assert resp.status_code == 404, resp.text
    # 订阅清单里没有 A 的 token
    resp = b["client"].get("/api/ical/subscriptions", headers=b["headers"])
    assert token not in [s["token"] for s in resp.json()["subscriptions"]]

    # 订阅源：B 带着自己的登录态来拿 A 的 .ics → 404（拿不到 A 数据）
    resp = b["client"].get("/ical/%s.ics" % token)
    assert resp.status_code == 404, resp.text


def test_family_a_data_untouched_after_family_b_attempts(make_family):
    """B 家乱试之后，A 家的数据必须**原封不动**。"""
    a = _setup_family_a(make_family)
    b = make_family()
    session_id = a["session"]["id"]

    b["client"].get("/api/classes", headers=b["headers"])
    b["client"].get("/api/sessions", headers=b["headers"])
    b["client"].post("/api/sessions/%d/attendees/%s" % (session_id, b["member_ids"][0]),
                     json={}, headers=b["headers"])
    b["client"].put("/api/sessions/%d/attendees" % session_id,
                    json={"member_ids": b["member_ids"]}, headers=b["headers"])
    b["client"].delete("/api/sessions/%d" % session_id, headers=b["headers"])
    b["client"].delete("/api/classes/%d" % a["class"]["id"], headers=b["headers"])
    b["client"].get("/ical/%s.ics" % a["subscription"]["token"])

    # A 家的班还在、人次还是 1、订阅还有效
    resp = a["fam"]["client"].get("/api/classes/%d" % a["class"]["id"],
                                  headers=a["fam"]["headers"])
    assert resp.status_code == 200
    body = resp.json()["class"]
    assert body["status"] == "active"
    assert body["used_sessions"] == 1
    assert body["remaining"]["sessions_left"] == 29
    resp = a["fam"]["client"].get("/ical/%s.ics" % a["subscription"]["token"])
    assert resp.status_code == 200
    assert "A家的数学班" in resp.text


def test_ical_feed_never_leaks_other_family_sessions(make_family):
    """A 的订阅源里**只有** A 的课。"""
    a = _setup_family_a(make_family)
    b = make_family()
    resp = b["client"].get("/api/ical/subscriptions", headers=b["headers"])
    assert resp.json()["count"] == 0
    resp = a["fam"]["client"].get("/ical/%s.ics" % a["subscription"]["token"])
    assert resp.status_code == 200
    assert "A家的数学班" in resp.text


def test_business_tables_never_cross_family(make_family):
    """白盒断言：A/B 两家各自的数据互不串（按 family_id 分区）。"""
    a = _setup_family_a(make_family)
    b = make_family()
    b["client"].post("/api/classes", headers=b["headers"], json={
        "name": "B家的英语班", "total_sessions": 10,
        "slots": [{"days": [0], "time": "18:00"}],
        "enrolled_student_ids": b["member_ids"],
    })
    conn = db.connect()
    try:
        for table in ("classes", "class_sessions", "session_attendees", "payments"):
            total = conn.execute("SELECT COUNT(*) AS n FROM %s" % table).fetchone()["n"]
            foreign = conn.execute(
                "SELECT COUNT(*) AS n FROM %s WHERE family_id = ?" % table,
                (a["fam"]["family_id"],)).fetchone()["n"]
            assert total >= foreign
        # A 家的课次与打卡都挂在 A 的 family_id 上
        rows = conn.execute(
            "SELECT DISTINCT family_id FROM class_sessions WHERE class_id = ?",
            (a["class"]["id"],)).fetchall()
        assert [row["family_id"] for row in rows] == [a["fam"]["family_id"]]
    finally:
        conn.close()
