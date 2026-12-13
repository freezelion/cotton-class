"""班级（classes）：CRUD + 多时段 slots + 归档软删 + 派生指标（None-safe）。

铁律：
  · **余额永远现算**：`used = COUNT(session_attendees JOIN class_sessions)`，
    classes 表**不存** used / remaining 字段（永远现算，不落库）。
  · **共享池**：`shared = len(json.loads(enrolled_student_ids)) > 1`
    ——⚠️ JSON 列**必须先解析**（本项目历史事故：`len(str)` 当成人数）。
  · **归档 = 软删**：`status='archived'`，历史数据一律保留可查。
  · **派生指标 None-safe**：算不出就返回 None（前端整块不渲染），**绝不 500**。
"""

from fastapi import APIRouter, Body, Depends

from . import db, deps, helpers, settings
from .helpers import ApiError

router = APIRouter()

VALID_MODES = ("sessions", "unlimited")
"""`sessions` = 按课时（有限）；`unlimited` = 不限次。"""

VALID_STATUS = ("active", "paused", "archived")

EDITABLE_FIELDS = (
    "name", "institution", "mode", "total_sessions", "start_date", "end_date",
    "weekday_mask", "start_time", "duration_min", "slots", "skip_dates",
    "default_attendee_ids", "enrolled_student_ids", "price_cny", "note", "status",
)
"""PUT 可改字段白名单（其余键忽略）。"""

SCHEDULE_FIELDS = ("slots", "weekday_mask", "start_time", "duration_min", "skip_dates")
"""改动这些字段 = 排课规则变了 → 需要清理未来未打卡的旧格子。"""


# ── 内部：取数 ────────────────────────────────────────────
def _fetch(conn, family_id, class_id):
    """按 (family_id, id) 取班级 —— 跨家庭的班级一律查不到（404）。"""
    return conn.execute(
        "SELECT * FROM classes WHERE id = ? AND family_id = ?",
        (class_id, family_id)).fetchone()


def _check_members(conn, family_id, member_ids):
    """校验成员都属于本家庭；不属于 → ApiError(400)。"""
    for member_id in member_ids:
        row = conn.execute(
            "SELECT id FROM members WHERE id = ? AND family_id = ?",
            (member_id, family_id)).fetchone()
        if not row:
            raise ApiError(400, "E_MEMBER_NOT_FOUND", "成员不存在：%s" % member_id)


def _members_map(conn, family_id):
    """本家庭成员 → {id: {id, name, role}}（批量查，禁 N+1）。"""
    rows = conn.execute(
        "SELECT id, name, role, relation FROM members WHERE family_id = ?",
        (family_id,)).fetchall()
    return {row["id"]: {"id": row["id"], "name": row["name"],
                        "role": row["role"], "relation": row["relation"]}
            for row in rows}


def _used_counts(conn, family_id, class_ids):
    """批量统计各班已打卡人次（禁 N+1）。"""
    out = {cid: 0 for cid in class_ids}
    if not class_ids:
        return out
    placeholders = ",".join("?" * len(class_ids))
    rows = conn.execute(
        "SELECT s.class_id AS cid, COUNT(*) AS n "
        "FROM session_attendees a JOIN class_sessions s ON a.session_id = s.id "
        "WHERE s.class_id IN (%s) AND s.family_id = ? GROUP BY s.class_id"
        % placeholders, list(class_ids) + [family_id]).fetchall()
    for row in rows:
        out[row["cid"]] = int(row["n"] or 0)
    return out


def _payment_summaries(conn, family_id, class_ids):
    """批量取缴费汇总 {total_amount, payment_count, latest_payment}（禁 N+1）。"""
    out = {cid: {"total_amount": 0, "payment_count": 0, "latest_payment": None}
           for cid in class_ids}
    if not class_ids:
        return out
    placeholders = ",".join("?" * len(class_ids))
    rows = conn.execute(
        "SELECT class_id AS cid, COUNT(*) AS cnt, COALESCE(SUM(amount_cny), 0) AS total "
        "FROM payments WHERE class_id IN (%s) AND family_id = ? GROUP BY class_id"
        % placeholders, list(class_ids) + [family_id]).fetchall()
    for row in rows:
        out[row["cid"]]["total_amount"] = int(row["total"] or 0)
        out[row["cid"]]["payment_count"] = int(row["cnt"] or 0)
    # 最近一笔：按 (paid_at, id) 升序遍历 → 留下最后一条 = 最新
    latest_rows = conn.execute(
        "SELECT * FROM payments WHERE class_id IN (%s) AND family_id = ? "
        "ORDER BY paid_at ASC, id ASC" % placeholders,
        list(class_ids) + [family_id]).fetchall()
    for row in latest_rows:
        out[row["class_id"]]["latest_payment"] = {
            "id": row["id"], "amount_cny": row["amount_cny"], "paid_at": row["paid_at"],
            "sessions_added": row["sessions_added"], "note": row["note"],
        }
    return out


# ── 派生指标 ──────────────────────────────────────────────
def compute_remaining(class_row, used, warn_threshold=3):
    """余额 / 预警（**现算**）。unlimited 或无课时 → 「不限」。"""
    total = class_row.get("total_sessions")
    unlimited = class_row.get("mode") == "unlimited" or total is None
    result = {
        "sessions_used": int(used or 0),
        "sessions_left": None,
        "quota_text": "不限",
        "warning": None,
    }
    if unlimited:
        return result
    total = int(total or 0)
    left = max(0, total - int(used or 0))
    result["sessions_left"] = left
    result["quota_text"] = str(total)
    if left <= 0:
        result["warning"] = "expired"
    elif left <= int(warn_threshold or 0):
        result["warning"] = "sessions"
    return result


def compute_metrics(class_row, used, paid_total):
    """对家长有价值的派生指标（**None-safe**：算不出就是 None）。"""
    total = class_row.get("total_sessions")
    out = {
        "unit_price": None,        # 单价 = Σ缴费 / 总课时（缺任一 → None）
        "invested": None,          # 已投入 = 单价 × 已用（**链式依赖单价**）
        "remaining_value": None,   # 剩余价值 = 单价 × 剩余（链式依赖单价）
        "freq_per_week": 0,        # 每周次数（各 slot 的星期**去重**计数）
        "progress_pct": None,      # 进度百分比
        "period_text": None,       # 周期描述
        "quota_text": "不限" if total is None else str(total),
    }
    try:
        total_int = int(total) if total is not None else None
    except (TypeError, ValueError):
        total_int = None

    # 单价：缴费总额 / 总课时（**除零 → None，不 500**）
    if paid_total and total_int:
        try:
            out["unit_price"] = round(float(paid_total) / total_int, 2)
        except (ZeroDivisionError, ValueError, TypeError):
            out["unit_price"] = None
    if out["unit_price"] is not None and total_int is not None:
        out["invested"] = round(out["unit_price"] * int(used or 0), 2)
        out["remaining_value"] = round(
            out["unit_price"] * max(0, total_int - int(used or 0)), 2)
    if total_int:
        try:
            out["progress_pct"] = round(int(used or 0) * 100.0 / total_int, 1)
        except (ZeroDivisionError, ValueError, TypeError):
            out["progress_pct"] = None

    # 每周频率：所有 slot 的 days **去重**（同一天两个时段 = 1 次/周）
    days = set()
    for slot in helpers.effective_slots(class_row):
        days.update(slot.get("days") or [])
    out["freq_per_week"] = len(days)

    start_date, end_date = class_row.get("start_date"), class_row.get("end_date")
    if start_date and end_date:
        first, last = helpers.parse_date(start_date), helpers.parse_date(end_date)
        if first and last:
            months = round(abs(helpers.days_between(first, last)) / 30.44)
            out["period_text"] = "%s 起 · 约 %d 个月（至 %s）" % (start_date, months, end_date)
        else:
            out["period_text"] = "%s 起 · 至 %s" % (start_date, end_date)
    elif start_date:
        out["period_text"] = "%s 起 · 无有效期" % start_date
    return out


# ── 组装对外结构 ──────────────────────────────────────────
def class_dict(conn, family_id, row, used, payment_summary, warn_threshold=3,
              members=None):
    """班级 → 对外 dict（余额现算 + 派生指标）。

    `members` 由调用方**批量**取好传进来（禁 N+1）。
    """
    data = {key: row[key] for key in row.keys()}
    data["enrolled_student_ids"] = helpers.id_list(row["enrolled_student_ids"])
    data["default_attendee_ids"] = helpers.id_list(row["default_attendee_ids"])
    data["skip_dates"] = helpers.json_list(row["skip_dates"])
    data["slots"] = helpers.normalize_slots(
        helpers.json_list(row["slots"]),
        start_time=row["start_time"] or "10:00",
        duration_min=row["duration_min"] or 90)
    data["slots_parsed"] = helpers.effective_slots(data)
    data["used_sessions"] = int(used or 0)
    data["student_count"] = len(data["enrolled_student_ids"])
    # ⚠️ 共享池：人数 >1（**先解析 JSON 再数**）
    data["shared"] = data["student_count"] > 1
    data["remaining"] = compute_remaining(data, used, warn_threshold)
    data["quota_text"] = data["remaining"]["quota_text"]
    data["payment_summary"] = payment_summary
    data["metrics"] = compute_metrics(data, used, payment_summary.get("total_amount", 0))
    members = members if members is not None else _members_map(conn, family_id)
    data["enrolled_students"] = [
        dict(members[mid], nickname=members[mid]["name"])
        for mid in data["enrolled_student_ids"] if mid in members
    ]
    return data


# ── 查询 ──────────────────────────────────────────────────
def get_class(family_id, class_id, conn=None):
    """取一个班级（含派生指标）；不存在或跨家庭 → None。"""
    own = conn is None
    conn = conn if conn is not None else db.connect()
    try:
        row = _fetch(conn, family_id, class_id)
        if not row:
            return None
        used = _used_counts(conn, family_id, [row["id"]])
        payments = _payment_summaries(conn, family_id, [row["id"]])
        threshold = settings.get_setting(family_id, "warn_sessions_threshold", conn=conn)
        return class_dict(conn, family_id, row, used.get(row["id"], 0),
                          payments.get(row["id"]), threshold)
    finally:
        if own:
            conn.close()


def list_classes(family_id, include_archived=False, member_id=None, conn=None):
    """列出班级（批量聚合，**禁 N+1**）。"""
    own = conn is None
    conn = conn if conn is not None else db.connect()
    try:
        sql = "SELECT * FROM classes WHERE family_id = ?"
        params = [family_id]
        if not include_archived:
            sql += " AND status != 'archived'"
        # ★ 2026-12-13 用户「临时课不应该出现在班级里」：
        #   加临时课（填了新课名）会由 create_oneoff_session 一次事务建一个
        #   「临时课专用班」(note=固定前缀, weekday_mask=0, mode=unlimited)。
        #   它只是临时课的容器，不是正式班 ⇒ 班级列表不展示它。
        #   ⚠️ 按 note 前缀过滤（不是按名字，名字可能和正式班重名/被改）。
        #   ⚠️ 只过滤列表展示；按 id 取详情/课次仍可用（临时课在日历/今天照常显示）。
        from .sessions_gen import ONEOFF_NOTE_PREFIX  # 延迟导入避免循环
        sql += " AND (note IS NULL OR note NOT LIKE ?)"
        params.append(ONEOFF_NOTE_PREFIX + "%")
        sql += " ORDER BY id DESC"
        rows = conn.execute(sql, params).fetchall()
        if not rows:
            return []
        class_ids = [row["id"] for row in rows]
        used_map = _used_counts(conn, family_id, class_ids)
        pay_map = _payment_summaries(conn, family_id, class_ids)
        members = _members_map(conn, family_id)      # 批量取一次（禁 N+1）
        threshold = settings.get_setting(family_id, "warn_sessions_threshold", conn=conn)
        out = []
        for row in rows:
            item = class_dict(conn, family_id, row, used_map.get(row["id"], 0),
                              pay_map.get(row["id"]), threshold, members)
            if member_id is not None and member_id not in item["enrolled_student_ids"]:
                continue
            out.append(item)
        return out
    finally:
        if own:
            conn.close()


def member_balance(family_id, member_id, conn=None):
    """某成员的课时余额：**专属 / 共享 两口径分开算，不相加**。

    · `total_sessions_left` = 专属班（shared=False）的剩余合计；
    · `shared_left`        = 共享班（shared=True）的剩余合计。
    共享池是多人共用一个池，按人累加会虚高，所以两口径**绝不合并**。
    """
    own = conn is None
    conn = conn if conn is not None else db.connect()
    try:
        classes = list_classes(family_id, include_archived=False, conn=conn)
        total_left, shared_left, items = 0, 0, []
        for item in classes:
            if member_id not in item["enrolled_student_ids"]:
                continue
            left = item["remaining"]["sessions_left"]
            entry = {
                "class_id": item["id"], "name": item["name"], "mode": item["mode"],
                "shared": item["shared"], "sessions_left": left,
                "quota_text": item["quota_text"], "warning": item["remaining"]["warning"],
            }
            items.append(entry)
            if isinstance(left, int):
                if item["shared"]:
                    shared_left += left
                else:
                    total_left += left
        return {
            "member_id": member_id,
            "total_sessions_left": total_left,
            "shared_left": shared_left,
            "classes": items,
        }
    finally:
        if own:
            conn.close()


# ── 写入 ──────────────────────────────────────────────────
def _normalize_name(value):
    name = str(value if value is not None else "").strip()
    if not name:
        raise ApiError(400, "E_CLASS_NAME", "班级名称不能为空")
    return name


def _normalize_mode(value):
    mode = str(value or "sessions").strip().lower()
    if mode not in VALID_MODES:
        raise ApiError(400, "E_CLASS_MODE",
                       "mode 只能是 %s" % " / ".join(VALID_MODES))
    return mode


def _normalize_total(value):
    if value is None:
        return None
    try:
        total = int(value)
    except (TypeError, ValueError):
        raise ApiError(400, "E_BAD_TOTAL", "总课时必须是整数")
    if total < 0:
        raise ApiError(400, "E_BAD_TOTAL", "总课时不能为负")
    return total


def _normalize_price(value):
    if value is None:
        return None
    try:
        price = int(value)
    except (TypeError, ValueError):
        raise ApiError(400, "E_BAD_PRICE", "价格必须是整数（元）")
    if price < 0:
        raise ApiError(400, "E_BAD_PRICE", "价格不能为负")
    return price


def _normalize_duration(value):
    if value is None:
        return None
    try:
        duration = int(value)
    except (TypeError, ValueError):
        raise ApiError(400, "E_BAD_DURATION", "时长必须是整数（分钟）")
    if duration <= 0 or duration > 1440:
        raise ApiError(400, "E_BAD_DURATION", "时长需在 1-1440 分钟之间")
    return duration


def _normalize_mask(value):
    """weekday_mask：整数（7-bit）或星期列表 → 整数掩码。"""
    if value is None:
        return 0
    if isinstance(value, (list, tuple)):
        return helpers.mask_from_days(value)
    try:
        return int(value) & 0x7F
    except (TypeError, ValueError):
        raise ApiError(400, "E_BAD_WEEKDAY_MASK", "weekday_mask 必须是整数或星期列表")


def _normalize_skip_dates(value):
    """跳过日 → 排序去重的日期串列表；非法日期 → 400。"""
    out = []
    for item in helpers.json_list(value):
        text = str(item).strip()
        if not helpers.valid_date(text):
            raise ApiError(400, "E_BAD_DATE", "跳过日格式应为 YYYY-MM-DD")
        if text not in out:
            out.append(text)
    return sorted(out)


def create_class(family_id, payload):
    """新建班级。返回带派生指标的班级 dict。"""
    body = payload or {}
    name = _normalize_name(body.get("name"))
    mode = _normalize_mode(body.get("mode"))
    total_sessions = _normalize_total(body.get("total_sessions"))
    if mode == "unlimited":
        total_sessions = None
    start_date = body.get("start_date") or helpers.today().isoformat()
    start_date = helpers.require_date(start_date, "开始日期").isoformat()
    end_date = body.get("end_date")
    if end_date:
        end_date = helpers.require_date(end_date, "结束日期").isoformat()
        if end_date < start_date:
            raise ApiError(400, "E_DATE_RANGE", "结束日期不能早于开始日期")
    start_time = str(body.get("start_time") or "10:00").strip()
    helpers.require_time(start_time, "上课时间")
    duration_min = _normalize_duration(body.get("duration_min")) or 90
    price_cny = _normalize_price(body.get("price_cny"))

    slots = helpers.normalize_slots(body.get("slots"),
                                     start_time=start_time, duration_min=duration_min)
    weekday_mask = _normalize_mask(body.get("weekday_mask"))
    if slots:
        weekday_mask = helpers.mask_from_days(
            [day for slot in slots for day in slot["days"]])
        if len(slots) == 1:
            # 单时段 → 同步 start_time / duration_min（回落分支也读它）
            start_time = slots[0]["time"]
            duration_min = slots[0]["duration"]
    elif not weekday_mask:
        raise ApiError(400, "E_NO_WEEKDAY", "必须指定上课日（slots 或 weekday_mask）")

    enrolled = helpers.id_list(body.get("enrolled_student_ids"))
    if not enrolled:
        raise ApiError(400, "E_NO_MEMBER", "至少选择一名成员")
    default_attendees = helpers.id_list(body.get("default_attendee_ids"))
    skip_dates = _normalize_skip_dates(body.get("skip_dates"))
    note = body.get("note")
    institution = body.get("institution")

    conn = db.connect()
    try:
        _check_members(conn, family_id, enrolled)
        _check_members(conn, family_id, default_attendees)
        for slot in slots:
            _check_members(conn, family_id, slot["default_attendee_ids"])
        now = db.now_str()
        cursor = conn.execute(
            "INSERT INTO classes (family_id, name, institution, mode, total_sessions, "
            "  weekday_mask, start_time, duration_min, slots, skip_dates, "
            "  default_attendee_ids, enrolled_student_ids, price_cny, start_date, "
            "  end_date, status, note, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (family_id, name, institution, mode, total_sessions, weekday_mask,
             start_time, duration_min,
             helpers.json_dumps(slots) if slots else None,
             helpers.json_dumps(skip_dates) if skip_dates else None,
             helpers.json_dumps(default_attendees) if default_attendees else None,
             helpers.json_dumps(enrolled), price_cny, start_date, end_date,
             note, now, now))
        class_id = cursor.lastrowid
    finally:
        conn.close()
    return get_class(family_id, class_id)


def update_class(family_id, class_id, fields):
    """部分更新班级。

    `fields` 的取值语义（**哨兵**）：
      · 键不存在 / 值为 `helpers.UNSET` → **保持原值**
      · 值为 `None` → **清空**
      · 其它 → 写入新值
    """
    conn = db.connect()
    try:
        row = _fetch(conn, family_id, class_id)
        if not row:
            raise ApiError(404, "E_CLASS_NOT_FOUND", "班级不存在")
        current = {key: row[key] for key in row.keys()}
        updates = {}
        for key, value in (fields or {}).items():
            if key not in EDITABLE_FIELDS:
                continue
            if value is helpers.UNSET:
                continue                      # 不传 = 保持
            updates[key] = value

        if "name" in updates:
            updates["name"] = _normalize_name(updates["name"])
        if "mode" in updates:
            updates["mode"] = _normalize_mode(updates["mode"])
            if updates["mode"] == "unlimited":
                updates["total_sessions"] = None
        if "total_sessions" in updates:
            updates["total_sessions"] = _normalize_total(updates["total_sessions"])
        if "price_cny" in updates:
            updates["price_cny"] = _normalize_price(updates["price_cny"])
        if "duration_min" in updates:
            updates["duration_min"] = _normalize_duration(updates["duration_min"])
        if "start_time" in updates and updates["start_time"] is not None:
            updates["start_time"] = helpers.require_time(updates["start_time"], "上课时间")
        if "status" in updates and updates["status"] is not None:
            status = str(updates["status"]).strip().lower()
            if status not in VALID_STATUS:
                raise ApiError(400, "E_BAD_STATUS",
                               "status 只能是 %s" % " / ".join(VALID_STATUS))
            updates["status"] = status
        if "start_date" in updates and updates["start_date"] is not None:
            updates["start_date"] = helpers.require_date(
                updates["start_date"], "开始日期").isoformat()
        if "end_date" in updates:
            if updates["end_date"] is None:
                updates["end_date"] = None
            else:
                updates["end_date"] = helpers.require_date(
                    updates["end_date"], "结束日期").isoformat()
        start_date = updates.get("start_date", current.get("start_date"))
        end_date = updates.get("end_date", current.get("end_date"))
        if start_date and end_date and str(end_date) < str(start_date):
            raise ApiError(400, "E_DATE_RANGE", "结束日期不能早于开始日期")
        if "skip_dates" in updates:
            updates["skip_dates"] = (_normalize_skip_dates(updates["skip_dates"])
                                     if updates["skip_dates"] is not None else None)
        if "default_attendee_ids" in updates:
            updates["default_attendee_ids"] = (
                helpers.id_list(updates["default_attendee_ids"])
                if updates["default_attendee_ids"] is not None else None)
        if "enrolled_student_ids" in updates:
            enrolled = (helpers.id_list(updates["enrolled_student_ids"])
                        if updates["enrolled_student_ids"] is not None else None)
            if not enrolled:
                raise ApiError(400, "E_NO_MEMBER", "至少选择一名成员")
            updates["enrolled_student_ids"] = enrolled
        if "weekday_mask" in updates:
            updates["weekday_mask"] = _normalize_mask(updates["weekday_mask"])
        if "slots" in updates:
            if updates["slots"] is None:
                updates["slots"] = None
            else:
                slots = helpers.normalize_slots(
                    helpers.json_list(updates["slots"]),
                    start_time=updates.get("start_time", current.get("start_time")) or "10:00",
                    duration_min=updates.get("duration_min",
                                             current.get("duration_min")) or 90)
                updates["slots"] = slots
                # ⚠️ 改 slots 必须**同步重算 weekday_mask**（回落分支会读它）
                if slots:
                    updates["weekday_mask"] = helpers.mask_from_days(
                        [day for slot in slots for day in slot["days"]])
                    if len(slots) == 1:
                        # 单时段 → 同步 start_time / duration_min（回落分支也读它）
                        updates.setdefault("start_time", slots[0]["time"])
                        updates.setdefault("duration_min", slots[0]["duration"])

        # 成员归属校验
        if updates.get("enrolled_student_ids"):
            _check_members(conn, family_id, updates["enrolled_student_ids"])
        if updates.get("default_attendee_ids"):
            _check_members(conn, family_id, updates["default_attendee_ids"])
        for slot in (updates.get("slots") or []):
            _check_members(conn, family_id, slot["default_attendee_ids"])

        if updates:
            assignments = []
            values = []
            for key, value in updates.items():
                assignments.append("%s = ?" % key)
                if key in ("slots", "skip_dates", "default_attendee_ids",
                           "enrolled_student_ids"):
                    value = helpers.json_dumps(value)   # None → NULL；[] → "[]"
                values.append(value)
            values.append(db.now_str())
            values.append(class_id)
            values.append(family_id)
            conn.execute(
                "UPDATE classes SET %s, updated_at = ? WHERE id = ? AND family_id = ?"
                % ", ".join(assignments), values)
    finally:
        conn.close()
    return get_class(family_id, class_id)


def archive_class(family_id, class_id):
    """归档（软删）：`status='archived'`。返回归档后的班级 dict。"""
    conn = db.connect()
    try:
        row = _fetch(conn, family_id, class_id)
        if not row:
            raise ApiError(404, "E_CLASS_NOT_FOUND", "班级不存在")
        conn.execute(
            "UPDATE classes SET status = 'archived', updated_at = ? "
            "WHERE id = ? AND family_id = ?",
            (db.now_str(), class_id, family_id))
    finally:
        conn.close()
    return get_class(family_id, class_id)


def restore_class(family_id, class_id):
    """取消归档（恢复）：`status='active'`。归档是软删、课次数据从未删除，
    恢复只翻回状态 ⇒ 已有未来课次重现，缺的由 list_sessions 的按需补生成兜底
    （生成器护栏①「仅 active 班」恢复后即放行）。返回恢复后的班级 dict。"""
    conn = db.connect()
    try:
        row = _fetch(conn, family_id, class_id)
        if not row:
            raise ApiError(404, "E_CLASS_NOT_FOUND", "班级不存在")
        conn.execute(
            "UPDATE classes SET status = 'active', updated_at = ? "
            "WHERE id = ? AND family_id = ?",
            (db.now_str(), class_id, family_id))
    finally:
        conn.close()
    return get_class(family_id, class_id)


# ── 接口 ──────────────────────────────────────────────────
@router.get("/api/classes")
def api_list_classes(include_archived: bool = False, member_id: str = None,
                     ctx=Depends(deps.current_family)):
    """列出本家庭的班级。`include_archived=true` 可带上归档班（历史查档）。"""
    items = list_classes(ctx["family_id"], include_archived=include_archived,
                         member_id=member_id)
    return {"ok": True, "classes": items, "count": len(items)}


@router.post("/api/classes")
def api_create_class(body: dict = Body(default=None),
                     ctx=Depends(deps.current_family)):
    """新建班级。"""
    item = create_class(ctx["family_id"], body or {})
    return {"ok": True, "class": item}


@router.get("/api/classes/{class_id}")
def api_get_class(class_id: int, ctx=Depends(deps.current_family)):
    """取一个班级（含派生指标）。跨家庭 → 404。"""
    item = get_class(ctx["family_id"], class_id)
    if not item:
        raise ApiError(404, "E_CLASS_NOT_FOUND", "班级不存在")
    return {"ok": True, "class": item}


@router.put("/api/classes/{class_id}")
def api_update_class(class_id: int, body: dict = Body(default=None),
                     ctx=Depends(deps.current_family)):
    """部分更新班级（**哨兵语义**：不传=保持，显式 null=清空）。"""
    body = body or {}
    fields = {key: (body[key] if key in body else helpers.UNSET)
              for key in EDITABLE_FIELDS}
    item = update_class(ctx["family_id"], class_id, fields)
    schedule_changed = any(key in body for key in SCHEDULE_FIELDS)
    if schedule_changed:
        # 排课规则变了 → 清理未来「未打卡」的自动格子并重排（不动人工课/已打卡）
        from . import sessions_gen      # 延迟导入：避免 sessions_gen ←→ classes 循环
        sessions_gen.regenerate_future_sessions(ctx["family_id"], class_id)
        item = get_class(ctx["family_id"], class_id)
    return {"ok": True, "class": item}


@router.delete("/api/classes/{class_id}")
def api_archive_class(class_id: int, ctx=Depends(deps.current_family)):
    """归档班级（软删，历史数据保留可查）。"""
    item = archive_class(ctx["family_id"], class_id)
    return {"ok": True, "archived": class_id, "class": item}


@router.post("/api/classes/{class_id}/restore")
def api_restore_class(class_id: int, ctx=Depends(deps.current_family)):
    """取消归档（恢复班级为 active，软删的反操作）。跨家庭 → 404。"""
    item = restore_class(ctx["family_id"], class_id)
    return {"ok": True, "restored": class_id, "class": item}


@router.get("/api/members/{member_id}/balance")
def api_member_balance(member_id: str, ctx=Depends(deps.current_family)):
    """某成员的课时余额：**专属 / 共享 两口径分开，不相加**。

    成员不属于本家庭 → 404（fail-closed）。
    """
    conn = db.connect()
    try:
        member = conn.execute(
            "SELECT id FROM members WHERE id = ? AND family_id = ?",
            (member_id, ctx["family_id"])).fetchone()
    finally:
        conn.close()
    if not member:
        raise ApiError(404, "E_MEMBER_NOT_FOUND", "成员不存在")
    balance = member_balance(ctx["family_id"], member_id)
    return {"ok": True, "balance": balance}
