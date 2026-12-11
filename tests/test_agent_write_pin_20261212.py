# -*- coding: utf-8 -*-
"""§18 写操作：PIN 识别角色 + 绿/黄/红三档（2026-12-12 用户拍板）。

用户原话：「如果有输入过PIN，按照PIN识别角色，如果没有输入过PIN,
写操作前需要对方输入PIN，才能继续。」
"""
from server import agent_context, intent, principal


MEMBERS = [{"id": "m1", "name": "小棉", "role": "member"},
           {"id": "m2", "name": "爸爸", "is_owner": 1}]


class FakeRequest:
    def __init__(self, token=""):
        self.headers = {"X-Pin-Token": token} if token else {}


def _env(monkeypatch):
    monkeypatch.setenv("COTTON_LLM_URL", "https://llm.example.invalid/v1")
    monkeypatch.setenv("COTTON_LLM_MODEL", "fake-model")
    monkeypatch.delenv("COTTON_LLM_KEY", raising=False)


def _write_env(action, tool, args=None):
    return {"action": action, "reply": "",
            "tool": tool, "args": args or {},
            "draft": {"name": "", "slots": [], "enrolledIds": [],
                      "confidence": 0.9, "warnings": []}}


# ── Principal：PIN 票 → 角色 ─────────────────────────────────
def test_principal_requires_pin_ticket():
    assert principal.resolve("f1", MEMBERS, request=FakeRequest("")) is None
    assert principal.resolve("f1", MEMBERS, request=FakeRequest("bad-token")) is None


def test_principal_from_valid_ticket(monkeypatch):
    monkeypatch.setattr(principal.pins, "ticket_holder",
                        lambda token, family_id: "m1" if token == "good" else None)
    who = principal.resolve("f1", MEMBERS, request=FakeRequest("good"))
    assert who and who["member_id"] == "m1" and who["name"] == "小棉"


def test_principal_ignores_body_identity(monkeypatch):
    """请求体里的 member_id 一律不信，只认 PIN 票。"""
    monkeypatch.setattr(principal.pins, "ticket_holder", lambda t, f: "m1")
    who = principal.resolve("f1", MEMBERS, body={"pin_token": "x", "member_id": "m2"})
    assert who["member_id"] == "m1"


# ── 写工具分档 ──────────────────────────────────────────────
def test_write_tools_have_three_tiers():
    assert agent_context.write_tool("checkin")["tier"] == "green"
    assert agent_context.write_tool("update_class")["tier"] == "yellow"
    assert agent_context.write_tool("archive_class")["tier"] == "red"


def test_no_principal_means_need_pin_before_write(monkeypatch):
    """没 PIN ⇒ 回 need_pin，**绝不执行写操作**。"""
    _env(monkeypatch)
    monkeypatch.setattr(intent, "call_llm_envelope",
                        lambda t, m, family_id=None, history=None: _write_env("tool", "checkin", {"session_id": 1}))
    called = []

    def boom(*a, **kw):
        called.append(1)

    monkeypatch.setattr(agent_context, "run_write_tool", boom)
    d = intent.build_draft({"text": "给小棉打卡"}, MEMBERS, family_id="f1", principal=None)
    assert d["action"] == "need_pin"
    assert not called, "没 PIN 却执行了写操作"
    assert "PIN" in d["reply"]


def test_green_write_executes_directly_with_principal(monkeypatch):
    _env(monkeypatch)
    monkeypatch.setattr(intent, "call_llm_envelope",
                        lambda t, m, family_id=None, history=None: _write_env("tool", "checkin", {"session_id": 1}))
    monkeypatch.setattr(agent_context, "run_write_tool",
                        lambda name, args, fam, who: (True, "已给 %s 打卡" % who["name"]))
    d = intent.build_draft({"text": "打卡"}, MEMBERS, family_id="f1",
                           principal={"member_id": "m1", "name": "小棉"})
    assert d["action"] == "done" and d["tier"] == "green"
    assert "小棉" in d["reply"]


def test_yellow_red_need_preview_confirm(monkeypatch):
    _env(monkeypatch)
    for tool, tier in (("update_class", "yellow"), ("archive_class", "red")):
        monkeypatch.setattr(intent, "call_llm_envelope",
                            lambda t, m, family_id=None, history=None, _t=tool: _write_env("tool", _t, {"class_id": 7}))
        monkeypatch.setattr(agent_context, "run_write_tool",
                            lambda name, args, fam, who: (True, "待确认：班 7"))
        d = intent.build_draft({"text": "改班"}, MEMBERS, family_id="f1",
                               principal={"member_id": "m2", "name": "爸爸"})
        assert d["action"] == "confirm" and d["tier"] == tier
        assert "确认" in d["reply"]


def test_readonly_tool_does_not_need_pin(monkeypatch):
    """只读工具（查课表）不需要 PIN。"""
    _env(monkeypatch)
    seq = [{"action": "tool", "tool": "list_classes", "args": {},
            "draft": {"name": "", "slots": [], "enrolledIds": []}},
           {"action": "reply", "reply": "家里 2 个班",
            "draft": {"name": "", "slots": [], "enrolledIds": []}}]
    calls = []

    def fake(t, m, family_id=None, history=None):
        calls.append(1)
        return seq[min(len(calls) - 1, len(seq) - 1)]

    monkeypatch.setattr(intent, "call_llm_envelope", fake)
    monkeypatch.setattr(agent_context, "run_tool",
                        lambda *a, **k: (True, "钢琴课 还剩 10 节"))
    d = intent.build_draft({"text": "有几个班"}, MEMBERS, family_id="f1", principal=None)
    assert d["action"] == "reply"
    assert "家里 2 个班" in d["reply"]


def test_build_draft_passes_chat_history_to_model(monkeypatch):
    """§19：会话记忆真的进了模型（不是前端摆设）。"""
    from server import intent
    _env(monkeypatch)
    seen = {}

    def fake_envelope(t, m, family_id=None, history=None):
        seen["history"] = history
        return {"action": "reply", "reply": "改成周日记下了",
                "draft": {"name": "", "slots": [], "enrolledIds": []}}

    monkeypatch.setattr(intent, "call_llm_envelope", fake_envelope)
    d = intent.build_draft({"text": "改成周日",
                            "history": [{"role": "user", "text": "钢琴课每周六上午十点"},
                                        {"role": "assistant", "text": "好，周六10:00"}]},
                           MEMBERS, family_id="f1")
    assert d["action"] == "reply"
    assert any("钢琴课" in (h.get("text") or "") for h in seen["history"])
