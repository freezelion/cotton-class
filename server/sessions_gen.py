"""排课生成（class_sessions）：按需补生成 + 查询 + 临时课。

按需补生成 `ensure_sessions_range(family_id, class_id, from, to)` 的**六道护栏**：
  ① 仅 **active** 班补（归档 / 暂停班不补）；
  ② 跨度 > 400 天 → **裁剪**（防误传超大区间）；
  ③ **过去日期一律不写**（`from = max(from, today)`）；
  ④ 尊重 `skip_dates` / `end_date` / `start_date`；
  ⑤ `INSERT OR IGNORE` → **幂等**（第二跑新增 0）；
  ⑥ 同批次 `existing` 集合含 `(date, time)` → **去重**（多时段同刻不重复）。

时段级默认参加人的**三级回落**也放在本模块（sessions_gen 不依赖 attendance，
attendance 反过来依赖本模块 —— 单向依赖，不成环）：
    1. `slots[].default_attendee_ids`（按时段匹配）
    2. `classes.default_attendee_ids`（班级级）
    3. 全部 `enrolled_student_ids`
"""

from fastapi import APIRouter, Body, Depends, Query

from . import db, deps, helpers
from .helpers import ApiError

router = APIRouter()

MAX_RANGE_DAYS = 400
"""单次补生成的最大跨度（天）。超过 → 裁剪到 `from + 400 天`。"""

LOOKAHEAD_DAYS = 60
"""默认向后预排的天数。"""


# ── 时段 / 默认参加人 ──────────────────────────────────────
def resolve_default_attendees(class_row, plan_time):
    """这节课的「应到成员」—— **三级回落**。

    1. `slots[].default_attendee_ids`（按时段匹配）
    2. `classes.default_attendee_ids`（班级级）
    3. 全部 `enrolled_student_ids`
    """
    target = str(plan_time or "")[:5]
    for slot in helpers.effective_slots(class_row):
        if str(slot.get("time") or "")[:5] == target:
            defaults = helpers.id_list(slot.get("default_attendee_ids"))
            if defaults:
                return defaults
    base = helpers.id_list(class_row.get("default_attendee_ids"))
    if base:
        return base
    return helpers.id_list(class_row.get("enrolled_student_ids"))


# ── 补生成 ────────────────────────────────────────────────
def ensure_sessions_range(family_id, class_id, from_date, to_date):
    """确保某班在 [from_date, to_date] 内已有课次（**幂等**）。返回本次新增数量。

    用户翻到哪个月就补哪个月 —— 由 `GET /api/sessions` 的 handler 调用。
    """
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT * FROM classes WHERE id = ? AND family_id = ?",
            (class_id, family_id)).fetchone()
        if not row:
            return 0
        # 护栏①：仅 active 班
        if str(row["status"] or "active") != "active":
            return 0
        d_from = helpers.require_date(from_date, "开始日期")
        d_to = helpers.require_date(to_date, "结束日期")
        if d_to < d_from:
            return 0
        # 护栏②：跨度 > 400 天 → 裁剪
        if helpers.days_between(d_from, d_to) > MAX_RANGE_DAYS:
            d_to = helpers.add_days(d_from, MAX_RANGE_DAYS)
        # 护栏③：过去日期一律不写
        today = helpers.today()
        if d_to < today:
            return 0
        if d_from < today:
            d_from = today
        # 护栏④：尊重班级自身的起止日期
        start_date = helpers.parse_date(row["start_date"])
        if start_date and d_from < start_date:
            d_from = start_date
        end_date = helpers.parse_date(row["end_date"])
        if end_date and d_to > end_date:
            d_to = end_date
        if d_to < d_from:
            return 0
        skip = set(helpers.json_list(row["skip_dates"]))
        slots = helpers.effective_slots(row)
        if not slots:
            return 0
        # 护栏⑥：existing 集合（含 (date, time)）—— 库里已有的 + 同批次新增的
        existing = set()
        for item in conn.execute(
                "SELECT plan_date, plan_time FROM class_sessions "
                "WHERE class_id = ? AND family_id = ? AND plan_date BETWEEN ? AND ?",
                (class_id, family_id, d_from.isoformat(), d_to.isoformat())).fetchall():
            existing.add((item["plan_date"], item["plan_time"]))

        added = 0
        day = d_from
        while day <= d_to:
            day_text = day.isoformat()
            weekday = day.weekday()
            if day_text not in skip:
                for slot in slots:
                    if weekday not in slot["days"]:
                        continue
                    key = (day_text, slot["time"])
                    if key in existing:
                        continue
                    existing.add(key)
                    # 护栏⑤：INSERT OR IGNORE → 幂等
                    cursor = conn.execute(
                        "INSERT OR IGNORE INTO class_sessions "
                        "(class_id, family_id, plan_date, plan_time, duration_min, source) "
                        "VALUES (?, ?, ?, ?, ?, 'auto')",
                        (class_id, family_id, day_text, slot["time"],
                         slot.get("duration")))
                    added += cursor.rowcount
            day = helpers.add_days(day, 1)
        return added
    finally:
        conn.close()


def regenerate_future_sessions(family_id, class_id, lookahead_days=LOOKAHEAD_DAYS):
    """排课规则变了 → 清理未来「未打卡」的自动格子并重排。

    ⚠️ **只删** `source='auto'` 且没有任何 attendee 的未来格子 ——
    人工临时课（manual）与已打卡的课**一律不动**（不丢数据）。
    """
    conn = db.connect()
    try:
        today_text = helpers.today().isoformat()
        conn.execute(
            "DELETE FROM class_sessions "
            "WHERE class_id = ? AND family_id = ? AND source = 'auto' "
            "  AND plan_date >= ? "
            "  AND id NOT IN (SELECT session_id FROM session_attendees)",
            (class_id, family_id, today_text))
    finally:
        conn.close()
    return ensure_sessions_range(
        family_id, class_id,
        helpers.today().isoformat(),
        helpers.add_days(helpers.today(), lookahead_days).isoformat())


# ── 查询 ──────────────────────────────────────────────────
def _session_rows(conn, family_id, from_date, to_date, class_id=None,
                  include_archived=True):
    sql = (
        "SELECT s.id, s.class_id, s.family_id, s.plan_date, s.plan_time, "
        "       s.duration_min, s.note, s.is_modified, s.source, "
        "       c.name AS class_name, c.status AS class_status, "
        "       c.enrolled_student_ids, c.default_attendee_ids, c.slots, "
        "       c.weekday_mask, c.start_time, c.duration_min AS class_duration_min "
        "FROM class_sessions s JOIN classes c ON c.id = s.class_id "
        "WHERE s.family_id = ? AND s.plan_date BETWEEN ? AND ?")
    params = [family_id, from_date, to_date]
    if not include_archived:
        sql += " AND c.status != 'archived'"
    if class_id is not None:
        sql += " AND s.class_id = ?"
        params.append(class_id)
    sql += " ORDER BY s.plan_date ASC, s.plan_time ASC"
    return conn.execute(sql, params).fetchall()


def _attendees_map(conn, family_id, session_ids):
    """批量取打卡记录（禁 N+1）。"""
    out = {sid: [] for sid in session_ids}
    if not session_ids:
        return out
    placeholders = ",".join("?" * len(session_ids))
    rows = conn.execute(
        "SELECT a.session_id, a.member_id, a.attended_at, a.note, m.name "
        "FROM session_attendees a JOIN members m ON m.id = a.member_id "
        "WHERE a.family_id = ? AND a.session_id IN (%s) "
        "ORDER BY a.attended_at ASC, a.id ASC" % placeholders,
        [family_id] + list(session_ids)).fetchall()
    for row in rows:
        out[row["session_id"]].append({
            "member_id": row["member_id"], "name": row["name"],
            "attended_at": row["attended_at"], "note": row["note"],
        })
    return out


def _members_map(conn, family_id):
    rows = conn.execute(
        "SELECT id, name, role FROM members WHERE family_id = ?", (family_id,)).fetchall()
    return {row["id"]: {"id": row["id"], "name": row["name"], "role": row["role"]}
            for row in rows}


def _session_dict(row, attendees, members):
    """一行 session → 对外 dict。"""
    enrolled = helpers.id_list(row["enrolled_student_ids"])
    class_like = {
        "enrolled_student_ids": enrolled,
        "default_attendee_ids": row["default_attendee_ids"],
        "slots": row["slots"],
        "weekday_mask": row["weekday_mask"],
        "start_time": row["start_time"],
        "duration_min": row["duration_min"] or row["class_duration_min"],
    }
    return {
        "id": row["id"],
        "class_id": row["class_id"],
        "family_id": row["family_id"],
        "plan_date": row["plan_date"],
        "plan_time": row["plan_time"],
        "duration_min": row["duration_min"] or row["class_duration_min"],
        "note": row["note"],
        "is_modified": bool(row["is_modified"]),
        "source": row["source"],
        "class_name": row["class_name"],
        "class_status": row["class_status"],
        "enrolled_student_ids": enrolled,
        "enrolled_students": [
            {"id": mid, "name": members[mid]["name"], "role": members[mid]["role"]}
            for mid in enrolled if mid in members
        ],
        "attendees": attendees,
        "attended_count": len(attendees),
        "status": "attended" if attendees else "planned",
        "default_attendee_ids": resolve_default_attendees(class_like, row["plan_time"]),
    }


def list_sessions(family_id, from_date, to_date, class_id=None, member_id=None,
                   include_archived=True):
    """列出区间内的课次 + 已打卡成员。

    ⚠️ `include_archived` **默认 True**（历史查询包含归档班 ——
    归档是软删，历史打卡是长期档案，绝不丢失）；
    只有排课 / 日历视图才传 False。
    """
    conn = db.connect()
    try:
        rows = _session_rows(conn, family_id, from_date, to_date,
                             class_id=class_id, include_archived=include_archived)
        if not rows:
            return []
        session_ids = [row["id"] for row in rows]
        attendees = _attendees_map(conn, family_id, session_ids)
        members = _members_map(conn, family_id)
        out = []
        for row in rows:
            item = _session_dict(row, attendees.get(row["id"], []), members)
            if member_id is not None and member_id not in item["enrolled_student_ids"]:
                continue
            out.append(item)
        return out
    finally:
        conn.close()


def get_session(family_id, session_id, conn=None):
    """取一个课次（含打卡明细）；不存在 / 跨家庭 → None。"""
    own = conn is None
    conn = conn if conn is not None else db.connect()
    try:
        row = conn.execute(
            "SELECT s.id, s.class_id, s.family_id, s.plan_date, s.plan_time, "
            "       s.duration_min, s.note, s.is_modified, s.source, "
            "       c.name AS class_name, c.status AS class_status, "
            "       c.enrolled_student_ids, c.default_attendee_ids, c.slots, "
            "       c.weekday_mask, c.start_time, c.duration_min AS class_duration_min "
            "FROM class_sessions s JOIN classes c ON c.id = s.class_id "
            "WHERE s.id = ? AND s.family_id = ?",
            (session_id, family_id)).fetchone()
        if not row:
            return None
        attendees = _attendees_map(conn, family_id, [row["id"]]).get(row["id"], [])
        members = _members_map(conn, family_id)
        return _session_dict(row, attendees, members)
    finally:
        if own:
            conn.close()


# ── 临时课（manual）────────────────────────────────────────
def create_manual_session(family_id, class_id, plan_date, plan_time, note=None,
                          member_ids=None):
    """补录一节临时课（`source='manual'`）。

    ⚠️ **统计口径与排课生成的课完全一致**：建完就是 class_sessions 里普通的一行，
    打卡即计入人次 → 余额 / 学员卡 / 日历自动反映，无需任何特判。
    """
    conn = db.connect()
    try:
        cls = conn.execute(
            "SELECT * FROM classes WHERE id = ? AND family_id = ?",
            (class_id, family_id)).fetchone()
        if not cls:
            raise ApiError(404, "E_CLASS_NOT_FOUND", "班级不存在")
        day_text = helpers.require_date(plan_date, "上课日期").isoformat()
        time_text = helpers.require_time(plan_time, "上课时间")
        enrolled = helpers.id_list(cls["enrolled_student_ids"])
        for member_id in helpers.id_list(member_ids):
            if member_id not in enrolled:
                raise ApiError(400, "E_NOT_ENROLLED",
                               "成员不在班级成员列表中：%s" % member_id)
        duplicate = conn.execute(
            "SELECT id FROM class_sessions "
            "WHERE class_id = ? AND plan_date = ? AND plan_time = ?",
            (class_id, day_text, time_text)).fetchone()
        if duplicate:
            raise ApiError(400, "E_DUPLICATE",
                           "该班在该时间已有一节课（id=%d）" % duplicate["id"])
        duration = None
        for slot in helpers.effective_slots(cls):
            if str(slot.get("time") or "")[:5] == time_text[:5]:
                duration = slot.get("duration")
                break
        duration = duration or cls["duration_min"] or 90
        cursor = conn.execute(
            "INSERT INTO class_sessions "
            "(class_id, family_id, plan_date, plan_time, duration_min, note, source) "
            "VALUES (?, ?, ?, ?, ?, ?, 'manual')",
            (class_id, family_id, day_text, time_text, duration, note))
        session_id = cursor.lastrowid
        for member_id in helpers.id_list(member_ids):
            conn.execute(
                "INSERT OR IGNORE INTO session_attendees "
                "(session_id, family_id, member_id) VALUES (?, ?, ?)",
                (session_id, family_id, member_id))
    finally:
        conn.close()
    return get_session(family_id, session_id)


ONEOFF_NOTE_PREFIX = "临时课专用班"     # 标记「为一次临时课自动建的班」，不排课


def create_oneoff_session(family_id, class_name, plan_date, plan_time,
                          duration_min=None, member_ids=None, note=None):
    """为**不在任何班级里的临时课**（如「临时数学辅导」）一次事务建好：
    一个不排课的班级 + 一节临时课（用户反馈 #6，方案 2）。

    · 班级 `weekday_mask=0`（排课生成器不碰）、`mode='unlimited'`（不消耗课时额度）
    · 成员全员 `enrolled_student_ids = 上课人`，所以 create_manual_session 的
      E_NOT_ENROLLED 校验自然通过（复用既有实现，不另写一套）
    · note 带固定前缀 ⇒ 班级列表能看出这是临时课自动建的，不误当正式班
    · 班级与课次**同一事务**：任一步失败整体回滚，不留空班

    返回 (class_id, session dict)。
    """
    import json as _json

    raw_name = str(class_name or "").strip()
    if not raw_name or len(raw_name) > 40:
        raise ApiError(400, "E_BAD_CLASS_NAME", "课程名要写 1–40 个字")
    name = raw_name if raw_name.startswith(ONEOFF_NOTE_PREFIX) \
        else ("%s（临时）" % raw_name)
    day_text = helpers.require_date(plan_date, "上课日期").isoformat()
    time_text = helpers.require_time(plan_time, "上课时间")
    ids = helpers.id_list(member_ids)
    duration = None
    try:
        duration = int(duration_min) if duration_min not in (None, "") else None
    except (TypeError, ValueError):
        duration = None
    duration = duration or 90

    conn = db.connect()
    try:
        with db.transaction(conn):
            # 成员必须属于本家庭（复用 classes 的校验口径）
            for mid in ids:
                row = conn.execute(
                    "SELECT id FROM members WHERE id = ? AND family_id = ?",
                    (mid, family_id)).fetchone()
                if not row:
                    raise ApiError(400, "E_NOT_ENROLLED", "成员不属于本家庭：%s" % mid)
            enrolled_json = _json.dumps(ids, ensure_ascii=False)
            now = db.now_str()
            cursor = conn.execute(
                "INSERT INTO classes (family_id, name, mode, weekday_mask, start_time, "
                "  duration_min, enrolled_student_ids, default_attendee_ids, "
                "  start_date, note, created_at, updated_at) "
                "VALUES (?,?,'unlimited',0,?,?,?,?,?,?,?,?)",
                (family_id, name, time_text, duration, enrolled_json, enrolled_json,
                 day_text, ONEOFF_NOTE_PREFIX, now, now))
            class_id = cursor.lastrowid
            conn.execute(
                "INSERT INTO class_sessions "
                "(class_id, family_id, plan_date, plan_time, duration_min, note, source) "
                "VALUES (?,?,?,?,?,?,'manual')",
                (class_id, family_id, day_text, time_text, duration, note))
            session_id = conn.execute(
                "SELECT last_insert_rowid()").fetchone()[0]
            for mid in ids:
                conn.execute(
                    "INSERT OR IGNORE INTO session_attendees "
                    "(session_id, family_id, member_id) VALUES (?,?,?)",
                    (session_id, family_id, mid))
    finally:
        conn.close()
    return class_id, get_session(family_id, session_id)


def delete_manual_session(family_id, session_id):
    """删除**临时课**（只允许 `source='manual'`）。

    排课生成的课（auto）拒绝删除 —— 它由补生成器管着，删了下次会「复活」。
    要停课请用班级的「跳过日 / 归档」。
    """
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT id, source FROM class_sessions WHERE id = ? AND family_id = ?",
            (session_id, family_id)).fetchone()
        if not row:
            raise ApiError(404, "E_SESSION_NOT_FOUND", "课次不存在")
        if str(row["source"] or "auto") != "manual":
            raise ApiError(400, "E_NOT_MANUAL",
                           "只能删除手动补录的临时课（排课生成的课请用跳过日/归档）")
        conn.execute("DELETE FROM session_attendees WHERE session_id = ? AND family_id = ?",
                     (session_id, family_id))
        conn.execute("DELETE FROM class_sessions WHERE id = ? AND family_id = ?",
                     (session_id, family_id))
    finally:
        conn.close()
    return True


# ── 调整课次（家长手动改时间 / 日期 / 时长）───────────────
def update_session(family_id, session_id, fields):
    """部分更新课次（哨兵语义 + 归属校验 + 归档拒绝 + `is_modified` 置 1）。

    哨兵（与 classes.update_class 同款）：
      · 键不存在 → 保持原值；
      · 显式 `null` → 清空该字段（`note` / `duration_min` 可清，
        `plan_date` / `plan_time` 不允许清空 → 400）；
      · 其它 → 校验后写入。
    `attendee_ids` 单独走 attendance.set_attendees（沿用本班成员校验）。
    """
    fields = fields or {}
    conn = db.connect()
    try:
        # 归属：跨家庭 / 不存在 → 404（同文案，不泄露存在性，与 members_routes 一致）
        row = conn.execute(
            "SELECT s.id, s.class_id, s.family_id, s.plan_date, s.plan_time, "
            "       s.duration_min, s.note, s.is_modified, s.source, "
            "       c.status AS class_status "
            "FROM class_sessions s JOIN classes c ON c.id = s.class_id "
            "WHERE s.id = ? AND s.family_id = ?",
            (session_id, family_id)).fetchone()
        if not row:
            raise ApiError(404, "E_SESSION_NOT_FOUND", "课次不存在")
        # 归档班 = 软删的历史档案，课次一律拒绝调整（与「归档班不补生成」同口径）
        if str(row["class_status"] or "active") == "archived":
            raise ApiError(400, "E_CLASS_ARCHIVED", "归档班级的课次不能调整")

        updates = {}
        if "plan_date" in fields:
            if fields["plan_date"] is None:
                raise ApiError(400, "E_BAD_DATE", "上课日期不能清空")
            updates["plan_date"] = helpers.require_date(
                fields["plan_date"], "上课日期").isoformat()
        if "plan_time" in fields:
            if fields["plan_time"] is None:
                raise ApiError(400, "E_BAD_TIME", "上课时间不能清空")
            updates["plan_time"] = helpers.require_time(fields["plan_time"], "上课时间")
        if "duration_min" in fields:
            value = fields["duration_min"]
            if value is None:
                updates["duration_min"] = None       # 清空 → 回落班级默认时长
            else:
                try:
                    duration = int(value)
                except (TypeError, ValueError):
                    raise ApiError(400, "E_BAD_DURATION", "时长必须是整数分钟")
                if duration <= 0:
                    raise ApiError(400, "E_BAD_DURATION", "时长必须大于 0 分钟")
                updates["duration_min"] = duration
        if "note" in fields:
            value = fields["note"]
            updates["note"] = None if value is None else str(value).strip()

        attendee_ids = None
        if "attendee_ids" in fields:
            value = fields["attendee_ids"]
            if value is not None and not isinstance(value, list):
                raise ApiError(400, "E_BAD_ATTENDEES", "attendee_ids 必须是数组")
            attendee_ids = value or []                # 显式 null = 清空名单

        # 先换打卡名单（内部再校验归属 / 本班成员），全部校验通过后才写课次字段，
        # 避免「成员不合法但时间已改」的半截更新。
        if attendee_ids is not None:
            from . import attendance  # 局部导入：attendance 依赖本模块，避免循环导入
            attendance.set_attendees(family_id, session_id, attendee_ids)

        updates["is_modified"] = 1                    # 语义：家长手动调过
        sets = ", ".join("%s = ?" % key for key in updates)
        vals = list(updates.values()) + [session_id, family_id]
        conn.execute(
            "UPDATE class_sessions SET %s WHERE id = ? AND family_id = ?" % sets, vals)
    finally:
        conn.close()
    return get_session(family_id, session_id)


# ── 接口 ──────────────────────────────────────────────────
@router.get("/api/sessions")
def api_list_sessions(from_date: str = Query(None, alias="from"),
                      to_date: str = Query(None, alias="to"),
                      class_id: int = None, member_id: str = None,
                      include_archived: bool = False,
                      ctx=Depends(deps.current_family)):
    """列出课次（**排课 / 日历视图**：默认不含归档班）。

    · `from` / `to`：`YYYY-MM-DD`（缺省 = 本月 1 日 ~ 今天 +60 天）
    · `class_id`：只看某个班
    · `include_archived=true`：带上归档班（历史查档）
    · **按 range 补生成**：翻到哪个月就补哪个月（历史是档案，过去不补）
    """
    today = helpers.today()
    start = from_date or today.replace(day=1).isoformat()
    end = to_date or helpers.add_days(today, LOOKAHEAD_DAYS).isoformat()
    helpers.require_date(start, "开始日期")
    helpers.require_date(end, "结束日期")

    # ⚠️ 按需补生成（护栏全在 ensure_sessions_range 里）
    if class_id is not None:
        ensure_sessions_range(ctx["family_id"], class_id, start, end)
    else:
        for class_id_item in _active_class_ids(ctx["family_id"]):
            ensure_sessions_range(ctx["family_id"], class_id_item, start, end)

    sessions = list_sessions(ctx["family_id"], start, end, class_id=class_id,
                             member_id=member_id, include_archived=include_archived)
    return {"ok": True, "sessions": sessions, "count": len(sessions),
            "from": start, "to": end}


def _active_class_ids(family_id):
    """本家庭的 active 班级 id（补生成用）。"""
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id FROM classes WHERE family_id = ? AND status = 'active'",
            (family_id,)).fetchall()
        return [row["id"] for row in rows]
    finally:
        conn.close()


@router.post("/api/sessions")
def api_create_session(body: dict = Body(default=None),
                       ctx=Depends(deps.current_family)):
    """补录一节临时课（`source='manual'`）。

    body: {class_id, plan_date, plan_time, note?, member_ids?}
    """
    body = body or {}
    if body.get("class_id") in (None, ""):
        # ★ 用户反馈 #6（方案 2）：带 class_name ⇒ 为这次课自动建一个不排课的班
        class_name = str(body.get("class_name") or "").strip()
        if not class_name:
            raise ApiError(400, "E_NO_CLASS", "缺少 class_id 或 class_name")
        _, item = create_oneoff_session(
            ctx["family_id"], class_name,
            body.get("plan_date"), body.get("plan_time"),
            duration_min=body.get("duration_min"),
            member_ids=body.get("member_ids"), note=body.get("note"))
        return {"ok": True, "session": item}
    try:
        class_id = int(body["class_id"])
    except (TypeError, ValueError):
        raise ApiError(400, "E_BAD_CLASS_ID", "class_id 必须是整数")
    item = create_manual_session(
        ctx["family_id"], class_id,
        body.get("plan_date"), body.get("plan_time"),
        note=body.get("note"), member_ids=body.get("member_ids"))
    return {"ok": True, "session": item}


@router.put("/api/sessions/{session_id}")
def api_update_session(session_id: int, body: dict = Body(default=None),
                       ctx=Depends(deps.current_family)):
    """调整课次：body 可带 {plan_date?, plan_time?, duration_min?, note?, attendee_ids?}。

    哨兵语义见 update_session：不传 = 保持，显式 null = 清空
    （`plan_date` / `plan_time` 传 null → 400）。改完 `is_modified` 置 1。
    """
    item = update_session(ctx["family_id"], session_id, body or {})
    return {"ok": True, "session": item}


@router.delete("/api/sessions/{session_id}")
def api_delete_session(session_id: int, ctx=Depends(deps.current_family)):
    """删除临时课（只允许 manual；auto → 400 E_NOT_MANUAL）。"""
    delete_manual_session(ctx["family_id"], session_id)
    return {"ok": True, "deleted": session_id}
