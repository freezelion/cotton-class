"""反馈接口回归：白名单 + 脱敏 + no-store + 分页。

🚨 红线（来自影像站反馈设计，移植到棉花）：
1. GET 返回体**绝不能**出现 contact / client_hash（不是查出来再删，是查询里就没有）。
2. 输出脱敏：邮箱 / 11 位手机号 / 6–20 位连续数字 → 【已隐藏】；**库里仍存原文**。
3. Cache-Control: no-store（运维改完状态，用户刷新就该看到）。
4. 状态只有三档：已收到 / 在调整 / 已上线。
"""
from tests.conftest import *  # noqa


def _post(client, text, rating=None, contact=None):
    body = {"text": text}
    if rating is not None:
        body["rating"] = rating
    if contact is not None:
        body["contact"] = contact
    return client.post("/api/feedback", json=body)


def test_submit_feedback_ok(client):
    r = _post(client, "希望支持导出日历", rating=5, contact="a@b.com")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["ok"] is True
    assert data["status"] == "received"
    assert data["status_label"] == "已收到"


def test_empty_text_rejected(client):
    r = client.post("/api/feedback", json={"text": "   "})
    assert r.status_code == 400, r.text


def test_list_never_leaks_contact_or_client_hash(client):
    """GET 返回体里不能有 contact / client_hash 字段名，也不能有联系方式原文。"""
    _post(client, "邮箱是 me@example.com 手机 13900000001", rating=4, contact="secret@example.com")
    r = client.get("/api/feedback")
    assert r.status_code == 200, r.text
    raw = r.text
    assert "contact" not in raw, raw
    assert "client_hash" not in raw, raw
    assert "secret@example.com" not in raw, raw
    assert "me@example.com" not in raw, raw
    assert "13900000001" not in raw, raw
    assert "【已隐藏】" in raw, raw


def test_redaction_keeps_original_in_db(client):
    """输出脱敏，但**库里存原文**（运维要能查原文来回复）。"""
    from server import db
    original = "联系我 13900000001 或 a@b.com"
    _post(client, original)
    conn = db.connect()
    try:
        row = conn.execute("SELECT text FROM feedback ORDER BY id DESC LIMIT 1").fetchone()
        assert row["text"] == original, row
    finally:
        conn.close()


def test_long_numbers_redacted(client):
    _post(client, "订单号 123456789012 是我的")
    r = client.get("/api/feedback")
    assert "123456789012" not in r.text, r.text


def test_no_store_header(client):
    r = client.get("/api/feedback")
    assert r.headers.get("cache-control") == "no-store", dict(r.headers)


def test_pagination_before_and_has_more(client):
    ids = []
    for i in range(5):
        ids.append(_post(client, "反馈 %d" % i).json()["id"])
    r = client.get("/api/feedback?limit=2")
    data = r.json()
    assert len(data["items"]) == 2, data
    assert data["has_more"] is True
    # 用 next_before 继续翻
    r2 = client.get("/api/feedback?limit=2&before=%d" % data["next_before"])
    d2 = r2.json()
    assert d2["items"], d2
    assert d2["items"][0]["id"] < data["items"][-1]["id"]


def test_rating_normalized(client):
    _post(client, "五星这条", rating=5)
    _post(client, "乱填这条", rating=99)
    _post(client, "不是数字这条", rating="abc")
    items = client.get("/api/feedback").json()["items"]
    by_text = {i["text"]: i["rating"] for i in items}
    assert by_text["五星这条"] == 5
    assert by_text["乱填这条"] is None      # 越界 → 归 null，不报错
    assert by_text["不是数字这条"] is None   # 非数字 → 归 null


def test_status_labels_are_three_fixed_words(client):
    """状态词表固定三档，不许发明第四档（未知值回落 received）。"""
    from server import db
    _post(client, "一条")
    conn = db.connect()
    try:
        conn.execute("UPDATE feedback SET status='bogus' WHERE id=(SELECT MAX(id) FROM feedback)")
        conn.commit()
    finally:
        conn.close()
    items = client.get("/api/feedback").json()["items"]
    assert items[0]["status"] == "received"
    assert items[0]["status_label"] == "已收到"


def test_submit_rate_limited(client):
    """公开端点必须防刷：超过每 IP 限额 → 429 + Retry-After。"""
    from server import feedback
    codes = [_post(client, "刷一条 %d" % i).status_code for i in range(feedback.FB_RATE_PER_HOUR + 3)]
    assert codes[:feedback.FB_RATE_PER_HOUR] == [200] * feedback.FB_RATE_PER_HOUR
    assert all(c == 429 for c in codes[feedback.FB_RATE_PER_HOUR:]), codes
