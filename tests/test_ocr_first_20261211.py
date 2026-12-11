# -*- coding: utf-8 -*-
"""§14B 回归：图片先 OCR 再判意图。

不真打网络、不碰数据库：OCR 与建课模型都 monkeypatch 掉，只验编排与口径。
"""
import pytest

from server import intent


MEMBERS = [{"id": "m1", "name": "小棉"}, {"id": "m2", "name": "小虎"}]


@pytest.fixture
def llm_env(monkeypatch):
    """§14：OCR 只在配了模型时走；这里给一个不会真联网的假配置。"""
    monkeypatch.setenv("COTTON_LLM_URL", "https://llm.example.invalid/v1")
    monkeypatch.setenv("COTTON_LLM_MODEL", "fake-model")
    monkeypatch.delenv("COTTON_LLM_KEY", raising=False)


def test_classify_person_photo_text_is_read_text():
    v = intent.classify_ocr_intent("张三 男 25岁 北京市朝阳区")
    assert v["intent"] == "read_text"
    assert "缺少" in v["reason"]


def test_classify_needs_all_three_signals():
    # 只有课程 + 周期，没有时间/时长 → 仍不建课（fail-closed）
    v = intent.classify_ocr_intent("钢琴课 每周六")
    assert v["intent"] == "read_text"
    assert "时间/时长线索" in v["reason"]


def test_classify_real_timetable_is_create_class():
    for text in (
        "钢琴课 每周六 10:00 90分钟",
        "创意美术班 每周日 下午三点 两小时",
        "奥数培训 周二四 19:30 一节",
    ):
        assert intent.classify_ocr_intent(text)["intent"] == "create_class", text


def test_ocr_image_unconfigured_makes_no_network(monkeypatch):
    monkeypatch.delenv("COTTON_LLM_URL", raising=False)
    monkeypatch.delenv("COTTON_LLM_MODEL", raising=False)

    def _boom(*a, **kw):
        raise AssertionError("没配模型时不允许发网络")

    monkeypatch.setattr(intent.urllib.request, "urlopen", _boom)
    out = intent.ocr_image("aGVsbG8=")
    assert out["text"] == "" and out["lines"] == []
    assert out["error"] == "unconfigured"     # 失败原因随结果一起返回（统一形状）


def test_photo_not_timetable_llm_says_reply(monkeypatch, llm_env):
    """照片不是课表 ⇒ LLM 判 reply ⇒ 只回话、不出卡（§15 LLM 优先）。"""
    monkeypatch.setattr(intent, "ocr_image", lambda b: {
        "text": "张三 男 25岁", "lines": ["张三", "男 25岁"]})
    seen = {}

    def fake_envelope(text, members, family_id=None, history=None):
        seen["text"] = text
        return {"action": "reply", "reply": "这是一张人物照片，我没建课。",
                "draft": {"name": "", "slots": [], "enrolledIds": [],
                          "confidence": 0.9, "warnings": []}}

    monkeypatch.setattr(intent, "call_llm_envelope", fake_envelope)
    d = intent.build_draft({"image_base64": "AAAA"}, MEMBERS)
    assert d["action"] == "reply"
    assert "没建课" in d["reply"]
    assert not d["name"] and not d["slots"]
    assert "张三 男 25岁" in seen["text"]        # LLM 拿到的是 OCR 原文
    assert d["ocrText"] == "张三 男 25岁"


def test_photo_unreadable_reports_no_text(monkeypatch, llm_env):
    """读不到字 ⇒ 直接回话（连 LLM 都不用调），不建课。"""
    monkeypatch.setattr(intent, "ocr_image", lambda b: {"text": "", "lines": []})

    def _boom(*a, **kw):
        raise AssertionError("读不到字就不该再调 LLM")

    monkeypatch.setattr(intent, "call_llm_envelope", _boom)
    d = intent.build_draft({"image_base64": "AAAA"}, MEMBERS)
    assert d["action"] == "reply"
    assert "没读到" in d["reply"]
    assert not d["name"] and not d["slots"]


def test_photo_timetable_uses_text_only_not_pixels(monkeypatch, llm_env):
    """课表照片 ⇒ OCR 文字（**不是像素**）进 LLM ⇒ create_class 草案。"""
    monkeypatch.setattr(intent, "ocr_image", lambda b: {
        "text": "钢琴课 每周六 10:00 90分钟", "lines": ["钢琴课 每周六 10:00 90分钟"]})
    seen = {}

    def fake_envelope(text, members, family_id=None, history=None):
        seen["text"] = text
        return {"action": "create_class", "reply": "", "draft": {
            "name": "钢琴课", "institution": "", "mode": "sessions",
            "total_sessions": None, "price_cny": None, "enrolledIds": [],
            "slots": [{"days": [5], "time": "10:00", "duration": 90,
                       "defaultAttendeeIds": []}],
            "confidence": 0.9, "warnings": []}}

    monkeypatch.setattr(intent, "call_llm_envelope", fake_envelope)
    d = intent.build_draft({"image_base64": "AAAA"}, MEMBERS)
    assert d["name"] == "钢琴课"
    assert d["action"] == "create_class"
    assert d["ocrText"] == "钢琴课 每周六 10:00 90分钟"
    assert "钢琴课" in seen["text"]
    assert "data:image" not in seen["text"]     # ★ 只传文字，不传像素


def test_text_only_path_is_unchanged(monkeypatch):
    """没有图片时不新增 OCR 字段、不改变原有规则路径。"""
    d = intent.build_draft({"text": "篮球 每周二四 19:30 90分钟 小棉和小虎"}, MEMBERS)
    assert d["name"] == "篮球"
    assert "ocrText" not in d
    assert "intent" not in d


# ── 星期坐标系纠偏（模型按 JS 习惯给 0=周日）────────────────
def test_days_corrected_from_source_text():
    d = intent.empty_draft()
    d["slots"] = [{"days": [6], "time": "10:00", "duration": 90}]
    intent._fix_days_from_source(d, "钢琴课 每周六 10:00")
    assert d["slots"][0]["days"] == [5]          # 5 = 周六（0=周一）
    assert any("校正" in w for w in d.get("warnings") or [])


def test_days_not_touched_when_source_has_no_weekday():
    d = intent.empty_draft()
    d["slots"] = [{"days": [6], "time": "10:00", "duration": 90}]
    intent._fix_days_from_source(d, "钢琴课 10:00")
    assert d["slots"][0]["days"] == [6]          # 原文没提星期 ⇒ 不动


def test_days_corrected_for_multiple_weekdays():
    d = intent.empty_draft()
    d["slots"] = [{"days": [1, 3], "time": "19:30", "duration": 90}]
    intent._fix_days_from_source(d, "奥数班 每周二四 19:30")
    assert d["slots"][0]["days"] == [1, 3]        # 二=1 四=3（本来就是对的，不动）
