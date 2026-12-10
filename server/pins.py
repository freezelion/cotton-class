"""成员 PIN（生日 PIN）与「个人视图票」。

语义（对齐 §39 共用设备认证模型）：
  · **PIN ≈ 身份，不是权限**：验过 PIN = 你现在就是这个人。
  · 默认 PIN = 生日 MMDD（4 位）；命中弱 PIN 黑名单 → 退 YYMMDD（6 位）。
  · 连错 5 次 → 锁 5 分钟（锁定期内**正确 PIN 也拒**）。
  · 验证通过 → 发**个人视图票**（pin_token，TTL 5 分钟，**可重复使用**）。
  · 改 PIN：owner 可改任何人；别人改自己的要带**本人有效票**。

⚠️ 弱 PIN 黑名单取值说明：
   任务书要求「照抄参考实现 auth_mw.py 里的 `_WEAK_PINS`」——但该文件里
   **并没有 `_WEAK_PINS` 这个常量**（已用 grep 全仓确认）。
   本模块改用设计稿 §39 §2.3「禁用 000000 / 111111 / 123456」为基准，
   扩展成 4~8 位数字的常见弱序列集合（见 WEAK_PINS）。
"""

import re
import secrets
import time
from datetime import date

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import JSONResponse

from . import config, db, deps, security

router = APIRouter()

# ── 弱 PIN 黑名单（4~8 位数字）──────────────────────────
WEAK_PINS = frozenset({
    # 4 位
    "0000", "1111", "2222", "3333", "4444", "5555", "6666", "7777", "8888", "9999",
    "1234", "4321", "1212", "6969", "2580", "1122", "1990", "2000", "2020", "1000",
    # 5 位
    "12345", "54321", "11111", "00000",
    # 6 位
    "000000", "111111", "222222", "333333", "444444", "555555", "666666",
    "777777", "888888", "999999", "123456", "654321", "121212", "010101",
    # 7~8 位
    "1234567", "12345678", "11111111", "00000000",
})

PIN_RE = re.compile(r"^\d{4,8}$")


def is_weak_pin(pin) -> bool:
    """这个 PIN 在不在弱名单里。"""
    return str(pin) in WEAK_PINS


def default_pin_for(birth_date) -> str:
    """生日 → 默认 PIN。

    MMDD（4 位）；命中弱名单 → YYMMDD（6 位：年两位 + 月 + 日）。
    退化仍命中弱名单时**照常落库**（is_default=1 表示"还没改过"，界面提示改）。
    """
    if isinstance(birth_date, date):
        y, m, d = birth_date.year, birth_date.month, birth_date.day
    else:
        try:
            parsed = date.fromisoformat(str(birth_date).strip())
        except (TypeError, ValueError):
            return ""
        y, m, d = parsed.year, parsed.month, parsed.day
    mmdd = "%02d%02d" % (m, d)
    if not is_weak_pin(mmdd):
        return mmdd
    return "%02d%02d%02d" % (y % 100, m, d)


def validate_pin(pin):
    """新 PIN 校验：4~8 位数字 + 非弱 PIN。返回 (是否合法, 错误码, 错误描述)。"""
    text = str(pin if pin is not None else "")
    if not PIN_RE.match(text):
        return False, "E_PIN_FORMAT", "PIN 必须是 4~8 位数字"
    if is_weak_pin(text):
        return False, "E_PIN_WEAK", "这个 PIN 太常见，请换一个"
    return True, "", ""


# ── 个人视图票（进程内）──────────────────────────────────
# token → {member_id, family_id, expires_at(epoch)}
_PIN_TOKENS = {}


def _prune_pin_tokens(now=None):
    now = now if now is not None else time.time()
    for token in [t for t, rec in _PIN_TOKENS.items() if rec["expires_at"] <= now]:
        _PIN_TOKENS.pop(token, None)


def issue_pin_token(member_id, family_id, ttl=None):
    """发一张个人视图票（TTL 默认 300 秒，**可重复使用**）。"""
    now = time.time()
    _prune_pin_tokens(now)
    ttl = ttl if ttl is not None else config.pin_token_ttl()
    token = secrets.token_urlsafe(32)
    _PIN_TOKENS[token] = {
        "member_id": member_id,
        "family_id": family_id,
        "expires_at": now + ttl,
    }
    return token, ttl


def verify_pin_token(token, member_id, family_id):
    """票是否有效且属于这个成员/家庭。"""
    if not token:
        return False
    rec = _PIN_TOKENS.get(token)
    if not rec:
        return False
    if rec["expires_at"] <= time.time():
        _PIN_TOKENS.pop(token, None)
        return False
    return rec["member_id"] == member_id and rec["family_id"] == family_id


def reset_pin_tokens():
    """清空所有票（测试用；也是进程重启时的自然状态）。"""
    _PIN_TOKENS.clear()


def ticket_holder(token, family_id):
    """有效票 → 持票人 member_id；票无效/过期/跨家庭 → None。"""
    if not token:
        return None
    rec = _PIN_TOKENS.get(token)
    if not rec:
        return None
    if rec["expires_at"] <= time.time():
        _PIN_TOKENS.pop(token, None)
        return None
    if rec["family_id"] != family_id:
        return None
    return rec["member_id"]


def is_owner_member(conn, member_id) -> bool:
    """这个成员档案是不是 owner（「我」/管理员）。"""
    row = conn.execute("SELECT is_owner FROM members WHERE id = ?",
                       (member_id,)).fetchone()
    return bool(row and int(row["is_owner"] or 0) == 1)


def may_set_pin(conn, ctx, member, token) -> bool:
    """谁能改这个成员的 PIN。

    口径（对齐任务书 §3.4「owner 直接可设任何人；非 owner 需带**该成员本人的**
    有效 pin_token」与 §39「PIN ≈ 身份，不是权限」）：

      · **没有票** → 操作人 = 家庭账号（= owner/管理员）→ 直接可设任何人；
      · **有票** → 操作人 = 持票人：
          - 持票人就是目标成员 → 本人持有效票，可改 ✓
          - 持票人是 owner 成员（管理员）→ 可改任何人 ✓
          - 持票人是**别的**成员（非 owner）→ 改不了别人的 PIN ✗（403）
      · **账号本身不是家庭 owner** → 必须带该成员本人的有效票。
    """
    actor = ticket_holder(token, ctx["family_id"])
    if actor is not None and actor != member["id"]:
        # 操作人是另一个成员：只有 owner 成员能动别人的 PIN
        return is_owner_member(conn, actor)
    if verify_pin_token(token, member["id"], ctx["family_id"]):
        return True                                   # 本人持有效票
    return deps.is_family_owner(ctx, member)          # 家庭账号（管理员）直接可设任何人


def _fail(status_code, code, message):
    return JSONResponse(status_code=status_code,
                        content={"ok": False, "code": code, "error": message})


def _get_member(conn, family_id, member_id):
    """按 (family_id, member_id) 取成员 —— **跨家庭的成员一律查不到**（404）。"""
    return conn.execute(
        "SELECT * FROM members WHERE id = ? AND family_id = ?",
        (member_id, family_id)).fetchone()


# ── 接口 ────────────────────────────────────────────────
@router.post("/api/pin/verify")
def pin_verify(body: dict = Body(default=None), ctx=Depends(deps.current_family)):
    """验证成员 PIN → 发个人视图票。

    失败语义：
      · 成员不存在 / 不属于本家庭 → 404（**两种错不区分**，防探测）
      · 成员没设过 PIN → 400
      · 锁定期内 → 423（**正确 PIN 也拒**）
      · PIN 错 → 401（并累加 fail_count，满 5 次锁定 5 分钟）
    """
    body = body or {}
    member_id = str(body.get("member_id") or "").strip()
    pin = body.get("pin")
    conn = db.connect()
    try:
        member = _get_member(conn, ctx["family_id"], member_id)
        if not member:
            return _fail(404, "E_MEMBER_NOT_FOUND", "成员不存在")
        prow = conn.execute(
            "SELECT * FROM member_pins WHERE member_id = ?", (member_id,)).fetchone()
        if not prow:
            return _fail(400, "E_NO_PIN", "该成员还没有设置 PIN")
        # 锁定中 → 423（正确 PIN 也不放行）
        locked_until = db.parse_time(prow["locked_until"])
        if locked_until is not None and locked_until > time.time():
            return _fail(423, "E_PIN_LOCKED", "PIN 已锁定，请稍后再试")
        if not security.verify_password(str(pin if pin is not None else ""), prow["pin_hash"]):
            fail_count = int(prow["fail_count"] or 0) + 1
            lock_minutes = config.pin_lock_minutes()
            locked_until = None
            if fail_count >= config.pin_fail_limit():
                locked_until = db.to_time_str(time.time() + lock_minutes * 60)
            conn.execute(
                "UPDATE member_pins SET fail_count = ?, locked_until = ?, updated_at = ? "
                "WHERE member_id = ?",
                (fail_count, locked_until, db.now_str(), member_id))
            return _fail(401, "E_PIN_INCORRECT", "PIN 不对")
        # 成功：清零失败计数与锁，发票
        conn.execute(
            "UPDATE member_pins SET fail_count = 0, locked_until = NULL, updated_at = ? "
            "WHERE member_id = ?", (db.now_str(), member_id))
    finally:
        conn.close()
    token, ttl = issue_pin_token(member_id, ctx["family_id"])
    return {"ok": True, "pin_token": token, "expires_in": ttl}


@router.post("/api/demo/session")
def demo_session(body: dict = Body(default=None), ctx=Depends(deps.current_family)):
    """**演示专用**：为演示家庭的户主直接签发个人视图票（免 PIN）。

    用途：登录页「一键体验演示」——访客不该被要求知道演示账号成员的生日 PIN。
    只对**演示家庭**生效（family 名 = 棉花家（演示）），且必须是该家庭的 owner；
    其它家庭调用一律 404（不泄露该端点存在）。

    返回 pin_token（与 /api/pin/verify 同款，TTL 同款），前端当作已选身份处理。
    """
    family = ctx.get("family") or {}
    if str(family.get("name") or "") != config.demo_family_name():
        return JSONResponse(status_code=404, content={"ok": False, "error": "Not Found"})
    conn = db.connect()
    try:
        owner = conn.execute(
            "SELECT id FROM members WHERE family_id=? AND is_owner=1 LIMIT 1",
            (ctx["family_id"],)).fetchone()
    finally:
        conn.close()
    if not owner:
        return JSONResponse(status_code=404, content={"ok": False, "error": "Not Found"})
    token, ttl = issue_pin_token(owner["id"], ctx["family_id"])
    return {"ok": True, "pin_token": token, "expires_in": ttl,
            "member_id": owner["id"], "member_name": "演示家长"}


@router.post("/api/pins/{member_id}/set")
def pin_set(member_id: str, request: Request, body: dict = Body(default=None),
            ctx=Depends(deps.current_family)):
    """设置/修改某成员的 PIN。

    授权：owner（家庭管理员）可改任何人；**以某成员身份**（持该成员的有效票）
    只能改自己的 PIN（请求头 `X-Pin-Token` 或 body 里的 `pin_token`）。
    """
    body = body or {}
    new_pin = body.get("new_pin")
    ok, code, message = validate_pin(new_pin)
    if not ok:
        return _fail(400, code, message)
    conn = db.connect()
    try:
        member = _get_member(conn, ctx["family_id"], member_id)
        if not member:
            return _fail(404, "E_MEMBER_NOT_FOUND", "成员不存在")
        token = body.get("pin_token")
        if not token and request is not None:
            token = request.headers.get("X-Pin-Token")
        if not may_set_pin(conn, ctx, member, token):
            return _fail(403, "E_PIN_REQUIRED", "需要该成员本人的 PIN 验证票")
        conn.execute(
            "INSERT INTO member_pins (member_id, pin_hash, is_default, fail_count, "
            "                          locked_until, updated_at, updated_by) "
            "VALUES (?, ?, 0, 0, NULL, ?, ?) "
            "ON CONFLICT(member_id) DO UPDATE SET pin_hash = excluded.pin_hash, "
            "  is_default = 0, fail_count = 0, locked_until = NULL, "
            "  updated_at = excluded.updated_at, updated_by = excluded.updated_by",
            (member_id, security.hash_password(str(new_pin)), db.now_str(), ctx["user"]["id"]))
    finally:
        conn.close()
    return {"ok": True, "member_id": member_id}


@router.get("/api/pins/{member_id}/status")
def pin_status(member_id: str, ctx=Depends(deps.current_family)):
    """查询某成员的 PIN 状态（owner 可见）。

    ⚠️ **永远不返回 PIN 值**（只回 is_default / locked_until / fail_count）。
    """
    conn = db.connect()
    try:
        member = _get_member(conn, ctx["family_id"], member_id)
        if not member:
            return _fail(404, "E_MEMBER_NOT_FOUND", "成员不存在")
        if not deps.is_family_owner(ctx, member):
            return _fail(403, "E_FORBIDDEN", "只有家庭管理员可以查看")
        prow = conn.execute(
            "SELECT is_default, fail_count, locked_until FROM member_pins WHERE member_id = ?",
            (member_id,)).fetchone()
    finally:
        conn.close()
    return {
        "ok": True,
        "member_id": member_id,
        "has_pin": bool(prow),
        "is_default": bool(prow["is_default"]) if prow else False,
        "fail_count": int(prow["fail_count"] or 0) if prow else 0,
        "locked_until": prow["locked_until"] if prow else None,
    }
