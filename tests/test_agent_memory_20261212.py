# -*- coding: utf-8 -*-
"""§19.3 家庭长期记忆的回归测试。

用户拍板：「做」（有限长期记忆）。
口径：1500 字符硬上限 / 只存稳定事实 / 明说才记 / PIN+确认 / 不存敏感内容。
"""
import pytest

from server import intent, memory
from tests.conftest import auth_headers  # noqa: F401  (pytest fixture 里的工具函数)


def _env(monkeypatch):
    monkeypatch.setenv("COTTON_LLM_URL", "https://llm.example.invalid/v1")
    monkeypatch.setenv("COTTON_LLM_MODEL", "fake-model")
    monkeypatch.delenv("COTTON_LLM_KEY", raising=False)


# ── 存储层 ──────────────────────────────────────────────────
def test_add_and_list(make_family):
    fam = make_family()
    memory.add_fact(fam["family_id"], "小棉喜欢周六上午的课")
    items = memory.list_facts(fam["family_id"])
    assert len(items) == 1 and "小棉" in items[0]["text"]


def test_duplicate_is_rejected(make_family):
    fam = make_family()
    memory.add_fact(fam["family_id"], "记住：小龙怕黑")
    with pytest.raises(memory.MemoryError) as e:
        memory.add_fact(fam["family_id"], "记住：小龙怕黑")
    assert e.value.code == "E_MEMORY_DUP"


def test_sensitive_content_is_refused(make_family):
    fam = make_family()
    for bad in ("我的密码是 8888", "身份证 110101199001011234",
                "小棉的病历在二楼抽屉"):
        with pytest.raises(memory.MemoryError) as e:
            memory.add_fact(fam["family_id"], bad)
        assert e.value.code == "E_MEMORY_SENSITIVE", bad


def test_family_cap_is_enforced(make_family):
    fam = make_family()
    fid = fam["family_id"]
    # 一直填到**被拒**为止（每条都短，避免先被"单条太长"拦下）
    i = 0
    refused = None
    while i < 500:
        try:
            memory.add_fact(fid, "事实%d 小棉偏好%d" % (i, i))
        except memory.MemoryError as e:
            refused = e.code
            break
        i += 1
    assert refused == "E_MEMORY_FULL"
    assert memory.used_chars(fid) <= memory.MAX_CHARS


def test_forget_removes_matching(make_family):
    fam = make_family()
    fid = fam["family_id"]
    memory.add_fact(fid, "小棉喜欢周六上午")
    memory.add_fact(fid, "小龙喜欢周三下午")
    assert memory.forget(fid, "周六") == 1
    assert len(memory.list_facts(fid)) == 1


def test_memory_is_per_family(make_family):
    a = make_family(names=("甲",))
    b = make_family(names=("乙",))
    memory.add_fact(a["family_id"], "甲家的事")
    assert memory.list_facts(b["family_id"]) == []


# ── 编排层：明说才记 + PIN 闸门 + 确认 ──────────────────────
def _remember_env(fact="小棉喜欢周六上午"):
    return {"action": "tool", "tool": "remember",
            "args": {"fact": fact},
            "draft": {"name": "", "slots": [], "enrolledIds": []}}


def test_remember_without_pin_asks_for_pin(monkeypatch):
    _env(monkeypatch)
    monkeypatch.setattr(intent, "call_llm_envelope",
                        lambda t, m, family_id=None, history=None: _remember_env())
    d = intent.build_draft({"text": "记住小棉喜欢周六上午"}, [],
                           family_id="f1", principal=None)
    assert d["action"] == "need_pin"
    assert "PIN" in d["reply"]


def test_remember_with_pin_previews_before_writing(monkeypatch, make_family):
    fam = make_family()
    _env(monkeypatch)
    monkeypatch.setattr(intent, "call_llm_envelope",
                        lambda t, m, family_id=None, history=None: _remember_env())
    d = intent.build_draft({"text": "记住小棉喜欢周六上午"}, [],
                           family_id=fam["family_id"],
                           principal={"member_id": fam["member_ids"][0], "name": "妈"})
    assert d["action"] == "confirm" and d["tier"] == "yellow"
    assert d["pending"] == "remember"
    assert memory.list_facts(fam["family_id"]) == []      # 还没写（等确认）


def test_sensitive_memory_is_explained_by_llm(monkeypatch, make_family):
    fam = make_family()
    _env(monkeypatch)
    monkeypatch.setattr(intent, "call_llm_envelope",
                        lambda t, m, family_id=None, history=None: _remember_env("我的密码是 8888"))
    seq = []

    def fake(t, m, family_id=None, history=None):
        seq.append(t)
        if len(seq) == 1:
            return _remember_env("我的密码是 8888")
        return {"action": "reply", "reply": "密码这种我可不敢记，换个别的记吧。",
                "draft": {"name": "", "slots": [], "enrolledIds": []}}

    monkeypatch.setattr(intent, "call_llm_envelope", fake)
    d = intent.build_draft({"text": "记住我的密码是8888"}, [],
                           family_id=fam["family_id"],
                           principal={"member_id": fam["member_ids"][0], "name": "妈"})
    assert d["action"] == "reply"
    assert "不敢记" in d["reply"]
    assert memory.list_facts(fam["family_id"]) == []      # 确实没写


def test_memory_is_injected_into_prompt(monkeypatch, make_family):
    fam = make_family()
    _env(monkeypatch)
    memory.add_fact(fam["family_id"], "小棉喜欢周六上午的课")
    seen = {}

    def fake(t, m, family_id=None, history=None):
        seen["system"] = True
        return {"action": "reply", "reply": "记得。",
                "draft": {"name": "", "slots": [], "enrolledIds": []}}

    captured = {}

    def capture(t, m, family_id=None, history=None):
        captured["t"] = t
        return fake(t, m, family_id=family_id, history=history)

    orig = intent.call_llm_envelope

    def spy(text, members, family_id=None, history=None):
        # 直接检查系统提示词里是否含记忆
        import server.intent as it
        seen["mem"] = it.memory.as_prompt(family_id) if family_id else ""
        return orig(text, members, family_id=family_id, history=history)

    monkeypatch.setattr(intent, "call_llm_envelope", spy)
    intent.build_draft({"text": "你记得我什么？"}, [],
                       family_id=fam["family_id"])
    assert "小棉喜欢周六上午的课" in (seen.get("mem") or "")


def test_remember_action_may_arrive_in_action_field_not_tool(monkeypatch, make_family):
    """★ 实测坑：模型把 remember 放在 **action** 字段（tool 为空），分发必须两个都认。"""
    fam = make_family()
    _env(monkeypatch)
    monkeypatch.setattr(intent, "call_llm_envelope",
                        lambda t, m, family_id=None, history=None: {
                            "action": "remember", "reply": "", "tool": "",
                            "args": {"fact": "小棉喜欢周六上午的课"},
                            "draft": {"name": "", "slots": [], "enrolledIds": []}})
    d = intent.build_draft({"text": "记住：小棉喜欢周六上午的课"}, [],
                           family_id=fam["family_id"],
                           principal={"member_id": fam["member_ids"][0], "name": "妈"})
    assert d["action"] == "confirm" and d["pending"] == "remember"
    assert "小棉喜欢周六上午的课" in d["reply"]


# ── 审计失败不许把主链路搞挂（写都成功了，不能报 500）──────────
def test_agent_confirm_survives_audit_failure(client, register, login, make_family):
    """记忆写成功但审计出错 ⇒ 仍应 200（审计不可见，主链路照常）。"""
    from server import intent_routes, pins
    fam = make_family(names=("小棉",))
    token, _ttl = pins.issue_pin_token(fam["member_ids"][0], fam["family_id"])

    def boom(*a, **k):
        raise RuntimeError("audit down")

    orig = intent_routes._write_audit
    intent_routes._write_audit = boom
    try:
        resp = fam["client"].post("/api/agent/confirm",
                                  json={"action": "remember",
                                        "args": {"fact": "小虎喜欢周三下午"},
                                        "confirm": True,
                                        "idempotency_key": "k-mem-1"},
                                  headers=dict(fam["headers"],
                                               **{"X-Pin-Token": token}))
        assert resp.status_code == 200, resp.text
        assert resp.json().get("ok") is True
    finally:
        intent_routes._write_audit = orig
    # 审计炸了，但记忆**真的写进去了**（不能回滚用户已经确认的动作）
    assert any("小虎喜欢周三下午" == i["text"] for i in memory.list_facts(fam["family_id"]))


def test_agent_confirm_requires_pin(client, register, login, make_family):
    """没有 PIN 票 ⇒ 401（写操作前必须先验身份）。"""
    fam = make_family(names=("小棉",))
    resp = fam["client"].post("/api/agent/confirm",
                              json={"action": "remember",
                                    "args": {"fact": "小虎喜欢周三下午"},
                                    "confirm": True,
                                    "idempotency_key": "k-mem-2"},
                              headers=fam["headers"])
    assert resp.status_code == 401, resp.text
    assert resp.json()["code"] == "E_PIN_REQUIRED"
