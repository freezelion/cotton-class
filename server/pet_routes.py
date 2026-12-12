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

from . import agent_guard, auth, db, deps, pet, pet_birth, pet_persona, pet_say, pet_shop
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


def _pet_of(conn, member_id, pet_id) -> str:
    """请求里的 pet_id 只认**已存在的宠物**；乱传的（含伪造 id）一律回落 main。

    ★ S4：不校验的话，action 里带任意 pet_id 会凭空造出一只「野宠物」状态行
    （还能白拿 checkin 铃），必须在路由层挡住。
    """
    pid = str(pet_id or "").strip() or "main"
    if pid == "main":
        return "main"
    try:
        row = conn.execute(
            "SELECT 1 FROM ai_pet_state WHERE member_id = ? AND pet_id = ? AND scope = ?",
            (str(member_id), pid, pet.SCOPE),
        ).fetchone()
    except Exception:
        row = None
    return pid if row else "main"


@router.get("/api/pet/state")
def pet_state(pet_id: str = "", ctx=Depends(deps.current_family)):
    """首屏一次拿全：阶段 / 棉铃 / 情绪 / 可喂 / 上次互动 / 互动天数。

    ★ S4：支持 ?pet_id=xxx 查看某只宝宝（不传 = main）；乱传回落 main。
    """
    conn = None
    try:
        conn = db.connect()
        member_id = _member_of(conn, ctx)
        if not member_id:
            return {"ok": True, "data": pet.default_state()}
        pid = _pet_of(conn, member_id, pet_id)
        return {"ok": True, "data": pet.state_data(conn, member_id, pet_id=pid)}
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
        # ★ S4：互动作用于请求指定的宠物（默认 main；伪造 id 回落 main）
        pid = _pet_of(conn, member_id, body.get("pet_id"))
        data = pet.perform_action(
            conn, ctx["family_id"], member_id, kind, dedup_key=dedup_key,
            pet_id=pid)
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


# ── 生宝宝（117 v2 / S4）：业务层在 pet_birth ──────────────
@router.post("/api/pet/birth")
def pet_birth_route(body: dict = Body(default=None), ctx=Depends(deps.current_family)):
    """生一只宝宝：主角 ≥ 棉花糖 + 30 铃；扣铃 / 建宝宝 / 继承装扮同一事务。

    不满足条件 400：E_NOT_MATURE / E_NOT_ENOUGH_SHELLS（message 带还差 N 铃）。
    """
    body = body if isinstance(body, dict) else {}
    conn = None
    try:
        conn = db.connect()
        member_id = _member_of(conn, ctx)
        if not member_id:
            raise ApiError(400, "E_MEMBER_NOT_FOUND", "还没有家庭成员")
        # 只能主角生；请求里伪造 pet_id 回落 main
        pid = _pet_of(conn, member_id, body.get("pet_id"))
        data = pet_birth.birth(ctx["family_id"], member_id, pid, conn=conn)
        return {"ok": True, "data": data}
    finally:
        _close(conn)


# ── 棉铃商店（117 v2 / S3）：五个端点，业务层在 pet_shop ──
# 鉴权口径与上面既有端点一致：deps.current_family + _member_of 服务端反查，
# 请求体里的 member_id / family_id 一律不看。ApiError 放行给 app.py 的
# 统一错误信封（400 + code + error），不吞。

def _shop_member(conn, ctx):
    """商店端点的当前成员：本家庭**插入序第一位**的在册成员（服务端定，请求体不看）。

    不能用 auth.list_members 的「第一位」：注册同一事务里所有成员 created_at
    相同（now_str 只有秒级），`(created_at, id)` 排序会落到 uuid 随机决胜，
    「当前成员」会漂移。按 rowid（插入序）取才确定，与注册时 members 列表
    顺序一致。同样绝不读请求体里的 member_id / family_id。
    """
    row = conn.execute(
        "SELECT id FROM members WHERE family_id = ? AND archived_at IS NULL "
        "ORDER BY rowid LIMIT 1", (str(ctx["family_id"]),)
    ).fetchone()
    return str(row["id"]) if row and row["id"] else ""


@router.get("/api/pet/shop")
def pet_shop_list(ctx=Depends(deps.current_family)):
    """本周上架商品（含 owned / equipped 标记）；文案缺图不报错。"""
    conn = None
    try:
        conn = db.connect()
        member_id = _shop_member(conn, ctx)
        if not member_id:
            return {"ok": True, "data": {"items": []}}
        items = pet_shop.list_items(ctx["family_id"], member_id, conn=conn)
        # 后台补文案（线程，不进同步路径；未配模型/失败静默）
        try:
            pet_shop.ensure_copy_background(items)
        except Exception:
            pass
        # 当前节日窗口（前端顶部横幅用；没有 → null）
        season = None
        try:
            season = pet_shop.active_festival()
        except Exception:
            season = None
        return {"ok": True, "data": {"items": items, "season": season}}
    except Exception:
        _LOG.debug("商店列表读取失败，回落空列表", exc_info=True)
        return {"ok": True, "data": {"items": []}}
    finally:
        _close(conn)


@router.post("/api/pet/shop/buy")
def pet_shop_buy(body: dict = Body(default=None), ctx=Depends(deps.current_family)):
    """买一件：扣铃 + owned + 流水同事务；余额不足/已拥有/下架都 400。"""
    body = body if isinstance(body, dict) else {}
    item_id = str(body.get("item_id") or "")
    pet_id = str(body.get("pet_id") or "main")
    conn = None
    try:
        conn = db.connect()
        member_id = _shop_member(conn, ctx)
        if not member_id:
            raise ApiError(400, "E_MEMBER_NOT_FOUND", "还没有家庭成员")
        data = pet_shop.buy(ctx["family_id"], member_id, pet_id, item_id, conn=conn)
        return {"ok": True, "data": data}
    finally:
        _close(conn)


@router.post("/api/pet/shop/equip")
def pet_shop_equip(body: dict = Body(default=None), ctx=Depends(deps.current_family)):
    """穿上一件已拥有的装饰；同槽位替换。"""
    body = body if isinstance(body, dict) else {}
    item_id = str(body.get("item_id") or "")
    slot = str(body.get("slot") or "")
    pet_id = str(body.get("pet_id") or "main")
    conn = None
    try:
        conn = db.connect()
        member_id = _shop_member(conn, ctx)
        if not member_id:
            raise ApiError(400, "E_MEMBER_NOT_FOUND", "还没有家庭成员")
        data = pet_shop.equip(ctx["family_id"], member_id, pet_id, slot, item_id,
                              conn=conn)
        return {"ok": True, "data": data}
    finally:
        _close(conn)


@router.post("/api/pet/shop/unequip")
def pet_shop_unequip(body: dict = Body(default=None), ctx=Depends(deps.current_family)):
    """脱下一件：只删穿戴记录，owned 与铃都不动。"""
    body = body if isinstance(body, dict) else {}
    slot = str(body.get("slot") or "")
    pet_id = str(body.get("pet_id") or "main")
    conn = None
    try:
        conn = db.connect()
        member_id = _shop_member(conn, ctx)
        if not member_id:
            raise ApiError(400, "E_MEMBER_NOT_FOUND", "还没有家庭成员")
        data = pet_shop.unequip(ctx["family_id"], member_id, pet_id, slot, conn=conn)
        return {"ok": True, "data": data}
    finally:
        _close(conn)


@router.get("/api/pet/shop/owned")
def pet_shop_owned(ctx=Depends(deps.current_family)):
    """已购清单（带穿戴槽标记）。"""
    conn = None
    try:
        conn = db.connect()
        member_id = _shop_member(conn, ctx)
        if not member_id:
            return {"ok": True, "data": {"items": []}}
        items = pet_shop.owned(ctx["family_id"], member_id, pet_id="main", conn=conn)
        return {"ok": True, "data": {"items": items}}
    except Exception:
        _LOG.debug("已购清单读取失败，回落空列表", exc_info=True)
        return {"ok": True, "data": {"items": []}}
    finally:
        _close(conn)
