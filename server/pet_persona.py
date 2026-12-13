# -*- coding: utf-8 -*-
"""棉棉性格 + 智能化反馈语（117 / S2 施工段 3）。

设计要点（任务书 §2.1 / §3）：
  · **性格只影响说话风格，不影响任何数值**。生成时（ai_pet_state 首次落库）确定性分配，
    以 member_id + pet_id 派生种子，注入 rnd 可复现（单测用）。
  · **反馈语走池子 + 后台补货**（同 pet_say 的招呼语模式）：GET 请求只读池，
    池空/过期才在后台线程补，**用户交互的同步路径绝不调 LLM**。
  · **fail-closed**：LLM 没配 / 不可达 / 返回脏数据 ⇒ 返回预置文案（每 kind ≥4 条），
    绝不返回空串让用户看到空白。
  · **不许编**：LLM 只写一句口语短句；「今天几节课 / 打了几次卡 / 铃够不够」
    这些事实由本模块查真实数据后塞进 prompt，模型不得自己造数字。
  · 反馈语**不是互动**，不写 ai_pet_events，不新增 kind。
"""
import datetime
import hashlib
import random
import time
import uuid

from . import db, intent
from .pet_say import _clean, _is_stale

# ── 性格：≥6 种，只写进 prompt，不参与任何数值计算 ─────────────
PERSONALITIES = {
    "chatterbox": {"label": "话痨", "style": "话多又热情，一句话里总想多聊两句，爱用叠词"},
    "proud": {"label": "傲娇", "style": "嘴上有点小傲娇，其实很在意你，语气带点别扭的关心"},
    "greedy": {"label": "贪吃", "style": "三句话不离好吃的，提到铃和喂养会特别来劲"},
    "clingy": {"label": "黏人", "style": "软软黏人，喜欢撒娇，盼着你多陪它一会儿"},
    "sleepy": {"label": "迷糊", "style": "慢半拍、有点迷糊，说话轻轻的，偶尔打个小盹"},
    "coach": {"label": "教练", "style": "像个小教练，稳稳地鼓励你，喜欢说加油和坚持"},
}
PERSONALITY_KEYS = tuple(sorted(PERSONALITIES))

# 反馈语 kind（daily 给主界面播报，其余给 pet/feed/evolve/weak/rebirth 即时反馈）
SUPPORTED_KINDS = frozenset({"pet", "feed", "evolve", "weak", "rebirth", "daily"})
_KIND_HINT = {
    "pet": "用户轻轻摸了摸棉棉",
    "feed": "用户喂了棉棉一次",
    "evolve": "棉棉长大进阶了",
    "weak": "棉棉有点虚弱、没力气了",
    "rebirth": "棉棉重新开始新的一代",
    "daily": "用户今天第一次打开主界面",
}

# 预置兜底：每个 kind ≥4 条，随机取；LLM 不可用时绝不空白。
FALLBACK = {
    "pet": ["棉棉好舒服呀", "摸摸头，好开心", "再摸一会儿嘛", "舒服得眯起眼"],
    "feed": ["吃饱啦，有力气了", "好好吃，谢谢你", "棉棉吃得圆滚滚", "还想再来一口"],
    "evolve": ["棉棉长大啦", "又长高一点点", "新样子可爱吗", "棉棉升级咯"],
    "weak": ["棉棉有点没力气", "肚子空空的", "陪陪棉棉好不好", "摸摸头就会好点"],
    "rebirth": ["棉棉又回来啦", "新的一代请多关照", "重新开始也长大", "棉棉满血复活"],
    "daily": ["今天也要加油呀", "棉棉在等你哦", "新的一天开始啦", "我们一起来学习吧"],
}
MAX_LEN = 40
BATCH = 4
FRESH_HOURS = 6
MAX_POOL = 16

PROMPT = (
    "你是「棉花·辅导班管理」App 里的小助手棉棉，住在右上角的小圆窗里。\n"
    "\n"
    "# 任务\n"
    "只写**一句**给小朋友看的反馈短句（8–18 字），口语化、像小伙伴说话，"
    "不要客服腔、不要问问题、不要列清单、不要 emoji、不要标点结尾。\n"
    "\n"
    "# 你的性格（只管说话风格，不要说出性格名）\n"
    "{style}\n"
    "\n"
    "# 硬规则：不许编\n"
    "- 只能使用下面「事实上下文」里给出的数字和安排；事实里没有的**一律不许提**。\n"
    "- 不许复述用户刚做的动作本身（例如不要写「你喂食了」「你摸了摸」）。\n"
    "- 标「还没上课」的课是未来安排，**绝不能说成「没去/没打卡/没来」**；"
    "只有事实明确标「未打卡」的课才能提醒，且不要臆测「今天/今晚」这种时间词。\n"
    "- 不同句子之间要真的不一样，不要换几个字重复同一句。\n"
    "\n"
    "# 事实上下文（代码查的真实数据，唯一可用事实）\n"
    "{facts}\n"
    "\n"
    "# 返回格式（严格 JSON，不要 markdown 围栏）\n"
    '{{"lines": ["第一句", "第二句", "第三句", "第四句"]}}\n'
)

_TABLE = "pet_feedback_sayings"


# ── 性格分配 ──────────────────────────────────────────────────
def _seed_of(member_id, pet_id):
    raw = ("%s|%s" % (str(member_id), str(pet_id))).encode("utf-8")
    return int.from_bytes(hashlib.sha256(raw).digest()[:8], "big")


def assign_personality(member_id, pet_id="main", rnd=None):
    """确定性分配：同一 member+pet 恒定同一种性格；注入 rnd 可复现（单测）。

    rnd 只需有 random()；不传时按 id 派生种子。性格只用于 prompt，不碰数值。
    """
    rng = rnd if rnd is not None else random.Random(_seed_of(member_id, pet_id))
    try:
        value = float(rng.random())
    except Exception:
        value = 0.0
    if not (value >= 0 and value < float("inf")):
        value = 0.0
    index = int(value * len(PERSONALITY_KEYS)) % len(PERSONALITY_KEYS)
    return PERSONALITY_KEYS[index]


def personality_of(conn, member_id, pet_id="main"):
    """读已有性格；老库（S0 迁移前的 NULL）按确定性规则回算，不写库（GET 无副作用）。"""
    try:
        row = conn.execute(
            "SELECT personality FROM ai_pet_state "
            "WHERE member_id = ? AND pet_id = ? AND scope = 'user'",
            (str(member_id), str(pet_id)),
        ).fetchone()
        if row and row[0] in PERSONALITIES:
            return str(row[0])
    except Exception:
        pass
    return assign_personality(member_id, pet_id)


def style_of(personality):
    return PERSONALITIES.get(str(personality or ""), PERSONALITIES["chatterbox"])["style"]


def personality_label(personality):
    return PERSONALITIES.get(str(personality or ""), PERSONALITIES["chatterbox"])["label"]


# ── 事实上下文（只在这里查，喂给 prompt，模型不许自己编）──────
def _facts(conn, family_id, members, member_id=None, now=None):
    lines = []
    at = datetime.datetime.now() if now is None else now
    try:
        from . import agent_context
        ctx = agent_context.build_context(str(family_id or ""), members or [], now=at)
        if ctx:
            lines.append(str(ctx))
    except Exception:
        pass

    day = at.strftime("%Y-%m-%d")
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM ai_pet_events "
            "WHERE member_id = ? AND pet_id = 'main' AND kind = 'checkin' "
            "AND amount > 0 AND substr(created_at, 1, 10) = ? "
            "AND COALESCE(dedup_key, '') NOT LIKE 'undo:%'",
            (str(member_id or ""), day),
        ).fetchone()
        lines.append("今天已经打了 %d 次卡。" % (max(0, int(row["n"] or 0)) if row else 0))
    except Exception:
        pass

    try:
        from . import pet
        state = pet.state_data(conn, str(member_id or ""), time.time(), pet_id="main")
        shells = max(0, int(state.get("shells") or 0))
        if shells >= pet.FEED_COST:
            lines.append("现在有 %d 铃，够喂棉棉。" % shells)
        else:
            lines.append("现在有 %d 铃，还差 %d 铃才能喂。" % (shells, pet.FEED_COST - shells))
    except Exception:
        pass

    return "\n".join(lines)


def _daily_fact_line(conn, family_id, members, member_id=None):
    """daily 兜底也带真实数字（LLM 没回来时，播报仍是基于事实的一句话）。"""
    text = _facts(conn, family_id, members, member_id)
    for part in text.split("\n"):
        if "节课" in part or "次卡" in part or "铃" in part:
            return part
    return ""


# ── 池子（独立表：避免 pet_say.refresh() 的 DELETE 把反馈语一起清掉）──
def _ensure_table(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS %s (" % _TABLE +
        " id TEXT PRIMARY KEY,"
        " family_id TEXT NOT NULL,"
        " kind TEXT NOT NULL,"
        " text TEXT NOT NULL,"
        " hits INTEGER NOT NULL DEFAULT 0,"
        " created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))"
        ")")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_pet_feedback_sayings ON %s(family_id, kind, created_at)" % _TABLE)


def _pool(family_id, kind, conn=None):
    own = conn is None
    c = conn or db.connect()
    try:
        _ensure_table(c)
        rows = c.execute(
            "SELECT id, text, hits, created_at FROM %s "
            "WHERE family_id = ? AND kind = ? ORDER BY created_at DESC, id DESC "
            "LIMIT ?" % _TABLE,
            (str(family_id), str(kind), MAX_POOL),
        ).fetchall()
        return [{"id": r[0], "text": r[1], "hits": r[2], "created_at": r[3]} for r in rows]
    except Exception:
        return []
    finally:
        if own:
            c.close()


_last_pick = {}   # (family_id, kind) → 上一次返回的 id；保证连点两次不同句


def _pick(family_id, kind, pool):
    if not pool:
        return ""
    last = _last_pick.get((str(family_id), str(kind)), "")
    candidates = [p for p in pool if p["hits"] == min(x["hits"] for x in pool)]
    if len(candidates) > 1 and last:
        others = [p for p in candidates if p["id"] != last]
        if others:
            candidates = others
    item = random.choice(candidates)
    _last_pick[(str(family_id), str(kind))] = item["id"]
    conn = db.connect()
    try:
        _ensure_table(conn)
        conn.execute("UPDATE %s SET hits = hits + 1 WHERE id = ?" % _TABLE, (item["id"],))
        conn.commit()
    except Exception:
        pass
    finally:
        conn.close()
    return item["text"]


_FALLBACK_LAST = {}   # 无池时也不连着重复同一句兜底


def _pick_fallback(kind, extra=""):
    items = list(FALLBACK.get(str(kind), FALLBACK["pet"]))
    key = str(kind)
    last = _FALLBACK_LAST.get(key, "")
    if len(items) > 1 and last in items:
        items = [t for t in items if t != last]
    text = random.choice(items)
    _FALLBACK_LAST[key] = text
    # ★ 2026-12-13 修复「文案格式不对：今天已经打了 0 次卡。，今天也要加油呀」：
    #   extra（_daily_fact_line）本身以句号结尾，再拼「，」⇒「。，」双标点。
    #   ⇒ 去掉 extra 的尾标点再拼逗号；已是「，」结尾则不再加。
    clean = str(extra or "").strip().rstrip("。.!！?？,，")
    prefix = (clean + "，") if clean else ""
    return prefix + text


# ── LLM 生成（只在 refresh 里调用；请求路径不直接调）─────────
def _generate(family_id, members, kind, personality, facts, llm=None):
    url, model, _key = intent._llm_config()
    if not url or not model:
        return []
    raw = (llm or intent._llm_raw_content)([
        {"role": "system", "content": PROMPT.format(
            style=style_of(personality), facts=facts or "（暂无事实数据，不要提具体安排）")},
        {"role": "user", "content": "%s。请写 4 条不同的反馈短句。" % _KIND_HINT.get(kind, "请写反馈短句")},
    ])
    content = raw[0] if isinstance(raw, tuple) else raw
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    obj = intent._extract_json_object(content)
    if not isinstance(obj, dict):
        return []
    items = obj.get("lines")
    if not isinstance(items, list):
        items = obj.get("sayings")
    if not isinstance(items, list):
        return []
    out = []
    for item in items:
        t = _clean(item, MAX_LEN)
        if t and t not in out:
            out.append(t)
    return out[:BATCH]


def refresh(family_id, members, kind, personality, facts, llm=None):
    """后台补货：生成一批替换该 kind 的池；失败返回 0（请求路径已有兜底）。"""
    texts = _generate(family_id, members, kind, personality, facts, llm=llm)
    if not texts:
        return 0
    conn = db.connect()
    try:
        _ensure_table(conn)
        conn.execute(
            "DELETE FROM %s WHERE family_id = ? AND kind = ?" % _TABLE,
            (str(family_id), str(kind)),
        )
        for t in texts:
            conn.execute(
                "INSERT INTO %s (id, family_id, kind, text, hits, created_at) "
                "VALUES (?,?,?,?,0,datetime('now','localtime'))" % _TABLE,
                (uuid.uuid4().hex, str(family_id), str(kind), t),
            )
        conn.commit()
        return len(texts)
    except Exception:
        return 0
    finally:
        conn.close()


def ensure(family_id, members, kind, personality, facts):
    """对外主入口：**立刻**给一条文案（池子命中或预置），不阻塞；陈旧则后台补货。

    返回 {"text", "personality", "pool", "stale"}；text 永远非空（fail-closed）。
    """
    kind = str(kind or "")
    pool = _pool(family_id, kind)
    if not pool:
        # 家庭第一次用：同步补一次，让首条反馈也能是 LLM 文案（没配模型时 _generate 秒回 []）
        try:
            refresh(family_id, members, kind, personality, facts)
            pool = _pool(family_id, kind)
        except Exception:
            pool = []
    stale = _is_stale(pool)
    text = _pick(family_id, kind, pool)
    if not text:
        extra = ""
        if kind == "daily":
            conn = db.connect()
            try:
                extra = _daily_fact_line(conn, family_id, members)
            finally:
                conn.close()
        text = _pick_fallback(kind, extra)
    if stale:
        # 没配模型时不要每次请求都白起一个线程
        url, model, _key = intent._llm_config()
        if url and model:
            ensure_background(family_id, members, kind, personality, facts)
    return {"text": text, "personality": personality or "chatterbox",
            "pool": len(pool), "stale": stale}


def ensure_background(family_id, members, kind, personality, facts):
    """后台线程刷新；失败静默，绝不拖慢用户。"""
    import threading

    def _job():
        try:
            refresh(family_id, members, kind, personality, facts)
        except Exception:
            pass

    threading.Thread(target=_job, daemon=True).start()
