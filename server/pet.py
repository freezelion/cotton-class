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

from . import agent_guard, db, pet_persona, pet_stages

_LOG = logging.getLogger(__name__)

SCOPE = "user"                      # 与 user_ui_prefs 同一口径：每成员一只
INTERACT_KINDS = frozenset({"open_chat", "confirm", "checkin", "uncheckin", "pet", "feed"})
SHELL_KINDS = frozenset({"open_chat", "confirm", "checkin", "pet"})

FEED_COST = 5                       # 喂养消耗 5 铃
FEED_DAILY_LIMIT = 2                # 每日最多喂 2 次
CHECKIN_DAILY_LIMIT = 3             # checkin 每自然日最多给 3 次铃
PET_WINDOW_SEC = 6 * 3600           # 抚摸 6 小时窗口
CELEBRATE_WINDOW_SEC = 300          # 刚完成 feed / confirm 的 5 分钟庆祝窗
DAY_SEC = 86400

_MESSAGES = {
    "pet": "棉棉很舒服",
    "open_chat": "今天来过啦",
    "checkin": "打卡成功，棉棉 +1 铃",
    "uncheckin": "取消打卡，棉铃 -1",
    "confirm": "安排好了，棉棉 +1 铃",
    "feed": "棉棉吃饱了",
}


def stage_of(days) -> str:
    """互动天数 → 阶段（门槛表在 pet_stages，v2 友好化：0/2/5/10/18/30/45/60+）。

    保留本函数名供既有调用方使用；实现统一委托给阶段常量模块，避免两处门槛漂移。
    """
    return pet_stages.stage_of_days(days)


def _today_interactions(conn, member_id, day, pet_id="main") -> int:
    """今日互动次数：当日互动流水**行数**（排除 undo: 冲正行）。

    与「互动天数」不同：这里一天互动 N 次就是 N（成长值口径修复，设计稿 §9.5 A2）。
    只认真正算互动的五种 kind；S0 预留的 birth/buy 等不算。
    """
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM ai_pet_events "
            "WHERE member_id = ? AND pet_id = ? "
            "AND kind IN ('open_chat','confirm','checkin','pet','feed') "
            "AND substr(created_at, 1, 10) = ? "
            "AND COALESCE(dedup_key, '') NOT LIKE 'undo:%'",
            (str(member_id), str(pet_id), day),
        ).fetchone()
        return max(0, int(row["n"] or 0)) if row else 0
    except Exception:
        _LOG.debug("今日互动次数现算失败，按 0 次", exc_info=True)
        return 0


def _stage_progress(days) -> dict:
    """阶段进度：只做字段映射，计算真源仍是 pet_stages.stage_progress（不另算一遍）。"""
    info = pet_stages.stage_progress(days)
    return {
        "stage": info["key"],
        "stage_name": info["name"],
        "days": info["days"],
        "next_stage": info["next_key"],
        "next_stage_name": info["next_name"],
        "next_threshold": info["next_at"],
        "days_left": info["remaining"],
        "percent": info["progress"],
    }


def default_state() -> dict:
    """故障兜底：一个「什么都没发生」的新棉棉；字段与 state_data 完全一致。"""
    return {
        "stage": "sprout",
        "shells": 0,
        "mood": "smile",
        # S2：性格只影响说话风格（不参与任何数值），生成时确定性分配
        "personality": pet_persona.assign_personality("__default__"),
        "can_feed": False,
        "last_fed_at": None,
        "last_pet_at": None,
        "interact_days": 0,
        "today_interactions": 0,
        "stage_progress": _stage_progress(0),
    }


def count_interact_days(conn, member_id, pet_id="main") -> int:
    """互动天数 = 有互动记录的自然日去重计数（不是次数累加）。"""
    try:
        row = conn.execute(
            # ★ 冲正行（dedup_key 前缀 undo:）不算互动：昨天打卡、今天撤销，
            #   不该给今天凭空 +1 互动天（会虚增阶段）
            "SELECT COUNT(DISTINCT substr(created_at, 1, 10)) AS n "
            "FROM ai_pet_events WHERE member_id = ? AND pet_id = ? "
            "AND COALESCE(dedup_key, '') NOT LIKE 'undo:%'",
            (str(member_id), str(pet_id))
        ).fetchone()
        return max(0, int(row["n"] or 0)) if row else 0
    except Exception:
        _LOG.debug("互动天数现算失败，按 0 天", exc_info=True)
        return 0


def _feed_count_today(conn, member_id, day, pet_id="main") -> int:
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM ai_pet_events "
            "WHERE member_id = ? AND pet_id = ? AND kind = 'feed' "
            "AND substr(created_at, 1, 10) = ?",
            (str(member_id), str(pet_id), day),
        ).fetchone()
        return max(0, int(row["n"] or 0)) if row else 0
    except Exception:
        return 0


def _last_at(conn, member_id, kind, pet_id="main"):
    try:
        row = conn.execute(
            "SELECT created_at FROM ai_pet_events "
            "WHERE member_id = ? AND pet_id = ? AND kind = ? "
            "ORDER BY created_at DESC, id DESC LIMIT 1",
            (str(member_id), str(pet_id), kind),
        ).fetchone()
        return str(row["created_at"]) if row and row["created_at"] else None
    except Exception:
        return None


def mood_of(conn, member_id, now=None, pet_id="main") -> str:
    """情绪现算：celebrate > happy > sleepy > hungry > smile，命中第一个即返回。

    「今日课全打卡」与「今日有互动」共用 ai_pet_events：打卡成功会记 checkin，
    因此今日全打卡必然落在同一口径里，不另开一条查询。
    从未喂过不算饿（新棉棉先给笑脸），避免出现「第一天就蔫」的反直觉体验。
    """
    at = time.time() if now is None else float(now)
    try:
        recent = db.to_time_str(at - CELEBRATE_WINDOW_SEC)
        row = conn.execute(
            "SELECT 1 FROM ai_pet_events WHERE member_id = ? AND pet_id = ? "
            "AND kind IN ('feed','confirm') AND created_at >= ? LIMIT 1",
            (str(member_id), str(pet_id), recent),
        ).fetchone()
        if row is not None:
            return "celebrate"

        today = db.to_time_str(at)[:10]
        row = conn.execute(
            "SELECT 1 FROM ai_pet_events WHERE member_id = ? AND pet_id = ? "
            "AND substr(created_at, 1, 10) = ? LIMIT 1",
            (str(member_id), str(pet_id), today),
        ).fetchone()
        if row is not None:
            return "happy"

        hour = time.localtime(at).tm_hour
        if hour >= 22 or hour < 7:
            return "sleepy"

        last_fed = _last_at(conn, member_id, "feed", pet_id)
        fed_at = db.parse_time(last_fed)
        if fed_at is not None and at - fed_at > DAY_SEC:
            return "hungry"
    except Exception:
        _LOG.debug("情绪现算失败，回落 smile", exc_info=True)
    return "smile"


def state_data(conn, member_id, now=None, pet_id="main") -> dict:
    """首屏一次拿全：阶段/棉铃/情绪/可喂/上次互动/互动天数。"""
    at = time.time() if now is None else float(now)
    try:
        row = conn.execute(
            "SELECT shells, last_fed_at, last_pet_at FROM ai_pet_state "
            "WHERE member_id = ? AND pet_id = ? AND scope = ?",
            (str(member_id), str(pet_id), SCOPE)
        ).fetchone()
    except Exception:
        _LOG.debug("宠物状态读取失败，回落默认值", exc_info=True)
        row = None

    days = count_interact_days(conn, member_id, pet_id)
    shells = max(0, int(row["shells"] or 0)) if row else 0
    today = db.to_time_str(at)[:10]
    fed_today = _feed_count_today(conn, member_id, today, pet_id)
    return {
        "stage": stage_of(days),
        "shells": shells,
        "mood": mood_of(conn, member_id, at, pet_id),
        # S2：性格来自库（老库 NULL 时按 id 确定性回算，不写库）
        "personality": pet_persona.personality_of(conn, member_id, pet_id),
        "can_feed": shells >= FEED_COST and fed_today < FEED_DAILY_LIMIT,
        "last_fed_at": str(row["last_fed_at"]) if row and row["last_fed_at"] else None,
        "last_pet_at": str(row["last_pet_at"]) if row and row["last_pet_at"] else None,
        "interact_days": days,
        "today_interactions": _today_interactions(conn, member_id, today, pet_id),
        "stage_progress": _stage_progress(days),
    }


def _upsert_state(conn, member_id, *, shells_delta, ts, last_fed=None, last_pet=None,
                  pet_id="main"):
    """状态行就地增减；stage / interact_days / feed_count 一律现算后回填，不另存真相。"""
    days = count_interact_days(conn, member_id, pet_id)
    today = ts[:10]
    fed_today = _feed_count_today(conn, member_id, today, pet_id)
    conn.execute(
        "INSERT INTO ai_pet_state "
        "(member_id, pet_id, scope, stage, personality, shells, feed_count, last_fed_at, "
        " last_pet_at, interact_days, reserved_exchange_json, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(member_id, pet_id, scope) DO UPDATE SET "
        "stage = excluded.stage, "
        # 老库 personality 为 NULL 时确定性回填；已有性格不覆盖（换性格会前后矛盾）
        "personality = COALESCE(ai_pet_state.personality, excluded.personality), "
        "shells = MAX(0, ai_pet_state.shells + excluded.shells), "
        "feed_count = excluded.feed_count, "
        "last_fed_at = COALESCE(excluded.last_fed_at, ai_pet_state.last_fed_at), "
        "last_pet_at = COALESCE(excluded.last_pet_at, ai_pet_state.last_pet_at), "
        "interact_days = excluded.interact_days, updated_at = excluded.updated_at",
        (str(member_id), str(pet_id), SCOPE, stage_of(days),
         pet_persona.assign_personality(member_id, pet_id),
         shells_delta, fed_today, last_fed, last_pet, days,
         db.json_dumps({"pending": 0, "history": []}), ts),
    )


def _today_checkin_keys(conn, member_id, day, pet_id="main"):
    """今天所有**给铃**行的 dedup_key（排除 undo: 冲正行）。"""
    rows = conn.execute(
        "SELECT dedup_key FROM ai_pet_events "
        "WHERE member_id = ? AND pet_id = ? AND kind = 'checkin' "
        "AND substr(created_at, 1, 10) = ? "
        "AND amount > 0 AND COALESCE(dedup_key, '') NOT LIKE 'undo:%'",
        (str(member_id), str(pet_id), day),
    ).fetchall()
    return [str(r[0] or "") for r in rows if r[0]]


def _reversed_keys(conn, member_id, pet_id="main"):
    """已被冲正的原 key 集合（冲正行 dedup = undo:<原key>）。"""
    rows = conn.execute(
        "SELECT dedup_key FROM ai_pet_events "
        "WHERE member_id = ? AND pet_id = ? AND kind = 'checkin' AND amount < 0 "
        "AND dedup_key LIKE 'undo:%'",
        (str(member_id), str(pet_id)),
    ).fetchall()
    return {str(r[0])[5:] for r in rows if r[0]}


def _checkin_dedup(conn, member_id, day, pet_id="main"):
    """打卡给铃的键与数额。

    ★ 2026-12-12 加冲正后重写（否则「取消→再打卡」会两头坏）：
      · **索引单调递增**（取今天已用过的最大槽位 +1），不复用被冲正腾出的编号——
        编号一复用，幂等闸门会把「重新打卡」当成同一笔而吞掉，白打不给铃；
      · **上限按净得数判**（今天已给铃且未被冲正的笔数），
        所以「打了又取消」会把名额还回来，但反复打/撤刷不出超过 3 颗。
    """
    keys = _today_checkin_keys(conn, member_id, day, pet_id)
    reversed_set = _reversed_keys(conn, member_id, pet_id)
    used = set()
    net = 0
    for k in keys:
        parts = k.split(":")
        if len(parts) >= 3:
            try:
                used.add(int(parts[2]))
            except ValueError:
                pass
        if k not in reversed_set:
            net += 1
    slot = (max(used) + 1) if used else 1
    amount = 1 if net < CHECKIN_DAILY_LIMIT else 0
    return "checkin:%s:%d" % (day, slot), amount


def _find_reversible_checkin(conn, member_id, pet_id="main"):
    """找**最近一笔还没被冲正**的打卡给铃流水，返回它的 dedup_key（没有则 None）。

    ⚠️ 台账里 checkin 只记「哪天第几槽」，不记具体课次/成员（既有设计，不改口径），
      所以撤销时冲的是「最近那笔还没退的」——
      总数一定对（退一次 = 少一颗），只是退到哪一行按时间倒序取。
    """
    try:
        row = conn.execute(
            "SELECT e.dedup_key AS k FROM ai_pet_events e "
            "WHERE e.member_id = ? AND e.pet_id = ? AND e.kind = 'checkin' AND e.amount > 0 "
            "AND COALESCE(e.dedup_key, '') NOT LIKE 'undo:%' "
            "AND NOT EXISTS (SELECT 1 FROM ai_pet_events u "
            "                WHERE u.member_id = e.member_id AND u.pet_id = e.pet_id "
            "                  AND u.kind = 'checkin' "
            "                  AND u.amount < 0 AND u.dedup_key = 'undo:' || e.dedup_key) "
            "ORDER BY e.created_at DESC LIMIT 1",
            (str(member_id), str(pet_id)),
        ).fetchone()
        return str(row["k"]) if row and row["k"] else None
    except Exception:
        _LOG.debug("查找可冲正打卡失败", exc_info=True)
        return None


def perform_action(conn, family_id, member_id, kind, dedup_key=None, now=None,
                   pet_id="main") -> dict:
    """记一次互动；给铃/扣铃与流水、状态在同一事务，同 dedup_key 只生效一次。

    返回体 = state_data 全字段 + gained（本次实际收支）/ message / stage_changed / replay。
    kind 只认 INTERACT_KINDS；未知 kind 直接回当前状态，什么都不写。
    """
    name = str(kind or "").strip().lower()
    at = time.time() if now is None else float(now)
    before = state_data(conn, member_id, at, pet_id)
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
        dedup, amount = _checkin_dedup(conn, member_id, day, pet_id)
        if amount == 0:
            # ★ 奖励已满这一次**不进幂等闸门**：否则它占掉的槽位键会在
            #   「取消一次后再打」时被当成重复而吞掉（白打不给铃）
            return dict(before, gained=0, message="今天打卡奖励已经拿满啦",
                        stage_changed=False, replay=False)
    elif name == "uncheckin":
        # ★ 取消打卡 ⇒ 冲正（用户 2026-12-12：「我取消打卡居然没有减棉铃」）
        #   没有可退的（从没打过卡 / 已退过）→ amount=0，什么都不写
        orig = _find_reversible_checkin(conn, member_id, pet_id)
        if not orig:
            return dict(before, gained=0, message="没有需要退回的打卡奖励",
                        stage_changed=False, replay=False)
        dedup = "undo:%s" % orig
        amount = -1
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
                # 表 CHECK 只认这几种 kind ⇒ 冲正行写成 kind='checkin' + 负数，
                # 由 dedup_key 的 undo: 前缀标识；台账两条都在，可审计（不静默改历史行）
                row_kind = "checkin" if name == "uncheckin" else name
                conn.execute(
                    "INSERT INTO ai_pet_events "
                    "(id, member_id, pet_id, kind, amount, dedup_key, created_at) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (uuid.uuid4().hex, str(member_id), str(pet_id),
                     row_kind, amount, dedup, ts),
                )
                _upsert_state(
                    conn, member_id, shells_delta=amount, ts=ts,
                    last_fed=ts if name == "feed" else None,
                    last_pet=ts if name == "pet" else None,
                    pet_id=pet_id,
                )
    except Exception:
        _LOG.debug("宠物动作写入失败，整笔回滚并返回当前状态", exc_info=True)
        return dict(default_state(), gained=0, message="", stage_changed=False, replay=False)

    after = state_data(conn, member_id, at, pet_id)
    message = _MESSAGES.get(name, "")
    if name == "pet" and (replay or amount == 0):
        # ★ S2：6 小时窗口内再摸也要有反馈**并说明原因**（不许点了没反应）
        message = "棉棉刚摸过，歇会儿（6 小时内再摸不再给铃）"
    if name == "feed" and amount < 0:
        message = "棉棉吃饱了，-5 铃"
    if name == "checkin" and amount == 0:
        message = "今天打卡奖励已经拿满啦"
    if name == "uncheckin" and replay:
        message = "这笔打卡之前已经退过了"
    return dict(
        after,
        gained=0 if (replay or amount == 0) else amount,
        message=message,
        stage_changed=(before["stage"] != after["stage"]),
        replay=bool(replay),
    )
