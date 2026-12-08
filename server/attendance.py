"""打卡（session_attendees）：**按人次**记账。

口径：
  · 一次打卡 = **一个人次** = 扣 1 节（`used` 现算，见 classes.py）。
  · `UNIQUE(session_id, member_id)` → **重复打卡幂等**（同一格同一人只算 1 次）。
  · 打卡对象必须是该班 **enrolled** 的成员，否则 400（不能扣别人的课时）。
  · 「应到成员」= **三级回落**（时段级 > 班级级 > 全部 enrolled），
    实现见 `sessions_gen.resolve_default_attendees`（本模块依赖它，避免成环）。
"""

from fastapi import APIRouter, Body, Depends

from . import db, deps, helpers, sessions_gen
from .helpers import ApiError

router = APIRouter()


def _session_and_class(conn, family_id, session_id):
    """取课次 + 所属班级（**跨家庭一律查不到** → 404）。"""
    row = conn.execute(
        "SELECT s.id AS session_id, s.class_id, s.plan_date, s.plan_time, "
        "       c.enrolled_student_ids, c.default_attendee_ids, c.slots, "
        "       c.weekday_mask, c.start_time, c.duration_min "
        "FROM class_sessions s JOIN classes c ON c.id = s.class_id "
        "WHERE s.id = ? AND s.family_id = ?",
        (session_id, family_id)).fetchone()
    if not row:
        raise ApiError(404, "E_SESSION_NOT_FOUND", "课次不存在")
    return row


def _check_enrolled(row, member_ids):
    """成员必须在班级 enrolled 列表里。"""
    enrolled = helpers.id_list(row["enrolled_student_ids"])
    for member_id in member_ids:
        if member_id not in enrolled:
            raise ApiError(400, "E_NOT_ENROLLED",
                           "成员不在班级成员列表中：%s" % member_id)
    return enrolled


def record_attendance(family_id, session_id, member_id, note=None):
    """记录一人次（**幂等**：已打过就忽略，不重复计数）。"""
    conn = db.connect()
    try:
        row = _session_and_class(conn, family_id, session_id)
        _check_enrolled(row, [member_id])
        conn.execute(
            "INSERT OR IGNORE INTO session_attendees "
            "(session_id, family_id, member_id, note) VALUES (?, ?, ?, ?)",
            (session_id, family_id, member_id, note))
    finally:
        conn.close()
    return sessions_gen.get_session(family_id, session_id)


def remove_attendance(family_id, session_id, member_id):
    """取消一人次（删掉打卡行 → 人次 -1）。"""
    conn = db.connect()
    try:
        _session_and_class(conn, family_id, session_id)
        conn.execute(
            "DELETE FROM session_attendees "
            "WHERE session_id = ? AND family_id = ? AND member_id = ?",
            (session_id, family_id, member_id))
    finally:
        conn.close()
    return sessions_gen.get_session(family_id, session_id)


def set_attendees(family_id, session_id, member_ids):
    """**全量替换**某课次的打卡名单（先清后加）。

    批量/还原场景用；未在名单里的成员 → 400（不能扣不在班的课时）。
    """
    ids = helpers.id_list(member_ids)
    conn = db.connect()
    try:
        row = _session_and_class(conn, family_id, session_id)
        _check_enrolled(row, ids)
        conn.execute(
            "DELETE FROM session_attendees WHERE session_id = ? AND family_id = ?",
            (session_id, family_id))
        for member_id in ids:
            conn.execute(
                "INSERT OR IGNORE INTO session_attendees "
                "(session_id, family_id, member_id) VALUES (?, ?, ?)",
                (session_id, family_id, member_id))
    finally:
        conn.close()
    return sessions_gen.get_session(family_id, session_id)


def default_attendees(family_id, session_id):
    """这节课的「应到成员」（三级回落）—— 打卡弹窗默认勾谁。"""
    conn = db.connect()
    try:
        row = _session_and_class(conn, family_id, session_id)
        class_like = {
            "enrolled_student_ids": row["enrolled_student_ids"],
            "default_attendee_ids": row["default_attendee_ids"],
            "slots": row["slots"],
            "weekday_mask": row["weekday_mask"],
            "start_time": row["start_time"],
            "duration_min": row["duration_min"],
        }
        return sessions_gen.resolve_default_attendees(class_like, row["plan_time"])
    finally:
        conn.close()


# ── 接口 ──────────────────────────────────────────────────
@router.post("/api/sessions/{session_id}/attendees/{member_id}")
def api_record_attendance(session_id: int, member_id: str,
                           body: dict = Body(default=None),
                           ctx=Depends(deps.current_family)):
    """打卡（一人次，**幂等**）。body 可带 {"note": "..."}。"""
    body = body or {}
    item = record_attendance(ctx["family_id"], session_id, member_id,
                             note=body.get("note"))
    return {"ok": True, "session": item}


@router.delete("/api/sessions/{session_id}/attendees/{member_id}")
def api_remove_attendance(session_id: int, member_id: str,
                           ctx=Depends(deps.current_family)):
    """取消打卡（人次 -1）。"""
    item = remove_attendance(ctx["family_id"], session_id, member_id)
    return {"ok": True, "session": item}


@router.put("/api/sessions/{session_id}/attendees")
def api_set_attendees(session_id: int, body: dict = Body(default=None),
                      ctx=Depends(deps.current_family)):
    """**全量替换**打卡名单：body = {"member_ids": ["..."]}。"""
    body = body or {}
    if "member_ids" not in body:
        raise ApiError(400, "E_BAD_BODY", "member_ids 必填（数组）")
    if not isinstance(body.get("member_ids"), list):
        raise ApiError(400, "E_BAD_BODY", "member_ids 必须是数组")
    item = set_attendees(ctx["family_id"], session_id, body["member_ids"])
    return {"ok": True, "session": item}


@router.get("/api/sessions/{session_id}/attendees/default")
def api_default_attendees(session_id: int, ctx=Depends(deps.current_family)):
    """这节课的「应到成员」（三级回落：时段级 > 班级级 > 全部 enrolled）。"""
    return {"ok": True, "member_ids": default_attendees(ctx["family_id"], session_id)}
