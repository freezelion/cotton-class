"""账号体系：一家一号（手机号 + 密码）+ 家庭成员档案 + 生日 PIN 初始化。

账号语义（产品核心，勿改）：
  · **一家人一个账号**（手机号 + 密码）→ 登录即"定家庭"。
  · 家庭成员是「档案」不是账号：没有独立手机号/密码，初始 PIN = 生日 MMDD。
  · 登录后选成员 + 本人 PIN → 定"操作人"（见 pins.py）。

注册是**单事务**：user → family → members → 每个成员的默认生日 PIN，
任何一步失败**整体回滚，一行都不留**。
"""

import re
import secrets
import sqlite3
import time
import uuid
from datetime import date

from fastapi import APIRouter, Body, Depends, Request, Response
from fastapi.responses import JSONResponse

from . import config, db, deps, pins, security

router = APIRouter()

PHONE_RE = re.compile(r"^1[3-9]\d{9}$")
MIN_PASSWORD_LENGTH = 6

# 角色归一（业务层归一，不靠 CHECK 拦；CHECK 只写在 CREATE TABLE 里）
ROLE_ALIASES = {
    "parent": "parent", "家长": "parent",
    "student": "student", "学生": "student", "孩子": "student",
}


def _fail(status_code, code, message):
    return JSONResponse(status_code=status_code,
                        content={"ok": False, "code": code, "error": message})


def normalize_role(raw):
    """角色归一；非法值返回 None（调用方回 400）。"""
    text = str(raw if raw is not None else "").strip().lower()
    if not text:
        return "student"
    return ROLE_ALIASES.get(text)


# ── 注册限流（进程内计数）────────────────────────────────
# 同 IP 每小时注册次数上限；0 = 关闭（自部署友好），官方托管实例设 5。
_REG_ATTEMPTS = {}


def check_register_rate(ip):
    """返回 (是否放行, 建议等待秒数)。"""
    limit = config.reg_rate_per_hour()
    if limit <= 0:
        return True, 0
    now = time.time()
    hits = [t for t in _REG_ATTEMPTS.get(ip, []) if now - t < 3600]
    if len(hits) >= limit:
        _REG_ATTEMPTS[ip] = hits
        return False, int(3600 - (now - hits[0])) + 1
    hits.append(now)
    _REG_ATTEMPTS[ip] = hits
    return True, 0


def reset_register_rate():
    """清空限流计数（测试用）。"""
    _REG_ATTEMPTS.clear()


# ── 建号 ────────────────────────────────────────────────
def create_family_account(phone, password, nickname=None, family_name=None, members=None):
    """单事务建号：user → family → members → 每个成员的默认生日 PIN。

    返回 {"user_id", "family_id", "members": [...]}
    """
    now = db.now_str()
    user_id = str(uuid.uuid4())
    family_id = str(uuid.uuid4())
    created_members = []
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO users (id, phone, password_hash, nickname, status, "
            "                    must_change_password, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'active', 0, ?, ?)",
            (user_id, phone, security.hash_password(password),
             nickname or None, now, now))
        fam_name = family_name or ("%s的家" % (nickname or phone))
        conn.execute(
            "INSERT INTO families (id, name, owner_user_id, created_at) VALUES (?, ?, ?, ?)",
            (family_id, fam_name, user_id, now))
        for member in members:
            member_id = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO members (id, family_id, name, relation, birth_date, role, "
                "                        is_owner, avatar_color, avatar, archived_at, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, NULL, ?)",
                (member_id, family_id, member["name"], member.get("relation"),
                 member.get("birth_date"), member["role"],
                 1 if member.get("is_owner") else 0,
                 member.get("avatar"), now))
            birth_date = member.get("birth_date")
            if birth_date:
                default_pin = pins.default_pin_for(birth_date)
                conn.execute(
                    "INSERT INTO member_pins (member_id, pin_hash, is_default, fail_count, "
                    "                          locked_until, updated_at, updated_by) "
                    "VALUES (?, ?, 1, 0, NULL, ?, ?)",
                    (member_id, security.hash_password(default_pin), now, user_id))
            created_members.append({
                "id": member_id, "name": member["name"], "relation": member.get("relation"),
                "birth_date": birth_date, "role": member["role"],
                "is_owner": 1 if member.get("is_owner") else 0,
                "has_default_pin": bool(birth_date),
                "avatar": member.get("avatar"),
            })
    return {"user_id": user_id, "family_id": family_id, "members": created_members}


def _normalize_avatar(raw):
    """头像归一：只留**一个** emoji，脏值 → None（不抛异常）。

    · None / 空串 / 非字符串 → None（缺省 = 前端回落首字头像）；
    · 取**第一个**字符（多贴了只认第一个）；
    · 区域指示符（国旗类，2 个码位）特殊处理，别截成半个；
    · 老 payload（没有 avatar 字段）→ None，向后兼容。
    """
    if raw is None:
        return None
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    first = text[0]
    if "🇦" <= first <= "🇿" and len(text) > 1:
        return text[:2]
    return first


def _validate_member(raw, index):
    """校验并归一一个成员。返回 (归一后的成员, None) 或 (None, 错误信息)。"""
    if not isinstance(raw, dict):
        return None, ("E_MEMBER_INVALID", "第 %d 个成员格式不对" % (index + 1))
    name = str(raw.get("name") or "").strip()
    if not name:
        return None, ("E_MEMBER_NAME", "第 %d 个成员的名字不能为空" % (index + 1))
    birth_raw = raw.get("birth_date")
    try:
        birth = date.fromisoformat(str(birth_raw).strip())
    except (TypeError, ValueError):
        return None, ("E_BIRTH_DATE",
                      "第 %d 个成员的 birth_date 必须是 YYYY-MM-DD" % (index + 1))
    if birth > date.today():
        return None, ("E_BIRTH_FUTURE",
                      "第 %d 个成员的 birth_date 不能是未来日期" % (index + 1))
    role = normalize_role(raw.get("role"))
    if role is None:
        return None, ("E_ROLE",
                      "第 %d 个成员的 role 只能是 student 或 parent" % (index + 1))
    relation = _normalize_relation(raw.get("relation"))
    return {
        "name": name,
        "relation": relation,
        "birth_date": birth.isoformat(),
        "role": role,
        "is_owner": bool(raw.get("is_owner")),
        "avatar": _normalize_avatar(raw.get("avatar")),
    }, None


def _normalize_relation(raw):
    """关系文案归一：**英文枚举绝不存进库、也绝不显示给用户**。

    历史事故：注册页某些路径把 role 枚举（parent/child…）当成 relation 存了下来，
    于是「我的」页直接渲染出 "parent" 这种内部字段名。
    这里把常见英文枚举映射成中文；已是中文的（妈妈/女儿/哥哥…）原样保留。
    """
    text = str(raw or "").strip()
    if not text:
        return None
    mapping = {
        "parent": "家长", "father": "爸爸", "dad": "爸爸", "mother": "妈妈", "mom": "妈妈",
        "child": "孩子", "son": "儿子", "daughter": "女儿", "brother": "哥哥", "sister": "姐姐",
        "grandpa": "爷爷", "grandma": "奶奶", "maternal_grandpa": "外公",
        "maternal_grandma": "外婆", "student": "学生", "guardian": "监护人", "family": "家人",
    }
    return mapping.get(text.lower(), text)


def authenticate(phone, password):
    """校验手机号 + 密码；成功返回 user dict，失败返回 None。"""
    if not phone or password is None:
        return None
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT id, phone, password_hash, nickname, must_change_password, status "
            "FROM users WHERE phone = ?", (phone,)).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    if str(row["status"] or "active").strip().lower() != "active":
        return None
    if not security.verify_password(str(password), row["password_hash"]):
        return None
    return {
        "id": row["id"], "phone": row["phone"], "nickname": row["nickname"],
        "must_change_password": row["must_change_password"],
    }


def issue_session(user_id, device="web"):
    """签发会话（30 天）。返回 token。"""
    token = secrets.token_urlsafe(32)
    now = time.time()
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO sessions (token, user_id, device, created_at, expires_at, last_seen_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (token, user_id, device,
             db.to_time_str(now),
             db.to_time_str(now + config.session_days() * 86400),
             db.to_time_str(now)))
    finally:
        conn.close()
    return token


def revoke_session(token):
    """删会话（登出）。"""
    if not token:
        return
    conn = db.connect()
    try:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    finally:
        conn.close()


def list_members(family_id):
    """按家庭列出成员（含 has_default_pin 标记）。"""
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT m.id, m.name, m.relation, m.birth_date, m.role, m.is_owner, "
            "       m.avatar_color, m.avatar, m.archived_at, "
            "       (p.member_id IS NOT NULL AND p.is_default = 1) AS has_default_pin "
            "FROM members m LEFT JOIN member_pins p ON p.member_id = m.id "
            "WHERE m.family_id = ? ORDER BY m.created_at, m.id", (family_id,)).fetchall()
    finally:
        conn.close()
    return [{
        "id": r["id"], "name": r["name"], "relation": r["relation"],
        "birth_date": r["birth_date"], "role": r["role"], "is_owner": r["is_owner"],
        "avatar_color": r["avatar_color"], "avatar": r["avatar"],
        "archived_at": r["archived_at"],
        "has_default_pin": bool(r["has_default_pin"]),
    } for r in rows]


# ── 接口 ────────────────────────────────────────────────
def client_ip(request) -> str:
    """真实客户端 IP。默认只认 socket 对端；COTTON_TRUST_PROXY=1（官方实例
    在 nginx 后）时取 X-Forwarded-For 第一段。头部可伪造，故开关默认关。"""
    if config.trust_proxy():
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            return xff.split(",")[0].strip() or "unknown"
    return request.client.host if request.client else "unknown"


@router.post("/api/register")
def register(request: Request, body: dict = Body(default=None)):
    """注册一家一号。

    body: {phone, password(≥6), nickname?, family_name?,
           members: [{name, relation?, birth_date, role}]}
    """
    ip = client_ip(request)
    allowed, retry_after = check_register_rate(ip)
    if not allowed:
        return _fail(429, "E_RATE_LIMIT",
                     "注册太频繁，请 %d 秒后再试" % retry_after)
    body = body or {}
    phone = str(body.get("phone") or "").strip()
    password = body.get("password")
    if not PHONE_RE.match(phone):
        return _fail(400, "E_PHONE", "手机号格式不对")
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        return _fail(400, "E_PASSWORD", "密码至少 %d 位" % MIN_PASSWORD_LENGTH)
    nickname = str(body.get("nickname") or "").strip() or None
    family_name = str(body.get("family_name") or "").strip() or None
    raw_members = body.get("members")
    if raw_members is None:
        raw_members = []
    if not isinstance(raw_members, list):
        return _fail(400, "E_MEMBERS", "members 必须是数组")
    members, err = [], None
    for index, raw in enumerate(raw_members):
        normalized, error = _validate_member(raw, index)
        if error:
            code, message = error
            return _fail(400, code, message)
        members.append(normalized)
    # 必须有且只有一个 owner：输入里没显式指定 → 服务端补一个「我」
    owners = [m for m in members if m["is_owner"]]
    if len(owners) > 1:
        return _fail(400, "E_OWNER", "只能有一个 owner 成员")
    if not owners:
        members.append({
            "name": nickname or "家长",
            "relation": "parent",
            "birth_date": None,      # 服务端补的 owner 没有生日 → 没有默认 PIN
            "role": "parent",
            "is_owner": True,
        })
    else:
        owners[0]["is_owner"] = True
    try:
        result = create_family_account(phone, password, nickname, family_name, members)
    except sqlite3.IntegrityError as exc:           # 手机号重复 → 唯一约束冲突
        if "phone" in str(exc):
            return _fail(409, "E_PHONE_EXISTS", "这个手机号已经注册过了")
        raise
    return {
        "ok": True,
        "user_id": result["user_id"],
        "family_id": result["family_id"],
        "members": result["members"],
    }


@router.post("/api/login")
def login(response: Response, body: dict = Body(default=None)):
    """登录：手机号 + 密码 → 会话 token（Cookie + body 双给）。

    密码错 / 用户不存在 → **同一个 401 同一个文案**（防账号枚举）。
    """
    body = body or {}
    phone = str(body.get("phone") or "").strip()
    password = body.get("password")
    user = authenticate(phone, password)
    if not user:
        return _fail(401, "E_AUTH_FAILED", "手机号或密码错误")
    token = issue_session(user["id"], device=str(body.get("device") or "web"))
    expires_at = db.to_time_str(time.time() + config.session_days() * 86400)
    response.set_cookie(
        deps.SESSION_COOKIE_NAME, token, httponly=True, samesite="lax",
        max_age=config.session_days() * 86400, path="/")
    conn = db.connect()
    try:
        fam = conn.execute(
            "SELECT id, name FROM families WHERE owner_user_id = ?",
            (user["id"],)).fetchone()
    finally:
        conn.close()
    return {
        "ok": True,
        "token": token,
        "expires_at": expires_at,
        "user": {"id": user["id"], "phone": user["phone"], "nickname": user["nickname"]},
        "family": {"id": fam["id"], "name": fam["name"]} if fam else None,
    }


@router.get("/api/me")
def me(ctx=Depends(deps.current_family)):
    """我：账号 + 家庭 + 全部成员（含 has_default_pin）。"""
    family = ctx.get("family") or {}
    return {
        "ok": True,
        "user": ctx["user"],
        "family": {"id": family.get("id"), "name": family.get("name")},
        "members": list_members(ctx["family_id"]),
        "expires_at": ctx.get("expires_at"),
    }


@router.post("/api/logout")
def logout(ctx=Depends(deps.current_family)):
    """登出：删掉当前会话。"""
    revoke_session(ctx["token"])
    return {"ok": True}
