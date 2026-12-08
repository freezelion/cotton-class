"""iCal 订阅：`.ics` 生成 + 时区/时间格式 + 中文名 + 撤销 + 跨家庭隔离。

对应任务书 §一.12 与 §三（TZID、DTSTART 正则、中文班名不 500）。
"""

import re
from datetime import timedelta

from server import helpers

DTSTART_RE = re.compile(r"^DTSTART;TZID=Asia/Shanghai:\d{8}T\d{6}$")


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


def _subscribe(fam, name="小明的课", class_scope=None):
    resp = fam["client"].post("/api/ical/subscriptions", headers=fam["headers"],
                              json={"name": name, "class_scope": class_scope})
    assert resp.status_code == 200, resp.text
    return resp.json()["subscription"]


def _sessions(fam, class_id):
    today = helpers.today()
    resp = fam["client"].get(
        "/api/sessions?from=%s&to=%s&class_id=%d"
        % (today.isoformat(), (today + timedelta(days=2)).isoformat(), class_id),
        headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    return resp.json()["sessions"]


# ── 生成内容 ──────────────────────────────────────────────
def test_ical_contains_timezone_and_six_digit_time(make_family):
    fam = make_family()
    item = _create(fam)
    _sessions(fam, item["id"])          # 触发补生成
    subscription = _subscribe(fam)
    resp = fam["client"].get("/ical/%s.ics" % subscription["token"])
    assert resp.status_code == 200, resp.text
    text = resp.text
    assert "TZID:Asia/Shanghai" in text
    assert "DTSTART;TZID=Asia/Shanghai:" in text
    starts = [line for line in text.split("\r\n") if line.startswith("DTSTART;TZID=")]
    assert starts
    for line in starts:
        assert DTSTART_RE.match(line), line
        # 6 位时间（HHMMSS）
        assert re.search(r"T\d{6}$", line)
    # VTIMEZONE 里的 DTSTART 不带 TZID（RFC 5545 要求）
    assert "DTSTART:19700101T000000" in text
    assert "BEGIN:VCALENDAR" in text and "END:VCALENDAR" in text


def test_ical_media_type_and_content_disposition(make_family):
    fam = make_family()
    item = _create(fam, name="奥数班")
    _sessions(fam, item["id"])
    subscription = _subscribe(fam, name="小明的课")
    resp = fam["client"].get("/ical/%s.ics" % subscription["token"])
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/calendar")
    disposition = resp.headers["content-disposition"]
    assert "filename*=UTF-8''" in disposition
    # latin-1 那份必须是纯 ASCII（安全化）
    plain = disposition.split(";")[1]
    assert plain.encode("ascii", "ignore").decode("ascii") == plain
    assert plain.strip().startswith('filename="')


def test_chinese_class_name_does_not_crash(make_family):
    """中文班名 / 中文订阅名 → 不 500。"""
    fam = make_family()
    item = _create(fam, name="奥数思维班（提高班）")
    _sessions(fam, item["id"])
    subscription = _subscribe(fam, name="小明的奥数课")
    resp = fam["client"].get("/ical/%s.ics" % subscription["token"])
    assert resp.status_code == 200, resp.text
    assert "BEGIN:VCALENDAR" in resp.text


def test_ical_only_contains_future_unchecked_sessions(make_family):
    """只订阅**未来未打卡**的格子。"""
    fam = make_family()
    item = _create(fam)
    sessions = _sessions(fam, item["id"])
    assert len(sessions) >= 2
    checked = sessions[0]
    fam["client"].post(
        "/api/sessions/%d/attendees/%s" % (checked["id"], fam["member_ids"][0]),
        json={}, headers=fam["headers"])
    subscription = _subscribe(fam)
    resp = fam["client"].get("/ical/%s.ics" % subscription["token"])
    assert resp.status_code == 200
    text = resp.text
    assert "UID:session-%d@cotton-class" % checked["id"] not in text
    assert "UID:session-%d@cotton-class" % sessions[1]["id"] in text


def test_ical_class_scope_filters_classes(make_family):
    fam = make_family()
    first = _create(fam, name="数学班")
    second = _create(fam, name="英语班")
    _sessions(fam, first["id"])
    _sessions(fam, second["id"])
    subscription = _subscribe(fam, class_scope=[first["id"]])
    resp = fam["client"].get("/ical/%s.ics" % subscription["token"])
    assert resp.status_code == 200
    text = resp.text
    assert "数学班" in text
    assert "英语班" not in text


# ── 撤销（软删）──────────────────────────────────────────
def test_revoked_subscription_returns_404(make_family):
    fam = make_family()
    item = _create(fam)
    _sessions(fam, item["id"])
    subscription = _subscribe(fam)
    resp = fam["client"].delete("/api/ical/subscriptions/%s" % subscription["token"],
                                headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["subscription"]["is_valid"] is False
    resp = fam["client"].get("/ical/%s.ics" % subscription["token"])
    assert resp.status_code == 404, resp.text


def test_unknown_token_returns_404(make_family):
    fam = make_family()
    resp = fam["client"].get("/ical/00000000-0000-0000-0000-000000000000.ics")
    assert resp.status_code == 404


# ── 隔离 ─────────────────────────────────────────────────
def test_other_family_cannot_see_or_revoke_subscription(make_family):
    """B 家拿 A 的 token → 一律 404。"""
    a = make_family()
    b = make_family()
    item = _create(a)
    _sessions(a, item["id"])
    subscription = _subscribe(a)

    resp = b["client"].get("/api/ical/subscriptions/%s" % subscription["token"],
                           headers=b["headers"])
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "E_ICAL_NOT_FOUND"

    resp = b["client"].delete("/api/ical/subscriptions/%s" % subscription["token"],
                              headers=b["headers"])
    assert resp.status_code == 404, resp.text

    # B 的订阅清单里没有 A 的 token
    resp = b["client"].get("/api/ical/subscriptions", headers=b["headers"])
    tokens = [s["token"] for s in resp.json()["subscriptions"]]
    assert subscription["token"] not in tokens


def test_other_family_logged_in_cannot_fetch_feed(make_family):
    """B 家登录态请求 A 的 .ics → 404（fail-closed 隔离）。"""
    a = make_family()
    b = make_family()
    item = _create(a)
    _sessions(a, item["id"])
    subscription = _subscribe(a)
    resp = b["client"].get("/ical/%s.ics" % subscription["token"])
    assert resp.status_code == 404, resp.text


def test_anonymous_calendar_app_can_fetch_feed(make_family):
    """日历 App（不带登录态）→ 正常拿到订阅内容（能力 URL）。"""
    fam = make_family()
    item = _create(fam)
    _sessions(fam, item["id"])
    subscription = _subscribe(fam)
    resp = fam["client"].get("/ical/%s.ics" % subscription["token"])
    assert resp.status_code == 200, resp.text
    assert "BEGIN:VCALENDAR" in resp.text


def test_subscription_endpoints_require_login(client):
    assert client.get("/api/ical/subscriptions").status_code == 401
    assert client.post("/api/ical/subscriptions", json={}).status_code == 401
