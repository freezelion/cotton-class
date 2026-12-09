"""家庭成员自助维护：新增 / 编辑 / 归档恢复。

事故根因：前端 me 页调 POST/PUT/DELETE /api/members，后端从未实现 →
FastAPI 无匹配路由 → 落到静态兜底 mount（只认 GET）→ 405 Method Not Allowed。
注册时批量建成员走 auth.create_family_account，所以此前测试没覆盖单成员维护路径。

复用 auth._validate_member / _normalize_avatar / pins.default_pin_for，语义与注册一致。
"""
import uuid
from datetime import date, datetime

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from . import auth, db, deps, pins, security

router = APIRouter()


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _owned_member(conn, family_id, member_id):
    row = conn.execute("SELECT * FROM members WHERE id=? AND family_id=?",
                       (member_id, family_id)).fetchone()
    if not row:
        # 跨家庭/不存在同文案，不泄露存在性
        raise HTTPException(status_code=404, detail="Not Found")
    return row


def _default_pin(conn, member_id, birth_date, user_id):
    """新成员默认 PIN = 生日；与注册批量建成员同一函数。"""
    pin = pins.default_pin_for(birth_date)
    if not pin:
        return
    conn.execute(
        "INSERT OR REPLACE INTO member_pins(member_id,pin_hash,is_default,fail_count,locked_until,updated_at,updated_by) "
        "VALUES(?,?,1,0,NULL,?,?)",
        (member_id, security.hash_password(pin), _now(), user_id))


@router.post("/api/members")
def create_member(request: Request, body: dict = Body(default=None),
                  ctx=Depends(deps.current_family)):
    """新增成员：姓名/关系/生日/角色/头像；生日即默认 PIN。"""
    raw = body or {}
    item, err = auth._validate_member(raw, 0)
    if err:
        raise HTTPException(status_code=400, detail={"code": err[0], "error": err[1]})
    family = ctx["family_id"]
    conn = db.connect()
    try:
        mid = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO members(id,family_id,name,relation,birth_date,role,is_owner,avatar,created_at) "
            "VALUES(?,?,?,?,?,?,0,?,?)",
            (mid, family, item["name"], item.get("relation"), item["birth_date"],
             item.get("role", "student"), item.get("avatar"), _now()))
        if item.get("birth_date"):
            _default_pin(conn, mid, item["birth_date"], ctx["user"]["id"])
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "member": next(m for m in auth.list_members(family) if m["id"] == mid)}


@router.put("/api/members/{member_id}")
def update_member(member_id: str, body: dict = Body(default=None),
                  ctx=Depends(deps.current_family)):
    """编辑成员：只更新传来的字段；改生日同步重置默认 PIN。"""
    raw = body or {}
    conn = db.connect()
    try:
        _owned_member(conn, ctx["family_id"], member_id)
        sets, vals = [], []
        for key, col in (("name", "name"), ("relation", "relation"),
                         ("birth_date", "birth_date"), ("role", "role")):
            if key in raw:
                if key == "name" and not str(raw[key] or "").strip():
                    raise HTTPException(status_code=400,
                                        detail={"code": "E_MEMBER_NAME", "error": "名字不能为空"})
                if key == "birth_date" and raw[key]:
                    try:
                        date.fromisoformat(str(raw[key]).strip())
                    except (TypeError, ValueError):
                        raise HTTPException(status_code=400,
                                            detail={"code": "E_BIRTH_DATE", "error": "生日格式不对"})
                sets.append(f"{col}=?")
                vals.append(raw[key])
        if "avatar" in raw:
            sets.append("avatar=?")
            vals.append(auth._normalize_avatar(raw["avatar"]))
        if sets:
            vals += [member_id, ctx["family_id"]]
            conn.execute(f"UPDATE members SET {','.join(sets)} WHERE id=? AND family_id=?", vals)
        if "birth_date" in raw and raw["birth_date"]:
            _default_pin(conn, member_id, raw["birth_date"], ctx["user"]["id"])
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "member": next(
        m for m in auth.list_members(ctx["family_id"]) if m["id"] == member_id)}


@router.delete("/api/members/{member_id}")
def archive_member(member_id: str, body: dict = Body(default=None),
                   ctx=Depends(deps.current_family)):
    """归档 / 取消归档。archived=false 恢复；历史课次不动。"""
    restore = bool((body or {}).get("archived") is False)
    conn = db.connect()
    try:
        _owned_member(conn, ctx["family_id"], member_id)
        conn.execute("UPDATE members SET archived_at=? WHERE id=? AND family_id=?",
                     (None if restore else _now(), member_id, ctx["family_id"]))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "archived": not restore}
