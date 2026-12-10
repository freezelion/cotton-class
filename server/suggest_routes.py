"""主动建议路由（P3-A / U3）：四条路由全部登录可见、按 family_id 隔离。

硬约束（任务书 §0 / §U3）：

1. **建议是「追加」不是「放行」**：本模块只读或只记建议，
   绝不替任何业务端点做放行判断。
2. **AI 故障不可见**：底层 `suggestions.*` 已吞异常；本模块再兜一层，
   任何失败都返回空列表 / `ok=False`，**绝不 5xx、绝不阻塞页面**。
3. **身份以服务端为准**：`family_id` 一律取 `deps.current_family` 解析出的
   会话上下文；请求体里传来的 `family_id` 一概不信（跨家庭不可见）。
4. **都不进公开白名单**：`PUBLIC_API_PATHS` 保持写死不变，
   中间件 fail-closed + `Depends(current_family)` 双保险。
5. **生成 / 展示分离**：`GET /api/suggestions` 只读（`list_suggestions` 不写表）；
   只有 `POST /api/suggestions/shown` 才写 shown 记录并计频控。
"""

import logging

from fastapi import APIRouter, Body, Depends

from . import db, deps, suggestions
from .helpers import ApiError

_LOG = logging.getLogger(__name__)

router = APIRouter()


# ── 内部：输入归一（脏值不抛 5xx，非法业务值才 400）────────
def _close(conn):
    """连接关闭也静默：故障不可见。"""
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass


def _bool(raw, default=False):
    """开关归一：None → 默认；bool / 数字 / 常见字符串 → bool。"""
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return raw != 0
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def _weight(raw, default=0.5):
    """权重归一：脏值回落默认；越界 → 400（明确的业务校验，不是故障）。"""
    if raw is None:
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    if not (0.0 <= value <= 1.0):
        raise ApiError(400, "E_SUGGEST_WEIGHT", "weight 需在 0~1 之间")
    return value


def _read_settings(family_id):
    """读本家庭四类建议开关（缺行给默认值）。**只读**，绝不写表。"""
    stored = {}
    conn = None
    try:
        conn = db.connect()
        rows = conn.execute(
            "SELECT kind, enabled, weight FROM agent_suggestion_weights "
            "WHERE family_id = ?", (str(family_id),)).fetchall()
        for row in rows:
            stored[row["kind"]] = row
    except Exception:
        _LOG.debug("建议开关读取失败，回落默认值", exc_info=True)
    finally:
        _close(conn)
    items = []
    for kind in suggestions.ALL_KINDS:
        row = stored.get(kind)
        items.append({
            "kind": kind,
            "enabled": (bool(row["enabled"]) if row is not None
                        else kind in suggestions.DEFAULT_ENABLED),
            "weight": (float(row["weight"]) if row is not None else 0.5),
        })
    return items


def _write_settings(family_id, overrides):
    """按 (family_id, kind) upsert 开关；未知 kind → 400。写失败静默返回 False。"""
    pairs = []
    for raw in overrides:
        if not isinstance(raw, dict):
            continue
        kind = str(raw.get("kind") or "").strip()
        if kind not in suggestions.ALL_KINDS:
            raise ApiError(400, "E_SUGGEST_KIND", "未知建议类型：%s" % (kind or "<空>"))
        item = {"kind": kind}
        if "enabled" in raw:
            item["enabled"] = _bool(raw["enabled"])
        if "weight" in raw:
            item["weight"] = _weight(raw["weight"])
        pairs.append(item)
    if not pairs:
        raise ApiError(400, "E_SUGGEST_EMPTY", "没有要修改的建议开关")

    conn = None
    try:
        conn = db.connect()
        with db.transaction(conn):
            for item in pairs:
                kind = item["kind"]
                row = conn.execute(
                    "SELECT enabled, weight FROM agent_suggestion_weights "
                    "WHERE family_id = ? AND kind = ?",
                    (str(family_id), kind)).fetchone()
                enabled = (item["enabled"] if "enabled" in item
                           else (bool(row["enabled"]) if row is not None
                                 else kind in suggestions.DEFAULT_ENABLED))
                weight = (item["weight"] if "weight" in item
                          else (float(row["weight"]) if row is not None else 0.5))
                conn.execute(
                    "INSERT INTO agent_suggestion_weights "
                    "(family_id, kind, weight, shown_count, adopted_count, "
                    " dismissed_count, enabled, updated_at) "
                    "VALUES (?,?,?,0,0,0,?,?) "
                    "ON CONFLICT(family_id, kind) DO UPDATE SET "
                    "  weight = excluded.weight, enabled = excluded.enabled, "
                    "  updated_at = excluded.updated_at",
                    (str(family_id), kind, weight, 1 if enabled else 0, db.now_str()))
        return True
    except ApiError:
        raise
    except Exception:
        _LOG.debug("建议开关写入失败，已静默", exc_info=True)
        return False
    finally:
        _close(conn)


# ── 路由 ────────────────────────────────────────────────────
@router.get("/api/suggestions")
def suggestions_list(limit: int = 5, ctx=Depends(deps.current_family)):
    """只读建议列表：`list_suggestions` 不写任何表；故障 → 空列表，不 5xx。"""
    try:
        limit = max(0, int(limit))
    except (TypeError, ValueError):
        limit = 5
    try:
        items = suggestions.list_suggestions(ctx["family_id"], limit=limit)
    except Exception:
        _LOG.debug("建议读取失败，返回空列表", exc_info=True)
        items = []
    return {"ok": True, "items": items, "limit": limit}


@router.post("/api/suggestions/shown")
def suggestions_shown(body: dict = Body(default=None),
                      ctx=Depends(deps.current_family)):
    """标记已展示：只有这里写 shown 记录并计频控；失败静默 `ok=False`。"""
    body = body if isinstance(body, dict) else {}
    kind = str(body.get("kind") or "").strip()
    if kind not in suggestions.ALL_KINDS:
        return {"ok": False, "kind": kind, "reason": "未知建议类型"}
    ok = suggestions.mark_shown(ctx["family_id"], kind)
    return {"ok": bool(ok), "kind": kind}


@router.post("/api/suggestions/respond")
def suggestions_respond(body: dict = Body(default=None),
                        ctx=Depends(deps.current_family)):
    """记录采纳 / 忽略：写权重并记 responded_at；失败也 200，不 5xx。"""
    body = body if isinstance(body, dict) else {}
    kind = str(body.get("kind") or "").strip()
    action = str(body.get("action") or "").strip()
    if kind not in suggestions.ALL_KINDS:
        return {"ok": False, "kind": kind, "reason": "未知建议类型"}
    return suggestions.respond(ctx["family_id"], kind, action)


@router.get("/api/suggestions/settings")
def suggestions_settings_get(ctx=Depends(deps.current_family)):
    """读本家庭每类建议的 enabled + weight（跨家庭不可见）。"""
    return {"ok": True, "items": _read_settings(ctx["family_id"])}


@router.post("/api/suggestions/settings")
def suggestions_settings_post(body: dict = Body(default=None),
                               ctx=Depends(deps.current_family)):
    """改本家庭建议开关：body={"settings":[{"kind","enabled","weight"}]}，
    也接受单条 {"kind": ..., "enabled": ..., "weight": ...}。
    ⚠️ 只认会话里的 family_id，body 里带的 family_id 一律忽略。
    """
    body = body if isinstance(body, dict) else {}
    raw = body.get("settings", body.get("items"))
    if raw is None:
        raw = [body] if "kind" in body else []
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        raise ApiError(400, "E_SUGGEST_SETTINGS", "settings 需为数组")
    ok = _write_settings(ctx["family_id"], raw)
    return {"ok": ok, "items": _read_settings(ctx["family_id"])}
