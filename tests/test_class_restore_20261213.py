"""2026-12-13 用户「归档以后没有办法取消归档」：软删必须有对称的恢复操作。

归档 = status='archived'（历史课次/打卡/缴费都保留）；恢复 = 翻回 active，
之后课次生成器护栏①放行 ⇒ 未来课次自动补生成。
"""

from datetime import timedelta

from server import helpers, sessions_gen


def _create(fam):
    return fam["client"].post(
        "/api/classes",
        json={
            "name": "待恢复的数学课",
            "total_sessions": 10,
            "slots": [{"days": [1], "time": "16:00", "duration": 90}],
            "enrolled_student_ids": fam["member_ids"],
        },
        headers=fam["headers"],
    ).json()["class"]


def _ids(client, headers, archived=False):
    q = "?include_archived=true" if archived else ""
    return [c["id"] for c in client.get("/api/classes" + q, headers=headers).json()["classes"]]


def test_archive_then_restore_roundtrip(make_family):
    fam = make_family()
    cls = _create(fam)
    cid = cls["id"]

    # 归档：从默认列表消失、带 archived 还能查到
    assert fam["client"].delete(f"/api/classes/{cid}", headers=fam["headers"]).status_code == 200
    assert cid not in _ids(fam["client"], fam["headers"])
    assert cid in _ids(fam["client"], fam["headers"], archived=True)

    # 恢复：翻回 active，重新出现在默认列表
    resp = fam["client"].post(f"/api/classes/{cid}/restore", headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["restored"] == cid
    assert resp.json()["class"]["status"] == "active"
    assert cid in _ids(fam["client"], fam["headers"])


def test_restore_then_generator_resumes(make_family):
    """归档期间不生成课次；恢复后同一区间再调生成器应放行（护栏①恢复）。"""
    fam = make_family()
    cls = _create(fam)
    cid = cls["id"]
    assert fam["client"].delete(f"/api/classes/{cid}", headers=fam["headers"]).status_code == 200
    today = helpers.today()
    rng = (today.isoformat(), (today + timedelta(days=7)).isoformat())

    # 归档期：生成器护栏①拦截，一节都不生成
    assert sessions_gen.ensure_sessions_range(fam["family_id"], cid, *rng) == 0

    # 恢复后：同一区间放行
    assert fam["client"].post(f"/api/classes/{cid}/restore", headers=fam["headers"]).status_code == 200
    assert sessions_gen.ensure_sessions_range(fam["family_id"], cid, *rng) > 0


def test_restore_other_family_is_404(make_family):
    """跨家庭不能恢复别人的班（fail-closed，和 archive/get 同口径）。"""
    a, b = make_family(), make_family()
    cid = _create(a)["id"]
    assert b["client"].post(f"/api/classes/{cid}/restore", headers=b["headers"]).status_code == 404


def test_restore_missing_class_is_404(make_family):
    fam = make_family()
    assert fam["client"].post("/api/classes/999999/restore", headers=fam["headers"]).status_code == 404
