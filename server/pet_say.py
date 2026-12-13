# -*- coding: utf-8 -*-
"""棉棉的随机短提示（用户 2026-12-12：「主界面的圆形形象，应该有随机的打招呼或者提醒
或者提醒点我进入对话等使用说明提示，**通过 LLM 输出**，我们可以预设一个专门的提示词，
让 LLM 输出简短信息」）。

设计要点：
  · **专门的提示词**（SAY_PROMPT）：只产出**一句话**的短提示，不做任何工具调用、不产出业务字段
  · **缓存池**：一次生成一批（默认 4 条）存起来，页面打开时**立刻**取一条显示（不阻塞 UI）；
    池子空了/过期（>6 小时）才在**后台**再生成一批 ⇒ 不让 3–5 秒的模型推理挡住首屏
  · **短但完整**：≤32 字（2026-12-13 用户反馈「文字总是显示不全」⇒ 上限放宽，
    前端气泡改成可换行 2~3 行完整显示，不再截断成省略号）
  · **不许编**：涉及家里具体安排的内容由调用方把**真实数据**放进上下文；
    这里只让它写"打招呼/提醒/怎么用"这类不依赖数据的话
  · 失败/没配模型 ⇒ 静默返回空（前端不显示气泡），绝不硬编码假句子
"""
import datetime
import json
import random
import re
import uuid

from . import agent_context, db, intent


SAY_PROMPT = (
    "你是「棉花·辅导班管理」App 里的 AI 助手棉棉，"
    "住在 App 右上角的小圆窗里，会蹦会动。用户还没点开对话框时，你想冒个泡说一句话。\n"
    "\n"
    "# 你要写的是「一句随手的话」，不是正经回答\n"
    "写 4 条彼此不同的短消息，每条满足：\n"
    "- **不超过 32 个字**（硬要求：宁可短一点，也不要被截断显示不全）\n"
    "- 口语化、像小朋友/小伙伴说话，不要客服腔、不要标点结尾\n"
    "- 三种类型各来一点：**打招呼**（现在什么时段/心情）、"
    "**轻轻提醒**（今天还没打卡/有件事别忘了）、"
    "**使用引导**（点我一下就能说话，比如「点我一下说话」）\n"
    "- 不许编造家里的具体安排（不许说「你今天有美术课」这种，除非上下文里给了真实数据）\n"
    "- **标注「还没上课」的课是未来安排，绝不能说成「没打卡/没去」**；只有标「未打卡」才能提醒\n"
    "- 不要问问题、不要列清单、不要 emoji\n"
    "\n"
    "# 返回格式（严格 JSON，不要 markdown 围栏）\n"
    '{"sayings": ["第一句", "第二句", "第三句", "第四句"]}\n'
)

MAX_LEN = 18
BATCH = 4
FRESH_HOURS = 6
MAX_POOL = 16


# ── 存储 ────────────────────────────────────────────────────
def _ensure_table(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS agent_sayings ("
        " id TEXT PRIMARY KEY,"
        " family_id TEXT NOT NULL,"
        " text TEXT NOT NULL,"
        " kind TEXT NOT NULL DEFAULT 'say',"
        " hits INTEGER NOT NULL DEFAULT 0,"
        " created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))"
        ")")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_sayings_family ON agent_sayings(family_id, created_at)")


def _pool(family_id, conn=None):
    own = conn is None
    c = conn or db.connect()
    try:
        _ensure_table(c)
        rows = c.execute(
            "SELECT id, text, hits, created_at FROM agent_sayings "
            "WHERE family_id = ? ORDER BY created_at DESC", (family_id,)).fetchall()
        return [{"id": r[0], "text": r[1], "hits": r[2], "created_at": r[3]} for r in rows]
    finally:
        if own:
            c.close()


def _clean(text, max_len=None):
    """去掉标点/换行，截到 max_len 字（默认 18）；不合格返回 ''。

    ★ 2026-12-12：max_len 可选，反馈语（pet_persona）复用同一个清洗口径，
      默认参数不变 ⇒ 既有招呼语行为零变化。
    """
    limit = MAX_LEN if max_len is None else max_len
    t = re.sub(r"[\s\u3000]+", "", str(text or ""))
    t = t.strip("，。！？、,.!?~～…-—·「」\"'()（）")
    if not t:
        return ""
    chars = list(t)
    if len(chars) > limit:
        return ""
    return t


def _generate(family_id, members):
    """调 LLM 生成一批短提示；失败返回 []（静默）。"""
    now = datetime.datetime.now()
    hour = now.hour
    part = ("半夜" if hour < 5 else "早上" if hour < 11 else "中午" if hour < 14 else
            "下午" if hour < 18 else "晚上")
    ctx = agent_context.build_context(family_id, members)
    names = "、".join(str(m.get("name") or "") for m in (members or []) if m.get("name"))
    user_text = (
        "现在是%s，家里的人有：%s。\n"
        "如果下面这些是真实情况，可以轻轻提一句（不要复述细节）：\n%s"
        % (part, names or "（还没加人）", ctx or "（暂无安排）"))
    url, model, key = intent._llm_config()
    if not url or not model:
        return []
    content = intent._llm_raw_content([
        {"role": "system", "content": SAY_PROMPT},
        {"role": "user", "content": user_text},
    ])[0]
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    raw = intent._extract_json_object(content)
    if not isinstance(raw, dict):
        return []
    items = raw.get("sayings")
    if not isinstance(items, list):
        return []
    out = []
    for item in items:
        t = _clean(item)
        if t:
            out.append(t)
    return out[:BATCH]


def refresh(family_id, members):
    """重新生成一批并入库（**后台调用**，失败静默）。"""
    texts = _generate(family_id, members)
    if not texts:
        return 0
    conn = db.connect()
    try:
        _ensure_table(conn)
        conn.execute("DELETE FROM agent_sayings WHERE family_id = ?", (family_id,))
        for t in texts:
            conn.execute(
                "INSERT INTO agent_sayings (id, family_id, text, kind, hits, created_at) "
                "VALUES (?,?,?,'say',0,datetime('now','localtime'))",
                (uuid.uuid4().hex, family_id, t))
        conn.commit()
        return len(texts)
    finally:
        conn.close()


def _is_stale(pool):
    if len(pool) < 2:
        return True
    newest = pool[0].get("created_at")
    if not newest:
        return True
    try:
        ts = datetime.datetime.strptime(str(newest), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return True
    return (datetime.datetime.now() - ts) > datetime.timedelta(hours=FRESH_HOURS)


def pick(family_id):
    """取一条短提示（优先没被用过的）；**不触网**（快）。"""
    pool = _pool(family_id)
    if not pool:
        return ""
    fresh = [p for p in pool if not p["hits"]] or pool
    item = random.choice(fresh)
    conn = db.connect()
    try:
        conn.execute("UPDATE agent_sayings SET hits = hits + 1 WHERE id = ?", (item["id"],))
        conn.commit()
    finally:
        conn.close()
    return item["text"]


def ensure(family_id, members):
    """对外主入口：**立刻**给一条（缓存命中），顺带判断要不要后台刷新。

    池子完全为空（家庭第一次用）⇒ 同步生成一次：前端本来就是异步等气泡，
    让首次招呼能真正冒出来，而不是「下次切页再说」。
    """
    pool = _pool(family_id)
    if not pool:
        try:
            refresh(family_id, members)
            pool = _pool(family_id)
        except Exception:
            pool = []
    text = pick(family_id) if pool else ""
    stale = _is_stale(pool)
    return {"text": text, "stale": stale, "pool": len(pool)}


def ensure_background(family_id, members):
    """后台刷新（用线程跑，不阻塞请求）。"""
    import threading

    def _job():
        try:
            refresh(family_id, members)
        except Exception:
            pass

    threading.Thread(target=_job, daemon=True).start()
