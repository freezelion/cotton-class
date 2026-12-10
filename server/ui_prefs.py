"""用户级界面偏好存储（P4-A / U1）。

硬约束（任务书 §0）：

1. **只有「用户级 + 设备级」两层，没有家庭级**（用户 2026-10-11 纠正）。
   作用域仅 'user' / 'device'；成员本身已归属唯一家庭，故按 member_id 定位即可，
   不设家庭级作用域。
2. 字段白名单 ALLOWED：非法键 / 非法值一律**静默忽略**（不报错、不写库）。
3. **故障不可见**：读失败（连接异常、表缺失、脏 JSON、历史脏值）一律返回
   DEFAULTS，不抛异常；未知值回落到默认值。
4. 写操作落 P2 审计：`agent_guard.record(conn, family_id, channel='ui_prefs',
   action='set_prefs', ...)`。family_id / actor_id 以服务端为准，由路由层从
   `deps.current_family` 上下文传入；不传则按 member_id 反查 members。
5. 不引入新依赖：只用标准库 + 本仓库 db / agent_guard；时间用本地时间字符串
   （+08:00 语义）。
"""

from . import agent_guard, db

# ── 字段白名单（测试可直接锁住，不得放宽）─────────────────────
ALLOWED = {
    "calendar_view": ["week", "month", "agenda"],       # 日历默认视图
    "home_focus": ["reminders", "rewards", "today"],     # 首页主卡片
    "today_card_density": ["comfortable", "compact"],    # 今天页卡片密度
    "class_detail_layout": ["card", "list"],             # 班级详情排布
    "detail_level": ["concise", "normal", "verbose"],    # 文案详略
    "tone": ["plain", "warm"],                           # 语气
}

DEFAULTS = {
    "calendar_view": "month",
    "home_focus": "today",
    "today_card_density": "comfortable",
    "class_detail_layout": "card",
    "detail_level": "normal",
    "tone": "plain",
}


def apply_patch(current, patch) -> dict:
    """纯函数：按白名单把 current 与 patch 合并成完整 prefs，不改入参。

    · current / patch 只认 dict；非 dict（含 None）静默跳过。
    · 非法键、非法值静默忽略；patch 后写同键覆盖 current。
    · 返回值总是含全部 DEFAULTS 键——前端拿到即可直接用，未知值回落默认。
    """
    result = dict(DEFAULTS)
    for source in (current, patch):
        if not isinstance(source, dict):
            continue
        for key, value in source.items():
            if key in ALLOWED and value in ALLOWED[key]:
                result[key] = value
    return result


def get_prefs(member_id, device_id=None) -> dict:
    """读用户级 → 缺失读设备级 → 再缺失返回 DEFAULTS。任何异常都吞掉。

    设备级兜底的两种落库形态都兼容：优先按 device_id 列找（共用设备），
    再兼容「以 device_id 作为 member_id 存 scope='device'」的写法。
    """
    try:
        conn = db.connect()
        try:
            row = conn.execute(
                "SELECT prefs_json FROM user_ui_prefs "
                "WHERE member_id = ? AND scope = 'user'", (str(member_id),)
            ).fetchone()
            if row is None and device_id:
                dev = str(device_id)
                row = conn.execute(
                    "SELECT prefs_json FROM user_ui_prefs "
                    "WHERE scope = 'device' AND (device_id = ? OR member_id = ?) "
                    "ORDER BY CASE WHEN device_id = ? THEN 0 ELSE 1 END, "
                    "updated_at DESC, member_id DESC LIMIT 1",
                    (dev, dev, dev),
                ).fetchone()
            if row is not None:
                stored = db.json_loads(row["prefs_json"])
                if isinstance(stored, dict):
                    # 历史脏键/脏值在这里一并过滤回落默认（组件目录是死的）
                    return apply_patch(stored, {})
        finally:
            conn.close()
    except Exception:
        pass
    return dict(DEFAULTS)


def _family_id(conn, member_id) -> str:
    """按 member_id 反查 family_id（成员归属唯一家庭）；查不到返回空串。"""
    try:
        row = conn.execute(
            "SELECT family_id FROM members WHERE id = ?", (str(member_id),)
        ).fetchone()
        if row is not None and row["family_id"]:
            return str(row["family_id"])
    except Exception:
        pass
    return ""


def set_prefs(member_id, device_id, patch, *, family_id=None, actor_id=None,
              conn=None) -> dict:
    """只写用户级（scope='user'）；设备级仅作读取兜底，不由本函数创建。

    · 先按当前**生效**偏好合并 patch（非法键/值静默忽略），再整份写回。
    · family_id / actor_id 由路由层从服务端上下文传入，不从请求体读取；
      不传则按 member_id 反查，查不到用空串（审计照留，不阻断写入）。
    · 偏好写入与审计在同一事务：审计失败则整体回滚（fail-closed）。
    · 返回合并后的完整 prefs。
    """
    merged = apply_patch(get_prefs(member_id, device_id), patch)
    own = conn is None
    conn = conn if conn is not None else db.connect()
    try:
        fid = str(family_id) if family_id is not None else _family_id(conn, member_id)
        actor = str(actor_id) if actor_id is not None else str(member_id)
        with db.transaction(conn):
            conn.execute(
                "INSERT INTO user_ui_prefs "
                "(member_id, device_id, scope, prefs_json, updated_at) "
                "VALUES (?,?,?,?,?) "
                "ON CONFLICT(member_id, scope) DO UPDATE SET "
                "device_id = excluded.device_id, prefs_json = excluded.prefs_json, "
                "updated_at = excluded.updated_at",
                (str(member_id), str(device_id) if device_id else None,
                 "user", db.json_dumps(merged), db.now_str()),
            )
            agent_guard.record(
                conn, fid, actor_id=actor, channel="ui_prefs", action="set_prefs",
                preview=patch if isinstance(patch, dict) else {},
                result=merged, affected=1,
            )
        return merged
    finally:
        if own:
            conn.close()
