"""主动建议引擎（P3-A / U2）：事件触发 → 生成 → 频控 → 展示 → 用户反应。

硬约束（任务书 §0）：

1. **建议是「追加」不是「放行」**：本模块只读业务表，从不替任何业务端点做放行判断。
2. **AI 故障不可见**：所有公开函数把异常吞掉，返回空列表 / False / 安全字典，绝不 5xx。
3. **默认保守**：权重表首次初始化只开 `sessions_low` / `missed_streak` 两类。
4. **频控硬数字**：每日总条数 ≤3、同类 ≥6 小时、权重 ≥0.3，一律硬编码不得放宽。
5. **建议必须带证据**：每条候选都带具体数字（余额 / 课次 / 日期）与 evidence 原文。
6. **忽略降权、采纳升权**：`respond` 改权重并记 `responded_at`。
7. **不引入新依赖**：只用标准库 + 本仓库 db / helpers。

口径：`used = COUNT(session_attendees JOIN class_sessions)` 按人次现算，
**从不读 classes 里的冗余 used / remaining 字段**（那两个字段本就不存在）。
时间一律本地时间字符串（+08:00 语义）。
"""

import uuid
from datetime import timedelta

from . import db, helpers

# ── 常量（测试可直接锁住，不得放宽）────────────────────────
ALL_KINDS = ("sessions_low", "missed_streak", "sessions_expiring", "week_idle")
"""四类触发器。"""

DEFAULT_ENABLED = frozenset({"sessions_low", "missed_streak"})
"""默认只开这两类，其余类型需用户在设置里手动开启。"""

DAILY_LIMIT = 3
"""每 family 今日 shown 总条数上限。"""

SAME_KIND_INTERVAL_HOURS = 6
"""同一类型最小间隔（小时）。"""

MIN_SCORE = 0.3
"""权重低于此值的类型不出建议。"""

ADOPT_DELTA = 0.1
DISMISS_DELTA = 0.15
"""采纳 / 忽略的权重步长。"""

WEEK_IDLE_MIN = 3
"""本周未打卡课次达到该数才出 `week_idle`。"""

MISSED_STREAK_MIN = 3
"""连续无人打卡课次达到该数才出 `missed_streak`。"""

SESSION_LOW_THRESHOLD = 2
"""余额 ≤ 该值触发 `sessions_low`。"""

EXPIRING_DAYS = 30
"""到期日在该天数内触发 `sessions_expiring`。"""


# ── 内部：权重表 ────────────────────────────────────────────
def _init_weights(conn, family_id):
    """首次初始化权重表：四类各一行，默认只开两类（幂等，INSERT OR IGNORE）。"""
    now = db.now_str()
    for kind in ALL_KINDS:
        conn.execute(
            "INSERT OR IGNORE INTO agent_suggestion_weights "
            "(family_id, kind, weight, shown_count, adopted_count, dismissed_count, "
            " enabled, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            (str(family_id), kind, 0.5, 0, 0, 0,
             1 if kind in DEFAULT_ENABLED else 0, now))


def _weight_row(conn, family_id, kind, initialize):
    """取 (family, kind) 权重行；不存在时按 initialize 决定是否补默认行。

    initialize=False（list_suggestions 走这条路）→ **只读**，用内存默认值代替，
    保证「读建议」不会因为初始化权重而写表、污染频控。
    """
    row = conn.execute(
        "SELECT * FROM agent_suggestion_weights WHERE family_id = ? AND kind = ?",
        (str(family_id), kind)).fetchone()
    if row is None and initialize:
        _init_weights(conn, family_id)
        row = conn.execute(
            "SELECT * FROM agent_suggestion_weights WHERE family_id = ? AND kind = ?",
            (str(family_id), kind)).fetchone()
    return row


def _weight_value(conn, family_id, kind, row):
    """有效权重：权重表为准；若该类型已有 suggestion.score，取两者较小值。

    这样无论调用方改的是权重表的 weight 还是 suggestion.score，
    把任一个压到 0.3 以下都会立即停推（fail-closed）。
    """
    score = float(row["weight"]) if row is not None else 0.5
    try:
        latest = conn.execute(
            "SELECT score FROM agent_suggestions WHERE family_id = ? AND kind = ? "
            "ORDER BY shown_at DESC, created_at DESC LIMIT 1",
            (str(family_id), kind)).fetchone()
    except Exception:
        latest = None
    if latest is not None and latest["score"] is not None:
        try:
            score = min(score, float(latest["score"]))
        except (TypeError, ValueError):
            pass
    return score


def _enabled(row, kind):
    """是否开启：有权重行看 enabled，无行看默认白名单。"""
    if row is None:
        return kind in DEFAULT_ENABLED
    return bool(row["enabled"])


# ── 内部：现算取数 ──────────────────────────────────────────
def _used_counts(conn, family_id, class_ids):
    """批量统计各班已打卡人次（现算，禁 N+1、禁读冗余字段）。"""
    out = {cid: 0 for cid in class_ids}
    if not class_ids:
        return out
    placeholders = ",".join("?" * len(class_ids))
    rows = conn.execute(
        "SELECT s.class_id AS cid, COUNT(*) AS n "
        "FROM session_attendees a JOIN class_sessions s ON a.session_id = s.id "
        "WHERE s.class_id IN (%s) AND s.family_id = ? GROUP BY s.class_id"
        % placeholders, list(class_ids) + [str(family_id)]).fetchall()
    for row in rows:
        out[row["cid"]] = int(row["n"] or 0)
    return out


def _scheduled_class_ids(conn, family_id):
    """有排课（至少 1 个课次）的班级 id 集合。"""
    rows = conn.execute(
        "SELECT DISTINCT class_id FROM class_sessions WHERE family_id = ?",
        (str(family_id),)).fetchall()
    return {int(row["class_id"]) for row in rows}


def _unattended_session_ids(conn, family_id):
    """本家庭无人打卡的课次 id 集合（只读）。"""
    rows = conn.execute(
        "SELECT s.id FROM class_sessions s "
        "WHERE s.family_id = ? "
        "  AND NOT EXISTS (SELECT 1 FROM session_attendees a "
        "                  WHERE a.session_id = s.id AND a.family_id = s.family_id)",
        (str(family_id),)).fetchall()
    return {int(row["id"]) for row in rows}


def _make(kind, title, detail, evidence, action):
    """统一候选建议结构：证据 / 动作都要能落到前端。"""
    return {
        "kind": kind,
        "title": str(title),
        "detail": str(detail),
        "evidence": evidence,
        "action": action,
        "score": 0.5,
    }


# ── 内部：四类触发器（每类独立 try，坏数据不影响其余类）──────
def _trigger_sessions_low(conn, family_id):
    """余额 ≤2 节且该班有排课 → 建议续费。余额现算。"""
    out = []
    rows = conn.execute(
        "SELECT id, name, mode, total_sessions, price_cny "
        "FROM classes WHERE family_id = ? AND status != 'archived' "
        "ORDER BY id ASC", (str(family_id),)).fetchall()
    if not rows:
        return out
    class_ids = [int(row["id"]) for row in rows]
    used_map = _used_counts(conn, family_id, class_ids)
    scheduled = _scheduled_class_ids(conn, family_id)
    placeholders = ",".join("?" * len(class_ids))
    paid_rows = conn.execute(
        "SELECT class_id AS cid, COALESCE(SUM(amount_cny), 0) AS total "
        "FROM payments WHERE class_id IN (%s) AND family_id = ? GROUP BY class_id"
        % placeholders, class_ids + [str(family_id)]).fetchall()
    paid_map = {int(row["cid"]): int(row["total"] or 0) for row in paid_rows}
    for row in rows:
        cid = int(row["id"])
        if row["mode"] == "unlimited" or row["total_sessions"] is None:
            continue
        if cid not in scheduled:
            continue
        total = int(row["total_sessions"] or 0)
        used = used_map.get(cid, 0)
        left = max(0, total - used)
        if left > SESSION_LOW_THRESHOLD:
            continue
        price = row["price_cny"]
        if price is None and total and paid_map.get(cid):
            # 与 classes.compute_metrics 一致：单价 = Σ缴费 / 总课时
            price = round(float(paid_map[cid]) / total, 2)
        evidence = {
            "class_id": cid,
            "total_sessions": total,
            "used": used,
            "remaining": left,
            "unit_price": price,
            "price_cny": row["price_cny"],
        }
        out.append(_make(
            "sessions_low",
            "%s只剩 %d 节了" % (row["name"], left),
            "%s共 %d 节，已打卡 %d 人次，现剩 %d 节（单价 %s 元）"
            % (row["name"], total, used, left, price),
            evidence,
            {"type": "renew", "class_id": cid},
        ))
    return out


def _trigger_missed_streak(conn, family_id):
    """同一班级最近连续 ≥3 个**已到期**课次无人打卡 → 提醒补录。

    ★ 2026-12-13 线上 bug（用户：「美术连着 9 次没人打卡，时间都是 2027」）：
      自动排课会预生成整段未来的课次，未来课次天然没有打卡记录，
      旧口径从最大日期倒着数，把「还没上」全数成「没打卡」。
      ⇒ 只对 plan_date < 今天 的课次计数。注意**不能用 BETWEEN 把未来截掉**
      （窗口外的未来课次会错误中断 streak），直接不在集合里即可。"""
    out = []
    unattended = _unattended_session_ids(conn, family_id)
    if not unattended:
        return out
    today_iso = helpers.today().isoformat()
    rows = conn.execute(
        "SELECT id, name FROM classes WHERE family_id = ? AND status != 'archived' "
        "ORDER BY id ASC", (str(family_id),)).fetchall()
    for row in rows:
        cid = int(row["id"])
        sessions = conn.execute(
            "SELECT id, plan_date FROM class_sessions "
            "WHERE family_id = ? AND class_id = ? AND plan_date < ? "
            "ORDER BY plan_date DESC, plan_time DESC, id DESC",
            (str(family_id), cid, today_iso)).fetchall()
        streak = []
        for item in sessions:
            if int(item["id"]) not in unattended:
                break
            streak.append({"session_id": int(item["id"]),
                           "plan_date": item["plan_date"]})
        if len(streak) < MISSED_STREAK_MIN:
            continue
        dates = [item["plan_date"] for item in streak]
        out.append(_make(
            "missed_streak",
            "%s连着 %d 次没人打卡" % (row["name"], len(streak)),
            "%s最近 %d 个课次（%s）均无打卡记录"
            % (row["name"], len(streak), "、".join(str(d) for d in dates)),
            {"class_id": cid, "streak": len(streak), "sessions": streak,
             "session_ids": [item["session_id"] for item in streak]},
            {"type": "review_attendance", "class_id": cid},
        ))
    return out


def _trigger_sessions_expiring(conn, family_id):
    """班级 end_date 在 30 天内（且未过期）→ 提醒续期。"""
    out = []
    today = helpers.today()
    rows = conn.execute(
        "SELECT id, name, end_date FROM classes "
        "WHERE family_id = ? AND status != 'archived' AND end_date IS NOT NULL "
        "ORDER BY id ASC", (str(family_id),)).fetchall()
    for row in rows:
        end = helpers.parse_date(row["end_date"])
        if end is None:
            continue
        days = helpers.days_between(today, end)
        if days < 0 or days > EXPIRING_DAYS:
            continue
        out.append(_make(
            "sessions_expiring",
            "%s %s 到期" % (row["name"], row["end_date"]),
            "%s到期日 %s，距今还有 %d 天"
            % (row["name"], row["end_date"], days),
            {"class_id": int(row["id"]), "end_date": row["end_date"],
             "days_left": days},
            {"type": "renew", "class_id": int(row["id"])},
        ))
    return out


def _trigger_week_idle(conn, family_id):
    """本周（周一~周日）≥3 个课次无人打卡 → 提醒补录。"""
    today = helpers.today()
    monday = today - timedelta(days=today.weekday())
    # ★ 同 missed_streak：本周末段是未来，只统计 周一~昨天 已发生课次
    end_day = today - timedelta(days=1)
    start, end = monday.isoformat(), end_day.isoformat()
    unattended = _unattended_session_ids(conn, family_id)
    if not unattended:
        return []
    rows = conn.execute(
        "SELECT id, plan_date FROM class_sessions "
        "WHERE family_id = ? AND plan_date BETWEEN ? AND ? "
        "ORDER BY plan_date ASC, plan_time ASC, id ASC",
        (str(family_id), start, end)).fetchall()
    items = [{"session_id": int(row["id"]), "plan_date": row["plan_date"]}
             for row in rows if int(row["id"]) in unattended]
    if len(items) < WEEK_IDLE_MIN:
        return []
    return [_make(
        "week_idle",
        "本周还有 %d 节课没记录" % len(items),
        "本周（%s ~ %s）有 %d 个课次无人打卡"
        % (start, end, len(items)),
        {"sessions": items, "session_ids": [i["session_id"] for i in items],
         "count": len(items), "week_start": start, "week_end": end},
        {"type": "review_attendance"},
    )]


# ── 公开：触发器 ────────────────────────────────────────────
def collect_triggers(family_id) -> list:
    """扫描本家庭真实数据，产出候选建议（含依据）。**只读**，异常吞掉返回 []。"""
    try:
        conn = db.connect()
        try:
            builders = (_trigger_sessions_low, _trigger_missed_streak,
                        _trigger_sessions_expiring, _trigger_week_idle)
            result = []
            for builder in builders:
                try:
                    result.extend(builder(conn, str(family_id)))
                except Exception:
                    # 单类触发器坏数据不影响其余类（AI 故障不可见）
                    continue
            return result
        finally:
            conn.close()
    except Exception:
        return []


# ── 公开：频控 ──────────────────────────────────────────────
def _can_show(conn, family_id, kind, initialize):
    """频控判据（硬编码）：① 开启 ② 同类 ≥6h ③ 今日 <3 ④ 权重 ≥0.3。"""
    fid = str(family_id)
    kind = str(kind)
    if kind not in ALL_KINDS:
        return False, "未知建议类型"
    row = _weight_row(conn, fid, kind, initialize)
    if not _enabled(row, kind):
        return False, "该类型未开启"
    score = _weight_value(conn, fid, kind, row)
    if score < MIN_SCORE:
        return False, "权重过低（%s < %s）" % (score, MIN_SCORE)

    try:
        last = conn.execute(
            "SELECT shown_at FROM agent_suggestions "
            "WHERE family_id = ? AND kind = ? "
            "ORDER BY shown_at DESC, created_at DESC LIMIT 1",
            (fid, kind)).fetchone()
    except Exception:
        last = None
    if last is not None:
        last_ts = db.parse_time(last["shown_at"])
        now_ts = db.parse_time(db.now_str())
        if last_ts is not None and now_ts is not None:
            if now_ts - last_ts < SAME_KIND_INTERVAL_HOURS * 3600:
                return False, "同类建议 6 小时内已展示"

    try:
        today = helpers.today().isoformat()
        shown = conn.execute(
            "SELECT COUNT(*) AS n FROM agent_suggestions "
            "WHERE family_id = ? AND substr(shown_at, 1, 10) = ?",
            (fid, today)).fetchone()
        today_count = int(shown["n"] or 0) if shown is not None else 0
    except Exception:
        today_count = DAILY_LIMIT  # 查不出来就保守停推
    if today_count >= DAILY_LIMIT:
        return False, "今日建议已达上限 %d 条" % DAILY_LIMIT
    return True, "可以展示"


def can_show(family_id, kind) -> tuple:
    """返回 (能不能出, 原因)。异常一律吞掉 → (False, 原因)。"""
    try:
        conn = db.connect()
        try:
            return _can_show(conn, family_id, kind, initialize=True)
        finally:
            conn.close()
    except Exception as exc:
        return False, "频控检查失败：%s" % exc


# ── 公开：生成与记录（生成/展示分离）────────────────────────
def list_suggestions(family_id, limit=5) -> list:
    """返回本家庭当前该展示的建议（已过频控）。**只读**，不写任何表。

    ⚠️ 2026-12-11 实测修正：同类建议**折叠成一条**（其余同类计入 `also` 计数）。
       原实现按班级逐条出，演示库（从无打卡）一次返回 3 条 `missed_streak`，
       正好把「每日 ≤3 条」的上限吃光，真正该提示的其它类型反而出不来。
       ⇒ 同 kind 只返回第一条 + `also` 计数；`limit` 仍按**返回条目数**计
       （与既有 `test_get_list_honors_limit` 的口径一致）。
    """
    try:
        candidates = collect_triggers(family_id)
        conn = db.connect()
        try:
            out = []
            seen_kinds = set()
            for item in candidates:
                kind = item.get("kind")
                if kind in seen_kinds:
                    continue
                ok, reason = _can_show(conn, family_id, kind,
                                       initialize=False)
                if not ok:
                    continue
                row = _weight_row(conn, family_id, kind, initialize=False)
                data = dict(item)
                data["score"] = _weight_value(conn, family_id, kind, row)
                data["reason"] = reason
                # 同类还有几条（折叠提示，不单独展示）
                extra = sum(1 for c in candidates if c.get("kind") == kind) - 1
                if extra > 0:
                    data["also"] = extra
                seen_kinds.add(kind)
                out.append(data)
                if len(out) >= max(0, int(limit or 0)):
                    break
            return out
        finally:
            conn.close()
    except Exception:
        return []


def mark_shown(family_id, kind) -> bool:
    """真正渲染出来时写一条 shown 记录并计频控；失败静默返回 False。"""
    try:
        conn = db.connect()
        try:
            fid, kind = str(family_id), str(kind)
            _init_weights(conn, fid)
            row = _weight_row(conn, fid, kind, initialize=True)
            score = _weight_value(conn, fid, kind, row)
            title = kind
            detail = None
            evidence = None
            action = None
            try:
                for item in collect_triggers(fid):
                    if item["kind"] == kind:
                        title = item["title"]
                        detail = item["detail"]
                        evidence = item["evidence"]
                        action = item["action"]
                        break
            except Exception:
                pass
            with db.transaction(conn):
                conn.execute(
                    "INSERT INTO agent_suggestions "
                    "(id, family_id, kind, title, detail, evidence_json, action_json, "
                    " score, status, shown_at, responded_at, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (uuid.uuid4().hex, fid, kind, title, detail,
                     db.json_dumps(evidence), db.json_dumps(action), score,
                     "shown", db.now_str(), None, db.now_str()))
                conn.execute(
                    "UPDATE agent_suggestion_weights "
                    "SET shown_count = shown_count + 1, updated_at = ? "
                    "WHERE family_id = ? AND kind = ?",
                    (db.now_str(), fid, kind))
            return True
        finally:
            conn.close()
    except Exception:
        return False


# ── 公开：用户反应（权重学习）──────────────────────────────
def respond(family_id, kind, action) -> dict:
    """action ∈ 'adopted' | 'dismissed'；采纳 +0.1、忽略 -0.15（clamp 0~1），
    记 responded_at 与计数。异常吞掉返回安全字典，不抛。
    """
    fid, kind = str(family_id), str(kind)
    if action not in ("adopted", "dismissed"):
        return {"ok": False, "reason": "无效 action", "kind": kind}
    try:
        conn = db.connect()
        try:
            _init_weights(conn, fid)
            row = _weight_row(conn, fid, kind, initialize=True)
            if row is None:
                return {"ok": False, "reason": "权重表不可用", "kind": kind}
            delta = ADOPT_DELTA if action == "adopted" else -DISMISS_DELTA
            old = float(row["weight"] if row["weight"] is not None else 0.5)
            new = max(0.0, min(1.0, old + delta))
            now = db.now_str()
            counter = ("adopted_count" if action == "adopted"
                       else "dismissed_count")
            with db.transaction(conn):
                conn.execute(
                    "UPDATE agent_suggestion_weights SET weight = ?, "
                    " %s = %s + 1, updated_at = ? WHERE family_id = ? AND kind = ?"
                    % (counter, counter),
                    (new, now, fid, kind))
                # 同步最近一条 shown 记录：score 与权重一致，并记 responded_at
                conn.execute(
                    "UPDATE agent_suggestions SET score = ?, status = ?, "
                    "responded_at = ? WHERE id = ("
                    " SELECT id FROM agent_suggestions WHERE family_id = ? AND kind = ? "
                    " ORDER BY shown_at DESC, created_at DESC LIMIT 1)",
                    (new, action, now, fid, kind))
            return {
                "ok": True, "family_id": fid, "kind": kind, "action": action,
                "score": new, "weight": new,
                "adopted_count": int(row["adopted_count"] or 0)
                                 + (1 if action == "adopted" else 0),
                "dismissed_count": int(row["dismissed_count"] or 0)
                                   + (1 if action == "dismissed" else 0),
            }
        finally:
            conn.close()
    except Exception as exc:
        return {"ok": False, "reason": "权重更新失败：%s" % exc, "kind": kind}
