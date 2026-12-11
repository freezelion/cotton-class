# -*- coding: utf-8 -*-
"""规则层收紧：不再给任意句子编班名（2026-12-12）。

线上实测到的三个问题：
  · 「今天天气不错」→ 班名「气不错」+ 课次「周日 16:00 90分钟」（点「就这样」就写脏数据）
  · 「帮我看看小棉下周的课」→ 班名「看看」
  · 「今天」里的「天」被当成「周日」（天=周日的同义词）
"""
from server import intent


MEMBERS = [{"id": "m1", "name": "小棉"}, {"id": "m2", "name": "小虎"}]


def test_today_is_not_a_weekday():
    days, _ = intent._find_days("今天天气不错")
    assert days == [], days


def test_tomorrow_yesterday_are_not_weekdays():
    for text in ("明天上午十点", "昨天晚上八点", "后天要上课"):
        days, _ = intent._find_days(text)
        assert days == [], (text, days)


def test_real_weekday_still_parsed():
    assert intent._find_days("每周六上午十点")[0] == [5]
    assert intent._find_days("每周天上午十点")[0] == [6]
    assert intent._find_days("每周二四晚上七点")[0] == [1, 3]


def test_chat_sentence_yields_no_rule_draft():
    """闲聊句不得造出班名。"""
    for text in ("今天天气不错", "帮我看看小棉下周的课", "挺好的"):
        assert intent.parse_rule(text, MEMBERS) is None, text


def test_real_class_still_parsed():
    d = intent.parse_rule("钢琴课每周六上午十点，90分钟", MEMBERS)
    assert d is not None
    assert d["name"] == "钢琴课"
    assert d["slots"][0]["days"] == [5]
    assert d["slots"][0]["time"] == "10:00"
    assert d["slots"][0]["duration"] == 90


def test_name_without_schedule_is_not_a_draft():
    """只有名字、没有课次线索 → 不出空壳卡（交给模型）。"""
    assert intent.parse_rule("钢琴课", MEMBERS) is None


def test_quoted_name_is_accepted_even_without_class_word():
    """用户自己用引号指定的名字 ⇒ 算数（用户明确指定，不拦）。"""
    d = intent.parse_rule("「速算」每周二上午十点", MEMBERS)
    assert d is not None
    assert d["name"] == "速算"


def test_build_draft_chat_goes_to_model_not_rule(monkeypatch):
    """★ §15：规则不命中 ⇒ 走模型（LLM 是唯一语义裁判），不是假课卡。"""
    called = {}

    def _fake_envelope(text, members, family_id=None, history=None):
        called["text"] = text
        return {"action": "reply", "reply": "今天天气不错。",
                "draft": {"name": "", "slots": [], "enrolledIds": [],
                          "confidence": 0.9, "warnings": []}}

    monkeypatch.setattr(intent, "call_llm_envelope", _fake_envelope)
    d = intent.build_draft({"text": "今天天气不错"}, MEMBERS)
    assert called, "应落到模型"
    assert d["action"] == "reply"
    assert not d["name"]
    assert not d["slots"]
