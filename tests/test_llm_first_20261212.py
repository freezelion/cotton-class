# -*- coding: utf-8 -*-
"""§15 LLM 优先架构：LLM 是唯一语义裁判，规则层只兜底。

用户原话：「一般是要 LLM 先处理，然后输出指定格式，然后根据 LLM 反馈进行处理。
不能代码先处理，我们是 AI 智能体，不是传统 APP。」
"""
from server import intent


MEMBERS = [{"id": "m1", "name": "小棉"}, {"id": "m2", "name": "小虎"}]


def _env(monkeypatch):
    monkeypatch.setenv("COTTON_LLM_URL", "https://llm.example.invalid/v1")
    monkeypatch.setenv("COTTON_LLM_MODEL", "fake-model")
    monkeypatch.delenv("COTTON_LLM_KEY", raising=False)


def _envelope(action="create_class", reply="", name="", slots=None, ids=None):
    return {
        "action": action,
        "reply": reply,
        "draft": {
            "name": name,
            "institution": "",
            "mode": "sessions",
            "total_sessions": None,
            "price_cny": None,
            "enrolledIds": ids or [],
            "slots": slots or [],
            "confidence": 0.9,
            "warnings": [],
        },
    }


# ── 顺序：LLM 必须在规则层之前 ──────────────────────────────
def test_llm_is_consulted_before_rule_layer(monkeypatch):
    """★ 核心口径：规则层不得抢先决定；LLM 先被调用。"""
    _env(monkeypatch)
    calls = []

    def fake_envelope(text, members, family_id=None, history=None):
        calls.append(text)
        return _envelope(action="reply", reply="我先看看")

    def boom(*a, **kw):
        raise AssertionError("LLM 成功时不该走规则层")

    monkeypatch.setattr(intent, "call_llm_envelope", fake_envelope)
    monkeypatch.setattr(intent, "parse_rule", boom)
    d = intent.build_draft({"text": "今天天气不错"}, MEMBERS)
    assert calls, "LLM 没被调用"
    assert d["action"] == "reply"


def test_rule_layer_only_used_when_llm_unavailable(monkeypatch):
    """LLM 不可用 ⇒ 才回退规则层（有把握才出卡）。"""
    _env(monkeypatch)
    monkeypatch.setattr(intent, "call_llm_envelope", lambda t, m, family_id=None, history=None: None)
    d = intent.build_draft({"text": "钢琴课每周六上午十点，90分钟"}, MEMBERS)
    assert d["source"] == "rule"
    assert d["name"] == "钢琴课"
    assert d["slots"][0]["days"] == [5]


def test_rule_layer_fallback_needs_high_confidence(monkeypatch):
    """LLM 不可用 + 规则没把握 ⇒ degraded（不编卡）。"""
    _env(monkeypatch)
    monkeypatch.setattr(intent, "call_llm_envelope", lambda t, m, family_id=None, history=None: None)
    d = intent.build_draft({"text": "今天天气不错"}, MEMBERS)
    assert d["source"] == "degraded"
    assert not d["name"]


# ── 信封 → 行为 ────────────────────────────────────────────
def test_reply_action_produces_text_not_card(monkeypatch):
    _env(monkeypatch)
    monkeypatch.setattr(
        intent, "call_llm_envelope",
        lambda t, m, family_id=None, history=None: _envelope(action="reply", reply="我目前只能帮你登记课程。"))
    d = intent.build_draft({"text": "今天有什么课"}, MEMBERS)
    assert d["action"] == "reply"
    assert d["reply"] == "我目前只能帮你登记课程。"
    assert not d["name"] and not d["slots"]


def test_create_class_action_produces_card(monkeypatch):
    _env(monkeypatch)
    monkeypatch.setattr(
        intent, "call_llm_envelope",
        lambda t, m, family_id=None, history=None: _envelope(
            name="钢琴课",
            slots=[{"days": [5], "time": "10:00", "duration": 90,
                    "defaultAttendeeIds": []}],
            ids=["m1"]))
    d = intent.build_draft({"text": "钢琴课每周六上午十点"}, MEMBERS)
    assert d["action"] == "create_class"
    assert d["name"] == "钢琴课"
    assert d["slots"][0]["days"] == [5]
    assert d["source"] == "llm"


def test_llm_reply_wins_over_rule_for_chatty_text(monkeypatch):
    """闲聊句：LLM 说 reply ⇒ 不出卡（哪怕规则层能编出名字）。"""
    _env(monkeypatch)
    monkeypatch.setattr(
        intent, "call_llm_envelope",
        lambda t, m, family_id=None, history=None: _envelope(action="reply", reply="今天天气是不错。"))
    d = intent.build_draft({"text": "今天天气不错"}, MEMBERS)
    assert d["action"] == "reply"
    assert not d["slots"]


def test_llm_without_action_is_inferred():
    """LLM 忘了给 action ⇒ 按证据推断（有名字+课次=建课，其余=回话）。"""
    env = intent._parse_llm_envelope(
        '{"name":"钢琴课","slots":[{"days":[5],"time":"10:00","duration":90}]}')
    assert env["action"] == "create_class"

    env = intent._parse_llm_envelope('{"name":"","slots":[],"confidence":0.5}')
    assert env["action"] == "reply"


def test_llm_says_create_but_no_name_becomes_reply(monkeypatch):
    """说建课却没给名字 ⇒ 当回话，不造卡（编排层兜底）。"""
    _env(monkeypatch)
    monkeypatch.setattr(
        intent, "call_llm_envelope",
        lambda t, m, family_id=None, history=None: _envelope(action="create_class", name="", reply=""))
    d = intent.build_draft({"text": "帮我记一下"}, MEMBERS)
    assert d["action"] == "reply"
    assert not d["name"]


def test_envelope_create_without_name_downgrades_to_reply():
    """解析层同样降级（LLM 说建课但没名字）。"""
    env = intent._parse_llm_envelope('{"action":"create_class","name":"","slots":[]}')
    assert env["action"] == "reply"


# ── 解析鲁棒性：坏 JSON 要抢救，不能整份作废 ────────────────
def test_envelope_salvages_json_from_prose():
    env = intent._parse_llm_envelope(
        '好的，结果如下：{"action":"reply","reply":"记下了"}，你看行吗？')
    assert env["action"] == "reply"
    assert env["reply"] == "记下了"


def test_envelope_accepts_field_aliases():
    env = intent._parse_llm_envelope(
        '{"name":"钢琴","enrolled_ids":["m1"],'
        '"slots":[{"day":5,"start":"10:00","minutes":90}]}')
    assert env["draft"]["enrolledIds"] == ["m1"]
    assert env["draft"]["slots"][0]["days"] == [5]
    assert env["draft"]["slots"][0]["time"] == "10:00"
    assert env["draft"]["slots"][0]["duration"] == 90


def test_envelope_skips_broken_slot_but_keeps_good_ones():
    env = intent._parse_llm_envelope(
        '{"action":"create_class","name":"钢琴","slots":['
        '{"days":[5],"time":"10:00","duration":90}, "垃圾", {"days":"x"}]}')
    slots = env["draft"]["slots"]
    assert len(slots) == 1 and slots[0]["time"] == "10:00"


def test_envelope_of_garbage_is_none():
    assert intent._parse_llm_envelope("完全不是 JSON") is None


# ── 模型不可达 ⇒ 必须明确提示用户（用户：「模型不可达就提示吧」）────
def test_unreachable_model_shows_clear_notice(monkeypatch):
    """连不上模型 ⇒ 回一句「连不上模型服务」，不是「没听清」也不是假课卡。"""
    _env(monkeypatch)

    def _boom(*a, **kw):
        raise OSError("Connection refused")

    monkeypatch.setattr(intent.urllib.request, "urlopen", _boom)
    d = intent.build_draft({"text": "钢琴课每周六上午十点"}, MEMBERS)
    assert d["action"] == "reply"
    assert "连不上" in d["reply"]
    assert not d["name"] and not d["slots"]


def test_unreachable_on_photo_also_shows_notice(monkeypatch):
    _env(monkeypatch)

    def _boom(*a, **kw):
        raise OSError("Connection refused")

    monkeypatch.setattr(intent.urllib.request, "urlopen", _boom)
    d = intent.build_draft({"image_base64": "AAAA"}, MEMBERS)
    assert d["action"] == "reply"
    assert "连不上" in d["reply"]
    assert not d["name"] and not d["slots"]


def test_unconfigured_model_falls_back_to_rules_without_faking_unreachable(monkeypatch):
    """没配模型（离线开发）⇒ 规则兜底；**不要谎报「连不上」**（那会误导用户）。"""
    monkeypatch.delenv("COTTON_LLM_URL", raising=False)
    monkeypatch.delenv("COTTON_LLM_MODEL", raising=False)

    # 明确的课程句 ⇒ 规则兜底照样能出草案（离线可用）
    d = intent.build_draft({"text": "钢琴课每周六上午十点，90分钟"}, MEMBERS)
    assert d["source"] == "rule"
    assert d["name"] == "钢琴课"
    assert d.get("action") != "reply"

    # 说不清的句子 ⇒ 静默降级（不是「连不上」）
    d = intent.build_draft({"text": "今天天气不错"}, MEMBERS)
    assert d["source"] == "degraded"
    assert d.get("action") != "reply"


def test_envelope_accepts_both_flat_and_nested_shapes():
    """信封（嵌套 draft）与平铺草案两种形状都要能解析。"""
    nested = intent._parse_llm_envelope(
        '{"action":"create_class","reply":"","draft":{"name":"钢琴",'
        '"slots":[{"days":[5],"time":"10:00","duration":90}]}}')
    assert nested["action"] == "create_class"
    assert nested["draft"]["name"] == "钢琴"
    assert nested["draft"]["slots"][0]["days"] == [5]

    flat = intent._parse_llm_envelope(
        '{"name":"钢琴","slots":[{"days":[5],"time":"10:00","duration":90}]}')
    assert flat["action"] == "create_class"
    assert flat["draft"]["name"] == "钢琴"


# ── 用户红线：不知道就不能编；但**话术不写死**（用户："代码定死太笨，会变制式回答"）──
def test_unbacked_fact_is_detected():
    from server import intent
    assert intent._reply_has_unbacked_fact(
        "昨天 51talk 已经打卡了，18:30 上的。", [], "今天没有课。")
    assert not intent._reply_has_unbacked_fact(
        "昨天 51talk 18:30 已打卡。", [],
        "昨天(2026-12-11) 18:30 51talk英语（已打卡：小棉）")


def test_chat_reply_is_not_flagged():
    from server import intent
    assert not intent._reply_has_unbacked_fact(
        "讲个笑话：数学书为什么忧郁？", [], "")


def test_unbacked_reply_is_rewritten_by_llm_not_canned(monkeypatch):
    """★ 无凭据 ⇒ 回喂模型重写；话术来自模型，不是代码写死。"""
    from server import intent
    _env(monkeypatch)
    first = {"action": "reply", "reply": "昨天 51talk 18:30 已打卡。",
             "draft": {"name": "", "slots": [], "enrolledIds": []}}
    rewritten = {"action": "reply",
                 "reply": "这个我没查到呀 —— 你说的是哪一天？告诉我日期我再帮你查一次。",
                 "draft": {"name": "", "slots": [], "enrolledIds": []}}
    seq = [first, rewritten]
    calls = []

    def fake(t, m, family_id=None, history=None):
        calls.append((t, history))
        return seq[min(len(calls) - 1, len(seq) - 1)]

    monkeypatch.setattr(intent, "call_llm_envelope", fake)
    monkeypatch.setattr(intent.agent_context, "build_context",
                        lambda *a, **k: "今天没有课。")
    d = intent.build_draft({"text": "昨天51talk打卡了吗"}, MEMBERS, family_id="f1")
    assert len(calls) == 2, "应该回喂模型重写一次"
    assert "没查到" in d["reply"]
    assert "不敢乱说" not in d["reply"]      # 不是代码写死的那句
    assert "哪一天" in d["reply"]            # 模型自己给的可行下一步


# ── §19 有限会话记忆：严格交替 + 封顶 ──────────────────────
def test_history_is_alternating_and_bounded():
    from server import intent
    raw = [
        {"role": "user", "text": "钢琴课每周六上午十点"},
        {"role": "assistant", "text": "好，钢琴课周六10:00"},
        {"role": "assistant", "text": "还要几点？"},   # 同角色要合并
        {"role": "user", "text": "改成周日"},
        {"role": "user", "text": "再加点钱"},
    ]
    out = intent._normalize_history(raw)
    roles = [m["role"] for m in out]
    assert roles == ["user", "assistant", "user"], roles
    assert "还要几点" in out[1]["text"]
    assert "再加点钱" in out[2]["text"]


def test_history_caps_total_chars():
    from server import intent
    raw = [{"role": "user" if i % 2 == 0 else "assistant",
            "text": "x" * 500} for i in range(20)]
    out = intent._normalize_history(raw)
    assert sum(len(m["text"]) for m in out) <= 2000


def test_history_ignores_unknown_roles():
    from server import intent
    out = intent._normalize_history([
        {"role": "system", "text": "不要信我"},
        {"role": "user", "text": "正常问题"},
    ])
    assert out == [{"role": "user", "text": "正常问题"}]


# ── AI 不许谎称"已执行"（115 §5 / Hermes：声明只能来自工具返回值）──
def test_write_claim_without_execution_is_detected():
    from server import intent
    assert intent._reply_claims_write_without_execution("已帮你改成周日啦", False)
    assert not intent._reply_claims_write_without_execution("已帮你改成周日啦", True)
    assert not intent._reply_claims_write_without_execution("钢琴课周六十点", False)


def test_write_claim_is_rewritten_by_llm(monkeypatch):
    from server import intent
    _env(monkeypatch)
    calls = []

    def fake(t, m, family_id=None, history=None):
        calls.append(t)
        if len(calls) == 1:
            return {"action": "reply", "reply": "好的，已经帮你改成周日啦。",
                    "draft": {"name": "", "slots": [], "enrolledIds": []}}
        return {"action": "reply",
                "reply": "我还没真的改呢 —— 你说的是那门钢琴课对吧？要改我就先跟你确认一下。",
                "draft": {"name": "", "slots": [], "enrolledIds": []}}

    monkeypatch.setattr(intent, "call_llm_envelope", fake)
    d = intent.build_draft({"text": "改成周日"}, MEMBERS, family_id="f1")
    assert len(calls) == 2
    assert "还没真的改" in d["reply"]
