# -*- coding: utf-8 -*-
"""2026-12-13「绵绵说的话格式不对」：兜底文案拼接不许出现「。，」双标点。

_daily_fact_line 返回带句号的事实句；_pick_fallback 曾直接拼「，」⇒「0 次卡。，今天也要加油呀」。
"""

from server import pet_persona


def test_fallback_prefix_no_double_punctuation():
    text = pet_persona._pick_fallback("daily", "今天已经打了 0 次卡。")
    assert "。，" not in text
    assert text.startswith("今天已经打了 0 次卡，")


def test_fallback_existing_comma_not_doubled():
    text = pet_persona._pick_fallback("daily", "今天已经打了 2 次卡，")
    assert "，，" not in text
    assert text.startswith("今天已经打了 2 次卡，")


def test_fallback_without_extra_unchanged():
    text = pet_persona._pick_fallback("pet", "")
    assert "，" not in text[:1]
    assert text in pet_persona.FALLBACK["pet"]
