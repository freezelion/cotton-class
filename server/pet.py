"""宠物养成业务层（116 / P2）：状态现算、棉铃流水、给铃去重。

硬约束（任务书 §2）：
  1. member_id 只由路由层从会话 family_id 反查得到，本模块从不读请求参数里的 id。
  2. 情绪 mood 现算不落库；阶段 stage 由「互动自然日去重数」驱动。
  3. 给铃动作全部带 dedup_key，并用 agent_guard.idempotent 闸门；给铃/扣铃与
     流水、状态写在同一个 db.transaction 里，失败整体回滚。
  4. 故障不可见：异常由本模块吞掉返回默认值，绝不把路由打穿成 5xx。
  5. 只用标准库 + 既有 db / agent_guard；时间一律 db.now_str() 本地时间串。
"""
import logging
import time
import uuid

from . import agent_guard, db

_LOG = logging.getLogger(__name__)

SCOPE = "user"                      # 与 user_ui_prefs 同一口径：每成员一只
INTERACT_KINDS = frozenset({"open_chat", "confirm", "checkin", "pet", "feed"})
SHELL_KINDS = frozenset({"open_chat", "confirm", "checkin", "pet"})

FEED_COST = 5                       # 喂养消耗 5 铃
FEED_DAILY_LIMIT = 2                # 每日最多喂 2 次
CHECKIN_DAILY_LIMIT = 3             # checkin 每自然日最多给 3 次铃
PET_WINDOW_SEC = 6 * 3600           # 抚摸 6 小时窗口
CELEBRATE_WINDOW_SEC = 300          # 刚完成 feed / confirm 的 5 分钟庆祝窗
DAY_SEC = 86400

_STAGE_THRESHOLDS = ((30, "ball"), (7, "puff"), (0, "sprout"))
_MESSAGES = {
    "pet": "棉棉很舒服",
    "open_chat": "今天来过啦",
    "checkin": "打卡成功，棉棉 +1 铃",
    "confirm": "安排好了，棉棉 +1 铃",
    "feed": "棉棉吃饱了",
}


def stage_of(days) -> str:
    """互动天数 → 阶段：0-6 棉苗 / 7-29 棉朵 / >=30 棉球。"""
    try:
        value = max(0, int(days or 0))
    except (TypeError, ValueError):
        value = 0
    for threshold, name in _STAGE_THRESHOLDS:
        if value >= threshold:
            return name
    return "sprout"


def default_state() -> dict:
    """故障兜底：一个「什么都没发生」的新棉棉；字段与 state_data 完全一致。"""
    return {
        "stage": "sprout",
        "shells": 0,
        "mood": "smile",
        "can_feed": False,
        "last_fed_at": None,
        "last_pet_at": None,
        "interact_days": 0,
    }


def count_interact_days(conn, member_id) -> int:
    """互动天数 = 有互动记录的自然日去重计数（不是次数累加）。"""
    try:
        row = conn.execute(
            "SELECT COUNT(DISTINCT substr(created_at, 1, 10)) AS n "
            "FROM ai_pet_events WHERE member_id = ?", (str(member_id),)
        ).fetchone()
        return max(0, int(row["n"] or 0)) if row else 0
    except Exception:
        _LOG.debug("互动天数现算失败，按 0 天", exc_info=True)
        return 0


def _feed_count_today(conn, member_id, day) -> int:
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM ai_pet_events "
            "WHERE member_id = ? AND kind = 'feed' AND substr(created_at, 1, 10) = ?",
            (str(member_id), day),
        ).fetchone()
        return max(0, int(row["n"] or 0)) if row else 0
    except Exception:
        return 0


def _last_at(conn, member_id, kind):
    try:
        row = conn.execute(
            "SELECT created_at FROM ai_pet_events "
            "WHERE member_id = ? AND kind = ? ORDER BY created_at DESC, id DESC LIMIT 1",
            (str(member_id), kind),
        ).fetchone()
        return str(row["created_at"]) if row and row["created_at"] else None
    except Exception:
        return None


def mood_of(conn, member_id, now=None) -> str:
    """情绪现算：celebrate > happy > sleepy > hungry > smile，命中第一个即返回。

    「今日课全打卡」与「今日有互动」共用 ai_pet_events：打卡成功会记 checkin，
    因此今日全打卡必然落在同一口径里，不另开一条查询。
    从未喂过不算饿（新棉棉先给笑脸），避免出现「第一天就蔫」的反直觉体验。
    """
    at = time.time() if now is None else float(now)
    try:
        recent = db.to_time_str(at - CELEBRATE_WINDOW_SEC)
        row = conn.execute(
            "SELECT 1 FROM ai_pet_events WHERE member_id = ? "
            "AND kind IN ('feed','confirm') AND created_at >= ? LIMIT 1",
            (str(member_id), recent),
        ).fetchone()
        if row is not None:
            return "celebrate"

        today = db.to_time_str(at)[:10]
        row = conn.execute(
            "SELECT 1 FROM ai_pet_events WHERE member_id = ? "
            "AND substr(created_at, 1, 10) = ? LIMIT 1",
            (str(member_id), today),
        ).fetchone()
        if row is not None:
            return "happy"

        hour = time.localtime(at).tm_hour
        if hour >= 22 or hour < 7:
            return "sleepy"

        last_fed = _last_at(conn, member_id, "feed")
        fed_at = db.parse_time(last_fed)
        if fed_at is not None and at - fed_at > DAY_SEC:
            return "hungry"
    except Exception:
        _LOG.debug("情绪现算失败，回落 smile", exc_info=True)
    return "smile"


def state_data(conn, member_id, now=None) -> dict:
    """首屏一次拿全：阶段/棉铃/情绪/可喂/上次互动/互动天数。"""
    at = time.time() if now is None else float(now)
    try:
        row = conn.execute(
            "SELECT shells, last_fed_at, last_pet_at FROM ai_pet_state "
            "WHERE member_id = ? AND scope = ?", (str(member_id), SCOPE)
        ).fetchone()
    except Exception:
        _LOG.debug("宠物状态读取失败，回落默认值", exc_info=True)
        row = None

    days = count_interact_days(conn, member_id)
    shells = max(0, int(row["shells"] or 0)) if row else 0
    fed_today = _feed_count_today(conn, member_id, db.to_time_str(at)[:10])
    return {
        "stage": stage_of(days),
        "shells": shells,
        "mood": mood_of(conn, member_id, at),
        "can_feed": shells >= FEED_COST and fed_today < FEED_DAILY_LIMIT,
        "last_fed_at": str(row["last_fed_at"]) if row and row["last_fed_at"] else None,
        "last_pet_at": str(row["last_pet_at"]) if row and row["last_pet_at"] else None,
        "interact_days": days,
    }


def _upsert_state(conn, member_id, *, shells_delta, ts, last_fed=None, last_pet=None):
    """状态行就地增减；stage / interact_days / feed_count 一律现算后回填，不另存真相。"""
    days = count_interact_days(conn, member_id)
    today = ts[:10]
    fed_today = _feed_count_today(conn, member_id, today)
    conn.execute(
        "INSERT INTO ai_pet_state "
        "(member_id, scope, stage, shells, feed_count, last_fed_at, last_pet_at, "
        " interact_days, reserved_exchange_json, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(member_id, scope) DO UPDATE SET "
        "stage = excluded.stage, shells = MAX(0, ai_pet_state.shells + excluded.shells), "
        "feed_count = excluded.feed_count, "
        "last_fed_at = COALESCE(excluded.last_fed_at, ai_pet_state.last_fed_at), "
        "last_pet_at = COALESCE(excluded.last_pet_at, ai_pet_state.last_pet_at), "
        "interact_days = excluded.interact_days, updated_at = excluded.updated_at",
        (str(member_id), SCOPE, stage_of(days), shells_delta, fed_today,
         last_fed, last_pet, days, db.json_dumps({"pending": 0, "history": []}), ts),
    )


def _checkin_dedup(conn, member_id, day):
    """打卡槽位：每自然日 1..3，第 4 次起 amount=0（不给铃也不记流水）。"""
    row = conn.execute(
        "SELECT COUNT(DISTINCT dedup_key) AS n FROM ai_pet_events "
        "WHERE member_id = ? AND kind = 'checkin' AND substr(created_at, 1, 10) = ?",
        (str(member_id), day),
    ).fetchone()
    slot = max(0, int(row["n"] or 0)) + 1 if row else 1
    return "checkin:%s:%d" % (day, slot), 1 if slot <= CHECKIN_DAILY_LIMIT else 0


def perform_action(conn, family_id, member_id, kind, dedup_key=None, now=None) -> dict:
    """记一次互动；给铃/扣铃与流水、状态在同一事务，同 dedup_key 只生效一次。

    返回体 = state_data 全字段 + gained（本次实际收支）/ message / stage_changed / replay。
    kind 只认 INTERACT_KINDS；未知 kind 直接回当前状态，什么都不写。
    """
    name = str(kind or "").strip().lower()
    at = time.time() if now is None else float(now)
    before = state_data(conn, member_id, at)
    if name not in INTERACT_KINDS:
        return dict(before, gained=0, message="", stage_changed=False, replay=False)

    ts = db.to_time_str(at)
    day = ts[:10]
    if name == "feed":
        if not before["can_feed"]:
            return dict(before, gained=0, message="棉铃不够，或今天已经喂过两次",
                        stage_changed=False, replay=False)
        amount = -FEED_COST
        dedup = str(dedup_key or "") or ("feed:%s" % uuid.uuid4().hex)
    elif name == "pet":
        amount = 1
        dedup = "pet:%d" % int(at // PET_WINDOW_SEC)   # 6 小时窗口，同一窗口只给一次
    elif name == "open_chat":
        amount = 1
        dedup = "open_chat:%s" % day                    # 每自然日只给一次
    elif name == "checkin":
        dedup, amount = _checkin_dedup(conn, member_id, day)
    else:  # confirm：每条草案一次，前端带草案幂等键；没带才退化成随机键
        amount = 1
        dedup = str(dedup_key or "") or ("confirm:%s" % uuid.uuid4().hex)

    # 闸门 key 带 member_id，避免同一家庭多成员互相吃掉对方的窗口；family_id 由闸门自己隔离。
    gate_key = "%s:%s:%s" % (str(member_id), name, dedup)
    replay = False
    try:
        with db.transaction(conn):
            _, replay = agent_guard.idempotent(
                conn, family_id, gate_key, "pet_" + name, {"kind": name})
            if not replay and amount != 0:
                conn.execute(
                    "INSERT INTO ai_pet_events "
                    "(id, member_id, kind, amount, dedup_key, created_at) "
                    "VALUES (?,?,?,?,?,?)",
                    (uuid.uuid4().hex, str(member_id), name, amount, dedup, ts),
                )
                _upsert_state(
                    conn, member_id, shells_delta=amount, ts=ts,
                    last_fed=ts if name == "feed" else None,
                    last_pet=ts if name == "pet" else None,
                )
    except Exception:
        _LOG.debug("宠物动作写入失败，整笔回滚并返回当前状态", exc_info=True)
        return dict(default_state(), gained=0, message="", stage_changed=False, replay=False)

    after = state_data(conn, member_id, at)
    message = _MESSAGES.get(name, "")
    if name == "pet" and (replay or amount == 0):
        message = "棉棉很舒服"
    if name == "feed" and amount < 0:
        message = "棉棉吃饱了，-5 铃"
    if name == "checkin" and amount == 0:
        message = "今天打卡奖励已经拿满啦"
    return dict(
        after,
        gained=0 if (replay or amount == 0) else amount,
        message=message,
        stage_changed=(before["stage"] != after["stage"]),
        replay=bool(replay),
    )
