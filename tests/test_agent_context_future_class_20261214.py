# -*- coding: utf-8 -*-
"""2026-12-14 线上：凌晨绵绵说「今晚的英语课没去」回归。

上下文把今天**所有没打卡**的课次无条件标成「未打卡」，
未来的课（还没到上课时间）被 LLM 照字面说成「没去」。
口径：上课时刻已过才算「未打卡」，未到点只能标「还没上课」。
"""
import datetime

from tests.conftest import *  # noqa

from server import agent_context, db, helpers


def _mk(fid, name, day, tm="20:00"):
    conn = db.connect()
    try:
        cur = conn.execute(
            "INSERT INTO classes (family_id, name, mode, total_sessions, price_cny, "
            "end_date, enrolled_student_ids) VALUES (?,?,?,?,?,?,'[]')",
            (str(fid), name, "sessions", 30, 100, None))
        cid = int(cur.lastrowid)
        conn.execute(
            "INSERT INTO class_sessions (class_id, family_id, plan_date, plan_time) "
            "VALUES (?,?,?,?)", (cid, str(fid), day, tm))
        conn.commit()
        return cid
    finally:
        conn.close()


def _attend(fid, sid, member_id):
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO session_attendees (session_id, family_id, member_id) "
            "VALUES (?,?,?)", (sid, str(fid), str(member_id)))
        conn.commit()
    finally:
        conn.close()


def _ctx(fid, members, at_hour):
    today = helpers.today()
    now = datetime.datetime(today.year, today.month, today.day, at_hour, 30)
    return agent_context.build_context(fid, members, now=now)


def test_future_class_not_labeled_unattended_before_start(make_family):
    fam = make_family(names=("棉棉",))
    today = helpers.today().isoformat()
    _mk(fam["family_id"], "英语课", today, "20:00")
    members = [{"id": fam["member_ids"][0], "name": "棉棉"}]
    early = _ctx(fam["family_id"], members, 1)
    assert "英语课" in early
    assert "还没上课" in early, early
    assert "未打卡" not in early, early          # LLM 不会再照字面说「没去」


def test_past_due_class_labeled_unattended(make_family):
    fam = make_family(names=("棉棉",))
    today = helpers.today().isoformat()
    _mk(fam["family_id"], "英语课", today, "20:00")
    members = [{"id": fam["member_ids"][0], "name": "棉棉"}]
    late = _ctx(fam["family_id"], members, 21)
    assert "未打卡" in late and "还没上课" not in late, late


def test_checked_in_class_still_labeled_done(make_family):
    fam = make_family(names=("棉棉",))
    today = helpers.today().isoformat()
    sid = _mk(fam["family_id"], "英语课", today, "20:00")
    _attend(fam["family_id"], sid, fam["member_ids"][0])
    members = [{"id": fam["member_ids"][0], "name": "棉棉"}]
    ctx = _ctx(fam["family_id"], members, 21)
    assert "已打卡" in ctx and "未打卡" not in ctx, ctx


def test_session_arrived_boundaries():
    today = helpers.today()
    now = datetime.datetime(today.year, today.month, today.day, 1, 30)
    f = agent_context._session_arrived
    assert f(today.isoformat(), "20:00", today, now) is False
    assert f(today.isoformat(), "01:00", today, now) is True
    assert f((today - datetime.timedelta(days=1)).isoformat(), "20:00", today, now) is True
    assert f((today + datetime.timedelta(days=1)).isoformat(), "20:00", today, now) is False


def test_both_say_prompts_guard_future_classes():
    """两条绵绵 prompt（招呼语 + 反馈语）都必须明确禁止把「还没上课」说成没去。"""
    from server import pet_persona, pet_say
    for prompt in (pet_say.SAY_PROMPT, pet_persona.PROMPT):
        assert "还没上课" in prompt
        assert "没去" in prompt


def test_agent_context_never_says_english_not_gone_before_class(make_family):
    """用户原话回归：凌晨问家庭上下文，不得出现英语口语课「没去/未打卡」。"""
    fam = make_family(names=("棉棉",))
    today = helpers.today()
    _mk(fam["family_id"], "英语口语课", today.isoformat(), "20:00")
    ctx = _ctx(fam["family_id"], [{"id": fam["member_ids"][0], "name": "棉棉"}], 1)
    assert "英语口语课" in ctx
    assert "还没上课" in ctx
    assert "没去" not in ctx and "未打卡" not in ctx
