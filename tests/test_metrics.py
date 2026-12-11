"""派生指标（单价/进度/剩余价值/频率）+ 缴费多笔与汇总。

对应任务书 §一.9 / §一.10 与 §三（无课时班「不限」、freq 去重）。
"""

from datetime import timedelta

from server import db, helpers


def _create(fam, **overrides):
    payload = {
        "name": "数学班",
        "total_sessions": 30,
        "slots": [{"days": [0, 2, 4], "time": "16:00", "duration": 90}],
        "enrolled_student_ids": fam["member_ids"],
    }
    payload.update(overrides)
    resp = fam["client"].post("/api/classes", json=payload, headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    return resp.json()["class"]


def _pay(fam, class_id, amount, paid_at=None):
    resp = fam["client"].post("/api/classes/%d/payments" % class_id,
                              headers=fam["headers"],
                              json={"amount_cny": amount, "paid_at": paid_at})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _first_session(fam, class_id):
    """取这个班的第一条课次。

    ⚠️ 2026-12-12 修：原来只查「今天→明天」⇒ 课在周一/三/五时，
    碰上今天不是其中一天就没有课次 ⇒ IndexError（**与实现无关的偶发红**，
    改动前也会红）。改成查未来 21 天窗口，取第一条 —— 不依赖当天是星期几。
    """
    today = helpers.today()
    resp = fam["client"].get(
        "/api/sessions?from=%s&to=%s&class_id=%d"
        % (today.isoformat(), (today + timedelta(days=21)).isoformat(), class_id),
        headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    sessions = resp.json()["sessions"]
    assert sessions, "未来 21 天内应有课次"
    return sessions[0]


# ── 无课时班 → 「不限」────────────────────────────────────
def test_unlimited_class_metrics_are_none(make_family):
    """total=None → unit_price=None、显示口径「不限」（**不 500**）。

    ⚠️ 这里**必须先缴费**：缺「总课时」这一侧就该算不出单价 ——
    若实现写成「有缴费就硬算」，只有缴了费才暴露。
    """
    fam = make_family()
    item = _create(fam, total_sessions=None, mode="unlimited")
    _pay(fam, item["id"], 3000, "2026-01-05")
    body = fam["client"].get("/api/classes/%d" % item["id"],
                             headers=fam["headers"]).json()["class"]
    assert body["total_sessions"] is None
    assert body["quota_text"] == "不限"
    assert body["remaining"]["sessions_left"] is None
    assert body["metrics"]["unit_price"] is None
    assert body["metrics"]["invested"] is None
    assert body["metrics"]["remaining_value"] is None
    assert body["metrics"]["progress_pct"] is None
    assert body["metrics"]["quota_text"] == "不限"


def test_zero_total_does_not_crash(make_family):
    """总课时 = 0 → 除零不 500，指标为 None。"""
    fam = make_family()
    item = _create(fam, total_sessions=0)
    assert item["metrics"]["unit_price"] is None
    assert item["metrics"]["progress_pct"] is None
    assert item["remaining"]["sessions_left"] == 0


# ── 单价 / 已投入 / 剩余价值 ─────────────────────────────
def test_unit_price_and_value_chain(make_family):
    fam = make_family()
    item = _create(fam, total_sessions=30)
    _pay(fam, item["id"], 3000, "2026-01-05")
    session = _first_session(fam, item["id"])
    fam["client"].post("/api/sessions/%d/attendees/%s" % (session["id"], fam["member_ids"][0]),
                       json={}, headers=fam["headers"])

    body = fam["client"].get("/api/classes/%d" % item["id"],
                             headers=fam["headers"]).json()["class"]
    metrics = body["metrics"]
    assert metrics["unit_price"] == 100.0          # 3000 / 30
    assert metrics["invested"] == 100.0            # 单价 × 已用 1
    assert metrics["remaining_value"] == 2900.0    # 单价 × 剩余 29
    assert metrics["progress_pct"] == 3.3          # 1/30


def test_metrics_need_both_amount_and_total(make_family):
    """缺任一 → 单价 None（前端整块不渲染）。"""
    fam = make_family()
    item = _create(fam, total_sessions=30)
    body = fam["client"].get("/api/classes/%d" % item["id"],
                             headers=fam["headers"]).json()["class"]
    assert body["metrics"]["unit_price"] is None   # 没缴费

    item2 = _create(fam, name="不限班", total_sessions=None)
    _pay(fam, item2["id"], 1000, "2026-01-05")
    body2 = fam["client"].get("/api/classes/%d" % item2["id"],
                              headers=fam["headers"]).json()["class"]
    assert body2["metrics"]["unit_price"] is None  # 没总课时


# ── freq_per_week 去重 ───────────────────────────────────
def test_freq_per_week_deduplicates_weekdays(make_family):
    """两个 slot 都是 [1,3,5] → 3 次/周（**不是 6**）。"""
    fam = make_family()
    item = _create(fam, slots=[
        {"days": [1, 3, 5], "time": "16:00", "duration": 60},
        {"days": [1, 3, 5], "time": "18:00", "duration": 60},
    ])
    assert item["metrics"]["freq_per_week"] == 3


def test_freq_per_week_from_weekday_mask_fallback(make_family):
    """回落分支（无 slots）按 weekday_mask 数天。"""
    fam = make_family()
    item = _create(fam, slots=[], weekday_mask=[0, 1, 2, 3, 4])
    assert item["metrics"]["freq_per_week"] == 5


# ── 缴费：多笔追加 + 汇总 ─────────────────────────────────
def test_payments_are_appended_not_overwritten(make_family):
    fam = make_family()
    item = _create(fam)
    _pay(fam, item["id"], 1000, "2026-01-05")
    _pay(fam, item["id"], 500, "2026-02-05")
    resp = fam["client"].get("/api/classes/%d/payments" % item["id"],
                             headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["count"] == 2
    assert body["summary"]["payment_count"] == 2
    assert body["summary"]["total_amount"] == 1500
    assert body["summary"]["latest_payment"]["amount_cny"] == 500
    assert body["summary"]["latest_payment"]["paid_at"] == "2026-02-05"


def test_payment_summary_in_class_payload(make_family):
    fam = make_family()
    item = _create(fam)
    _pay(fam, item["id"], 800, "2026-01-05")
    body = fam["client"].get("/api/classes/%d" % item["id"],
                             headers=fam["headers"]).json()["class"]
    assert body["payment_summary"]["total_amount"] == 800
    assert body["payment_summary"]["payment_count"] == 1
    assert body["payment_summary"]["latest_payment"]["amount_cny"] == 800


def test_payment_validation(make_family):
    fam = make_family()
    item = _create(fam)
    resp = fam["client"].post("/api/classes/%d/payments" % item["id"],
                              headers=fam["headers"], json={"amount_cny": -1})
    assert resp.status_code == 400, resp.text
    assert resp.json()["code"] == "E_BAD_AMOUNT"
    resp = fam["client"].post("/api/classes/%d/payments" % item["id"],
                              headers=fam["headers"],
                              json={"amount_cny": 100, "paid_at": "2026/01/05"})
    assert resp.status_code == 400
    assert resp.json()["code"] == "E_BAD_DATE"


def test_payment_of_other_family_is_404(make_family):
    a = make_family()
    b = make_family()
    item = _create(a)
    resp = b["client"].post("/api/classes/%d/payments" % item["id"], headers=b["headers"],
                            json={"amount_cny": 100})
    assert resp.status_code == 404, resp.text
    resp = b["client"].get("/api/classes/%d/payments" % item["id"], headers=b["headers"])
    assert resp.status_code == 404


# ── 禁 N+1（列表函数里不许循环调聚合）─────────────────────
def _count_queries(monkeypatch):
    """统计一次 HTTP 调用里执行的 SQL 条数。"""
    counter = {"n": 0}
    original = db.connect

    def counting_connect(path=None):
        conn = original(path)
        conn.set_trace_callback(
            lambda sql: counter.__setitem__("n", counter["n"] + 1))
        return conn

    monkeypatch.setattr(db, "connect", counting_connect)
    return counter


def test_list_classes_does_not_n_plus_one(make_family, monkeypatch):
    """班级数从 1 涨到 6，**查询数不应线性增长**（批量 GROUP BY）。"""
    fam = make_family()
    _create(fam, name="班1")

    counter = _count_queries(monkeypatch)
    resp = fam["client"].get("/api/classes", headers=fam["headers"])
    assert resp.status_code == 200
    one_class_queries = counter["n"]
    assert resp.json()["count"] == 1

    for index in range(5):
        _create(fam, name="班%d" % (index + 2))
    counter["n"] = 0
    resp = fam["client"].get("/api/classes", headers=fam["headers"])
    assert resp.status_code == 200
    six_class_queries = counter["n"]
    assert resp.json()["count"] == 6

    # 批量口径：查询数基本恒定；若每班循环查聚合，6 个班会多出十几条
    assert six_class_queries <= one_class_queries + 2, (
        "one=%s six=%s" % (one_class_queries, six_class_queries))
