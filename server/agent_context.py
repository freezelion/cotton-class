# -*- coding: utf-8 -*-
"""家庭上下文 + 只读工具（§17 · AI 能力补齐）。

用户原话：「至少应该可以对于这个角色和他所属的家庭的所有安排都一清二楚才对啊，
可以查询，可以代为执行权限内的功能。能对话，讲笑话，知道时间，天气，新闻。这些是基本能力啊」

不变式（沿用 115 §4）：**不写业务规则**，只调用各模块**既有业务函数**（classes / sessions_gen / payments），
所以「网页能看到的，AI 也能看到；AI 看到的，也能被审计」。

本模块只做两件事：
  ① build_context()：把「今天几点、家里有哪些人、今天几节课、各班还剩多少、待缴多少」
     拼成一段**真实数据**塞进提示词 ⇒ AI 不用编就能答。
  ② TOOLS：只读工具清单（查课表 / 查班级 / 查余额）。写操作不在这里，
     写操作走既有 agent_guard 三档 + confirm 流程。
"""
import datetime
import json
import urllib.parse
import urllib.request

from . import attendance, classes, db, sessions_gen


# ── 上下文 ────────────────────────────────────────────────────
def _fmt_time(value):
    try:
        return str(value)[:5]
    except Exception:
        return ""


def _session_arrived(plan_date, tm, today, now):
    """课次的「上课时刻」是否已经过去。没到点的课**绝不能**叫「未打卡」——
    2026-12-14 线上：凌晨 1 点绵绵说「今晚的英语课没去」，因为今天晚上的课
    被无条件标了未打卡，LLM 照着念。"""
    try:
        day = datetime.date.fromisoformat(str(plan_date)[:10])
    except (ValueError, TypeError):
        return True
    if day != today:
        return day < today
    if not tm:
        return True  # 无时刻配置的课次：保守按已到期（维持旧行为）
    return now.strftime("%H:%M") >= tm


def build_context(family_id, members=None, now=None):
    """家庭上下文（纯文本，只读）。任何一步失败都返回空串，绝不让 AI 因为取数失败而崩。"""
    now = now or datetime.datetime.now()
    lines = []
    try:
        weekday = "一二三四五六日"[now.weekday()]
        lines.append("现在是 %s年%s月%s日（周%s）%02d:%02d。"
                     % (now.year, now.month, now.day, weekday, now.hour, now.minute))
    except Exception:
        pass

    if members:
        try:
            names = "、".join(str(m.get("name") or "") for m in members if m.get("name"))
            if names:
                lines.append("这个家庭有成员：%s。" % names)
        except Exception:
            pass

    # 今天的课次（用既有业务函数）
    try:
        today = now.date()
        # ⚠️ list_sessions 用 BETWEEN（两端都含）：today→today 才是"今天"，+1 会把明天的课也算进今天
        sessions = sessions_gen.list_sessions(family_id, today, today)
        items = sessions.get("sessions") if isinstance(sessions, dict) else sessions
        items = items or []
        if items:
            rows = []
            for s in items[:12]:
                # 真实字段（sessions_gen._session_dict）：plan_date / plan_time / class_name / status
                title = str(s.get("class_name") or "课")
                at = str(s.get("plan_date") or today)
                tm = _fmt_time(s.get("plan_time") or "")
                names = [str(a.get("name") or "") for a in (s.get("attendees") or [])
                         if isinstance(a, dict) and a.get("name")]
                if names:
                    done = "（%s 已打卡）" % "、".join(names)
                elif _session_arrived(s.get("plan_date") or today, tm, today, now):
                    done = "（未打卡）"
                else:
                    done = "（还没上课）"
                rows.append("%s %s %s%s" % (at, tm, title, done))
            lines.append("今天的安排：%s。" % "；".join(rows))
        else:
            lines.append("今天没有课。")
    except Exception:
        pass

    # 各班剩余与缴费（用既有业务函数）
    try:
        rows = classes.list_classes(family_id)
        items = rows.get("classes") if isinstance(rows, dict) else rows
        items = items or []
        if items:
            parts = []
            for c in items[:12]:
                name = str(c.get("name") or "班")
                remaining = c.get("remaining") or {}
                left = remaining.get("sessions_left")
                quota = remaining.get("quota_text") or ("不限" if left is None else "%s 课时" % left)
                paid = (c.get("payment") or {}).get("paid_total_cny")
                due = ""
                if isinstance(paid, (int, float)):
                    price = c.get("price_cny")
                    if isinstance(price, (int, float)) and price > 0:
                        gap = price - paid
                        if gap > 0:
                            due = "，待缴 %.0f 元" % gap
                parts.append("%s（还剩 %s%s）" % (name, quota, due))
            lines.append("已报的班：%s。" % "；".join(parts))
    except Exception:
        pass

    return "\n".join(lines)


# ── 只读工具 ──────────────────────────────────────────────────
def _tool_list_schedule(family_id, args, members):
    """查课表：今天 / 明天 / 本周 / 某天。"""
    now = datetime.datetime.now()
    scope = str((args or {}).get("scope") or (args or {}).get("date") or "today").strip()
    low = scope.lower()
    today = now.date()
    # ★ BETWEEN 两端都含 ⇒ 单日查询必须 start=end；范围查询 end 用最后一天
    if low in ("yesterday", "昨天"):
        start = end = today - datetime.timedelta(days=1)
        label = "昨天(%s)" % start
    elif low in ("before_yesterday", "前天", "前天晚上"):
        start = end = today - datetime.timedelta(days=2)
        label = "前天(%s)" % start
    elif low in ("tomorrow", "明天"):
        start = end = today + datetime.timedelta(days=1)
        label = "明天(%s)" % start
    elif low in ("last_week", "上周", "上个星期", "上一周"):
        start = today - datetime.timedelta(days=today.weekday() + 7)
        end = start + datetime.timedelta(days=6)
        label = "上周"
    elif low in ("week", "本周", "这周", "这一周"):
        start = today - datetime.timedelta(days=today.weekday())
        end = start + datetime.timedelta(days=6)
        label = "本周"
    elif low in ("last_month", "上月", "上个月"):
        first = today.replace(day=1)
        start = (first - datetime.timedelta(days=1)).replace(day=1)
        end = first - datetime.timedelta(days=1)
        label = "上月"
    elif low in ("month", "本月", "这个月"):
        start = today.replace(day=1)
        nxt = (start + datetime.timedelta(days=32)).replace(day=1)
        end = nxt - datetime.timedelta(days=1)
        label = "本月"
    elif low in ("past", "past7", "过去", "过去一周", "最近一周", "最近", "这七天"):
        start = today - datetime.timedelta(days=6)
        end = today
        label = "过去一周"
    elif low in ("recent", "最近几天", "最近n天"):
        try:
            days = max(1, min(30, int(str(args.get("days") or 7))))
        except (TypeError, ValueError):
            days = 7
        start = today - datetime.timedelta(days=days - 1)
        end = today
        label = "最近%d天" % days
    else:
        try:
            day = datetime.date.fromisoformat(scope[:10])
            start = end = day
            label = str(day)
        except ValueError:
            start = end = today
            label = "今天"
    res = sessions_gen.list_sessions(family_id, start, end)
    items = res.get("sessions") if isinstance(res, dict) else res
    items = items or []
    if not items:
        return "%s没有课。" % label
    out = ["%s共有 %d 节课：" % (label, len(items))]
    for s in items[:30]:
        at = str(s.get("plan_date") or "")
        tm = _fmt_time(s.get("plan_time") or "")
        names = [str(a.get("name") or "") for a in (s.get("attendees") or [])
                 if isinstance(a, dict) and a.get("name")]
        # ★ 与 build_context 同口径：没到上课时刻的课不能叫「未打卡」
        done = (("已打卡：" + "、".join(names)) if names else
                ("未打卡" if _session_arrived(at, tm, today, now) else "还没上课"))
        out.append("- %s %s %s（%s）" % (at, tm, str(s.get("class_name") or "课"), done))
    return "\n".join(out)


def _tool_list_classes(family_id, args, members):
    """查班级与剩余课时。"""
    rows = classes.list_classes(family_id)
    items = rows.get("classes") if isinstance(rows, dict) else rows
    items = items or []
    if not items:
        return "这个家庭还没有报任何班。"
    out = ["共 %d 个班：" % len(items)]
    for c in items:
        rem = (c.get("remaining") or {}).get("sessions_left")
        quota = "不限" if rem is None else "%s 课时" % rem
        out.append("- %s（还剩 %s）" % (str(c.get("name") or "班"), quota))
    return "\n".join(out)


def _tool_list_balance(family_id, args, members):
    """查余额/待缴（用既有 member_balance）。"""
    out = []
    for m in (members or []):
        try:
            bal = classes.member_balance(family_id, m.get("id"))
        except Exception:
            continue
        if isinstance(bal, dict):
            paid = bal.get("paid_total_cny")
            due = bal.get("due_total_cny")
            out.append("- %s：已缴 %s，待缴 %s" % (
                m.get("name"), paid if paid is not None else 0,
                due if due is not None else 0))
    return "\n".join(out) if out else "没有缴费记录。"


# ── 外部信息：天气 / 新闻（免费、无 key、stdlib） ──────────────
_WMO = {
    0: "晴", 1: "晴间多云", 2: "多云", 3: "阴",
    45: "雾", 48: "冻雾",
    51: "轻毛毛雨", 53: "毛毛雨", 55: "浓毛毛雨",
    61: "小雨", 63: "中雨", 65: "大雨",
    71: "小雪", 73: "中雪", 75: "大雪",
    80: "小阵雨", 81: "阵雨", 82: "强阵雨",
    85: "小阵雪", 86: "阵雪",
    95: "雷阵雨", 96: "雷阵雨伴冰雹", 99: "强雷暴",
}
_NEWS_RSS = "https://www.chinanews.com.cn/rss/scroll-news.xml"


def _http_json(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "cotton-class-agent/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _tool_get_weather(family_id, args, members):
    """查天气：open-meteo（地理编码 → 预报），免费无 key。"""
    city = str((args or {}).get("city") or (args or {}).get("location") or "").strip()
    if not city:
        return "要说查哪个城市呀（比如「北京天气」）。"
    try:
        q = urllib.parse.urlencode({"name": city, "count": 1,
                                    "language": "zh", "format": "json"})
        geo = _http_json("https://geocoding-api.open-meteo.com/v1/search?" + q)
        results = geo.get("results") or []
        if not results:
            return "没找到「%s」这个地方。" % city
        place = results[0]
        lat, lon = place.get("latitude"), place.get("longitude")
        q2 = urllib.parse.urlencode({
            "latitude": lat, "longitude": lon,
            "current": "temperature_2m,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min",
            "timezone": "Asia/Shanghai", "forecast_days": 1})
        fc = _http_json("https://api.open-meteo.com/v1/forecast?" + q2)
        cur = fc.get("current") or {}
        daily = (fc.get("daily") or {})
        temp = cur.get("temperature_2m")
        code = cur.get("weather_code")
        desc = _WMO.get(code, "天气") if isinstance(code, int) else "天气"
        hi = (daily.get("temperature_2m_max") or [None])[0]
        lo = (daily.get("temperature_2m_min") or [None])[0]
        out = "%s现在%s，%s°C" % (place.get("name") or city, desc, temp)
        if hi is not None and lo is not None:
            out += "，今天 %s~%s°C" % (lo, hi)
        return out + "。"
    except Exception:
        return "天气暂时查不到（数据源连不上）。"


def _tool_get_news(family_id, args, members):
    """查新闻：中新网即时新闻 RSS（免费无 key），取前几条标题。"""
    try:
        req = urllib.request.Request(_NEWS_RSS,
                                     headers={"User-Agent": "cotton-class-agent/1.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            raw = r.read()
        import xml.etree.ElementTree as ET
        root = ET.fromstring(raw)
        titles = []
        for item in root.findall(".//item")[:6]:
            t = (item.findtext("title") or "").strip()
            if t:
                titles.append(t)
        if not titles:
            return "新闻暂时读不到。"
        count = min(5, len(titles))
        return "刚看到的新闻：%s" % "；".join(titles[:count])
    except Exception:
        return "新闻暂时查不到（数据源连不上）。"


# ── 写工具（按 115 §5 绿/黄/红分档）─────────────────────────
# 绿：可逆、无账务 ⇒ 有 Principal 就直接执行 + 告知撤销方式
# 黄：结构性但影响面单一 ⇒ 只出 preview，**用户确认后**才执行
# 红：涉钱/账务/不可逆 ⇒ preview + 明确确认 + 幂等键
WRITE_TIERS = {}


def _write_checkin(family_id, args, principal):
    """绿档：给今天的某个课次打卡（执行人是 Principal，不是请求体里的 id）。"""
    session_id = (args or {}).get("session_id")
    try:
        session_id = int(session_id)
    except (TypeError, ValueError):
        return False, "要说给哪一节课打卡（session_id）。"
    member_id = (args or {}).get("member_id") or (principal or {}).get("member_id")
    if not member_id:
        return False, "没识别到是谁，不能打卡。"
    try:
        attendance.record_attendance(family_id, session_id, str(member_id))
        return True, "已给 %s 的这节课打卡；要撤销可以说「取消这次打卡」。"
    except Exception:
        return False, "这次打卡没成功（课次可能不存在或不属于这个家庭）。"


def _write_update_class(family_id, args, principal):
    """黄档：改班级信息；只出 preview，确认后由 confirm 端点执行。"""
    class_id = (args or {}).get("class_id")
    fields = {k: v for k, v in (args or {}).items()
              if k != "class_id" and v is not None}
    if not class_id or not fields:
        return False, "要说改哪个班、改成什么。"
    return True, "待确认：把班 %s 改成 %s" % (class_id, fields)


def _write_archive_class(family_id, args, principal):
    """红档：归档班级（软删，历史不丢）；只出 preview，确认后执行。"""
    class_id = (args or {}).get("class_id")
    if not class_id:
        return False, "要说归档哪个班。"
    return True, "待确认：归档班 %s（历史课次保留）" % class_id


WRITE_TOOLS = {
    "checkin": {"tier": "green", "desc": "给课次打卡。args: {session_id, member_id?}",
                "fn": _write_checkin,
                "undo": "用 attendance.remove_attendance 可撤销"},
    "update_class": {"tier": "yellow", "desc": "改班级信息。args: {class_id, 要改的字段}",
                     "fn": _write_update_class},
    "archive_class": {"tier": "red", "desc": "归档班级。args: {class_id}",
                      "fn": _write_archive_class},
}


def write_tool(name):
    return WRITE_TOOLS.get(str(name or "").strip())


def run_write_tool(name, args, family_id, principal):
    """写工具执行（**只在有 Principal 时才由编排层调用**）。"""
    spec = write_tool(name)
    if not spec:
        return False, "没有这个写工具：%s" % name
    try:
        ok, msg = spec["fn"](family_id, args or {}, principal)
        if ok and spec["tier"] == "green" and "%s" in msg:
            msg = msg % ((principal or {}).get("name") or "这位成员")
        return ok, msg
    except Exception:
        return False, "这次操作没成功（数据问题）。"


# 只读工具清单（name → {desc, fn}）
TOOLS = {
    "list_schedule": {
        "desc": "查家庭课表。args: {scope: today|yesterday|before_yesterday|tomorrow|week|last_week|month|last_month|past|recent|YYYY-MM-DD, days?}（默认 today）。返回含谁已打卡",
        "fn": _tool_list_schedule,
    },
    "list_classes": {
        "desc": "查已报班级与每个班还剩多少课时。args: {}",
        "fn": _tool_list_classes,
    },
    "list_balance": {
        "desc": "查各成员的缴费与待缴金额。args: {}",
        "fn": _tool_list_balance,
    },
    "get_weather": {
        "desc": '查天气。args: {city: 城市名}，比如 {"city":"北京"}',
        "fn": _tool_get_weather,
    },
    "get_news": {
        "desc": "查今天的即时新闻标题。args: {}",
        "fn": _tool_get_news,
    },
}


def tool_manifest():
    """给模型看的工具清单（只读）。"""
    return [{"name": name, "description": spec["desc"]} for name, spec in TOOLS.items()]


def run_tool(name, args, family_id, members):
    """执行只读工具；返回 (ok, result_text)。未知工具或失败都回一句话，不抛。"""
    spec = TOOLS.get(str(name or "").strip())
    if not spec:
        return False, "没有这个工具：%s" % name
    try:
        return True, spec["fn"](family_id, args or {}, members)
    except Exception:
        return False, "这个工具现在查不了（数据读取失败）。"
