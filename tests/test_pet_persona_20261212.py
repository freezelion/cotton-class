# -*- coding: utf-8 -*-
"""S2 施工段 3：性格分配 + 反馈语接口 + 6 小时抚摸窗口的端到端反馈。"""
import random

from server import db, pet, pet_persona

from conftest import auth_headers


def test_personality_deterministic_and_injectable():
    """同一种子结果一致；注入随机源可精确控制分配（单测不用靠运气）。"""
    a = pet_persona.assign_personality("m-1", rnd=random.Random(7))
    b = pet_persona.assign_personality("m-1", rnd=random.Random(7))
    assert a == b and a in pet_persona.PERSONALITIES

    class _Fixed:
        def random(self):
            return 0.0

    class _High:
        def random(self):
            return 0.999

    keys = pet_persona.PERSONALITY_KEYS
    assert pet_persona.assign_personality("m-x", rnd=_Fixed()) == keys[0]
    assert pet_persona.assign_personality("m-x", rnd=_High()) == keys[-1]
    # 不同成员可能的性格仍落在白名单里
    for i in range(30):
        assert pet_persona.assign_personality("m-%d" % i) in keys


def test_say_returns_preset_when_llm_unavailable(client, register, login, monkeypatch):
    monkeypatch.setattr(pet_persona.intent, "_llm_config", lambda: (None, None, None))
    register()
    headers = auth_headers(login())
    for kind in pet_persona.SUPPORTED_KINDS:
        resp = client.get("/api/pet/say?kind=" + kind, headers=headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["text"], "LLM 不可用时反馈语不能空白（fail-closed）"
        assert data["personality"] in pet_persona.PERSONALITIES


def test_say_pool_never_repeats_two_consecutive(client, register, login, monkeypatch):
    """池子足够大时，连续两次不返回同一句（hits + 上次 id 排除）。"""
    lines = ["第一句反馈", "第二句反馈", "第三句反馈", "第四句反馈"]
    monkeypatch.setattr(pet_persona, "_generate", lambda *a, **k: list(lines))
    register()
    headers = auth_headers(login())
    got = [client.get("/api/pet/say?kind=pet", headers=headers).json()["data"]["text"]
           for _ in range(4)]
    assert all(t in lines for t in got)
    assert all(got[i] != got[i + 1] for i in range(3)), got
    assert len(set(got)) >= 3


def test_legacy_say_shape_unchanged(client, register, login, monkeypatch):
    """不带 kind 的旧招呼语通道：仍是扁平 {ok,text,stale,pool}。"""
    monkeypatch.setattr(pet_persona.intent, "_llm_config", lambda: (None, None, None))
    register()
    body = client.get("/api/pet/say", headers=auth_headers(login())).json()
    assert body["ok"] is True
    assert set(("text", "stale", "pool")).issubset(body)
    assert "data" not in body


def test_pet_action_window_feedback_e2e(client, register, login, monkeypatch):
    """抚摸 → gained=1 → 6 小时内再摸 → gained=0 **但有说明文案**。"""
    monkeypatch.setattr(pet_persona.intent, "_llm_config", lambda: (None, None, None))
    register()
    headers = auth_headers(login())
    first = client.post("/api/pet/action", json={"kind": "pet"}, headers=headers).json()["data"]
    assert first["gained"] == 1
    assert first["personality"] in pet_persona.PERSONALITIES
    again = client.post("/api/pet/action", json={"kind": "pet"}, headers=headers).json()["data"]
    assert again["gained"] == 0
    assert again["replay"] is True
    assert "歇会儿" in again["message"] and "6 小时" in again["message"]
    # 展示层的反馈语也不能空白
    say = client.get("/api/pet/say?kind=pet", headers=headers).json()["data"]
    assert say["text"]


def test_personality_persisted_on_state_creation(db_env):
    """首次互动落库时写入性格；后续互动不覆盖。"""
    conn = db.connect()
    try:
        pet.perform_action(conn, "fam", "m-persist", "pet")
        row = conn.execute(
            "SELECT personality FROM ai_pet_state WHERE member_id = 'm-persist'").fetchone()
        assert row["personality"] in pet_persona.PERSONALITIES
        state = pet.state_data(conn, "m-persist")
        assert state["personality"] == row["personality"]
    finally:
        conn.close()
