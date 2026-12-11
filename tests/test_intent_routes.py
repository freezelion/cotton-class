"""U2 · 意图草案路由回归（server/intent_routes.py）。

覆盖任务书 §U2 四条必测：
  · 未登录 → 401/403（两条路由都不在公开白名单）
  · 登录后草案只含自己家庭成员（跨家庭 member id 被剔除）
  · 模型未配 → 200 + source=degraded（不是 5xx）
  · 调 draft 前后 classes 表行数不变（证明不落库）
另补一条 /api/intent/tools 自描述清单（writes=False、必须登录）。

全程不打真网络、不写业务表；临时库由 conftest 的 db_env 提供。
"""
from tests.conftest import *  # noqa

from server import db, intent

DRAFT_PATH = "/api/intent/draft"
TOOLS_PATH = "/api/intent/tools"


def _classes_count():
    conn = db.connect()
    try:
        return conn.execute("SELECT COUNT(*) AS n FROM classes").fetchone()["n"]
    finally:
        conn.close()


def _no_llm_env(monkeypatch):
    monkeypatch.delenv("COTTON_LLM_URL", raising=False)
    monkeypatch.delenv("COTTON_LLM_MODEL", raising=False)
    monkeypatch.delenv("COTTON_LLM_KEY", raising=False)


def test_unauthorized_without_login(client):
    """fail-closed：未登录调两条路由都应 401/403。"""
    assert client.post(DRAFT_PATH, json={"text": "篮球"}).status_code in (401, 403)
    assert client.get(TOOLS_PATH).status_code in (401, 403)


def test_draft_only_contains_own_family_members(client, register, login, make_family,
                                                 monkeypatch):
    """跨家庭 member id 必须被剔除（含 slots 的 defaultAttendeeIds）。"""
    _no_llm_env(monkeypatch)
    own_id = next(m["id"] for m in register()["members"] if m["name"] == "小明")
    other = make_family(names=("别家孩子",))
    foreign_id = other["member_ids"][0]

    # 模拟模型返回：夹带别家 member id；build_draft 的最后一道校验必须剔掉。
    # ★ §15：LLM 优先 ⇒ 现在的接缝是 call_llm_envelope（不是 call_llm）。
    def fake_call_llm_envelope(text, members, family_id=None, history=None):
        return {
            "action": "create_class",
            "reply": "",
            "draft": {
                "name": "钢琴",
                "institution": "",
                "mode": "sessions",
                "total_sessions": None,
                "price_cny": None,
                "enrolledIds": [own_id, foreign_id],
                "slots": [{
                    "days": [1], "time": "19:30", "duration": 90,
                    "defaultAttendeeIds": [own_id, foreign_id],
                }],
                "confidence": 0.8,
                "warnings": [],
            },
        }

    monkeypatch.setattr(intent, "call_llm_envelope", fake_call_llm_envelope)

    token = login()
    resp = client.post(DRAFT_PATH, json={"text": "钢琴"},
                       headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    draft = resp.json()["draft"]
    assert own_id in draft["enrolledIds"], draft
    assert foreign_id not in draft["enrolledIds"], draft
    assert draft["slots"][0]["defaultAttendeeIds"] == [own_id], draft
    assert any("剔除" in w and foreign_id in w for w in draft["warnings"]), draft


def test_unconfigured_llm_returns_degraded_not_5xx(client, register, login, monkeypatch):
    """模型未配 → 200 + source=degraded，绝不 5xx、绝不发网络。"""
    _no_llm_env(monkeypatch)

    def boom(*args, **kwargs):
        raise AssertionError("模型未配时不应发起网络调用")

    monkeypatch.setattr(intent.urllib.request, "urlopen", boom)

    register()
    token = login()
    resp = client.post(DRAFT_PATH, json={"text": "钢琴"},
                       headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is True
    assert data["draft"]["source"] == "degraded", data


def test_draft_does_not_insert_into_classes(client, register, login):
    """调 draft 前后 classes 行数不变 —— 证明草案阶段不落库。"""
    register()
    token = login()
    before = _classes_count()
    for text in ("篮球 每周二四 19:30 90分钟 小明", "钢琴", "随便一句话"):
        resp = client.post(DRAFT_PATH, json={"text": text},
                           headers=auth_headers(token))
        assert resp.status_code == 200, resp.text
        assert resp.json()["ok"] is True
    assert _classes_count() == before


def test_tools_lists_draft_capability_and_requires_login(client, register, login):
    """工具清单只读自描述；writes=False；登录后可读。"""
    assert client.get(TOOLS_PATH).status_code in (401, 403)
    register()
    token = login()
    resp = client.get(TOOLS_PATH, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    tools = resp.json()
    assert isinstance(tools, list) and tools, tools
    draft_tool = next(t for t in tools if t["name"] == "draft_class")
    assert draft_tool["kind"] == "draft"
    assert draft_tool["writes"] is False
    assert draft_tool["capability"] == "class.create"
