"""U1 · 意图草案模块单测（server/intent.py）。

覆盖：规则解析、12 小时制、不限次/总节数、成员名匹配不到留空+warning、
模型未配/超时/坏 JSON 静默降级、伪造 member_id 剔除、脏输入不崩。
**全程不打真网络、不碰数据库**（build_draft 是纯函数）。
"""
import json

import pytest

from server import intent

DRAFT_KEYS = {
    "name", "institution", "mode", "total_sessions", "price_cny",
    "enrolledIds", "slots", "confidence", "source", "warnings",
}
MEMBERS = [
    {"id": "m-xiaomian", "name": "小棉"},
    {"id": "m-xiaohu", "name": "小虎"},
]


def _no_llm_env(monkeypatch):
    monkeypatch.delenv("COTTON_LLM_URL", raising=False)
    monkeypatch.delenv("COTTON_LLM_MODEL", raising=False)
    monkeypatch.delenv("COTTON_LLM_KEY", raising=False)


def _with_llm_env(monkeypatch):
    monkeypatch.setenv("COTTON_LLM_URL", "https://llm.example.invalid/v1")
    monkeypatch.setenv("COTTON_LLM_MODEL", "fake-model")
    monkeypatch.delenv("COTTON_LLM_KEY", raising=False)


class _FakeResponse:
    """够用的 urllib 响应桩：status / read / close / getcode。"""

    def __init__(self, body, status=200):
        self.status = status
        self._body = body if isinstance(body, bytes) else str(body).encode("utf-8")
        self.closed = False

    def read(self):
        return self._body

    def close(self):
        self.closed = True

    def getcode(self):
        return self.status


def _llm_response(content):
    return _FakeResponse(json.dumps({
        "choices": [{"message": {"content": content}}],
    }))


# ── L0 规则解析 ────────────────────────────────────────────
def test_parse_rule_full_sentence():
    """「篮球 每周二四 19:30 90分钟 小棉和小虎」四槽全中。"""
    draft = intent.parse_rule("篮球 每周二四 19:30 90分钟 小棉和小虎", MEMBERS)
    assert draft is not None
    assert draft["name"] == "篮球"
    assert draft["source"] == "rule"
    assert draft["confidence"] >= 0.9
    slot = draft["slots"][0]
    assert slot["days"] == [1, 3]           # 周二=1、周四=3
    assert slot["time"] == "19:30"
    assert slot["duration"] == 90
    assert draft["enrolledIds"] == ["m-xiaomian", "m-xiaohu"]
    assert slot["defaultAttendeeIds"] == ["m-xiaomian", "m-xiaohu"]


def test_parse_rule_name_after_schedule():
    """班名出现在句中也能拿到；「两个孩子」不当成员也不当班名。"""
    draft = intent.parse_rule("每周二四 19:30 篮球 90分钟 两个孩子", MEMBERS)
    assert draft is not None
    assert draft["name"] == "篮球"
    assert draft["slots"][0]["days"] == [1, 3]
    assert draft["slots"][0]["time"] == "19:30"
    assert draft["slots"][0]["duration"] == 90
    assert draft["enrolledIds"] == []       # 没点名，不瞎猜成员


def test_parse_rule_12h_pm_and_weekdays():
    """7:30pm → 19:30；周一三五 → [0,2,4]；小时钟 1.5小时 → 90。"""
    draft = intent.parse_rule("英语阅读 7:30pm 每周一三五 1.5小时", MEMBERS)
    assert draft["slots"][0]["time"] == "19:30"
    assert draft["slots"][0]["days"] == [0, 2, 4]
    assert draft["slots"][0]["duration"] == 90
    assert draft["name"] == "英语阅读"


def test_parse_rule_chinese_evening_time():
    """晚上7点半 → 19:30；单日「周六」→ [5]。"""
    draft = intent.parse_rule("创意美术 晚上7点半 周六 90分钟", MEMBERS)
    assert draft["slots"][0]["time"] == "19:30"
    assert draft["slots"][0]["days"] == [5]
    assert draft["name"] == "创意美术"


def test_parse_rule_unlimited_and_total_sessions():
    """「不限次」「按次」→ unlimited；「30节」→ total_sessions=30。"""
    unlimited = intent.parse_rule("钢琴 不限次 每周日", MEMBERS)
    assert unlimited["mode"] == "unlimited"
    assert unlimited["total_sessions"] is None

    by_times = intent.parse_rule("钢琴 按次收费 每周日", MEMBERS)
    assert by_times["mode"] == "unlimited"

    counted = intent.parse_rule("钢琴 30节 每周日", MEMBERS)
    assert counted["mode"] == "sessions"
    assert counted["total_sessions"] == 30


def test_parse_rule_unknown_member_warns_and_leaves_blank():
    """句子里的「小燕」不在成员表里 → 不编造 id，warnings 说明。"""
    draft = intent.parse_rule("篮球 每周二四 19:30 小燕", [MEMBERS[0]])
    assert draft["enrolledIds"] == []
    assert draft["slots"][0]["defaultAttendeeIds"] == []
    assert any("小燕" in w for w in draft["warnings"])


def test_parse_rule_without_name_returns_none():
    """解析不出班级名就返回 None，让上层降级。"""
    assert intent.parse_rule("每周二四 19:30 90分钟", MEMBERS) is None
    assert intent.parse_rule("", MEMBERS) is None
    assert intent.parse_rule(None, MEMBERS) is None


# ── build_draft 编排 / 静默降级 ────────────────────────────
def test_build_draft_prefers_rule_and_skips_llm(monkeypatch):
    """规则置信度 ≥0.7 时直接用，绝不调模型（省 token）。"""
    def _should_not_call(*args, **kwargs):
        raise AssertionError("规则已命中，不应调用模型")

    monkeypatch.setattr(intent, "call_llm", _should_not_call)
    draft = intent.build_draft(
        {"text": "篮球 每周二四 19:30 90分钟"}, MEMBERS)
    assert draft["source"] == "rule"
    assert draft["name"] == "篮球"


def test_build_draft_model_unconfigured_no_network(monkeypatch):
    """模型未配 → degraded，且**一次网络请求都不发**。"""
    _no_llm_env(monkeypatch)
    called = []

    def _fake_urlopen(*args, **kwargs):
        called.append((args, kwargs))
        return _FakeResponse("{}")

    monkeypatch.setattr(intent.urllib.request, "urlopen", _fake_urlopen)
    draft = intent.build_draft({"text": "随便说点什么"}, MEMBERS)
    assert draft["source"] == "degraded"
    assert called == []


def test_build_draft_timeout_degraded_without_raising(monkeypatch):
    """模型超时 → degraded，不把 TimeoutError 抛给上层。"""
    _with_llm_env(monkeypatch)

    def _timeout(*args, **kwargs):
        assert kwargs.get("timeout") == intent.LLM_TIMEOUT == 1.5
        raise TimeoutError("model timeout")

    monkeypatch.setattr(intent.urllib.request, "urlopen", _timeout)
    draft = intent.build_draft({"text": "随便说点什么"}, MEMBERS)
    assert draft["source"] == "degraded"


def test_build_draft_bad_json_degraded(monkeypatch):
    """模型返回坏 JSON → degraded，不抛异常。"""
    _with_llm_env(monkeypatch)
    monkeypatch.setattr(
        intent.urllib.request, "urlopen",
        lambda *a, **k: _FakeResponse(b"{not json"))
    draft = intent.build_draft({"text": "随便说点什么"}, MEMBERS)
    assert draft["source"] == "degraded"


def test_build_draft_llm_fake_member_id_stripped(monkeypatch):
    """模型编造的 member_id 在 enrolledIds 和 slot 里都要被剔除。"""
    _with_llm_env(monkeypatch)
    # ★ §15：模型返回**信封**（action/reply + draft 字段）
    fake_draft = {
        "action": "create_class",
        "reply": "",
        "draft": {
            "name": "篮球课",
            "institution": "",
            "mode": "sessions",
            "total_sessions": 30,
            "price_cny": 2000,
            "enrolledIds": ["m-xiaomian", "FAKE-ID"],
            "slots": [{
                "days": [1, 3], "time": "19:30", "duration": 90,
                "defaultAttendeeIds": ["m-xiaomian", "FAKE-ID"],
            }],
            "confidence": 0.9,
            "warnings": [],
        },
    }
    monkeypatch.setattr(
        intent.urllib.request, "urlopen",
        lambda *a, **k: _llm_response(json.dumps(fake_draft, ensure_ascii=False)))

    # 文字没有排课槽位（规则置信度 0.5 < 0.7）→ 走模型
    draft = intent.build_draft({"text": "随便说点什么"}, MEMBERS)
    assert draft["source"] == "llm"
    assert draft["enrolledIds"] == ["m-xiaomian"]
    assert draft["slots"][0]["defaultAttendeeIds"] == ["m-xiaomian"]
    assert any("FAKE-ID" in w for w in draft["warnings"])


def test_call_llm_unconfigured_returns_none(monkeypatch):
    """直接调 call_llm：缺 COTTON_LLM_URL/MODEL 任一都返回 None。"""
    _no_llm_env(monkeypatch)
    assert intent.call_llm("篮球", MEMBERS, None) is None
    monkeypatch.setenv("COTTON_LLM_URL", "https://llm.example.invalid/v1")
    assert intent.call_llm("篮球", MEMBERS, None) is None   # 缺 MODEL 仍不发请求
    monkeypatch.delenv("COTTON_LLM_URL")
    monkeypatch.setenv("COTTON_LLM_MODEL", "fake-model")
    assert intent.call_llm("篮球", MEMBERS, None) is None   # 缺 URL 仍不发请求


def test_build_draft_garbage_input_never_crashes(monkeypatch):
    """None / 非 dict / 非字符串字段 / 图片但没模型 → 都不崩，返回 degraded。"""
    _no_llm_env(monkeypatch)
    for body in (None, "garbage", 123, {}, {"text": None},
                 {"text": object()}, {"image_base64": "AAAA"}):
        draft = intent.build_draft(body, MEMBERS)
        assert set(draft.keys()) == DRAFT_KEYS


def test_degraded_shape_has_all_draft_fields():
    """degraded 草案字段齐全，前端可直接当空表单用。"""
    draft = intent.degraded_draft()
    assert draft["name"] == ""
    assert draft["source"] == "degraded"
    assert draft["slots"] == []
    assert draft["enrolledIds"] == []
    assert set(draft.keys()) == DRAFT_KEYS
