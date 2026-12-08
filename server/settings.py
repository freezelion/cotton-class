"""应用设置（app_settings）：**按家庭隔离**的 key-value。

规则（任务书 §一.11）：
  · 复合主键 `(family_id, key)` —— 同一个 key 在不同家庭互不影响。
  · `get_setting` 按**默认值的类型强转**（int 不是 str）；脏值回落默认。
  · `set_setting` 只接受**白名单 key**，未知 key → 400。
"""

from fastapi import APIRouter, Body, Depends

from . import db, deps, helpers

router = APIRouter()

DEFAULT_SETTINGS = {
    "warn_sessions_threshold": 3,   # 课时剩余 ≤N 触发预警
    "week_start": 0,                # 周历起始日：0=周一, 6=周日
    "reminder_minutes": 60,         # iCal 提醒提前分钟数
}
"""默认值 = **类型的唯一真相**：`get_setting` 按这里的类型强转。"""

ALLOWED_KEYS = frozenset(DEFAULT_SETTINGS.keys())
"""允许写入的 key 白名单（写死）。"""

KEY_RANGES = {
    "warn_sessions_threshold": (0, 10000),
    "week_start": (0, 6),
    "reminder_minutes": (0, 10080),
}
"""取值区间（越界 → 400）。"""


def _coerce(key, raw):
    """按默认值的类型强转；脏值 → 回落默认（**不抛异常**）。"""
    default = DEFAULT_SETTINGS.get(key)
    if raw is None:
        return default
    text = str(raw).strip()
    if isinstance(default, bool):
        return text.lower() in ("1", "true", "yes", "on")
    if isinstance(default, int):
        try:
            return int(text)
        except (TypeError, ValueError):
            return default
    return text


def get_setting(family_id, key, conn=None):
    """读一个设置；没有记录 / 脏值 → 回落默认值。"""
    own = conn is None
    conn = conn if conn is not None else db.connect()
    try:
        row = conn.execute(
            "SELECT value FROM app_settings WHERE family_id = ? AND key = ?",
            (family_id, key)).fetchone()
    finally:
        if own:
            conn.close()
    if row is None:
        return DEFAULT_SETTINGS.get(key)
    if key not in DEFAULT_SETTINGS:
        return row["value"]
    return _coerce(key, row["value"])


def set_setting(family_id, key, value, conn=None):
    """写一个设置（upsert）。未知 key → ApiError(400)。返回落库后的值。"""
    if key not in ALLOWED_KEYS:
        raise helpers.ApiError(400, "E_SETTING_KEY",
                               "不支持的设置项：%s（可用：%s）"
                               % (key, "、".join(sorted(ALLOWED_KEYS))))
    coerced = _coerce(key, value)
    low, high = KEY_RANGES.get(key, (None, None))
    if low is not None and not (low <= int(coerced) <= high):
        raise helpers.ApiError(400, "E_SETTING_VALUE",
                               "%s 取值需在 %d ~ %d 之间" % (key, low, high))
    own = conn is None
    conn = conn if conn is not None else db.connect()
    try:
        conn.execute(
            "INSERT INTO app_settings (family_id, key, value, updated_at) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(family_id, key) DO UPDATE SET value = excluded.value, "
            "  updated_at = excluded.updated_at",
            (family_id, key, str(coerced), db.now_str()))
    finally:
        if own:
            conn.close()
    return coerced


def all_settings(family_id, conn=None):
    """本家庭全部设置（含默认值）—— 设置面板回填用。"""
    own = conn is None
    conn = conn if conn is not None else db.connect()
    try:
        out = dict(DEFAULT_SETTINGS)
        rows = conn.execute(
            "SELECT key, value FROM app_settings WHERE family_id = ?",
            (family_id,)).fetchall()
        stored = {row["key"]: row["value"] for row in rows}
    finally:
        if own:
            conn.close()
    for key in DEFAULT_SETTINGS:
        out[key] = _coerce(key, stored.get(key))
    return out


# ── 接口 ────────────────────────────────────────────────
@router.get("/api/settings")
def settings_get(ctx=Depends(deps.current_family)):
    """读本家庭的全部设置（含默认值，类型已强转）。"""
    return {"ok": True, "settings": all_settings(ctx["family_id"])}


@router.post("/api/settings")
def settings_post(body: dict = Body(default=None), ctx=Depends(deps.current_family)):
    """写设置：body = {"key": "...", "value": ...}（key 必须在白名单内）。

    也支持一次写多个：body = {"warn_sessions_threshold": 5, "week_start": 6}。
    未知 key → 400。
    """
    body = body or {}
    if "key" in body:
        pairs = [(str(body.get("key")), body.get("value"))]
    else:
        pairs = [(str(key), value) for key, value in body.items()]
    if not pairs:
        raise helpers.ApiError(400, "E_SETTING_EMPTY", "没有要写入的设置项")
    updated = {}
    for key, value in pairs:
        updated[key] = set_setting(ctx["family_id"], key, value)
    return {"ok": True, "settings": all_settings(ctx["family_id"]),
            "updated": updated}
