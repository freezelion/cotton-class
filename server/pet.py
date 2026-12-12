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
REAL_INTERACT_KINDS = frozenset({"confirm", "checkin", "pet", "feed"})
"""**实质互动**：open_chat 只是「打开聊天窗口」，不算真的陪它玩（否则 curious 永远触发不到）。"""

FEED_COST = 5                       # 喂养消耗 5 铃
FEED_DAILY_LIMIT = 2                # 每日最多喂 2 次
CHECKIN_DAILY_LIMIT = 3             # checkin 每自然日最多给 3 次铃
PET_WINDOW_SEC = 6 * 3600           # 抚摸 6 小时窗口
CELEBRATE_WINDOW_SEC = 300          # 刚完成 feed / confirm 的 5 分钟庆祝窗
DAY_SEC = 86400

# ── 117 v2 / 扩展表情触发条件（2026-12-13）────────────────
SURPRISE_WINDOW_SEC = 90           # 刚被摸 ⇒ surprise（受宠若惊）
WINK_INTERACT_COUNT = 3            # 今日互动 ≥3 次 ⇒ wink（心情好、卖萌）
CURIOUS_WINDOW_SEC = 30 * 60       # 刚开过聊天但没互动 ⇒ curious（想被理）
ANGRY_DAYS = 2                     # 连续 2 天没照顾 ⇒ angry（被冷落，早于虚弱）

# ── 117 v2 / S4 虚弱 / 重生（用户拍板：2 天虚弱、5 天重生；永远不删宠物）──
WEAK_DAYS = 2                       # 距上次照顾 > 2 天 ⇒ hunger_state='weak'
REBIRTH_DAYS = 5                    # 距上次照顾 > 5 天 ⇒ 触发重生
CARE_KINDS = frozenset({"open_chat", "confirm", "checkin", "pet", "feed"})
"""算「照顾」的互动：每次成功互动都刷新 hunger_at（打卡也算，口径已拍板）。"""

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
    """今日互动次数：当日互动**去重后的次数**（排除 undo: 冲正行）。

    与「互动天数」不同：这里一天互动 N 次就是 N（成长值口径修复，设计稿 §9.5 A2）。
    只认真正算互动的五种 kind；S0 预留的 birth/buy 等不算。

    ★ 2026-12-13：按 **dedup_key 去重**（COUNT(DISTINCT)）。
      抚摸的 dedup 是 6 小时窗口，同窗口摸多次只算 1 次互动；
      但事件行照记（每摸一次一行）—— 那样服务端情绪才能感知「刚被摸过」。
      「次数按去重、情绪按行数」两个口径各司其职。
    """
    try:
        row = conn.execute(
            "SELECT COUNT(DISTINCT COALESCE(dedup_key, id)) AS n FROM ai_pet_events "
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


def _count_today_kinds(conn, member_id, kinds, day, pet_id="main") -> int:
    """今日**指定 kind 集合**的互动行数（排除 undo: 冲正行）。

    ⚠️ 这里用字符串拼接而不是 % 格式化：SQL 里有 `LIKE 'undo:%'`，
    `%` 会被当格式符吃掉 → 抛异常 → 被 except 吞掉 → **静默返回 0**（踩过）。
    """
    if not kinds:
        return 0
    try:
        marks = ",".join("?" for _ in kinds)
        # ★ 按 dedup_key 去重（与 _today_interactions 同口径）：同窗口的多次抚摸算 1 次
        sql = ("SELECT COUNT(DISTINCT COALESCE(dedup_key, id)) AS n FROM ai_pet_events "
               "WHERE member_id = ? AND pet_id = ? AND kind IN (" + marks + ") "
               "AND substr(created_at, 1, 10) = ? "
               "AND COALESCE(dedup_key, '') NOT LIKE 'undo:%'")
        args = [str(member_id), str(pet_id)] + list(kinds) + [day]
        row = conn.execute(sql, args).fetchone()
        return max(0, int(row["n"] or 0)) if row else 0
    except Exception:
        _LOG.warning("按 kind 计今日互动失败，按 0 次", exc_info=True)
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
        # 117 v2 / S4：虚弱 / 重生 + 多只并存（main 之外还没宝宝就是空列表）
        "name": None,
        "generation": 1,
        "hunger_state": "ok",
        "hunger_days": 0,
        "pets": [],
    }


def count_interact_days(conn, member_id, pet_id="main") -> int:
    """互动天数 = 有互动记录的自然日去重计数（不是次数累加）。

    ★ 117 v2 / S4 两处口径收紧（对既有调用方是修复而非变卦）：
      · 只认五种真互动 kind —— S0 预留的 birth/buy/rebirth 等台账行**不算**互动天
        （_today_interactions 的注释早已写明这个口径，本函数此前漏了同样的过滤，
        S3 起 buy 行落库后会把买装扮那天虚增成互动天）；
      · 只数**最近一次 rebirth 流水之后**的互动 —— 重生后 interact_days 归零、
        重新长大（rebirth 动作「成长重置」的实现根基；birth 行挂在主角身上，
        生宝宝不会重置主角成长，宝宝自己的流水天然从出生之后才开始）。
    """
    try:
        # ★ 冲正行（dedup_key 前缀 undo:）不算互动：昨天打卡、今天撤销，
        #   不该给今天凭空 +1 互动天（会虚增阶段）
        row = conn.execute(
            "SELECT MAX(created_at) AS since FROM ai_pet_events "
            "WHERE member_id = ? AND pet_id = ? AND kind = 'rebirth'",
            (str(member_id), str(pet_id)),
        ).fetchone()
        since = str(row["since"]) if row and row["since"] else None
        sql = (
            "SELECT COUNT(DISTINCT substr(created_at, 1, 10)) AS n "
            "FROM ai_pet_events WHERE member_id = ? AND pet_id = ? "
            "AND kind IN ('open_chat','confirm','checkin','pet','feed') "
            "AND COALESCE(dedup_key, '') NOT LIKE 'undo:%'"
        )
        args = [str(member_id), str(pet_id)]
        if since:
            sql += " AND created_at >= ?"
            args.append(since)
        row = conn.execute(sql, args).fetchone()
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


def _last_at(conn, member_id, kind, pet_id="main", kinds=None):
    """最近一次某类互动的时间。kind=None 且给了 kinds ⇒ 在这组 kind 里取最近一次。"""
    try:
        if kinds:
            marks = ",".join("?" for _ in kinds)
            args = [str(member_id), str(pet_id)] + list(kinds)
            row = conn.execute(
                "SELECT created_at FROM ai_pet_events "
                "WHERE member_id = ? AND pet_id = ? AND kind IN (%s) "
                "ORDER BY created_at DESC, id DESC LIMIT 1" % marks,
                args,
            ).fetchone()
        else:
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
    """情绪现算（2026-12-13 扩到 9 档）。

    优先级（命中第一个即返回）：
        celebrate（刚喂/确认 5 分钟内）> surprise（刚被摸 90 秒内）
        > happy（今日有互动）> wink（今日互动 ≥3 次，卖萌）
        > curious（今日没互动但刚开过聊天 ⇒ 想被理）
        > sleepy（22:00–07:00）> angry（连续 2 天没互动 ⇒ 被冷落）
        > hungry（距上次喂 >24h）> smile（兜底）

    「今日课全打卡」与「今日有互动」共用 ai_pet_events：打卡成功会记 checkin，
    因此今日全打卡必然落在同一口径里，不另开一条查询。
    从未喂过不算饿（新棉棉先给笑脸），避免出现「第一天就蔫」的反直觉体验。

    ★ 新增 4 档（wink/surprise/curious/angry）都有**真实触发条件**，
      不是随机换脸：surprise=被摸的那一下；wink=今天被照顾多次；
      curious=来过了但没搭理它；angry=好几天没人理它。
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

        # surprise：刚被摸（90 秒窗）——「被吓一跳/受宠若惊」
        pet_recent = db.to_time_str(at - SURPRISE_WINDOW_SEC)
        row = conn.execute(
            "SELECT 1 FROM ai_pet_events WHERE member_id = ? AND pet_id = ? "
            "AND kind = 'pet' AND created_at >= ? LIMIT 1",
            (str(member_id), str(pet_id), pet_recent),
        ).fetchone()
        if row is not None:
            return "surprise"

        today = db.to_time_str(at)[:10]
        n_real = _count_today_kinds(conn, str(member_id), REAL_INTERACT_KINDS, today, pet_id)
        n_today = _today_interactions(conn, str(member_id), today, pet_id)
        if n_real >= 1:
            # 今天有**实质互动**（打卡/确认/喂食/抚摸）⇒ 心情好
            #   互动够多 ⇒ 开始卖萌（wink）
            # ★ 优先级高于 sleepy：深夜喂完食该显示开心，不是犯困。
            return "wink" if n_today >= WINK_INTERACT_COUNT else "happy"

        # 今天只开了聊天窗口、没实质互动：
        #   刚开的（30 分钟内）⇒ curious（想被理）；早开的 ⇒ 维持 happy 老口径
        last_chat = _last_at(conn, str(member_id), "open_chat", pet_id)
        chat_at = db.parse_time(last_chat)
        if chat_at is not None:
            if at - chat_at <= CURIOUS_WINDOW_SEC:
                return "curious"
            return "happy"

        hour = time.localtime(at).tm_hour
        if hour >= 22 or hour < 7:
            return "sleepy"
        # angry：连续 ≥2 天没有任何照顾 ⇒「被冷落」（仍早于虚弱阈值，表达不满而非虚弱）
        last_care = _last_at(conn, member_id, None, pet_id, kinds=CARE_KINDS)
        cared_at = db.parse_time(last_care)
        if cared_at is not None and at - cared_at >= ANGRY_DAYS * DAY_SEC:
            return "angry"

        last_fed = _last_at(conn, member_id, "feed", pet_id)
        fed_at = db.parse_time(last_fed)
        if fed_at is not None and at - fed_at > DAY_SEC:
            return "hungry"
    except Exception:
        _LOG.debug("情绪现算失败，回落 smile", exc_info=True)
    return "smile"


def hunger_info(conn, member_id, pet_id="main", now=None) -> dict:
    """虚弱判定（只读）：距上次照顾 > WEAK_DAYS 天 ⇒ hunger_state='weak'。

    hunger_at 从未被写过（老库 / 全新宠物）⇒ 按 ok 处理，不判饿
    （与 mood_of 的「从未喂过不算饿」同一反直觉兜底）。
    """
    at = time.time() if now is None else float(now)
    try:
        row = conn.execute(
            "SELECT hunger_at FROM ai_pet_state "
            "WHERE member_id = ? AND pet_id = ? AND scope = ?",
            (str(member_id), str(pet_id), SCOPE),
        ).fetchone()
        hunger_at = db.parse_time(row["hunger_at"]) if row and row["hunger_at"] else None
    except Exception:
        _LOG.debug("照顾时间读取失败，按 ok 处理", exc_info=True)
        hunger_at = None
    if hunger_at is None:
        return {"hunger_state": "ok", "hunger_days": 0}
    elapsed = max(0.0, at - hunger_at)
    return {
        "hunger_state": "weak" if elapsed > WEAK_DAYS * DAY_SEC else "ok",
        "hunger_days": int(elapsed // DAY_SEC),
    }


def _apply_hunger(conn, member_id, pet_id="main", now=None) -> bool:
    """5 天没照顾 ⇒ 触发重生（幂等：同一条 hunger_at 只触发一次）。

    重生动作（用户拍板 §2.3，"饿"永远不变成死亡）：
      · stage → 'sprout'；interact_days 归零（count_interact_days 的
        「rebirth 流水之后重数」口径实现，这里不用改列）；
      · shells = floor(shells / 2)（只有 1 颗 ⇒ 0）；
      · 装扮件数 = floor(件数 / 2)：留穿戴**较早**的一半，丢最近穿上的
        （只有 1 件 ⇒ 减半后 0 件 = 没了）；
      · 流水 kind='rebirth' amount=0 留痕，dedup_key = rebirth:<member>:<pet>:<原hunger_at>
        —— 同一次判定只可能命中同一个 key，天然幂等；
      · hunger_at = now（重生即不算饿）；generation +1（醒来是新一代小棉苗）。
    返回本次是否真的重生了。
    """
    at = time.time() if now is None else float(now)
    try:
        row = conn.execute(
            "SELECT hunger_at, shells FROM ai_pet_state "
            "WHERE member_id = ? AND pet_id = ? AND scope = ?",
            (str(member_id), str(pet_id), SCOPE),
        ).fetchone()
    except Exception:
        _LOG.debug("重生判定读取失败，跳过", exc_info=True)
        return False
    if not row or not row["hunger_at"]:
        return False
    hunger_at = db.parse_time(row["hunger_at"])
    if hunger_at is None or at - hunger_at <= REBIRTH_DAYS * DAY_SEC:
        return False

    stale = str(row["hunger_at"])
    dedup = "rebirth:%s:%s:%s" % (str(member_id), str(pet_id), stale)
    ts = db.to_time_str(at)
    own_tx = not conn.in_transaction
    if own_tx:
        conn.execute("BEGIN IMMEDIATE")
    try:
        dup = conn.execute(
            "SELECT 1 FROM ai_pet_events "
            "WHERE member_id = ? AND pet_id = ? AND kind = 'rebirth' AND dedup_key = ? "
            "LIMIT 1",
            (str(member_id), str(pet_id), dedup),
        ).fetchone()
        if dup:                      # 幂等：这一轮判定已经触发过一次重生
            if own_tx:
                conn.execute("COMMIT")
            return False
        # 装扮件数减半：floor(n/2) 留下的按穿戴时间最早的一半（丢最近穿的）
        equips = conn.execute(
            "SELECT slot FROM pet_equip WHERE member_id = ? AND pet_id = ? "
            "ORDER BY equipped_at, slot",
            (str(member_id), str(pet_id)),
        ).fetchall()
        keep = len(equips) // 2
        for slot_row in equips[keep:]:
            conn.execute(
                "DELETE FROM pet_equip WHERE member_id = ? AND pet_id = ? AND slot = ?",
                (str(member_id), str(pet_id), slot_row["slot"]))
        new_shells = max(0, int(row["shells"] or 0)) // 2
        conn.execute(
            "UPDATE ai_pet_state SET stage = 'sprout', shells = ?, "
            "generation = generation + 1, hunger_at = ?, interact_days = 0, "
            "feed_count = 0, updated_at = ? "
            "WHERE member_id = ? AND pet_id = ? AND scope = ?",
            (new_shells, ts, ts, str(member_id), str(pet_id), SCOPE),
        )
        conn.execute(
            "INSERT INTO ai_pet_events "
            "(id, member_id, pet_id, kind, amount, dedup_key, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (uuid.uuid4().hex, str(member_id), str(pet_id), "rebirth", 0, dedup, ts),
        )
        if own_tx:
            conn.execute("COMMIT")
        return True
    except Exception:
        if own_tx:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
        _LOG.debug("重生写入失败，本回合跳过（宠物原样保留）", exc_info=True)
        return False


def _pets_of(conn, member_id, at) -> list:
    """该成员的所有宠物（多只一起养）：main 恒排第一，其余按出生先后。

    每只含 pet_id/name/stage/shells/generation/personality/hunger_state/hunger_days；
    阶段一律按互动天数现算（库里 stage 列只是回填缓存，不当真相）。
    """
    try:
        rows = conn.execute(
            "SELECT pet_id, name, shells, generation FROM ai_pet_state "
            "WHERE member_id = ? AND scope = ? "
            "ORDER BY (pet_id = 'main') DESC, born_at, rowid",
            (str(member_id), SCOPE),
        ).fetchall()
    except Exception:
        _LOG.debug("宠物列表读取失败，回落空列表", exc_info=True)
        return []
    out = []
    for row in rows:
        pid = str(row["pet_id"] or "main")
        hunger = hunger_info(conn, member_id, pid, at)
        out.append({
            "pet_id": pid,
            "name": str(row["name"]) if row["name"] else None,
            "stage": stage_of(count_interact_days(conn, member_id, pid)),
            "shells": max(0, int(row["shells"] or 0)),
            "generation": max(1, int(row["generation"] or 1)),
            "personality": pet_persona.personality_of(conn, member_id, pid),
            "hunger_state": hunger["hunger_state"],
            "hunger_days": hunger["hunger_days"],
        })
    return out


def state_data(conn, member_id, now=None, pet_id="main") -> dict:
    """首屏一次拿全：阶段/棉铃/情绪/可喂/上次互动/互动天数 + 虚弱 + 全部宠物。

    ★ S4：进门前先做重生判定（5 天没照顾 ⇒ 重生再读）；顶层字段仍是
    「所请求那只」的状态（不传 pet_id = main，向后兼容），pets 数组列出全部。
    """
    at = time.time() if now is None else float(now)
    pet_id = str(pet_id or "main")
    _apply_hunger(conn, member_id, pet_id, at)
    try:
        row = conn.execute(
            "SELECT shells, last_fed_at, last_pet_at, name, generation "
            "FROM ai_pet_state "
            "WHERE member_id = ? AND pet_id = ? AND scope = ?",
            (str(member_id), pet_id, SCOPE)
        ).fetchone()
    except Exception:
        _LOG.debug("宠物状态读取失败，回落默认值", exc_info=True)
        row = None

    days = count_interact_days(conn, member_id, pet_id)
    shells = max(0, int(row["shells"] or 0)) if row else 0
    today = db.to_time_str(at)[:10]
    fed_today = _feed_count_today(conn, member_id, today, pet_id)
    hunger = hunger_info(conn, member_id, pet_id, at)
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
        # 117 v2 / S4：虚弱 / 重生 + 多只并存
        "name": str(row["name"]) if row and row["name"] else None,
        "generation": max(1, int(row["generation"] or 1)) if row else 1,
        "hunger_state": hunger["hunger_state"],
        "hunger_days": hunger["hunger_days"],
        "pets": _pets_of(conn, member_id, at),
    }


def _upsert_state(conn, member_id, *, shells_delta, ts, last_fed=None, last_pet=None,
                  pet_id="main", hunger=None):
    """状态行就地增减；stage / interact_days / feed_count 一律现算后回填，不另存真相。

    ★ S4：hunger（上次照顾时间）只在调用方明确传时刷新——五种照顾互动每次成功
    都传 ts；买装扮 / 冲正等不传 ⇒ COALESCE 保持原值。
    """
    days = count_interact_days(conn, member_id, pet_id)
    today = ts[:10]
    fed_today = _feed_count_today(conn, member_id, today, pet_id)
    conn.execute(
        "INSERT INTO ai_pet_state "
        "(member_id, pet_id, scope, stage, personality, shells, feed_count, last_fed_at, "
        " last_pet_at, hunger_at, interact_days, reserved_exchange_json, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(member_id, pet_id, scope) DO UPDATE SET "
        "stage = excluded.stage, "
        # 老库 personality 为 NULL 时确定性回填；已有性格不覆盖（换性格会前后矛盾）
        "personality = COALESCE(ai_pet_state.personality, excluded.personality), "
        "shells = MAX(0, ai_pet_state.shells + excluded.shells), "
        "feed_count = excluded.feed_count, "
        "last_fed_at = COALESCE(excluded.last_fed_at, ai_pet_state.last_fed_at), "
        "last_pet_at = COALESCE(excluded.last_pet_at, ai_pet_state.last_pet_at), "
        "hunger_at = COALESCE(excluded.hunger_at, ai_pet_state.hunger_at), "
        "interact_days = excluded.interact_days, updated_at = excluded.updated_at",
        (str(member_id), str(pet_id), SCOPE, stage_of(days),
         pet_persona.assign_personality(member_id, pet_id),
         shells_delta, fed_today, last_fed, last_pet, hunger, days,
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
            # ★ 2026-12-13：抚摸**每次都记事件**，即使 6 小时窗内不给铃。
            #   原来 replay 时整条不写 ⇒ 互动天数/次数漏记，而且服务端情绪不变
            #   （摸完还是旧表情，看不出摸过）。现在：不给铃但记互动（amount=0）。
            #   其他 kind 保持原语义（幂等就是幂等，不重复写）。
            should_write = (not replay) or (name == "pet")
            if should_write:
                # 表 CHECK 只认这几种 kind ⇒ 冲正行写成 kind='checkin' + 负数，
                # 由 dedup_key 的 undo: 前缀标识；台账两条都在，可审计（不静默改历史行）
                row_kind = "checkin" if name == "uncheckin" else name
                row_amount = amount if not replay else 0
                conn.execute(
                    "INSERT INTO ai_pet_events "
                    "(id, member_id, pet_id, kind, amount, dedup_key, created_at) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (uuid.uuid4().hex, str(member_id), str(pet_id),
                     row_kind, row_amount, dedup, ts),
                )
                _upsert_state(
                    conn, member_id, shells_delta=row_amount, ts=ts,
                    last_fed=ts if name == "feed" else None,
                    last_pet=ts if name == "pet" else None,
                    pet_id=pet_id,
                    # ★ S4 照顾口径：五种照顾互动每次成功都刷新 hunger_at（打卡也算，
                    #   用户已拍板）；uncheckin 是冲正不算照顾 ⇒ 不传、保持原值
                    hunger=ts if name in CARE_KINDS else None,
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
