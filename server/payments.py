"""缴费记录（payments）：**多笔追加流水，不覆盖**。

口径：
  · 金额**整数元**（不搞小数）；`paid_at` = 缴费日期 `YYYY-MM-DD`。
  · `payment_summary = {total_amount, payment_count, latest_payment}`
    —— 列表查询用**批量 GROUP BY**（**禁 N+1**：列表函数里不许循环调聚合）。
"""

from fastapi import APIRouter, Body, Depends

from . import db, deps, helpers
from .helpers import ApiError

router = APIRouter()


def _payment_dict(row):
    return {
        "id": row["id"], "class_id": row["class_id"], "family_id": row["family_id"],
        "amount_cny": row["amount_cny"], "paid_at": row["paid_at"],
        "sessions_added": row["sessions_added"], "valid_from": row["valid_from"],
        "valid_until": row["valid_until"], "note": row["note"],
        "created_at": row["created_at"],
    }


def add_payment(family_id, class_id, amount_cny, paid_at=None, sessions_added=None,
                valid_from=None, valid_until=None, note=None):
    """**追加**一笔缴费（不覆盖历史流水）。"""
    conn = db.connect()
    try:
        cls = conn.execute(
            "SELECT id FROM classes WHERE id = ? AND family_id = ?",
            (class_id, family_id)).fetchone()
        if not cls:
            raise ApiError(404, "E_CLASS_NOT_FOUND", "班级不存在")
        if amount_cny is None:
            raise ApiError(400, "E_BAD_AMOUNT", "金额不能为空")
        try:
            amount = int(amount_cny)
        except (TypeError, ValueError):
            raise ApiError(400, "E_BAD_AMOUNT", "金额必须是整数（元）")
        if amount < 0:
            raise ApiError(400, "E_BAD_AMOUNT", "金额不能为负")
        paid_text = helpers.require_date(
            paid_at or helpers.today().isoformat(), "缴费日期").isoformat()
        added = None
        if sessions_added is not None:
            try:
                added = int(sessions_added)
            except (TypeError, ValueError):
                raise ApiError(400, "E_BAD_SESSIONS", "购买课时数必须是整数")
            if added < 0:
                raise ApiError(400, "E_BAD_SESSIONS", "购买课时数不能为负")
        valid_from_text = None
        if valid_from:
            valid_from_text = helpers.require_date(valid_from, "生效日").isoformat()
        valid_until_text = None
        if valid_until:
            valid_until_text = helpers.require_date(valid_until, "到期日").isoformat()
        cursor = conn.execute(
            "INSERT INTO payments (class_id, family_id, amount_cny, paid_at, "
            "  sessions_added, valid_from, valid_until, note) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (class_id, family_id, amount, paid_text, added, valid_from_text,
             valid_until_text, note))
        payment_id = cursor.lastrowid
    finally:
        conn.close()
    return get_payment(family_id, payment_id)


def get_payment(family_id, payment_id, conn=None):
    """取一笔缴费；不存在 / 跨家庭 → None。"""
    own = conn is None
    conn = conn if conn is not None else db.connect()
    try:
        row = conn.execute(
            "SELECT * FROM payments WHERE id = ? AND family_id = ?",
            (payment_id, family_id)).fetchone()
        return _payment_dict(row) if row else None
    finally:
        if own:
            conn.close()


def list_payments(family_id, class_id=None, conn=None):
    """列出缴费流水（按缴费日期倒序）。"""
    own = conn is None
    conn = conn if conn is not None else db.connect()
    try:
        if class_id is not None:
            rows = conn.execute(
                "SELECT * FROM payments WHERE family_id = ? AND class_id = ? "
                "ORDER BY paid_at DESC, id DESC", (family_id, class_id)).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM payments WHERE family_id = ? "
                "ORDER BY paid_at DESC, id DESC", (family_id,)).fetchall()
        return [_payment_dict(row) for row in rows]
    finally:
        if own:
            conn.close()


def payment_summary(family_id, class_id, conn=None):
    """某班缴费汇总：总金额、笔数、最近一笔。"""
    summaries = payment_summaries(family_id, [class_id], conn=conn)
    return summaries.get(class_id) or {
        "total_amount": 0, "payment_count": 0, "latest_payment": None}


def payment_summaries(family_id, class_ids, conn=None):
    """**批量**缴费汇总（GROUP BY，一次查完 —— 禁 N+1）。"""
    own = conn is None
    conn = conn if conn is not None else db.connect()
    try:
        out = {cid: {"total_amount": 0, "payment_count": 0, "latest_payment": None}
               for cid in class_ids}
        if not class_ids:
            return out
        placeholders = ",".join("?" * len(class_ids))
        rows = conn.execute(
            "SELECT class_id AS cid, COUNT(*) AS cnt, "
            "       COALESCE(SUM(amount_cny), 0) AS total "
            "FROM payments WHERE family_id = ? AND class_id IN (%s) GROUP BY class_id"
            % placeholders, [family_id] + list(class_ids)).fetchall()
        for row in rows:
            out[row["cid"]]["total_amount"] = int(row["total"] or 0)
            out[row["cid"]]["payment_count"] = int(row["cnt"] or 0)
        # 最近一笔：按 (paid_at, id) 升序遍历 → 留下的最后一条 = 最新
        latest_rows = conn.execute(
            "SELECT * FROM payments WHERE family_id = ? AND class_id IN (%s) "
            "ORDER BY paid_at ASC, id ASC" % placeholders,
            [family_id] + list(class_ids)).fetchall()
        for row in latest_rows:
            out[row["class_id"]]["latest_payment"] = _payment_dict(row)
        return out
    finally:
        if own:
            conn.close()


# ── 接口 ──────────────────────────────────────────────────
@router.get("/api/classes/{class_id}/payments")
def api_list_class_payments(class_id: int, ctx=Depends(deps.current_family)):
    """列出某班的缴费流水（**多笔追加**，不覆盖）。"""
    conn = db.connect()
    try:
        cls = conn.execute(
            "SELECT id FROM classes WHERE id = ? AND family_id = ?",
            (class_id, ctx["family_id"])).fetchone()
        if not cls:
            raise ApiError(404, "E_CLASS_NOT_FOUND", "班级不存在")
    finally:
        conn.close()
    items = list_payments(ctx["family_id"], class_id=class_id)
    return {"ok": True, "payments": items, "count": len(items),
            "summary": payment_summary(ctx["family_id"], class_id)}


@router.post("/api/classes/{class_id}/payments")
def api_add_payment(class_id: int, body: dict = Body(default=None),
                    ctx=Depends(deps.current_family)):
    """新增一笔缴费：body = {amount_cny, paid_at?, sessions_added?, note?}。"""
    body = body or {}
    item = add_payment(
        ctx["family_id"], class_id,
        body.get("amount_cny", body.get("amount")),
        paid_at=body.get("paid_at"),
        sessions_added=body.get("sessions_added"),
        valid_from=body.get("valid_from"),
        valid_until=body.get("valid_until"),
        note=body.get("note"))
    return {"ok": True, "payment": item,
            "summary": payment_summary(ctx["family_id"], class_id)}


@router.get("/api/payments")
def api_list_payments(class_id: int = None, ctx=Depends(deps.current_family)):
    """列出本家庭的缴费流水（可按班级过滤）。"""
    items = list_payments(ctx["family_id"], class_id=class_id)
    return {"ok": True, "payments": items, "count": len(items)}
