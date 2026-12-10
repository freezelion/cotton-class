"""pytest 公共夹具。

约定：
  · **每个测试独享一个临时库**（tmp_path + `COTTON_DB` 环境变量注入）。
  · 进程内状态（注册限流计数、PIN 票）每个测试前清空，避免互相污染。
  · 仓库根要能 `import server`（不依赖 pytest 的 rootdir 魔法）。
"""

import os
import sys

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from server import app as app_module  # noqa: E402
from server import auth, db, feedback, pins  # noqa: E402

DEFAULT_PASSWORD = "test1234"


@pytest.fixture(autouse=True)
def _reset_process_state():
    """清掉进程内状态（限流计数 / PIN 票）。"""
    auth.reset_register_rate()
    feedback.reset_rate()
    pins.reset_pin_tokens()
    app_module.app.dependency_overrides.clear()
    yield
    app_module.app.dependency_overrides.clear()


@pytest.fixture()
def db_env(tmp_path, monkeypatch):
    """临时库：每个测试独享。"""
    dbfile = tmp_path / "cotton-test.db"
    monkeypatch.setenv("COTTON_DB", str(dbfile))
    monkeypatch.setenv("COTTON_REG_RATE_PER_HOUR", "0")
    db.ensure_schema()
    return dbfile


@pytest.fixture()
def client(db_env):
    """主客户端（带 Cookie 罐）。"""
    with TestClient(app_module.app) as c:
        yield c


@pytest.fixture()
def client_factory(db_env):
    """造独立客户端（隔离测试要用**不同 Cookie 罐**）。"""
    made = []

    def _make():
        c = TestClient(app_module.app)
        made.append(c)
        return c

    yield _make
    for c in made:
        c.close()


@pytest.fixture()
def register(client):
    """注册一家一号；返回响应 JSON。"""
    def _register(phone="13800138000", password=DEFAULT_PASSWORD, nickname="测试家长",
                  members=None, family_name=None, client_obj=None):
        payload = {
            "phone": phone,
            "password": password,
            "nickname": nickname,
            "members": members if members is not None else [
                {"name": "小明", "birth_date": "2015-11-02", "role": "student"},
            ],
        }
        if family_name:
            payload["family_name"] = family_name
        target = client_obj or client
        resp = target.post("/api/register", json=payload)
        assert resp.status_code == 200, resp.text
        return resp.json()

    return _register


@pytest.fixture()
def login(client):
    """登录取 token（Bearer 用）。"""
    def _login(phone="13800138000", password=DEFAULT_PASSWORD, client_obj=None):
        target = client_obj or client
        resp = target.post("/api/login", json={"phone": phone, "password": password})
        assert resp.status_code == 200, resp.text
        return resp.json()["token"]

    return _login


@pytest.fixture()
def counts():
    """三张关键表的行数（原子性断言用）。"""
    def _counts(dbfile=None):
        conn = db.connect()
        try:
            return {
                table: conn.execute("SELECT COUNT(*) AS n FROM %s" % table).fetchone()["n"]
                for table in ("users", "families", "members", "member_pins")
            }
        finally:
            conn.close()

    return _counts


def auth_headers(token):
    """Bearer 头（小程序侧用法；Cookie 罐在隔离测试里会串味）。"""
    return {"Authorization": "Bearer %s" % token}


@pytest.fixture()
def make_family(client_factory):
    """造家庭（**独立 Cookie 罐 + 独立账号**），供业务隔离测试用。

    返回 dict：{client, token, headers, family_id, members{name: id}, member_ids}
    """
    counter = {"n": 0}

    def _make(names=("甲", "乙"), phone=None):
        counter["n"] += 1
        phone = phone or "1390000%04d" % counter["n"]
        client = client_factory()
        payload = {
            "phone": phone, "password": DEFAULT_PASSWORD, "nickname": "测试家",
            "members": [{"name": name, "birth_date": "2015-11-02", "role": "student"}
                        for name in names],
        }
        resp = client.post("/api/register", json=payload)
        assert resp.status_code == 200, resp.text
        registered = resp.json()
        resp = client.post("/api/login", json={"phone": phone,
                                               "password": DEFAULT_PASSWORD})
        assert resp.status_code == 200, resp.text
        token = resp.json()["token"]
        named = [m["id"] for m in registered["members"] if m["name"] in names]
        return {
            "client": client,
            "token": token,
            "headers": {"Authorization": "Bearer %s" % token},
            "family_id": registered["family_id"],
            "members": {m["name"]: m["id"] for m in registered["members"]},
            # 只含**点名的**成员（注册时没指定 owner 的话，服务端会补一个「家长」）
            "member_ids": named,
            "all_member_ids": [m["id"] for m in registered["members"]],
        }

    return _make
