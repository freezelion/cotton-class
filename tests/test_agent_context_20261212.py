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


def test_manifest_lists_all_read_only_tools():
    names = [t["name"] for t in agent_context.tool_manifest()]
    assert names == ["list_schedule", "list_classes", "list_balance",
                     "get_weather", "get_news"]


# ── 天气 / 新闻工具（mock 网络，绝不在测试里真发请求）─────────
def test_weather_tool_uses_real_data(monkeypatch):
    from server import agent_context as a

    calls = []

    def fake_json(url, timeout=8):
        calls.append(url)
        if "geocoding" in url:
            return {"results": [{"name": "北京", "latitude": 39.9, "longitude": 116.4}]}
        return {"current": {"temperature_2m": -9.2, "weather_code": 0},
                "daily": {"temperature_2m_max": [-1.7],
                          "temperature_2m_min": [-10.2]}}

    monkeypatch.setattr(a, "_http_json", fake_json)
    ok, text = a.run_tool("get_weather", {"city": "北京"}, None, [])
    assert ok and "北京" in text and "-9.2" in text and "晴" in text
    assert "geocoding" in calls[0] and "forecast" in calls[1]


def test_weather_tool_without_city_asks_back(monkeypatch):
    from server import agent_context as a
    ok, text = a.run_tool("get_weather", {}, None, [])
    assert ok and "哪个城市" in text


def test_news_tool_parses_rss_titles(monkeypatch):
    from server import agent_context as a
    xml = ('''<?xml version="1.0"?><rss><channel><item><title>第一条新闻</title></item>
        <item><title>第二条新闻</title></item></channel></rss>''').encode("utf-8")

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return xml

    monkeypatch.setattr(a.urllib.request, "urlopen", lambda *a, **k: Resp())
    ok, text = a.run_tool("get_news", {}, None, [])
    assert ok and "第一条新闻" in text and "第二条新闻" in text


def test_weather_network_failure_is_honest(monkeypatch):
    from server import agent_context as a

    def boom(*a, **k):
        raise OSError("no network")

    monkeypatch.setattr(a.urllib.request, "urlopen", boom)
    ok, text = a.run_tool("get_weather", {"city": "北京"}, None, [])
    assert ok and "查不到" in text


def test_manifest_now_has_weather_and_news():
    from server import agent_context as a
    names = [t["name"] for t in a.tool_manifest()]
    assert "get_weather" in names and "get_news" in names


# ── 日期区间：BETWEEN 两端都含，曾经把明天的课算成今天 ──────
def test_today_scope_does_not_include_tomorrow(monkeypatch):
    today = __import__("datetime").date.today()
    seen = {}

    def fake_list(family_id, from_date, to_date, **kw):
        seen["range"] = (from_date, to_date)
        return [{"plan_date": str(from_date), "plan_time": "10:00",
                 "class_name": "钢琴课", "status": "planned", "attendees": []}]

    monkeypatch.setattr(agent_context.sessions_gen, "list_sessions", fake_list)
    ok, text = agent_context.run_tool("list_schedule", {"scope": "today"}, "f1", [])
    assert ok and seen["range"] == (today, today), seen["range"]
    # ★ 2026-12-14：课点未到只能标「还没上课」，到点后才「未打卡」——
    #   旧断言「恒为未打卡」正是凌晨误报「今晚的课没去」的病根。
    state = "未打卡" if __import__("datetime").datetime.now().strftime("%H:%M") >= "10:00" else "还没上课"
    assert "钢琴课" in text and state in text


def test_yesterday_scope_returns_yesterday(monkeypatch):
    today = __import__("datetime").date.today()
    yesterday = today - __import__("datetime").timedelta(days=1)
    seen = {}

    def fake_list(family_id, from_date, to_date, **kw):
        seen["range"] = (from_date, to_date)
        return [{"plan_date": str(from_date), "plan_time": "16:00",
                 "class_name": "51talk英语", "status": "attended",
                 "attendees": [{"id": "m1", "name": "小棉"}]}]

    monkeypatch.setattr(agent_context.sessions_gen, "list_sessions", fake_list)
    ok, text = agent_context.run_tool("list_schedule", {"scope": "yesterday"}, "f1", [])
    assert ok and seen["range"] == (yesterday, yesterday), seen["range"]
    assert "51talk英语" in text and "已打卡：小棉" in text


def test_explicit_date_scope(monkeypatch):
    seen = {}

    def fake_list(family_id, from_date, to_date, **kw):
        seen["range"] = (from_date, to_date)
        return []

    monkeypatch.setattr(agent_context.sessions_gen, "list_sessions", fake_list)
    agent_context.run_tool("list_schedule", {"scope": "2026-12-11"}, "f1", [])
    assert seen["range"] == (__import__("datetime").date(2026, 12, 11),) * 2


# ── 过去/未来的时间口径（用户实测「过去有什么课」答不上来）──────
def test_past_scopes_resolve_to_right_ranges(monkeypatch):
    import datetime
    today = datetime.date.today()
    seen = {}

    def fake_list(family_id, from_date, to_date, **kw):
        seen["range"] = (from_date, to_date)
        return []

    monkeypatch.setattr(agent_context.sessions_gen, "list_sessions", fake_list)
    cases = {
        "yesterday": today - datetime.timedelta(days=1),
        "before_yesterday": today - datetime.timedelta(days=2),
        "tomorrow": today + datetime.timedelta(days=1),
    }
    for scope, expect in cases.items():
        agent_context.run_tool("list_schedule", {"scope": scope}, "f1", [])
        assert seen["range"] == (expect, expect), scope

    # 上周：上周一~上周日
    agent_context.run_tool("list_schedule", {"scope": "last_week"}, "f1", [])
    start, end = seen["range"]
    assert (end - start).days == 6 and end < today

    # 过去一周：含今天往前 6 天
    agent_context.run_tool("list_schedule", {"scope": "past"}, "f1", [])
    start, end = seen["range"]
    assert end == today and (today - start).days == 6


def test_recent_scope_uses_days_arg(monkeypatch):
    import datetime
    seen = {}

    def fake_list(family_id, from_date, to_date, **kw):
        seen["range"] = (from_date, to_date)
        return []

    monkeypatch.setattr(agent_context.sessions_gen, "list_sessions", fake_list)
    agent_context.run_tool("list_schedule", {"scope": "recent", "days": 3}, "f1", [])
    start, end = seen["range"]
    assert end == datetime.date.today() and (datetime.date.today() - start).days == 2
