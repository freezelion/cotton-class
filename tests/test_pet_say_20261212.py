# -*- coding: utf-8 -*-
"""棉棉招呼语（pet_say）：清洗、池子、pick、无模型时静默。"""
from server import pet_say


def test_clean_rejects_long_and_empty():
    assert pet_say._clean("点我一下说话") == "点我一下说话"
    assert pet_say._clean("  今天也加油呀！ ") == "今天也加油呀"
    assert pet_say._clean("这一条超过了十八个字的长度限制所以必须被丢掉不要入库") == ""
    assert pet_say._clean("") == ""
    assert pet_say._clean("「带引号的」") == "带引号的"


def test_pick_uses_pool_without_llm(db_env, monkeypatch):
    monkeypatch.setattr(pet_say, "_generate",
                        lambda f, m: ["点我一下说话", "今天也加油呀", "别忘打卡哦", "我在呢"])
    assert pet_say.refresh("f1", []) == 4
    seen = {pet_say.pick("f1") for _ in range(6)}
    assert seen and seen.issubset({"点我一下说话", "今天也加油呀", "别忘打卡哦", "我在呢"})
    # 用过的会加 hits，但池子不删（还能出）
    out = pet_say.ensure("f1", [])
    assert out["pool"] == 4


def test_empty_family_without_llm_is_silent(db_env, monkeypatch):
    monkeypatch.setattr(pet_say.intent, "_llm_config", lambda: (None, None, None))
    out = pet_say.ensure("f-none", [])
    assert out["text"] == ""
