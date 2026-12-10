"""界面偏好路由（P4-A / U2）：GET / POST /api/ui/prefs。

硬约束（任务书 §0）：

1. **两层作用域**：用户级（member_id）+ 设备级兜底（device_id），**没有家庭级**。
   成员归属唯一家庭，路由只认会话里的 family_id：请求体 / query 传来的
   member_id 必须属于本家庭，否则 404（跨家庭不可见，且不泄露存在性）。
2. **只存白名单**：合并 / 过滤全部复用 `ui_prefs.apply_patch`；非法键值静默忽略。
3. **故障不可见**：读失败返回 DEFAULTS + source='default'，写失败 `ok=False`，
   都不抛 5xx；不新增公开端点（中间件 + `Depends(current_family)` 双保险）。
4. **写操作落 P2 审计**：复用 `ui_prefs.set_prefs`（内部 `agent_guard.record`，
   channel='ui_prefs'），family_id / actor_id 只从服务端会话取。
5. 不引入新依赖；时间字符串由既有 db.now_str 生成（+08:00 语义）。
"""

import logging

from fastapi import APIRouter, Body, Depends, HTTPException

from . import db, deps, ui_prefs

_LOG = logging.getLogger(__name__)

router = APIRouter()


def _close(conn):
    """连接关闭失败也静默：故障不可见。"""
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass


def _actor_id(ctx):
    """审计 actor 只从服务端会话取；请求体里的 id / 名字一律不信。"""
    return (ctx.get("user") or {}).get("id") or ""


def _resolve_member(conn, ctx, raw):
    """把请求里的 member_id 钉死在本家庭内；没传则回落到本家庭的 owner 成员。

    跨家庭 / 不存在的成员一律 404（同文案，不泄露存在性）。
    注册流程保证每个家庭至少有一位 is_owner=1 的成员。
    """
    family_id = ctx["family_id"]
    if raw:
        row = conn.execute(
            "SELECT id FROM members WHERE id = ? AND family_id = ?",
            (str(raw), str(family_id)),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Not Found")
        return str(raw)
    row = conn.execute(
        "SELECT id FROM members WHERE family_id = ? AND is_owner = 1 "
        "ORDER BY created_at, id LIMIT 1",
        (str(family_id),),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Not Found")
    return str(row["id"])


def _source_of(conn, member_id, device_id):
    """生效来源：user / device / default。只读，失败回落 default。"""
    try:
        row = conn.execute(
            "SELECT scope FROM user_ui_prefs WHERE member_id = ? AND scope = 'user'",
            (str(member_id),),
        ).fetchone()
        if row is not None:
            return "user"
        if device_id:
            dev = str(device_id)
            row = conn.execute(
                "SELECT scope FROM user_ui_prefs "
                "WHERE scope = 'device' AND (device_id = ? OR member_id = ?) "
                "ORDER BY CASE WHEN device_id = ? THEN 0 ELSE 1 END, "
                "updated_at DESC, member_id DESC LIMIT 1",
                (dev, dev, dev),
            ).fetchone()
            if row is not None:
                return "device"
    except Exception:
        _LOG.debug("偏好来源读取失败，按 default 处理", exc_info=True)
    return "default"


@router.get("/api/ui/prefs")
def ui_prefs_get(member_id: str = None, device_id: str = None,
                 ctx=Depends(deps.current_family)):
    """当前用户的完整偏好 + 生效来源；读取失败用 DEFAULTS，不影响页面。"""
    dev = str(device_id) if device_id else None
    mid = str(member_id) if member_id else ""
    conn = None
    try:
        conn = db.connect()
        mid = _resolve_member(conn, ctx, mid)
        prefs = ui_prefs.get_prefs(mid, dev)
        source = _source_of(conn, mid, dev)
        return {"ok": True, "prefs": prefs, "source": source,
                "member_id": mid, "device_id": dev}
    except HTTPException:
        raise
    except Exception:
        _LOG.debug("偏好读取失败，回落默认值", exc_info=True)
        return {"ok": True, "prefs": dict(ui_prefs.DEFAULTS), "source": "default",
                "member_id": mid, "device_id": dev}
    finally:
        _close(conn)


@router.post("/api/ui/prefs")
def ui_prefs_post(body: dict = Body(default=None),
                  ctx=Depends(deps.current_family)):
    """更新偏好：body 支持 {"patch": {...}} 或顶层直接给键值。

    member_id / device_id 是定位参数，**不当作偏好键**；其余键交给
    ui_prefs.set_prefs 按白名单过滤，非法键值静默忽略。写入 + 审计同事务。
    """
    body = body if isinstance(body, dict) else {}
    mid = str(body.get("member_id") or "")
    dev = str(body.get("device_id") or "") or None
    # 接受三种形状（实测教训：外部调用方第一反应是包一层 "prefs"）：
    #   ① {"patch": {...}}        ② {"prefs": {...}}        ③ 顶层直接给键值
    raw_patch = None
    for _wrapper in ("patch", "prefs"):
        if isinstance(body.get(_wrapper), dict):
            raw_patch = body[_wrapper]
            break
    if raw_patch is None:
        raw_patch = {key: value for key, value in body.items()
                     if key not in ("member_id", "device_id")}
    patch = raw_patch if isinstance(raw_patch, dict) else {}

    conn = None
    try:
        conn = db.connect()
        mid = _resolve_member(conn, ctx, mid)
        merged = ui_prefs.set_prefs(
            mid, dev, patch,
            family_id=ctx["family_id"], actor_id=_actor_id(ctx), conn=conn,
        )
        return {"ok": True, "prefs": merged, "source": "user",
                "member_id": mid, "device_id": dev}
    except HTTPException:
        raise
    except Exception:
        _LOG.debug("偏好写入失败，已静默", exc_info=True)
        return {"ok": False,
                "prefs": ui_prefs.apply_patch(ui_prefs.get_prefs(mid, dev), patch),
                "source": "default", "member_id": mid, "device_id": dev}
    finally:
        _close(conn)
