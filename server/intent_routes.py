"""意图路由（P1-A 草案 + P2-A 护栏确认）：草案只读，确认才写。

硬约束（两份任务书 §0）：

1. AI 永远是旁路：`build_draft` 故障静默降级为 `source="degraded"`；
   审计 / 幂等不可用也绝不把主链路抛成 5xx（故障不可见）。
2. 身份以服务端为准：审计 actor / family_id 一律来自 `deps.current_family`
   解析出的会话，**不信**请求体传来的任何 id / 名字。
3. 草案不写业务表；只有用户 `confirm=true` 走 `POST /api/intent/confirm`
   才调用**既有** `classes.create_class`（不新写业务逻辑）。未实现的 action
   返回 `E_ACTION_NOT_SUPPORTED`，不假装成功。
4. 四条路由都**不在** `deps.PUBLIC_API_PATHS` 白名单里 —— 必须登录
   （中间件 fail-closed + 依赖 `deps.current_family` 双保险）。
"""
import json
import logging

from fastapi import APIRouter, Body, Depends

from . import agent_guard, auth, classes, db, deps, intent
from .helpers import ApiError
from .intent import build_draft

_LOG = logging.getLogger(__name__)

router = APIRouter()

# 工具自描述清单（只读）。tier 复用 tier_of 的单一口径，避免两处漂移。
TOOLS = [
    {"name": "draft_class", "kind": "draft", "writes": False,
     "capability": "class.create", "tier": agent_guard.tier_of("draft_class")},
    {"name": "create_class", "kind": "write", "writes": True,
     "capability": "class.create", "tier": agent_guard.tier_of("create_class")},
]

# 本单元只接既有 create_class；其余 action 明确拒绝，不假装成功。
SUPPORTED_ACTIONS = frozenset({"create_class"})


def _actor_id(ctx):
    """审计 actor 只从服务端会话取；请求体里的 id / 名字一律不信。"""
    return (ctx.get("user") or {}).get("id")


def _write_audit(conn, family_id, actor_id, **kwargs):
    """写审计失败时静默：护栏不可见，主链路照常走，绝不 5xx。"""
    try:
        agent_guard.record(conn, family_id, actor_id=actor_id, **kwargs)
    except Exception:
        _LOG.debug("审计写入不可用，已跳过", exc_info=True)


def _audit_draft(ctx, draft):
    """草案落一行审计（confirmed=0）；审计表不可用也不影响草案返回。"""
    conn = None
    try:
        conn = db.connect()
        _write_audit(conn, ctx["family_id"], _actor_id(ctx),
                     channel="intent_draft", action="draft_class",
                     preview=draft, affected=0, confirmed=False)
    except Exception:
        _LOG.debug("审计连接不可用，已跳过", exc_info=True)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _draft_to_payload(draft):
    """草案字段 → 既有 `classes.create_class` 入参（只做字段映射，无业务判断）。"""
    draft = draft if isinstance(draft, dict) else {}
    slots = []
    for raw in draft.get("slots") or []:
        if not isinstance(raw, dict):
            continue
        slots.append({
            "days": raw.get("days") or [],
            "time": raw.get("time"),
            "duration": raw.get("duration"),
            "default_attendee_ids": (raw.get("defaultAttendeeIds")
                                     or raw.get("default_attendee_ids") or []),
        })
    first = slots[0] if slots else {}
    return {
        "name": draft.get("name"),
        "institution": draft.get("institution"),
        "mode": draft.get("mode") or "sessions",
        "total_sessions": draft.get("total_sessions"),
        "price_cny": draft.get("price_cny"),
        "start_time": first.get("time") or "10:00",
        "duration_min": first.get("duration") or 90,
        "enrolled_student_ids": (draft.get("enrolledIds")
                                 or draft.get("enrolled_student_ids") or []),
        "slots": slots,
    }


@router.post("/api/intent/draft")
def intent_draft(body: dict = Body(default=None), ctx=Depends(deps.current_family)):
    """根据描述产出建课草案；**不写业务表**，只补一条审计。"""
    body = body if isinstance(body, dict) else {}
    try:
        # 与 /api/me 同款查询：强制带 family_id，杜绝跨家庭成员混入。
        members = auth.list_members(ctx["family_id"])
        draft = build_draft(body, members)
    except Exception:
        _LOG.debug("草案生成失败，静默降级为空草案", exc_info=True)
        draft = intent.degraded_draft()
    _audit_draft(ctx, draft)
    return {"ok": True, "draft": draft}


@router.post("/api/intent/confirm")
def intent_confirm(body: dict = Body(default=None), ctx=Depends(deps.current_family)):
    """用户确认后执行：只调既有业务函数，不新写业务逻辑。"""
    body = body if isinstance(body, dict) else {}
    action = str(body.get("action") or "").strip()
    draft = body.get("draft") if isinstance(body.get("draft"), dict) else {}
    confirmed = body.get("confirm") is True
    key = str(body.get("idempotency_key") or "").strip()
    family_id = ctx["family_id"]
    actor_id = _actor_id(ctx)

    slots = [s for s in (draft.get("slots") or []) if isinstance(s, dict)]
    affected = max(1, len(slots))
    tier = agent_guard.tier_of(action, affected)

    # 1) 必须用户明确确认；错误信封里附 preview 与 tier 供前端回显。
    if not confirmed:
        preview = json.dumps(draft, ensure_ascii=False, sort_keys=True, default=str)
        raise ApiError(400, "E_NEEDS_CONFIRM",
                       "需用户明确确认：tier=%s；preview=%s" % (tier, preview))

    # 2) 未实现的动作直接拒绝，绝不假装成功。
    if action not in SUPPORTED_ACTIONS:
        raise ApiError(400, "E_ACTION_NOT_SUPPORTED",
                       "动作尚未实现：%s（不会代替你执行）" % (action or "<空>"))

    # 3) 幂等键必填；红档尤其要求显式 key + 明确确认。
    if not key:
        raise ApiError(400, "E_IDEMPOTENCY_KEY_REQUIRED",
                       "操作必须带幂等键 idempotency_key（红档要求显式确认）")

    conn = None
    placeholder = False
    replay = False
    cached = None
    try:
        try:
            conn = db.connect()
            cached, replay = agent_guard.idempotent(
                conn, family_id, key, action, body)
            placeholder = True
        except ApiError:
            raise                       # 同 key 不同请求 = 真实冲突，照常回 409
        except Exception:
            _LOG.debug("幂等闸门不可用，按无幂等继续主链路", exc_info=True)
            conn = None
            placeholder = False

        # replay 命中才跳过业务；占位行无结果时不能当作 replay（防假装成功）。
        if replay and cached is not None:
            result = cached
        else:
            try:
                # 既有业务函数，跨家庭成员由 create_class 自己 fail-closed 校验。
                result = classes.create_class(family_id, _draft_to_payload(draft))
            except Exception:
                # 业务失败 → 撤掉占位键，允许下次重试真正执行。
                if placeholder and conn is not None:
                    try:
                        conn.execute(
                            "DELETE FROM idempotency_keys "
                            "WHERE key = ? AND family_id = ? AND result_json IS NULL",
                            (key, str(family_id)))
                    except Exception:
                        _LOG.debug("幂等占位清理失败", exc_info=True)
                raise
            if conn is not None:
                try:
                    saved, _ = agent_guard.idempotent(
                        conn, family_id, key, action, body, result=result)
                    if saved is not None:
                        result = saved
                except Exception:
                    _LOG.debug("幂等结果回填失败（不影响主链路）", exc_info=True)
                _write_audit(conn, family_id, actor_id,
                             channel="intent_confirm", action=action,
                             preview=draft, result=result,
                             affected=affected, confirmed=True)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    return {"ok": True, "action": action, "tier": tier,
            "replay": bool(replay and cached is not None), "result": result}


@router.get("/api/intent/audit")
def intent_audit(limit: int = 50, before: str = None,
                 ctx=Depends(deps.current_family)):
    """本家庭最近 N 条审计（跨家庭不可见）；护栏不可用 → 空列表，不 5xx。"""
    try:
        limit = max(0, int(limit))
    except (TypeError, ValueError):
        limit = 50
    try:
        # list_audit 强制 WHERE family_id = ?，B 家看不到 A 家的任何记录。
        items = agent_guard.list_audit(ctx["family_id"], limit=limit, before=before)
    except Exception:
        _LOG.debug("审计读取不可用，返回空列表", exc_info=True)
        items = []
    return {"ok": True, "items": items, "limit": limit}


@router.get("/api/intent/tools")
def intent_tools(ctx=Depends(deps.current_family)):
    """工具自描述清单（只读）；tier 告知前端每档要几级确认。"""
    return [dict(tool) for tool in TOOLS]


@router.post("/api/intent/ui-patch")
def intent_ui_patch(body: dict = Body(default=None),
                    ctx=Depends(deps.current_family)):
    """U3：自然语言 → UI 偏好 patch **草案**（只读，不写库、不落审计）。

    · 规则解析零 token / 零网络（L0），解析不出返回空 patch，绝不瞎猜。
    · 不进公开白名单：中间件 fail-closed + Depends(current_family) 双保险。
    · 用户确认后才由前端 POST /api/ui/prefs 真正写入；本路由只给草案。
    · 异常一律吞掉返回空 patch（故障不可见，绝不 5xx）。
    """
    body = body if isinstance(body, dict) else {}
    text = body.get("text")
    if text is None:
        text = body.get("input")
    try:
        patch = intent.parse_ui_patch(text)
    except Exception:
        _LOG.debug("UI patch 解析失败，返回空草案", exc_info=True)
        patch = {}
    return {"ok": True, "patch": patch, "writes": False,
            "source": "rule" if patch else "none"}
