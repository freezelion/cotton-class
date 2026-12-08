"""iCal 订阅：生成 `.ics` 日历（RFC 5545）+ 订阅管理。

口径：
  · `GET /ical/{token}.ics` **免登录**（日历 App 直接订阅）—— token = uuid4，
    是**能力 URL**（谁拿到 token 谁就能看这一家的课表）。
  · **撤销 = 软删**（`revoked_at`）：撤销后 404，历史订阅记录保留可查。
  · **只订阅未来未打卡的格子**（已打卡的课不再出现在日历里）。
  · `DTSTART;TZID=Asia/Shanghai:YYYYMMDDTHHMMSS`（**6 位时间**，不写 `Z`）。
  · `Content-Disposition` 文件名：latin-1 安全化 + `filename*=UTF-8''`（RFC 5987）。

⚠️ 隔离口径：请求若带**登录态**且属于**别的家庭** → 404（fail-closed）；
不带登录态的请求（真·日历 App）照常返回 —— 这是订阅链接的正常用法。
"""

import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import Response

from . import db, deps, helpers, settings
from .helpers import ApiError

router = APIRouter()

CALENDAR_NAME = "辅导班日历"
"""订阅的默认日历名。"""

TZID = "Asia/Shanghai"
"""日历时区（本地时间 +08:00 语义）。"""

DEFAULT_REMINDER_MINUTES = 60
"""默认提醒提前分钟数（settings.reminder_minutes 可改）。"""


# ── 订阅管理 ──────────────────────────────────────────────
def _subscription_dict(row):
    scope = helpers.json_list(row["class_scope"])
    return {
        "token": row["token"], "family_id": row["family_id"],
        "name": row["name"], "class_scope": scope or None,
        "revoked_at": row["revoked_at"], "created_at": row["created_at"],
        "is_valid": row["revoked_at"] is None,
        "subscription_url": "/ical/%s.ics" % row["token"],
    }


def create_subscription(family_id, name=None, class_scope=None):
    """建一个订阅（token = uuid4）。`class_scope` = 班级 id 列表（None = 全部）。"""
    token = str(uuid.uuid4())
    scope_ids = helpers.int_list(class_scope)
    if scope_ids:
        conn = db.connect()
        try:
            for class_id in scope_ids:
                row = conn.execute(
                    "SELECT id FROM classes WHERE id = ? AND family_id = ?",
                    (class_id, family_id)).fetchone()
                if not row:
                    raise ApiError(400, "E_CLASS_NOT_FOUND",
                                   "班级不存在：%s" % class_id)
        finally:
            conn.close()
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO ical_subscriptions (token, family_id, class_scope, name, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (token, family_id,
             helpers.json_dumps(scope_ids) if scope_ids else None,
             name or None, db.now_str()))
    finally:
        conn.close()
    return get_subscription(family_id, token)


def get_subscription(family_id, token, conn=None):
    """按 (family_id, token) 取订阅；跨家庭 → None（404）。"""
    own = conn is None
    conn = conn if conn is not None else db.connect()
    try:
        row = conn.execute(
            "SELECT * FROM ical_subscriptions WHERE token = ? AND family_id = ?",
            (token, family_id)).fetchone()
        return _subscription_dict(row) if row else None
    finally:
        if own:
            conn.close()


def find_subscription(token, conn=None):
    """按 token 取订阅（**不限家庭**）—— 供公开 `.ics` 端点用。"""
    own = conn is None
    conn = conn if conn is not None else db.connect()
    try:
        row = conn.execute(
            "SELECT * FROM ical_subscriptions WHERE token = ?", (token,)).fetchone()
        return _subscription_dict(row) if row else None
    finally:
        if own:
            conn.close()


def list_subscriptions(family_id, conn=None):
    """本家庭的全部订阅（含已撤销）。"""
    own = conn is None
    conn = conn if conn is not None else db.connect()
    try:
        rows = conn.execute(
            "SELECT * FROM ical_subscriptions WHERE family_id = ? ORDER BY created_at DESC",
            (family_id,)).fetchall()
        return [_subscription_dict(row) for row in rows]
    finally:
        if own:
            conn.close()


def revoke_subscription(family_id, token):
    """撤销订阅（**软删**：写 `revoked_at`）。"""
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT token, revoked_at FROM ical_subscriptions "
            "WHERE token = ? AND family_id = ?", (token, family_id)).fetchone()
        if not row:
            raise ApiError(404, "E_ICAL_NOT_FOUND", "订阅不存在")
        if row["revoked_at"] is None:
            conn.execute(
                "UPDATE ical_subscriptions SET revoked_at = ? WHERE token = ?",
                (db.now_str(), token))
    finally:
        conn.close()
    return get_subscription(family_id, token)


# ── .ics 生成 ─────────────────────────────────────────────
def _escape(text):
    """RFC 5545 文本转义。"""
    return (str(text or "")
            .replace("\\", "\\\\")
            .replace(";", "\\;")
            .replace(",", "\\,")
            .replace("\r\n", "\\n")
            .replace("\n", "\\n"))


def _fold(line):
    """RFC 5545 折行（每行 ≤75 字节）。"""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    chunks, current, size = [], [], 0
    for char in line:
        char_size = len(char.encode("utf-8"))
        limit = 75 if not chunks else 74      # 续行首字符是空格
        if size + char_size > limit:
            chunks.append("".join(current))
            current, size = [char], char_size
        else:
            current.append(char)
            size += char_size
    if current:
        chunks.append("".join(current))
    return "\r\n ".join(chunks)


def ical_sessions(family_id, class_scope=None):
    """订阅内容：**未来 + 未打卡** 的课次（归档班不出现）。"""
    conn = db.connect()
    try:
        sql = (
            "SELECT s.id, s.plan_date, s.plan_time, s.duration_min, s.note, "
            "       c.name AS class_name, c.duration_min AS class_duration_min, "
            "       c.enrolled_student_ids "
            "FROM class_sessions s JOIN classes c ON c.id = s.class_id "
            "WHERE s.family_id = ? AND c.status != 'archived' AND s.plan_date >= ? "
            "  AND NOT EXISTS (SELECT 1 FROM session_attendees a "
            "                  WHERE a.session_id = s.id)")
        params = [family_id, helpers.today().isoformat()]
        scope = helpers.int_list(class_scope)
        if scope:
            sql += " AND s.class_id IN (%s)" % ",".join("?" * len(scope))
            params += scope
        sql += " ORDER BY s.plan_date ASC, s.plan_time ASC"
        rows = conn.execute(sql, params).fetchall()
        return [{
            "id": row["id"], "plan_date": row["plan_date"],
            "plan_time": row["plan_time"],
            "duration_min": row["duration_min"] or row["class_duration_min"] or 90,
            "class_name": row["class_name"], "note": row["note"],
            "enrolled_student_ids": helpers.id_list(row["enrolled_student_ids"]),
        } for row in rows]
    finally:
        conn.close()


def build_ical(family_id, subscription):
    """生成 iCalendar 文本（RFC 5545，CRLF 换行）。"""
    reminder = settings.get_setting(family_id, "reminder_minutes")
    try:
        reminder = int(reminder)
    except (TypeError, ValueError):
        reminder = DEFAULT_REMINDER_MINUTES
    calendar_name = subscription.get("name") or CALENDAR_NAME
    sessions = ical_sessions(family_id, subscription.get("class_scope"))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Cotton Class//Tuition//ZH",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:%s" % _escape(calendar_name),
        "X-WR-TIMEZONE:%s" % TZID,
        "BEGIN:VTIMEZONE",
        "TZID:%s" % TZID,
        "BEGIN:STANDARD",
        "DTSTART:19700101T000000",
        "TZOFFSETFROM:+0800",
        "TZOFFSETTO:+0800",
        "TZNAME:CST",
        "END:STANDARD",
        "END:VTIMEZONE",
    ]
    for session in sessions:
        start = _local_stamp(session["plan_date"], session["plan_time"])
        end = _local_stamp(session["plan_date"], session["plan_time"],
                           session.get("duration_min") or 90)
        summary = _escape(session.get("class_name") or "辅导班")
        description = _escape("课程：%s" % (session.get("class_name") or ""))
        lines.extend([
            "BEGIN:VEVENT",
            "UID:session-%s@cotton-class" % session["id"],
            "DTSTAMP:%s" % stamp,
            "DTSTART;TZID=%s:%s" % (TZID, start),
            "DTEND;TZID=%s:%s" % (TZID, end),
            "SUMMARY:%s" % summary,
            "DESCRIPTION:%s" % description,
            "STATUS:TENTATIVE",
            "TRANSP:OPAQUE",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            "DESCRIPTION:%s" % _escape(calendar_name),
            "TRIGGER:-PT%dM" % reminder,
            "END:VALARM",
            "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"


def _local_stamp(day_text, time_text, duration_min=0):
    """(日期, 时间) → `YYYYMMDDTHHMMSS`（**6 位时间**，本地时区）。"""
    day = helpers.parse_date(day_text)
    if not day:
        return "19700101T000000"
    parts = str(time_text or "00:00").split(":")
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except (IndexError, TypeError, ValueError):
        hour, minute = 0, 0
    moment = datetime(day.year, day.month, day.day, hour, minute)
    if duration_min:
        moment = moment + timedelta(minutes=int(duration_min))
    return moment.strftime("%Y%m%dT%H%M%S")


def content_disposition(name):
    """`Content-Disposition`：latin-1 安全名 + `filename*=UTF-8''`（RFC 5987）。"""
    display = "%s.ics" % (name or CALENDAR_NAME)
    ascii_name = display.encode("latin-1", "replace").decode("latin-1")
    ascii_name = re.sub(r"[^\x20-\x7e]", "_", ascii_name).replace('"', "_")
    ascii_name = ascii_name.strip(" ._") or "subscription.ics"
    return ('attachment; filename="%s"; filename*=UTF-8\'\'%s'
            % (ascii_name, quote(display, safe="")))


# ── 接口 ──────────────────────────────────────────────────
@router.post("/api/ical/subscriptions")
def api_create_subscription(body: dict = Body(default=None),
                             ctx=Depends(deps.current_family)):
    """建订阅：body = {"name": "小明的课", "class_scope": [1, 2]}（class_scope 可省 = 全部）。"""
    body = body or {}
    scope = body.get("class_scope")
    if isinstance(scope, str):
        scope = helpers.json_list(scope)
    item = create_subscription(ctx["family_id"], name=body.get("name"),
                               class_scope=scope)
    return {"ok": True, "subscription": item}


@router.get("/api/ical/subscriptions")
def api_list_subscriptions(ctx=Depends(deps.current_family)):
    """列出本家庭的订阅（含已撤销的）。"""
    items = list_subscriptions(ctx["family_id"])
    return {"ok": True, "subscriptions": items, "count": len(items)}


@router.get("/api/ical/subscriptions/{token}")
def api_get_subscription(token: str, ctx=Depends(deps.current_family)):
    """取一个订阅；**跨家庭 → 404**。"""
    item = get_subscription(ctx["family_id"], token)
    if not item:
        raise ApiError(404, "E_ICAL_NOT_FOUND", "订阅不存在")
    return {"ok": True, "subscription": item}


@router.delete("/api/ical/subscriptions/{token}")
def api_revoke_subscription(token: str, ctx=Depends(deps.current_family)):
    """撤销订阅（软删）；**跨家庭 → 404**。"""
    item = revoke_subscription(ctx["family_id"], token)
    return {"ok": True, "subscription": item}


@router.get("/ical/{token}.ics")
def api_ical_feed(token: str, request: Request):
    """`.ics` 订阅源（**免登录** —— 日历 App 直接拉）。

    · token 不存在 / 已撤销 → 404
    · 请求带**别的家庭**的登录态 → 404（fail-closed 隔离）
    · 只含**未来未打卡**的课次
    """
    subscription = find_subscription(token)
    if not subscription or not subscription.get("is_valid"):
        raise ApiError(404, "E_ICAL_NOT_FOUND", "订阅不存在或已撤销")
    ctx = deps.resolve_session(deps.extract_token(request))
    if ctx and ctx.get("family_id") and ctx["family_id"] != subscription["family_id"]:
        raise ApiError(404, "E_ICAL_NOT_FOUND", "订阅不存在或已撤销")
    text = build_ical(subscription["family_id"], subscription)
    return Response(
        content=text,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": content_disposition(subscription.get("name"))},
    )
