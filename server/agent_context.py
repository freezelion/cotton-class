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

from . import classes, db, sessions_gen


# ── 上下文 ────────────────────────────────────────────────────
def _fmt_time(value):
    try:
        return str(value)[:5]
    except Exception:
        return ""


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
        sessions = sessions_gen.list_sessions(family_id, today, today + datetime.timedelta(days=1))
        items = sessions.get("sessions") if isinstance(sessions, dict) else sessions
        items = items or []
        if items:
            rows = []
            for s in items[:12]:
                # 真实字段（sessions_gen._session_dict）：plan_date / plan_time / class_name / status
                title = str(s.get("class_name") or "课")
                at = str(s.get("plan_date") or today)
                tm = _fmt_time(s.get("plan_time") or "")
                done = "（已打卡）" if s.get("status") == "attended" else "（未打卡）"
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
    scope = str((args or {}).get("scope") or (args or {}).get("date") or "today").lower()
    today = now.date()
    if scope in ("tomorrow", "明天"):
        start, end = today + datetime.timedelta(days=1), today + datetime.timedelta(days=2)
        label = "明天"
    elif scope in ("week", "本周", "这周"):
        start = today - datetime.timedelta(days=today.weekday())
        end = start + datetime.timedelta(days=7)
        label = "本周"
    elif scope in ("month", "本月"):
        start = today.replace(day=1)
        end = (start + datetime.timedelta(days=32)).replace(day=1)
        label = "本月"
    else:
        start, end = today, today + datetime.timedelta(days=1)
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
        done = "已打卡" if s.get("status") == "attended" else "未打卡"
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


# 只读工具清单（name → {desc, fn}）
TOOLS = {
    "list_schedule": {
        "desc": "查家庭课表。args: {scope: today|tomorrow|week|month}（默认 today）",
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
