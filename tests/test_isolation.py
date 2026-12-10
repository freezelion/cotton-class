"""隔离矩阵测试：家庭之间互不串味 + 未登录 fail-closed + 注册限流。

用例对应任务书 §四.5 / §四.6。
"""

import uuid

import pytest

from server import auth, db, deps


def _bearer(token):
    return {"Authorization": "Bearer %s" % token}


def _register_family(client, phone, nickname, members):
    resp = client.post("/api/register", json={
        "phone": phone, "password": "test1234", "nickname": nickname,
        "members": members,
    })
    assert resp.status_code == 200, resp.text
    return resp.json()


def _login(client, phone):
    resp = client.post("/api/login", json={"phone": phone, "password": "test1234"})
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


def _named(payload, name):
    return [m for m in payload["members"] if m["name"] == name][0]


# ── 隔离矩阵：A 家 → B 家 ────────────────────────────────
def test_family_a_cannot_touch_family_b(client_factory):
    """A 家(2 成员) 的 session 打 B 家(1 成员) 的成员：全部 404。"""
    a_client = client_factory()
    b_client = client_factory()
    a = _register_family(a_client, "13800138000", "A家", [
        {"name": "小明", "birth_date": "2015-11-02", "role": "student"},
        {"name": "小红", "birth_date": "2016-03-04", "role": "student"},
    ])
    b = _register_family(b_client, "13800138001", "B家", [
        {"name": "小刚", "birth_date": "2017-05-06", "role": "student"},
    ])
    a_token = _login(a_client, "13800138000")
    b_member = _named(b, "小刚")

    # 1) 对 B 的成员验 PIN → 404（不存在与跨家庭不区分）
    resp = a_client.post("/api/pin/verify",
                         json={"member_id": b_member["id"], "pin": "0506"},
                         headers=_bearer(a_token))
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "E_MEMBER_NOT_FOUND"

    # 2) 改 B 成员的 PIN → 404
    resp = a_client.post("/api/pins/%s/set" % b_member["id"],
                         json={"new_pin": "2233"}, headers=_bearer(a_token))
    assert resp.status_code == 404, resp.text
    assert resp.json()["code"] == "E_MEMBER_NOT_FOUND"

    # 3) 查 B 成员的 PIN 状态 → 404
    resp = a_client.get("/api/pins/%s/status" % b_member["id"],
                        headers=_bearer(a_token))
    assert resp.status_code == 404, resp.text

    # 4) A 的 /api/me 绝不含 B 的成员
    resp = a_client.get("/api/me", headers=_bearer(a_token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    names = [m["name"] for m in body["members"]]
    ids = [m["id"] for m in body["members"]]
    assert "小刚" not in names
    assert b_member["id"] not in ids
    assert "小明" in names and "小红" in names
    assert body["family"]["id"] == a["family_id"]

    # 5) B 的 PIN 没被 A 动过（生日 PIN 仍然可用）
    b_token = _login(b_client, "13800138001")
    resp = b_client.post("/api/pin/verify",
                         json={"member_id": b_member["id"], "pin": "0506"},
                         headers=_bearer(b_token))
    assert resp.status_code == 200, resp.text


def test_family_b_cannot_touch_family_a(client_factory):
    """反向再测一遍：B 家的 session 打 A 家的成员同样全部 404。"""
    a_client = client_factory()
    b_client = client_factory()
    a = _register_family(a_client, "13800138000", "A家", [
        {"name": "小明", "birth_date": "2015-11-02", "role": "student"},
        {"name": "小红", "birth_date": "2016-03-04", "role": "student"},
    ])
    b = _register_family(b_client, "13800138001", "B家", [
        {"name": "小刚", "birth_date": "2017-05-06", "role": "student"},
    ])
    b_token = _login(b_client, "13800138001")

    for name in ("小明", "小红"):
        a_member = _named(a, name)
        resp = b_client.post("/api/pin/verify",
                             json={"member_id": a_member["id"], "pin": "1102"},
                             headers=_bearer(b_token))
        assert resp.status_code == 404, (name, resp.text)
        resp = b_client.post("/api/pins/%s/set" % a_member["id"],
                             json={"new_pin": "2233"}, headers=_bearer(b_token))
        assert resp.status_code == 404, (name, resp.text)
        resp = b_client.get("/api/pins/%s/status" % a_member["id"],
                            headers=_bearer(b_token))
        assert resp.status_code == 404, (name, resp.text)

    # B 的 /api/me 绝不含 A 的成员
    resp = b_client.get("/api/me", headers=_bearer(b_token))
    assert resp.status_code == 200
    names = [m["name"] for m in resp.json()["members"]]
    assert "小明" not in names and "小红" not in names
    assert resp.json()["family"]["id"] == b["family_id"]


# ── 未登录：fail-closed ────────────────────────────────
def test_unauthenticated_api_calls_are_401(client, register):
    """未登录：除 /api/health 外全部 401（fail-closed，白名单写死）。"""
    payload = register(members=[{"name": "小明", "birth_date": "2015-11-02",
                                 "role": "student"}])
    kid = _named(payload, "小明")
    assert client.get("/api/me").status_code == 401
    assert client.post("/api/pin/verify",
                       json={"member_id": kid["id"], "pin": "1102"}).status_code == 401
    assert client.post("/api/pins/%s/set" % kid["id"],
                       json={"new_pin": "2233"}).status_code == 401
    assert client.get("/api/pins/%s/status" % kid["id"]).status_code == 401
    assert client.post("/api/logout").status_code == 401
    # 公开端点
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["ok"] is True


def test_health_is_public_without_db_session(client):
    """/api/health 不查库、不用登录态也能 200。"""
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_unknown_api_path_is_401_not_404(client):
    """fail-closed 闸门在路由之前：未知的 /api/* 也是 401（不是 404）。"""
    resp = client.get("/api/not-a-real-endpoint")
    assert resp.status_code == 401, resp.text
    assert resp.json()["code"] == "E_UNAUTHORIZED"


def test_public_whitelist_is_explicit():
    """公开端点白名单**写死在代码里**，且必须与这份显式清单完全一致。

    这条测试的意图不是"永远三条"，而是：**任何新增公开端点都必须经过这里显式承认**，
    不允许在路由代码里悄悄放开。加一条就得在这里加一条并写明理由。

    当前四条：
      · /api/health   存活探测
      · /api/register 注册（自带每 IP 限流）
      · /api/login    登录
      · /api/feedback 反馈（公开可提交 + 公开只读列表）
        —— GET 只回白名单字段且输出脱敏（联系方式绝不出接口）；
           POST 自带每 IP 限流（见 server/feedback.py 与 test_feedback.py）。
    """
    assert deps.PUBLIC_API_PATHS == frozenset({
        "/api/health", "/api/register", "/api/login", "/api/feedback"})


# ── 注册限流 ────────────────────────────────────────────
def test_register_rate_limit_blocks_second_registration(client, monkeypatch):
    """限流开启（env=1）：同 IP 第 2 次注册 → 429。"""
    monkeypatch.setenv("COTTON_REG_RATE_PER_HOUR", "1")
    auth.reset_register_rate()
    payload = {
        "phone": "13800138000", "password": "test1234", "nickname": "限流",
        "members": [{"name": "小明", "birth_date": "2015-11-02", "role": "student"}],
    }
    first = client.post("/api/register", json=payload)
    assert first.status_code == 200, first.text
    second = client.post("/api/register",
                         json=dict(payload, phone="13800138001"))
    assert second.status_code == 429, second.text
    assert second.json()["code"] == "E_RATE_LIMIT"


def test_register_rate_limit_off_by_default(client_factory):
    """默认 env=0（自部署）→ 限流关闭，两次注册都过。"""
    c1 = client_factory()
    c2 = client_factory()
    assert c1.post("/api/register", json={
        "phone": "13800138000", "password": "test1234", "nickname": "自部署",
        "members": [{"name": "小明", "birth_date": "2015-11-02", "role": "student"}],
    }).status_code == 200
    assert c2.post("/api/register", json={
        "phone": "13800138001", "password": "test1234", "nickname": "自部署2",
        "members": [{"name": "小红", "birth_date": "2016-03-04", "role": "student"}],
    }).status_code == 200


def test_trust_proxy_uses_xff(client, monkeypatch):
    """COTTON_TRUST_PROXY=1：XFF 第一跳算不同 IP → 不被限流误伤（反代场景）。"""
    monkeypatch.setenv("COTTON_REG_RATE_PER_HOUR", "1")
    monkeypatch.setenv("COTTON_TRUST_PROXY", "1")
    auth.reset_register_rate()
    payload = {"phone": "13800138000", "password": "test1234",
               "members": [{"name": "小明", "birth_date": "2015-11-02", "role": "student"}]}
    a = client.post("/api/register", json=payload,
                    headers={"X-Forwarded-For": "1.2.3.4, 172.18.0.1"})
    b = client.post("/api/register", json=dict(payload, phone="13800138001"),
                    headers={"X-Forwarded-For": "5.6.7.8, 172.18.0.1"})
    assert a.status_code == 200, a.text
    assert b.status_code == 200, b.text  # 不同 IP，各占自己的额度


def test_no_trust_proxy_ignores_xff(client, monkeypatch):
    """默认关闭：XFF 可伪造，必须忽略（自部署安全）。"""
    monkeypatch.setenv("COTTON_REG_RATE_PER_HOUR", "1")
    monkeypatch.delenv("COTTON_TRUST_PROXY", raising=False)
    auth.reset_register_rate()
    payload = {"phone": "13800138000", "password": "test1234",
               "members": [{"name": "小明", "birth_date": "2015-11-02", "role": "student"}]}
    a = client.post("/api/register", json=payload,
                    headers={"X-Forwarded-For": "1.2.3.4"})
    b = client.post("/api/register", json=dict(payload, phone="13800138001"),
                    headers={"X-Forwarded-For": "5.6.7.8"})
    assert a.status_code == 200, a.text
    assert b.status_code == 429, b.text  # 同一 socket IP（testclient），XFF 无效


# ── 护栏/建议新表隔离守卫（P2-A / P3-A U1）─────────────────
GUARD_TABLES = (
    "agent_audit_log", "idempotency_keys",
    "agent_suggestions", "agent_suggestion_weights",
)


@pytest.mark.parametrize("table", GUARD_TABLES)
def test_guard_tables_are_family_scoped(db_env, table):
    """新增护栏/建议表必须带 family_id，A/B 两家数据按 family_id 分区互不可见。"""
    conn = db.connect()
    try:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(%s)" % table)}
        assert "family_id" in cols, table

        # 新表的结构规格：id 为 TEXT uuid4 / 复合主键 / enabled 开关列
        if table == "agent_suggestions":
            pk = [r for r in conn.execute("PRAGMA table_info(%s)" % table)
                  if r["pk"] == 1]
            assert pk and pk[0]["type"].upper() == "TEXT", table
        elif table == "agent_suggestion_weights":
            assert "enabled" in cols, table
            pk = [r["name"] for r in conn.execute("PRAGMA table_info(%s)" % table)
                  if r["pk"]]
            assert pk == ["family_id", "kind"], (table, pk)

        # 同 key 跨家庭也必须能共存（幂等键主键 = key + family_id）
        shared_key = uuid.uuid4().hex
        for fam in ("fam-a", "fam-b"):
            if table == "agent_audit_log":
                conn.execute(
                    "INSERT INTO agent_audit_log "
                    "(id, family_id, actor_id, channel, action, created_at) "
                    "VALUES (?,?,?,?,?,?)",
                    (uuid.uuid4().hex, fam, "u-" + fam, "intent_draft",
                     "draft_class", db.now_str()))
            elif table == "idempotency_keys":
                conn.execute(
                    "INSERT INTO idempotency_keys "
                    "(key, family_id, action, request_hash, created_at) "
                    "VALUES (?,?,?,?,?)",
                    (shared_key, fam, "create_class", "hash-a", db.now_str()))
            elif table == "agent_suggestions":
                conn.execute(
                    "INSERT INTO agent_suggestions "
                    "(id, family_id, kind, title, shown_at, created_at) "
                    "VALUES (?,?,?,?,?,?)",
                    (uuid.uuid4().hex, fam, "sessions_low", "测试建议",
                     db.now_str(), db.now_str()))
            else:  # agent_suggestion_weights
                conn.execute(
                    "INSERT INTO agent_suggestion_weights "
                    "(family_id, kind, enabled, updated_at) "
                    "VALUES (?,?,?,?)",
                    (fam, "sessions_low", 1, db.now_str()))
        total = conn.execute("SELECT COUNT(*) AS n FROM %s" % table).fetchone()["n"]
        only_a = conn.execute(
            "SELECT COUNT(*) AS n FROM %s WHERE family_id = ?" % table,
            ("fam-a",)).fetchone()["n"]
        assert total == 2 and only_a == 1, (table, total, only_a)
    finally:
        conn.close()

