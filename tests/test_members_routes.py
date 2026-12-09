"""成员维护端点回归：405 事故——前端 me 页调 POST/PUT/DELETE /api/members，
后端从未实现，落静态 mount → 405。这组测试钉死三个方法及语义。"""


def _login(client, register):
    register()
    r = client.post("/api/login", json={"phone": "13800138000", "password": "test1234"})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def test_add_member_creates_birthday_pin(client, register):
    tok = _login(client, register)
    h = {"Authorization": "Bearer " + tok}
    r = client.post("/api/members", headers=h, json={
        "name": "妈妈", "relation": "妈妈", "birth_date": "1985-06-14", "role": "parent", "avatar": "👩"})
    assert r.status_code == 200, r.text
    m = r.json()["member"]
    assert m["name"] == "妈妈" and m["avatar"] == "👩"
    me = client.get("/api/me", headers=h).json()
    mom = [x for x in me["members"] if x["id"] == m["id"]][0]
    assert mom["has_default_pin"] is True  # 生日自动建 PIN

    # 用生日 PIN 能验证成功（0614）
    p = client.post("/api/pin/verify", headers=h, json={"member_id": m["id"], "pin": "0614"})
    assert p.status_code == 200, p.text


def test_update_member_and_birthday_pin_reset(client, register):
    tok = _login(client, register)
    h = {"Authorization": "Bearer " + tok}
    r = client.post("/api/members", headers=h, json={
        "name": "临时", "birth_date": "2010-01-02", "role": "student"})
    mid = r.json()["member"]["id"]
    u = client.put("/api/members/" + mid, headers=h, json={"name": "小明", "birth_date": "2015-11-02"})
    assert u.status_code == 200, u.text
    assert u.json()["member"]["name"] == "小明"
    p = client.post("/api/pin/verify", headers=h, json={"member_id": mid, "pin": "1102"})
    assert p.status_code == 200, p.text  # 改生日 → PIN 同步重建


def test_archive_restore_member(client, register):
    tok = _login(client, register)
    h = {"Authorization": "Bearer " + tok}
    r = client.post("/api/members", headers=h, json={
        "name": "临时", "birth_date": "2010-01-02", "role": "student"})
    mid = r.json()["member"]["id"]
    a = client.request("DELETE", "/api/members/" + mid, headers=h, json={})
    assert a.status_code == 200 and a.json()["archived"] is True
    assert [x for x in client.get("/api/me", headers=h).json()["members"] if x["id"] == mid][0]["archived_at"]
    b = client.request("DELETE", "/api/members/" + mid, headers=h, json={"archived": False})
    assert b.status_code == 200 and b.json()["archived"] is False
    assert not [x for x in client.get("/api/me", headers=h).json()["members"] if x["id"] == mid][0]["archived_at"]


def test_member_endpoints_not_405(client, register):
    """静态兜底曾把未知 POST 变成 405；三个端点必须是真路由。"""
    tok = _login(client, register)
    h = {"Authorization": "Bearer " + tok}
    r = client.post("/api/members", headers=h, json={
        "name": "甲", "birth_date": "2010-01-02", "role": "student"})
    assert r.status_code != 405, r.text
    assert r.status_code == 200


def test_relation_english_enum_is_normalized_to_chinese(client, register):
    """历史事故：注册某些路径把 role 枚举（parent/child…）当 relation 存库，
    「我的」页直接渲染出 "parent"。后端必须在写库前归一成中文。"""
    register()
    r = client.post("/api/register", json={
        "phone": "13800138007", "password": "test1234", "nickname": "枚举测试",
        "members": [{"name": "甲", "relation": "parent", "birth_date": "2010-01-02", "role": "parent"}]})
    assert r.status_code == 200, r.text
    m = r.json()["members"][0]
    assert m["relation"] == "家长", m
