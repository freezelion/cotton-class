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
    assert intent.ocr_image("aGVsbG8=") == {"text": "", "lines": []}


def test_photo_not_timetable_never_calls_draft_model(monkeypatch, llm_env):
    monkeypatch.setattr(intent, "ocr_image", lambda b: {
        "text": "张三 男 25岁", "lines": ["张三", "男 25岁"]})

    def _boom(*a, **kw):
        raise AssertionError("不是课表就不许调用建课模型")

    monkeypatch.setattr(intent, "call_llm", _boom)
    d = intent.build_draft({"image_base64": "AAAA"}, MEMBERS)
    assert d["source"] == "degraded"         # 旧版前端也造不出卡
    assert d["intent"] == "read_text"
    assert d["ocrText"] == "张三 男 25岁"
    assert d["ocrLines"] == ["张三", "男 25岁"]
    assert not d["name"] and not d["slots"]


def test_photo_unreadable_reports_no_text(monkeypatch, llm_env):
    monkeypatch.setattr(intent, "ocr_image", lambda b: {"text": "", "lines": []})
    d = intent.build_draft({"image_base64": "AAAA"}, MEMBERS)
    assert d["intent"] == "unreadable"
    assert "没有读到" in d["reason"]


def test_photo_timetable_uses_text_only_not_pixels(monkeypatch, llm_env):
    monkeypatch.setattr(intent, "ocr_image", lambda b: {
        "text": "钢琴课 每周六 10:00 90分钟", "lines": ["钢琴课 每周六 10:00 90分钟"]})
    seen = {}

    def _fake_call_llm(text, members, image_b64=None):
        seen["text"] = text
        seen["image_b64"] = image_b64
        return {"name": "钢琴课", "slots": [{"days": [6], "time": "10:00",
                                             "duration": 90}], "enrolledIds": []}

    monkeypatch.setattr(intent, "call_llm", _fake_call_llm)
    d = intent.build_draft({"image_base64": "AAAA"}, MEMBERS)
    assert d["name"] == "钢琴课"
    assert d["intent"] == "create_class"
    assert d["ocrText"] == "钢琴课 每周六 10:00 90分钟"
    assert "钢琴课" in seen["text"]
    assert seen["image_b64"] is None          # ★ 不再把图片直接喂给建课模型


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
