"""用户反馈：提交 + 公开只读列表（"大家的反馈"）。

移植自影像站反馈功能的设计（design-docs/2026-12-05-影像反馈历史列表设计.md），
口径完全一致：

· 状态三档（对用户说人话）：
    received → 已收到（默认）
    working  → 在调整
    done     → 已上线（**必须真的已上线**，不许提前标）
· GET 严格白名单：`id, created_at, rating, text, status, status_at, note`
  —— `contact` / `client_hash` **从查询里就不存在**，不是查出来再删。
· 输出脱敏（第二道防线）：text / note 出接口前把邮箱、11 位手机号、
  6–20 位连续数字替换成 `【已隐藏】`。
  *为什么*：用户可能把联系方式写在反馈正文里，光靠"不查 contact 列"挡不住。
  库里存原样（运维要能查原文），**只在输出时脱敏**。
· `Cache-Control: no-store` —— 运维改完状态，用户刷新就该看到。
· 反馈是**全局公开**的，不按家庭隔离（这是"大家的反馈"）。

运营改状态走 `scripts/feedback_admin.py`（服务器本机跑，不挂 HTTP 路由）。
"""
import re
import time
from datetime import datetime

from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from . import db

router = APIRouter()

# ── 提交限流（反馈是公开端点，必须防刷）─────────────────
# 每 IP 每小时最多提交次数；不区分是否登录（公开端点没有登录态）。
_FB_ATTEMPTS = {}
FB_RATE_PER_HOUR = 10


def _check_rate(ip):
    """返回 (是否放行, 建议等待秒数)。"""
    limit = FB_RATE_PER_HOUR
    if limit <= 0:
        return True, 0
    now = time.time()
    hits = [t for t in _FB_ATTEMPTS.get(ip, []) if now - t < 3600]
    if len(hits) >= limit:
        _FB_ATTEMPTS[ip] = hits
        return False, int(3600 - (now - hits[0])) + 1
    hits.append(now)
    _FB_ATTEMPTS[ip] = hits
    return True, 0


def reset_rate():
    """清空限流计数（测试用）。"""
    _FB_ATTEMPTS.clear()

# ── 状态词表（不许发明第四档）───────────────────────────
STATUS_LABELS = {
    "received": "已收到",
    "working": "在调整",
    "done": "已上线",
}
VALID_STATUS = tuple(STATUS_LABELS.keys())

# ── 输出脱敏：邮箱 / 11 位手机号 / 6–20 位连续数字 ──────
_RE_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_RE_PHONE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_RE_LONGNUM = re.compile(r"(?<!\d)\d{6,20}(?!\d)")
REDACTED = "【已隐藏】"


def redact(text):
    """把可能的联系方式替换成【已隐藏】。库内存原样，只在输出时脱敏。"""
    if not text:
        return text
    out = _RE_EMAIL.sub(REDACTED, str(text))
    out = _RE_PHONE.sub(REDACTED, out)
    out = _RE_LONGNUM.sub(REDACTED, out)
    return out


def _ensure_table(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS feedback ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " created_at TEXT DEFAULT (datetime('now','localtime')),"
        " rating INTEGER,"
        " text TEXT NOT NULL,"
        " contact TEXT,"
        " client_hash TEXT,"
        " status TEXT NOT NULL DEFAULT 'received',"
        " status_at TEXT,"
        " note TEXT)")
    # 存量库补列（幂等迁移）
    cols = {r[1] for r in conn.execute("PRAGMA table_info(feedback)")}
    for name, decl in (("status", "TEXT NOT NULL DEFAULT 'received'"),
                       ("status_at", "TEXT"), ("note", "TEXT")):
        if name not in cols:
            conn.execute("ALTER TABLE feedback ADD COLUMN %s %s" % (name, decl))


@router.post("/api/feedback")
def submit_feedback(request: Request, body: dict = Body(default=None)):
    """提交一条反馈。**不需要登录**（访客也能提）。"""
    body = body or {}
    text = str(body.get("text") or "").strip()
    if not text:
        return JSONResponse(status_code=400,
                            content={"ok": False, "error": "说点什么再提交吧"})
    if len(text) > 2000:
        text = text[:2000]

    # 限流：公开端点必须防刷（每 IP 每小时 10 条）
    try:
        ip = request.client.host if request.client else ""
    except Exception:
        ip = ""
    allowed, retry_after = _check_rate(ip)
    if not allowed:
        return JSONResponse(
            status_code=429,
            content={"ok": False, "error": "提交有点频繁，歇一会儿再试"},
            headers={"Retry-After": str(retry_after)})

    rating = body.get("rating")
    try:
        rating = int(rating) if rating is not None else None
    except (TypeError, ValueError):
        rating = None
    if rating is not None and not (1 <= rating <= 5):
        rating = None

    contact = str(body.get("contact") or "").strip() or None
    if contact and len(contact) > 120:
        contact = contact[:120]

    # 匿名指纹：只用于去重统计，不回传、不展示
    client_hash = None
    try:
        ip = request.client.host if request.client else ""
        if ip:
            import hashlib
            client_hash = hashlib.sha256(ip.encode()).hexdigest()[:16]
    except Exception:
        client_hash = None

    conn = db.connect()
    try:
        _ensure_table(conn)
        conn.execute(
            "INSERT INTO feedback (created_at, rating, text, contact, client_hash, status) "
            "VALUES (?,?,?,?,?, 'received')",
            (db.now_str(), rating, text, contact, client_hash))
        conn.commit()
        new_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    finally:
        conn.close()

    return {"ok": True, "id": new_id,
            "status": "received", "status_label": STATUS_LABELS["received"]}


@router.get("/api/feedback")
def list_feedback(request: Request):
    """公开只读列表（"大家的反馈"）。

    · 字段白名单：只 SELECT id/created_at/rating/text/status/status_at/note
    · 输出脱敏：text / note 过 redact()
    · 分页：?before=<id>&limit=<n>（limit 默认 10、上限 20），id DESC
    · Cache-Control: no-store
    """
    try:
        before = int(request.query_params.get("before") or 0)
    except (TypeError, ValueError):
        before = 0
    try:
        limit = int(request.query_params.get("limit") or 10)
    except (TypeError, ValueError):
        limit = 10
    limit = max(1, min(20, limit))

    conn = db.connect()
    try:
        _ensure_table(conn)
        if before > 0:
            rows = conn.execute(
                "SELECT id, created_at, rating, text, status, status_at, note "
                "FROM feedback WHERE id < ? ORDER BY id DESC LIMIT ?",
                (before, limit + 1)).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, created_at, rating, text, status, status_at, note "
                "FROM feedback ORDER BY id DESC LIMIT ?",
                (limit + 1,)).fetchall()
    finally:
        conn.close()

    has_more = len(rows) > limit
    rows = rows[:limit]
    items = []
    for r in rows:
        status = r["status"] if r["status"] in STATUS_LABELS else "received"
        items.append({
            "id": r["id"],
            "date": (str(r["created_at"]) or "")[:10],
            "rating": r["rating"],
            "text": redact(r["text"]),
            "status": status,
            "status_label": STATUS_LABELS[status],
            "note": redact(r["note"]) if r["note"] else "",
            "status_date": (str(r["status_at"]) or "")[:10] if r["status_at"] else "",
        })

    next_before = items[-1]["id"] if items else 0
    return JSONResponse(
        content={"ok": True, "items": items,
                 "next_before": next_before, "has_more": has_more},
        headers={"Cache-Control": "no-store"})
