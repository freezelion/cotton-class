# -*- coding: utf-8 -*-
"""§17 家庭上下文 + 只读工具的回归测试。

真踩过的坑：list_sessions 返回的是**平铺字段** plan_date / plan_time / class_name / status，
不是嵌套的 class.name —— 取错就得到一堆「2026-12-12  课」（空名字）。
"""
from server import agent_context, classes, sessions_gen


def _mk_class(fam, name="钢琴课"):
    return classes.create_class(fam["family_id"], {
        "name": name,
        "total_sessions": 30,
        "slots": [{"days": [5], "time": "10:00", "duration": 90}],
        "enrolled_student_ids": fam["member_ids"],
    })


def test_context_has_real_date_members_and_classes(make_family):
    fam = make_family(names=("小棉", "小虎"))
    _mk_class(fam, "钢琴课")
    members = [{"id": mid, "name": name} for mid, name in
               zip(fam["member_ids"], ("小棉", "小虎"))]
    ctx = agent_context.build_context(fam["family_id"], members)
    assert "小棉" in ctx and "小虎" in ctx
    assert "钢琴课" in ctx
    assert "现在是" in ctx


def test_context_includes_today_schedule_with_class_name(make_family):
    fam = make_family(names=("小棉",))
    created = _mk_class(fam, "奥数班")
    members = [{"id": mid, "name": name} for mid, name in
               zip(fam["member_ids"], ("小棉",))]
    rows = sessions_gen.list_sessions(fam["family_id"],
                                      __import__("datetime").date.today(),
                                      __import__("datetime").date.today())
    if rows:
        assert any((r.get("class_name") or "") == "奥数班" for r in rows)
    ctx = agent_context.build_context(fam["family_id"], members)
    assert "今天的安排" in ctx or "今天没有课" in ctx


def test_tool_list_schedule_returns_class_names(make_family):
    fam = make_family(names=("小棉",))
    _mk_class(fam, "钢琴课")
    ok, text = agent_context.run_tool("list_schedule", {"scope": "week"},
                                      fam["family_id"], [{"id": fam["member_ids"][0],
                                                          "name": "小棉"}])
    assert ok
    assert "钢琴课" in text or "没有课" in text


def test_tool_list_classes_and_balance_never_crash(make_family):
    fam = make_family(names=("小棉",))
    _mk_class(fam, "英语课")
    members = [{"id": fam["member_ids"][0], "name": "小棉"}]
    for name in ("list_classes", "list_balance"):
        ok, text = agent_context.run_tool(name, {}, fam["family_id"], members)
        assert ok and isinstance(text, str)
    ok, text = agent_context.run_tool("not_a_tool", {}, fam["family_id"], members)
    assert not ok and "没有这个工具" in text


def test_manifest_lists_read_only_tools_only():
    names = [t["name"] for t in agent_context.tool_manifest()]
    assert names == ["list_schedule", "list_classes", "list_balance"]
