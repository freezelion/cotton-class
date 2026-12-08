"""班级（classes）：CRUD / 多时段 / 共享池 / 部分更新哨兵 / 归档软删。

对应任务书 §三（派生指标与人次在 test_metrics.py / test_attendance.py）。
"""

from server import helpers


def _create(fam, **overrides):
    """建一个班（默认两学员 + 周一三五 16:00）。"""
    payload = {
        "name": "数学班",
        "total_sessions": 30,
        "slots": [{"days": [0, 2, 4], "time": "16:00", "duration": 90}],
        "enrolled_student_ids": fam["member_ids"],
    }
    payload.update(overrides)
    return fam["client"].post("/api/classes", json=payload, headers=fam["headers"])


# ── CRUD ──────────────────────────────────────────────────
def test_create_class_returns_derived_fields(make_family):
    fam = make_family()
    resp = _create(fam, note="每周三次")
    assert resp.status_code == 200, resp.text
    item = resp.json()["class"]
    assert item["name"] == "数学班"
    assert item["total_sessions"] == 30
    assert item["used_sessions"] == 0
    assert item["note"] == "每周三次"
    assert item["status"] == "active"
    assert item["slots"][0]["days"] == [0, 2, 4]
    assert item["slots"][0]["time"] == "16:00"
    # 余额现算（不是落库的字段）
    assert item["remaining"]["sessions_left"] == 30
    assert item["remaining"]["sessions_used"] == 0


def test_get_class_roundtrip(make_family):
    fam = make_family()
    created = _create(fam).json()["class"]
    resp = fam["client"].get("/api/classes/%d" % created["id"], headers=fam["headers"])
    assert resp.status_code == 200
    assert resp.json()["class"]["name"] == "数学班"


def test_create_class_rejects_bad_input(make_family):
    fam = make_family()
    # 空名
    resp = _create(fam, name="   ")
    assert resp.status_code == 400, resp.text
    assert resp.json()["code"] == "E_CLASS_NAME"
    # 非法 mode
    resp = _create(fam, mode="weekly")
    assert resp.status_code == 400
    assert resp.json()["code"] == "E_CLASS_MODE"
    # 非法上课时间
    resp = _create(fam, slots=[{"days": [0], "time": "25:00"}])
    assert resp.status_code == 400
    assert resp.json()["code"] == "E_BAD_TIME"
    # 没有上课日
    resp = _create(fam, slots=[], weekday_mask=0)
    assert resp.status_code == 400
    assert resp.json()["code"] == "E_NO_WEEKDAY"
    # 一个人都不选
    resp = _create(fam, enrolled_student_ids=[])
    assert resp.status_code == 400
    assert resp.json()["code"] == "E_NO_MEMBER"


def test_create_class_rejects_foreign_member(make_family):
    """ enrolled 只能是本家庭的成员。"""
    a = make_family()
    b = make_family()
    resp = _create(a, enrolled_student_ids=[b["member_ids"][0]])
    assert resp.status_code == 400, resp.text
    assert resp.json()["code"] == "E_MEMBER_NOT_FOUND"


# ── 共享池（JSON 必须先解析）──────────────────────────────
def test_shared_flag_uses_parsed_json_length(make_family):
    """`shared = len(json.loads(enrolled_student_ids)) > 1`。

    ⚠️ 防线用例：enrolled_student_ids 在库里是 **JSON 字符串**，
    直接 `len(str)` 会得到字符串长度（历史事故）。这里断言人数口径。
    """
    solo = make_family(names=("甲",))
    resp = _create(solo)
    assert resp.status_code == 200
    item = resp.json()["class"]
    assert item["student_count"] == 1
    assert item["shared"] is False

    pair = make_family(names=("甲", "乙"))
    item = _create(pair).json()["class"]
    assert item["student_count"] == 2
    assert item["shared"] is True
    # 库里存的是 JSON 文本（长度 ≠ 人数）
    assert item["enrolled_student_ids"] == pair["member_ids"]


def test_member_balance_splits_shared_and_exclusive(make_family):
    """每学员合计分「专属 / 共享」两口径，**共享不相加**。"""
    fam = make_family(names=("甲", "乙"))
    # 专属班（只有甲）
    resp = fam["client"].post("/api/classes", headers=fam["headers"], json={
        "name": "甲的专属班", "total_sessions": 10,
        "slots": [{"days": [0], "time": "16:00"}],
        "enrolled_student_ids": [fam["members"]["甲"]],
    })
    assert resp.status_code == 200
    # 共享班（甲乙共用）
    resp = fam["client"].post("/api/classes", headers=fam["headers"], json={
        "name": "共享班", "total_sessions": 20,
        "slots": [{"days": [1], "time": "18:00"}],
        "enrolled_student_ids": fam["member_ids"],
    })
    assert resp.status_code == 200

    resp = fam["client"].get("/api/members/%s/balance" % fam["members"]["甲"],
                              headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    balance = resp.json()["balance"]
    assert balance["total_sessions_left"] == 10     # 专属班
    assert balance["shared_left"] == 20             # 共享班（**不相加**）
    assert len(balance["classes"]) == 2


# ── 部分更新哨兵 ──────────────────────────────────────────
def test_put_sentinel_null_clears_and_omitted_keeps(make_family):
    """显式 null = 清空；不传 = 保持（回读验证）。"""
    fam = make_family()
    created = _create(fam, note="原始备注").json()["class"]
    class_id = created["id"]

    # 1) 不传 note → 保持
    resp = fam["client"].put("/api/classes/%d" % class_id,
                             json={"institution": "某机构"}, headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    item = resp.json()["class"]
    assert item["note"] == "原始备注"        # ← 没传 → 保持
    assert item["institution"] == "某机构"

    # 2) 显式 null → 清空（并回读验证）
    resp = fam["client"].put("/api/classes/%d" % class_id,
                             json={"note": None}, headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["class"]["note"] is None
    resp = fam["client"].get("/api/classes/%d" % class_id, headers=fam["headers"])
    assert resp.json()["class"]["note"] is None      # ← 回读确认已清空


def test_put_required_field_empty_string_is_400(make_family):
    fam = make_family()
    created = _create(fam).json()["class"]
    resp = fam["client"].put("/api/classes/%d" % created["id"],
                             json={"name": ""}, headers=fam["headers"])
    assert resp.status_code == 400, resp.text
    assert resp.json()["code"] == "E_CLASS_NAME"


def test_put_slots_recomputes_weekday_mask(make_family):
    """改 slots 必须**同步重算 weekday_mask**（回落分支会读它）。"""
    fam = make_family()
    created = _create(fam).json()["class"]
    class_id = created["id"]
    assert created["weekday_mask"] == helpers.mask_from_days([0, 2, 4])

    resp = fam["client"].put("/api/classes/%d" % class_id, headers=fam["headers"],
                             json={"slots": [{"days": [1, 3], "time": "19:30"}]})
    assert resp.status_code == 200, resp.text
    item = resp.json()["class"]
    assert item["weekday_mask"] == helpers.mask_from_days([1, 3])
    # 回落分支（slots 空）能用重算后的掩码
    resp = fam["client"].put("/api/classes/%d" % class_id, headers=fam["headers"],
                             json={"slots": []})
    item = resp.json()["class"]
    assert item["slots_parsed"][0]["days"] == [1, 3]
    # 单时段时 start_time 与该时段同步（回落分支读它）
    assert item["slots_parsed"][0]["time"] == "19:30"


# ── 归档（软删）───────────────────────────────────────────
def test_archive_class_is_soft_delete(make_family):
    fam = make_family()
    created = _create(fam).json()["class"]
    resp = fam["client"].delete("/api/classes/%d" % created["id"],
                                headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["class"]["status"] == "archived"

    # 默认列表不含归档班
    resp = fam["client"].get("/api/classes", headers=fam["headers"])
    ids = [c["id"] for c in resp.json()["classes"]]
    assert created["id"] not in ids
    # 带上归档 → 还能查到（历史不丢）
    resp = fam["client"].get("/api/classes?include_archived=true",
                             headers=fam["headers"])
    ids = [c["id"] for c in resp.json()["classes"]]
    assert created["id"] in ids


# ── 隔离 / 鉴权 ───────────────────────────────────────────
def test_class_of_other_family_is_404(make_family):
    a = make_family()
    b = make_family()
    created = _create(a).json()["class"]
    resp = b["client"].get("/api/classes/%d" % created["id"], headers=b["headers"])
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "E_CLASS_NOT_FOUND"
    # B 家也改不了 / 删不了 A 家的班
    resp = b["client"].put("/api/classes/%d" % created["id"], headers=b["headers"],
                           json={"name": "抢来的"})
    assert resp.status_code == 404
    resp = b["client"].delete("/api/classes/%d" % created["id"], headers=b["headers"])
    assert resp.status_code == 404


def test_class_endpoints_require_login(client):
    """未登录 → 401（fail-closed 闸门）。"""
    assert client.get("/api/classes").status_code == 401
    assert client.post("/api/classes", json={"name": "x"}).status_code == 401
    assert client.get("/api/classes/1").status_code == 401
