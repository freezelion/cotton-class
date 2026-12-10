"""演示会话端点回归：/api/demo/session 只能用于演示家庭。

⚠️ 安全要点：这是**免 PIN 拿个人视图票**的端点 —— 一旦对普通家庭开放，
   任何登录用户都能绕过 PIN 拿到 owner 票。所以必须严格锁死。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server import app as app_module  # noqa: E402
from server import auth, db, pins  # noqa: E402

DEFAULT_PASSWORD = "test1234"


@pytest.fixture()
def client(db_env):
    with TestClient(app_module.app) as c:
        yield c


def _register(client, phone="13800138000", family_name="测试家"):
    r = client.post("/api/register", json={
        "phone": phone, "password": DEFAULT_PASSWORD, "nickname": "测试家长",
        "family_name": family_name,
        "members": [{"name": "小明", "birth_date": "2015-11-02", "role": "student"}],
    })
    assert r.status_code == 200, r.text
    return r.json()


def _login(client, phone="13800138000"):
    r = client.post("/api/login", json={"phone": phone, "password": DEFAULT_PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def test_demo_session_rejected_for_normal_family(client):
    """普通家庭调 /api/demo/session → 404（不泄露端点存在，也不能拿票）。"""
    _register(client)
    token = _login(client)
    r = client.post("/api/demo/session", headers={"Authorization": "Bearer " + token}, json={})
    assert r.status_code == 404, r.text
    assert "pin_token" not in r.json()


def test_demo_session_rejected_for_family_named_similar(client):
    """家庭名只是**完全匹配**才放行 —— 「棉花家（演示）2」这种不能混过去。"""
    _register(client, phone="13800138001", family_name="棉花家（演示）2")
    token = _login(client, "13800138001")
    r = client.post("/api/demo/session", headers={"Authorization": "Bearer " + token}, json={})
    assert r.status_code == 404, r.text


def test_demo_session_requires_login(client):
    """未登录 → 401（鉴权中间件先拦）。"""
    r = client.post("/api/demo/session", json={})
    assert r.status_code in (401, 403), r.text


def test_demo_session_issues_ticket_for_demo_family(client):
    """演示家庭 → 拿到票，且票能当身份用。"""
    from server import config
    demo_name = config.demo_family_name()
    _register(client, phone="13800138002", family_name=demo_name)
    token = _login(client, "13800138002")
    r = client.post("/api/demo/session", headers={"Authorization": "Bearer " + token}, json={})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data.get("ok") is True
    assert data.get("pin_token")
    assert data.get("member_id")
    # 票据可复用：带着它读 /api/me 应该正常
    m = client.get("/api/me", headers={
        "Authorization": "Bearer " + token, "X-Pin-Token": data["pin_token"]})
    assert m.status_code == 200, m.text
