"""账号体系测试：注册 / 登录 / 会话 / 原子性。"""

import datetime

from server import db, security


def _count(dbfile, table):
    conn = db.connect()
    try:
        return conn.execute("SELECT COUNT(*) AS n FROM %s" % table).fetchone()["n"]
    finally:
        conn.close()


def test_register_happy_path(client, register, login, db_env):
    """注册 happy：响应结构 + 三表行数 + 默认生日 PIN 能用。"""
    payload = register(members=[
        {"name": "小明", "relation": "儿子", "birth_date": "2015-11-02", "role": "student"},
    ])
    assert payload["ok"] is True
    assert payload["user_id"]
    assert payload["family_id"]
    members = payload["members"]
    # 输入 1 个成员 + 服务端补的 owner「我」= 2 个
    assert len(members) == 2
    owner = [m for m in members if m["is_owner"] == 1]
    assert len(owner) == 1
    kid = [m for m in members if m["name"] == "小明"][0]
    assert kid["role"] == "student"
    assert kid["has_default_pin"] is True

    assert _count(db_env, "users") == 1
    assert _count(db_env, "families") == 1
    assert _count(db_env, "members") == 2
    assert _count(db_env, "member_pins") == 1     # 只有有生日的成员有 PIN

    # 默认 PIN = 生日 MMDD（2015-11-02 → 1102）能用
    # 注：/api/pin/verify 需已登录（任务书 §3.4），先登录再验证
    token = login()
    resp = client.post("/api/pin/verify",
                        json={"member_id": kid["id"], "pin": "1102"},
                        headers={"Authorization": "Bearer %s" % token})
    assert resp.status_code == 200, resp.text
    assert resp.json()["pin_token"]


def test_register_family_name_default(client, register, db_env):
    """家庭名默认 = 「<昵称>的家」。"""
    register(nickname="王小明")
    conn = db.connect()
    try:
        row = conn.execute("SELECT name FROM families").fetchone()
    finally:
        conn.close()
    assert row["name"] == "王小明的家"


def test_register_phone_duplicate_conflict(client, register):
    """手机号重复 → 409 E_PHONE_EXISTS。"""
    register(phone="13800138000")
    resp = client.post("/api/register", json={
        "phone": "13800138000", "password": "test1234",
        "members": [{"name": "小红", "birth_date": "2016-01-01", "role": "student"}],
    })
    assert resp.status_code == 409
    assert resp.json()["code"] == "E_PHONE_EXISTS"


def test_register_validation_failures_leave_no_rows(client, db_env, counts):
    """校验失败 → users/families/members/member_pins 零新增行。"""
    before = counts()
    cases = [
        # 成员名空串
        {"phone": "13800000002", "password": "test1234",
         "members": [{"name": "   ", "birth_date": "2015-11-02", "role": "student"}]},
        # 生日在未来
        {"phone": "13800000003", "password": "test1234",
         "members": [{"name": "小明", "birth_date": "2099-01-01", "role": "student"}]},
        # 生日格式错
        {"phone": "13800000004", "password": "test1234",
         "members": [{"name": "小明", "birth_date": "2015/11/02", "role": "student"}]},
        # role 非法
        {"phone": "13800000005", "password": "test1234",
         "members": [{"name": "小明", "birth_date": "2015-11-02", "role": "grandpa"}]},
        # 手机号格式错
        {"phone": "12345", "password": "test1234", "members": []},
        # 密码太短
        {"phone": "13800000006", "password": "123", "members": []},
    ]
    for payload in cases:
        resp = client.post("/api/register", json=payload)
        assert resp.status_code == 400, (payload, resp.text)
        assert resp.json()["ok"] is False
    assert counts() == before


def test_register_is_atomic_when_write_fails(client, db_env, counts, monkeypatch):
    """写到一半失败 → 整体回滚，一行都不留。"""
    before = counts()
    real_hash = security.hash_password
    calls = {"n": 0}

    def flaky(password):
        calls["n"] += 1
        if calls["n"] == 2:          # 第 2 次 = 成员 PIN（用户/家庭/成员行已写）
            raise RuntimeError("模拟写入中断")
        return real_hash(password)

    monkeypatch.setattr(security, "hash_password", flaky)
    with pytest.raises(RuntimeError):
        client.post("/api/register", json={
            "phone": "13800000007", "password": "test1234",
            "members": [{"name": "小明", "birth_date": "2015-11-02", "role": "student"}],
        })
    assert counts() == before


def test_login_success_sets_cookie_and_token(client, register):
    """登录：Cookie + body 都给 token。"""
    register(phone="13800138000")
    resp = client.post("/api/login",
                        json={"phone": "13800138000", "password": "test1234"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["token"]
    assert body["user"]["phone"] == "13800138000"
    assert body["family"]["id"]
    assert "session_token" in resp.cookies or resp.headers.get("set-cookie")


def test_login_wrong_password_and_unknown_user_same_message(client, register):
    """错密码 与 不存在的用户 → 同一个 401 同一个文案（防枚举）。"""
    register(phone="13800138000")
    wrong = client.post("/api/login",
                         json={"phone": "13800138000", "password": "wrong-pass"})
    unknown = client.post("/api/login",
                          json={"phone": "13900000000", "password": "wrong-pass"})
    assert wrong.status_code == 401
    assert unknown.status_code == 401
    assert wrong.json()["code"] == unknown.json()["code"]
    assert wrong.json()["error"] == unknown.json()["error"]


def test_me_returns_family_and_members(client, register, login):
    """/api/me：账号 + 家庭 + 成员（含 has_default_pin）。"""
    register(members=[{"name": "小明", "birth_date": "2015-11-02", "role": "student"}])
    token = login()
    resp = client.get("/api/me", headers={"Authorization": "Bearer %s" % token})
    assert resp.status_code == 200
    body = resp.json()
    assert body["user"]["phone"] == "13800138000"
    assert body["family"]["name"]
    names = [m["name"] for m in body["members"]]
    assert "小明" in names
    kid = [m for m in body["members"] if m["name"] == "小明"][0]
    assert kid["has_default_pin"] is True


# ── 动物头像（§113 §3）────────────────────────────────
def test_register_avatar_roundtrip(client, register, login, db_env):
    """注册带 avatar → 落库 → 回读一致（注册响应 / /api/me / 库里都是同一只）。"""
    payload = register(members=[
        {"name": "小明", "birth_date": "2015-11-02", "role": "student", "avatar": "🐰"},
        {"name": "小红", "birth_date": "2016-03-04", "role": "student", "avatar": "🦊"},
    ])
    kid = [m for m in payload["members"] if m["name"] == "小明"][0]
    fox = [m for m in payload["members"] if m["name"] == "小红"][0]
    assert kid["avatar"] == "🐰"
    assert fox["avatar"] == "🦊"

    token = login()
    resp = client.get("/api/me", headers={"Authorization": "Bearer %s" % token})
    assert resp.status_code == 200
    members = resp.json()["members"]
    assert [m for m in members if m["name"] == "小明"][0]["avatar"] == "🐰"
    assert [m for m in members if m["name"] == "小红"][0]["avatar"] == "🦊"

    conn = db.connect()
    try:
        rows = {r["name"]: r["avatar"] for r in
                conn.execute("SELECT name, avatar FROM members").fetchall()}
    finally:
        conn.close()
    assert rows["小明"] == "🐰"
    assert rows["小红"] == "🦊"


def test_avatar_absent_is_null_everywhere(client, register, login, db_env):
    """老 payload（没有 avatar）→ 全链 NULL，不报错（向后兼容）。"""
    payload = register(members=[
        {"name": "小明", "birth_date": "2015-11-02", "role": "student"},
    ])
    kid = [m for m in payload["members"] if m["name"] == "小明"][0]
    assert kid["avatar"] is None

    token = login()
    resp = client.get("/api/me", headers={"Authorization": "Bearer %s" % token})
    assert resp.status_code == 200
    members = resp.json()["members"]
    assert [m for m in members if m["name"] == "小明"][0]["avatar"] is None

    conn = db.connect()
    try:
        row = conn.execute("SELECT avatar FROM members WHERE name = ?",
                           ("小明",)).fetchone()
    finally:
        conn.close()
    assert row["avatar"] is None


def test_me_sliding_renewal(client, register, login, db_env):
    """剩余不足 7 天 → 自动续到 30 天后。"""
    register()
    token = login()
    # 手改 expires_at：只剩 3 天
    soon = db.to_time_str(__import__("time").time() + 3 * 86400)
    conn = db.connect()
    try:
        conn.execute("UPDATE sessions SET expires_at = ? WHERE token = ?", (soon, token))
    finally:
        conn.close()
    resp = client.get("/api/me", headers={"Authorization": "Bearer %s" % token})
    assert resp.status_code == 200
    conn = db.connect()
    try:
        row = conn.execute("SELECT expires_at FROM sessions WHERE token = ?",
                           (token,)).fetchone()
    finally:
        conn.close()
    left_days = (db.parse_time(row["expires_at"]) - __import__("time").time()) / 86400.0
    assert left_days > 29, left_days


def test_me_no_renewal_when_session_fresh(client, register, login, db_env):
    """剩余还很多（20 天）→ 不续期（否则每次请求都写库）。"""
    register()
    token = login()
    fresh = db.to_time_str(__import__("time").time() + 20 * 86400)
    conn = db.connect()
    try:
        conn.execute("UPDATE sessions SET expires_at = ? WHERE token = ?", (fresh, token))
    finally:
        conn.close()
    client.get("/api/me", headers={"Authorization": "Bearer %s" % token})
    conn = db.connect()
    try:
        row = conn.execute("SELECT expires_at FROM sessions WHERE token = ?",
                           (token,)).fetchone()
    finally:
        conn.close()
    left_days = (db.parse_time(row["expires_at"]) - __import__("time").time()) / 86400.0
    assert 19 < left_days < 21, left_days


def test_expired_session_rejected(client, register, login, db_env):
    """已过期的会话 → 401（fail-closed，不续命）。"""
    register()
    token = login()
    past = db.to_time_str(__import__("time").time() - 86400)
    conn = db.connect()
    try:
        conn.execute("UPDATE sessions SET expires_at = ? WHERE token = ?", (past, token))
    finally:
        conn.close()
    resp = client.get("/api/me", headers={"Authorization": "Bearer %s" % token})
    assert resp.status_code == 401
    assert resp.json()["code"] == "E_UNAUTHORIZED"


def test_logout_deletes_session(client, register, login, db_env):
    """登出：会话行被删，之后 /api/me 401。"""
    register()
    token = login()
    resp = client.post("/api/logout", headers={"Authorization": "Bearer %s" % token})
    assert resp.status_code == 200
    conn = db.connect()
    try:
        n = conn.execute("SELECT COUNT(*) AS n FROM sessions WHERE token = ?",
                         (token,)).fetchone()["n"]
    finally:
        conn.close()
    assert n == 0
    assert client.get("/api/me",
                      headers={"Authorization": "Bearer %s" % token}).status_code == 401


import pytest  # noqa: E402  （放在文件末尾避免与上方夹具顺序混淆）
