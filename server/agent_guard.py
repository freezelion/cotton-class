"""护栏基建（P2-A / U1）：审计 / 幂等 / 确认分档。

硬约束（任务书 §0）：

1. AI 永远是旁路：本模块只提供被业务侧显式调用的纯工具函数，**不挂任何路由**、
   不替任何业务端点做放行判断；AI 不可用不影响 POST /api/classes 等主链路。
2. 故障不可见：调用方（路由层）必须把审计/幂等调用包在 try/except 里——护栏出错
   时主链路照常走，绝不把护栏异常抛成 5xx。本模块的函数本身保持"诚实"：
   成功就返回结果，数据库错误照常上抛，由调用方吞掉。
3. 身份以服务端为准：family_id / actor_id 一律由调用方从 `deps.current_family`
   解析出的上下文传入；本模块**从不**从请求体里读 id / 名字。
4. 本模块没有任何"AI 直接写业务表"的路径：审计只写 agent_audit_log（只增不改），
   草案内容只进 preview_json，真正落库仍由用户确认后走既有业务函数。
5. 不引入新依赖：只用标准库 + 本仓库 db / helpers。
"""

import hashlib
import json
import re
import uuid

from . import db
from .helpers import UNSET, ApiError

# ── 确认分档（代码常量，测试可直接锁住）────────────────────
TIER_GREEN = "green"    # 可逆、无账务 → 直接执行 + 可撤销
TIER_YELLOW = "yellow"  # 结构性但影响面单一 → inline 回显 + 一键确定
TIER_RED = "red"        # 涉钱/账务/不可逆/审核 → preview 清单 + 明确确认

# 动作名同时接受英文（路由侧规范名）与中文别名（任务书口径）。
_GREEN_ACTIONS = frozenset({
    "mark_attendance", "record_attendance", "attendance", "标记出勤",
})
_YELLOW_ACTIONS = frozenset({
    "draft_class", "draft", "create_class", "create_session", "add_session",
    "update_class", "edit_class", "补录课次", "创课", "改课",
})
_RED_ACTIONS = frozenset({
    "deduct_sessions", "consume_sessions", "use_sessions", "扣课时",
    "issue_points", "grant_points", "add_points", "发积分",
    "deduct_points", "spend_points", "扣积分",
    "archive_class", "archive", "归档",
    "delete_class", "delete", "删除",
    "change_price", "update_price", "set_price", "改单价",
})

# ── 脱敏（security.py 只有哈希工具，没有脱敏工具，故本文件内实现）──
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_FCA_TOKEN_RE = re.compile(r"fca_[A-Za-z0-9_\-]+", re.I)
_BEARER_RE = re.compile(r"(?P<scheme>Bearer\s+)[\w.\-/+=]+", re.I)


def _redact(value):
    """任意可 JSON 序列化对象 → 脱敏后的 TEXT（存 preview_json / result_json）。

    脱敏四类：邮箱、手机号、`fca_` token、`Bearer xxx`。
    None 保持 None（与 db.json_dumps 的 None-safe 口径一致）。
    """
    if value is None:
        return None
    text = value if isinstance(value, str) else json.dumps(
        value, ensure_ascii=False, default=str)
    text = _EMAIL_RE.sub("[EMAIL]", text)
    text = _PHONE_RE.sub("[PHONE]", text)
    text = _FCA_TOKEN_RE.sub("fca_[REDACTED]", text)
    text = _BEARER_RE.sub(r"\g<scheme>[REDACTED]", text)
    return text


def record(conn, family_id, *, actor_id, channel, action,
           preview=None, result=None, affected=0, confirmed=False) -> str:
    """写一条审计（**只 INSERT，绝不 UPDATE/DELETE**），返回 audit id。

    family_id / actor_id 由调用方从服务端上下文传入，不信请求体。
    preview / result 先脱敏再存；时间用本地时间字符串（+08:00 语义）。
    """
    audit_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO agent_audit_log "
        "(id, family_id, actor_id, channel, action, preview_json, result_json, "
        " affected, confirmed, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (audit_id, str(family_id), actor_id, str(channel), str(action),
         _redact(preview), _redact(result), int(affected or 0),
         1 if confirmed else 0, db.now_str()))
    return audit_id


def list_audit(family_id, limit=50, before=None) -> list:
    """本家庭审计，按 created_at 倒序，可翻页；只回白名单字段。

    白名单：id / created_at / channel / action / affected / confirmed /
    preview / result。actor_id 与 family_id 不外泄。
    """
    conn = db.connect()
    try:
        sql = (
            "SELECT id, created_at, channel, action, affected, confirmed, "
            "preview_json, result_json FROM agent_audit_log WHERE family_id = ?")
        args = [str(family_id)]
        if before:
            sql += " AND created_at < ?"
            args.append(str(before))
        sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
        args.append(max(0, int(limit)))
        rows = conn.execute(sql, args).fetchall()
    finally:
        conn.close()
    return [{
        "id": row["id"],
        "created_at": row["created_at"],
        "channel": row["channel"],
        "action": row["action"],
        "affected": row["affected"],
        "confirmed": bool(row["confirmed"]),
        "preview": db.json_loads(row["preview_json"]),
        "result": db.json_loads(row["result_json"]),
    } for row in rows]


def idempotent(conn, family_id, key, action, request_body: dict, result=UNSET):
    """幂等闸门：返回 (首次结果, 是否为 replay)。

    · key 不存在 → 落占位行（含 request_hash / 脱敏后的 result），返回
      (result, False)，调用方**必须继续执行业务**。
    · 同 key + 同 request_hash → 返回 (首次 result_json, True)，调用方**不得
      重复执行业务**（原样返回首次结果）。
    · 同 key + 不同 request_hash → ApiError(409, 'E_IDEMPOTENCY_CONFLICT')。
    · request_hash 排除 confirm 字段：预览与确认可共用同一 key。
    · 业务执行完后可再调一次并传 `result=...`，把首次结果补写进占位行
      （不算 replay，便于路由层在业务成功后回填）。
    """
    body = request_body if isinstance(request_body, dict) else {}
    clean = {k: v for k, v in body.items() if k != "confirm"}
    fingerprint = json.dumps(
        clean, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        default=str).encode("utf-8")
    request_hash = hashlib.sha256(fingerprint).hexdigest()

    fam = str(family_id)
    row = conn.execute(
        "SELECT request_hash, result_json FROM idempotency_keys "
        "WHERE key = ? AND family_id = ?", (str(key), fam)).fetchone()

    if row is not None:
        if row["request_hash"] != request_hash:
            raise ApiError(409, "E_IDEMPOTENCY_CONFLICT",
                           "同一幂等键不能用于不同请求，请换新 key")
        # 占位行回填：只有传了 result 且首次结果尚未写入时才补写。
        if result is not UNSET and row["result_json"] is None:
            conn.execute(
                "UPDATE idempotency_keys SET result_json = ? "
                "WHERE key = ? AND family_id = ?",
                (_redact(result), str(key), fam))
            return (db.json_loads(_redact(result)), False)
        return (db.json_loads(row["result_json"]), True)

    stored = None if result is UNSET else _redact(result)
    conn.execute(
        "INSERT INTO idempotency_keys "
        "(key, family_id, action, request_hash, result_json, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (str(key), fam, str(action), request_hash, stored, db.now_str()))
    return (db.json_loads(stored), False)


def tier_of(action: str, affected: int = 1) -> str:
    """确认分档：未知 action → red（fail-closed）。

    affected >= 3 → 至少 yellow；>= 5 → red（压过一切低档）。
    """
    name = str(action or "").strip().lower()
    try:
        count = int(affected)
    except (TypeError, ValueError):
        count = 1

    if name in _GREEN_ACTIONS:
        tier = TIER_GREEN
    elif name in _YELLOW_ACTIONS:
        tier = TIER_YELLOW
    else:
        tier = TIER_RED                      # 未知 / 未登记 → 红档兜底

    if count >= 5:
        return TIER_RED
    if count >= 3 and tier == TIER_GREEN:
        return TIER_YELLOW
    return tier
