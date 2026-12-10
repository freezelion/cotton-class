"""中文数字解析回归（P6 语音链路实测暴露的洞）。

背景（2026-12-11 实测）：ASR 把中文语音转成「上午十点」「六十分钟」，
而旧正则只认阿拉伯数字 → 匹配不上 → 静默落到默认值 16:00 / 90 分钟，
用户以为系统听懂了，实际全错。**这类静默错值比报错更危险。**
"""
import pytest

from server.intent import _cn_to_int, _find_duration, _find_time


# ── 中文数字 → int ────────────────────────────────────────
@pytest.mark.parametrize("text,expect", [
    ("十", 10), ("十一", 11), ("二十", 20), ("二十三", 23), ("三十", 30),
    ("零", 0), ("三", 3), ("九", 9), ("两", 2),
])
def test_cn_to_int(text, expect):
    assert _cn_to_int(text) == expect


def test_cn_to_int_unsupported_returns_none():
    """超出支持范围（≥100 / 非数字）→ None，不猜。"""
    assert _cn_to_int("一百") is None
    assert _cn_to_int("") is None
    assert _cn_to_int("ABC") is None


# ── 时间 ──────────────────────────────────────────────────
def test_chinese_ten_oclock():
    """语音主场景：上午十点 → 10:00（修前静默变成 16:00）。"""
    assert _find_time("钢琴课每周六上午十点开始")[0] == "10:00"


@pytest.mark.parametrize("text,expect", [
    ("上午十点", "10:00"),
    ("下午三点", "15:00"),
    ("晚上七点", "19:00"),
    ("晚上七点半", "19:30"),
    ("中午十二点", "12:00"),
    ("上午十二点", "00:00"),
    ("十点十五分", "10:15"),
    ("十点三十分", "10:30"),
    ("两点", "02:00"),
    ("二十点", "20:00"),
])
def test_chinese_time_variants(text, expect):
    assert _find_time(text)[0] == expect


def test_arabic_still_works():
    """旧的阿拉伯数字行为不能被改坏。"""
    assert _find_time("钢琴 每周六 10:00 60分钟")[0] == "10:00"
    assert _find_time("下午3点")[0] == "15:00"
    assert _find_time("晚上8点半")[0] == "20:30"
    assert _find_time("3:30 pm")[0] == "15:30"


# ── 时长 ──────────────────────────────────────────────────
@pytest.mark.parametrize("text,expect", [
    ("六十分钟", 60),
    ("九十分钟", 90),
    ("半小时", None),       # 「半小时」不是「X小时」，不解析（避免误吞）
    ("两个小时", 120),
    ("四十五分钟", 45),
])
def test_chinese_duration(text, expect):
    got = _find_duration(text)
    if expect is None:
        assert got is None
    else:
        assert got[0] == expect


def test_arabic_duration_still_works():
    assert _find_duration("60分钟")[0] == 60
    assert _find_duration("1.5小时")[0] == 90
    assert _find_duration("2h")[0] == 120


# ── 端到端（复现线上那次真实语音的原文）──────────────────
def test_full_voice_utterance():
    """实测原文：'钢琴课每周六上午十点开始，持续六十分钟。'

    修前 → time=16:00 duration=90（默认值，用户以为听懂了）
    修后 → time=10:00 duration=60
    """
    text = "钢琴课每周六上午十点开始，持续六十分钟。"
    assert _find_time(text)[0] == "10:00"
    assert _find_duration(text)[0] == 60
