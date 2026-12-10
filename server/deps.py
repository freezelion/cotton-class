"""鉴权依赖层：把「登录态」翻译成「家庭上下文」。

身份三层模型（详见 docs/ARCHITECTURE.md）：

  L1 账号层   手机号 + 密码 → 登录 → **定家庭**（一个账号 = 一个家庭）
  L2 成员层   家庭成员是「档案」不是账号（无独立手机号/密码，初始 PIN = 生日）
  L3 操作层   选「我是谁」+ 本人 PIN → **发个人视图票**（TTL 5 分钟，可重复用）

fail-closed：`PUBLIC_API_PATHS` 是**唯一**的公开端点白名单（写死在代码里），
其余 /api/* 一律要登录态。
"""

import time

from fastapi import HTTPException, Request

from . import config, db

# ── 公开端点白名单（写死，改这里 = 改安全边界）────────────
PUBLIC_API_PATHS = frozenset({
    "/api/health",     # 存活探测
    "/api/register",   # 注册（自带限流）
    "/api/login",      # 登录
    # 反馈：公开可提交 + 公开只读列表（"大家的反馈"，与影像站口径一致）。
    # ⚠️ GET 只回白名单字段并做输出脱敏（联系方式绝不出接口）；
    #    POST 自带每 IP 限流。改这里 = 改安全边界，务必同步看 server/feedback.py。
    "/api/feedback",
})

SESSION_COOKIE_NAME = "session_token"


def extract_token(request: Request):
    """从请求里取会话 token：Cookie 优先，其次 `Authorization: Bearer`。"""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        return token.strip()
    auth_header = request.headers.get("authorization") or ""
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return None


def resolve_session(token):
    """解析会话 → 上下文 dict；无效/过期 → None。

    上下文 = {"user": {...}, "family": {...} | None, "family_id": str | None, "token": str}

    滑动续期：剩余有效期不足 `slide_threshold_days()`（默认 7 天）时，
    自动把 expires_at 延到 `slide_renew_days()`（默认 30 天）后。
    """
    if not token:
        return None
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT s.token, s.user_id, s.expires_at, s.last_seen_at, "
            "       u.phone, u.nickname, u.status, u.must_change_password "
            "FROM sessions s JOIN users u ON u.id = s.user_id "
            "WHERE s.token = ?", (token,)).fetchone()
        if not row:
            return None
        if str(row["status"] or "active").strip().lower() != "active":
            return None
        expires_at = db.parse_time(row["expires_at"])
        if expires_at is None or expires_at <= time.time():
            # 已过期 → 清掉这条会话（fail-closed：过期即拒，不续命）
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            return None
        # 滑动续期：剩余不足阈值才延（否则每次请求都写库）
        remaining_days = (expires_at - time.time()) / 86400.0
        if remaining_days < config.slide_threshold_days():
            new_expires = time.time() + config.slide_renew_days() * 86400
            conn.execute(
                "UPDATE sessions SET last_seen_at = ?, expires_at = ? WHERE token = ?",
                (db.now_str(), db.to_time_str(new_expires), token))
            expires_at = new_expires
        fam = conn.execute(
            "SELECT id, name, owner_user_id FROM families WHERE owner_user_id = ?",
            (row["user_id"],)).fetchone()
        return {
            "token": token,
            "user": {
                "id": row["user_id"],
                "phone": row["phone"],
                "nickname": row["nickname"],
                "must_change_password": row["must_change_password"],
            },
            "family": {
                "id": fam["id"],
                "name": fam["name"],
                "owner_user_id": fam["owner_user_id"],
            } if fam else None,
            "family_id": fam["id"] if fam else None,
            "expires_at": db.to_time_str(expires_at),
        }
    finally:
        conn.close()


def current_family(request: Request):
    """FastAPI 依赖：登录态 → 家庭上下文；没有/过期 → 401。"""
    ctx = getattr(request.state, "session_ctx", None)
    if ctx is None:
        ctx = resolve_session(extract_token(request))
        if ctx is None:
            raise HTTPException(
                status_code=401,
                detail={"code": "E_UNAUTHORIZED", "error": "未登录或登录态已过期"})
    if not ctx.get("family_id"):
        raise HTTPException(
            status_code=401,
            detail={"code": "E_NO_FAMILY", "error": "账号未绑定家庭"})
    return ctx


def is_family_owner(ctx, member_row=None) -> bool:
    """当前登录用户是不是这个家庭的管理员（owner）。

    判定口径（两条都算）：
      · 家庭 owner_user_id == 当前 user_id（注册人）
      · 成员档案 is_owner == 1（显式指定的「我」）
    """
    family = ctx.get("family") or {}
    if family.get("owner_user_id") and family["owner_user_id"] == ctx["user"]["id"]:
        return True
    if member_row is not None and int(member_row["is_owner"] or 0) == 1:
        return True
    return False
