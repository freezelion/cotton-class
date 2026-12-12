"""宠物养成路由（116 / P2）：state / action / events + 棉铃商店（S3）五个端点。

硬约束（任务书 §1.2 / §2.2）：
  1. `ctx=Depends(deps.current_family)` 必须带；三个端点都不进 PUBLIC_API_PATHS，
     中间件 + 依赖双保险，未登录一律 401（不返回任何状态字段）。
  2. member_id 只从会话 family_id 反查本家庭的 owner 成员，**绝不读请求参数里的
     member_id / family_id**（与 Q10 越权洞同源）。
  3. 异常吞掉返回默认信封，不弹错、不出 5xx；照抄 intent_routes 的静默形态。
  4. 响应统一 `{ok, data:{...}}`，裸形状在前端 api() 里会变 undefined。
"""
import logging
import time

from fastapi import APIRouter, Body, Depends

from . import agent_guard, auth, db, deps, pet, pet_persona, pet_say, pet_shop
from .helpers import ApiError

_LOG = logging.getLogger(__name__)

router = APIRouter()


def _close(conn):
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass


def _member_of(conn, ctx):
    """当前家庭成员：只按服务端 family_id 反查，请求里传什么 id 都不看。"""
    row = conn.execute(
        "SELECT id FROM members WHERE family_id = ? AND is_owner = 1 "
        "ORDER BY created_at, id LIMIT 1", (str(ctx["family_id"]),)
    ).fetchone()
    return str(row["id"]) if row and row["id"] else ""


@router.get("/api/pet/state")
def pet_state(ctx=Depends(deps.current_family)):
    """首屏一次拿全：阶段 / 棉铃 / 情绪 / 可喂 / 上次互动 / 互动天数。"""
    conn = None
    try:
        conn = db.connect()
        member_id = _member_of(conn, ctx)
        if not member_id:
            return {"ok": True, "data": pet.default_state()}
        return {"ok": True, "data": pet.state_data(conn, member_id, pet_id="main")}
    except Exception:
        _LOG.debug("宠物状态读取失败，回落默认值", exc_info=True)
        return {"ok": True, "data": pet.default_state()}
    finally:
        _close(conn)


@router.get("/api/pet/say")
def pet_say_line(kind: str = "", ctx=Depends(deps.current_family)):
    """棉棉说一句话。

    · **不带 kind**（旧通道）：主界面随机招呼语，返回扁平 {ok,text,stale,pool}，行为零变化。
    · **带 kind**（pet/feed/evolve/weak/rebirth/daily）：反馈语，返回
      `{ok:true,data:{text,personality}}`；只读池 + 后台补货，LLM 不可达给预置文案。
    """
    kind = str(kind or "").strip().lower()
    members = auth.list_members(ctx["family_id"])
    if kind in pet_persona.SUPPORTED_KINDS:
        conn = None
        personality = ""
        try:
            conn = db.connect()
            member_id = _member_of(conn, ctx)
            personality = (pet_persona.personality_of(conn, member_id) if member_id
                           else pet_persona.assign_personality(ctx["family_id"]))
            facts = pet_persona._facts(conn, ctx["family_id"], members, member_id)
            out = pet_persona.ensure(ctx["family_id"], members, kind, personality, facts)
            return {"ok": True, "data": {
                "text": out.get("text") or "", "personality": out.get("personality") or personality,
            }}
        except Exception:
            _LOG.debug("反馈语读取失败，回落预置文案", exc_info=True)
            return {"ok": True, "data": {
                "text": pet_persona._pick_fallback(kind),
                "personality": personality or pet_persona.assign_personality(ctx["family_id"]),
            }}
        finally:
            _close(conn)

    # ── 旧通道（无 kind）：招呼语，保持原响应形状与语义 ──
    try:
        out = pet_say.ensure(ctx["family_id"], members)
    except Exception:
        return {"ok": True, "text": "", "stale": False, "pool": 0}
    if out.get("stale"):
        try:
            pet_say.ensure_background(ctx["family_id"], members)
        except Exception:
            pass
    return {"ok": True, "text": out.get("text") or "",
            "stale": bool(out.get("stale")), "pool": int(out.get("pool") or 0)}


@router.post("/api/pet/action")
def pet_action(body: dict = Body(default=None), ctx=Depends(deps.current_family)):
    """一次互动：pet / feed（兼供 open_chat / confirm / checkin 上报）。

    body 里的 member_id / family_id 一律忽略；身份只认会话。
    """
    body = body if isinstance(body, dict) else {}
    kind = body.get("kind")
    dedup_key = str(body.get("dedup_key") or "") or None
    conn = None
    try:
        conn = db.connect()
        member_id = _member_of(conn, ctx)
        if not member_id:
            return {"ok": True, "data": pet.default_state()}
        data = pet.perform_action(
            conn, ctx["family_id"], member_id, kind, dedup_key=dedup_key,
            pet_id="main")
        return {"ok": True, "data": data}
    except Exception:
        _LOG.debug("宠物动作失败，回落默认值", exc_info=True)
        return {"ok": True, "data": pet.default_state()}
    finally:
        _close(conn)


@router.get("/api/pet/events")
def pet_events(days: int = 14, ctx=Depends(deps.current_family)):
    """互动流水：默认 14 天，上限 90 天；只回三个白名单字段。"""
    conn = None
    try:
        try:
            span = max(1, min(90, int(days)))
        except (TypeError, ValueError):
            span = 14
        since = db.to_time_str(time.time() - span * pet.DAY_SEC)
        conn = db.connect()
        member_id = _member_of(conn, ctx)
        if not member_id:
            return {"ok": True, "data": {"items": []}}
        rows = conn.execute(
            "SELECT kind, amount, created_at FROM ai_pet_events "
            "WHERE member_id = ? AND created_at >= ? "
            "ORDER BY created_at DESC, id DESC LIMIT 200",
            (member_id, since),
        ).fetchall()
        items = [{
            "kind": str(row["kind"] or ""),
            "amount": int(row["amount"] or 0),
            "created_at": str(row["created_at"] or ""),
        } for row in rows]
        return {"ok": True, "data": {"items": items}}
    except Exception:
        _LOG.debug("宠物流水读取失败，回落空列表", exc_info=True)
        return {"ok": True, "data": {"items": []}}
    finally:
        _close(conn)
