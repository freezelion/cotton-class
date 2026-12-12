# -*- coding: utf-8 -*-
"""棉铃商店业务层（117 v2 / S3）。

硬约束（任务书 §1 / §3）：
  1. **只出不进**：buy 只扣铃（amount=-price），全模块没有任何给铃路径。
  2. LLM **不进同步路径**：list/buy 只读缓存 + 种子预置文案；后台线程才调模型补货。
  3. 每周轮换按 ISO 自然周算批号：同一周集合稳定，跨周换一批；算法确定性（种子表 +
     按周取模轮转），不每次随机。
  4. 商品来源优先 `pet_items` 的活动行；不足时用 `pet_shop_seed` 补齐（种子不是唯一真相）。
  5. 买：同一事务内「扣铃 + 写 owned + 写 ai_pet_events(kind='buy', amount=-price)」，
     dedup_key = buy:<member_id>:<pet_id>:<item_id>，已拥有/余额不足都拒绝且不扣铃。
"""
import datetime
import logging
import re
import threading
import uuid

from . import agent_guard, db, intent, pet, pet_lunar, pet_shop_seed

_LOG = logging.getLogger(__name__)

SCOPE = "user"                       # 与 ai_pet_state 同一口径
BATCH_PER_KIND = 3                   # 每周每类上架 3 件（3 配件 + 3 背景）
MIN_POOL_PER_KIND = 6                # 池子不足这个数 ⇒ 用种子补齐
MAX_BATCH = 12                       # 单批上限 = 轮换 6–8 件 + 节日插队 ≤ 4 件
SEASONAL_MAX = 4                     # 节日窗口内最多插队件数（任务书 §2.2）
COPY_PROMPT = (
    "你是「棉花·辅导班管理」App 里棉棉的装饰商店文案助手。\n"
    "给下面每个商品写 ①一个短短的商品名（≤6 字）②一句吐槽式描述（≤20 字，"
    "口语、像小伙伴说话、不许客服腔、不许 emoji、不许编造价格、不许编造具体课程安排）。\n"
    "严格返回 JSON，不要 markdown 围栏："
    '{"items":[{"id":"原样带回商品 id","name":"新名字","desc":"一句话"}]}\n'
)


# ── 时间 / 周批号 ──────────────────────────────────────
def _as_date(now):
    """把 now（datetime/date/时间戳/时间串/None）归一成 date；脏值回落到今天。"""
    if now is None:
        return datetime.date.today()
    if isinstance(now, datetime.datetime):
        return now.date()
    if isinstance(now, datetime.date):
        return now
    if isinstance(now, (int, float)):
        try:
            return datetime.datetime.fromtimestamp(float(now)).date()
        except (ValueError, OSError, OverflowError):
            return datetime.date.today()
    text = str(now).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return datetime.date.today()


def week_key(now=None):
    """ISO 周批号 = ISO 年 * 100 + ISO 周号（跨年不撞号，同一周恒定）。"""
    iso = _as_date(now).isocalendar()
    return int(iso[0]) * 100 + int(iso[1])


# ── 文案缓存（pet_shop_copy：不碰 db.py schema，仿 pet_say 自建表）──
def _ensure_copy_table(conn):
    conn.execute(
        'CREATE TABLE IF NOT EXISTS pet_shop_copy ('
        ' item_id TEXT PRIMARY KEY,'
        ' name TEXT NOT NULL,'
        ' "desc" TEXT NOT NULL,'
        ' created_at TEXT NOT NULL)')


def _copy_map(conn):
    """item_id → (name, desc)；只读，不触网。"""
    try:
        _ensure_copy_table(conn)
        rows = conn.execute(
            'SELECT item_id, name, "desc" FROM pet_shop_copy '
            'WHERE name <> \'\' AND "desc" <> \'\'').fetchall()
        return {str(r["item_id"]): (str(r["name"]), str(r["desc"])) for r in rows}
    except Exception:
        _LOG.debug("商店文案缓存读取失败，回落种子预置文案", exc_info=True)
        return {}


def _clean_copy(text, limit):
    """文案清洗：去多余空白、截到 limit；不合格返回 ''。"""
    value = re.sub(r"\s+", "", str(text or "")).strip("，。！？、,.!?~～…-—·「」\"'()（）")
    return value[:limit] if value else ""


def generate_copy(items):
    """后台调 LLM 生成文案 → {item_id: (name, desc)}；未配置/不可达返回 {}（静默）。"""
    url, model, _key = intent._llm_config()
    if not url or not model:
        return {}
    listing = "\n".join(
        "- id=%s kind=%s 参考名=%s 参考描述=%s" %
        (it["id"], it["kind"], it.get("name", ""), it.get("desc", ""))
        for it in items)
    try:
        content = intent._llm_raw_content([
            {"role": "system", "content": COPY_PROMPT},
            {"role": "user", "content": listing},
        ])[0]
        if isinstance(content, list):
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        raw = intent._extract_json_object(content)
        rows = raw.get("items") if isinstance(raw, dict) else None
        if not isinstance(rows, list):
            return {}
        out = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            item_id = str(row.get("id") or "")
            name = _clean_copy(row.get("name"), 6)
            desc = _clean_copy(row.get("desc"), 20)
            if item_id and name and desc:
                out[item_id] = (name, desc)
        return out
    except Exception:
        _LOG.debug("商店文案生成失败（不可达/坏响应），回落种子预置文案", exc_info=True)
        return {}


def ensure_copy_background(items):
    """后台补货（线程，不阻塞请求）；未配模型直接跳过，失败静默。"""
    url, model, _key = intent._llm_config()
    if not url or not model:
        return
    items = [it for it in (items or []) if it and it.get("id")]

    def _job():
        try:
            copy = generate_copy(items)
            if not copy:
                return
            conn = db.connect()
            try:
                _ensure_copy_table(conn)
                with db.transaction(conn):
                    for item_id, (name, desc) in copy.items():
                        conn.execute(
                            'INSERT INTO pet_shop_copy (item_id, name, "desc", created_at) '
                            'VALUES (?,?,?,?) '
                            'ON CONFLICT(item_id) DO UPDATE SET '
                            'name=excluded.name, "desc"=excluded."desc", '
                            'created_at=excluded.created_at',
                            (item_id, name, desc, db.now_str()))
            finally:
                conn.close()
        except Exception:
            _LOG.debug("商店文案后台写入失败，保留种子预置文案", exc_info=True)

    threading.Thread(target=_job, daemon=True).start()


# ── 商品池：DB 优先 + 种子补齐 ──────────────────────────
def _db_item(row, copy_map):
    """pet_items 行 → 统一商品字典；文案缓存覆盖库里的空/旧文案。"""
    item = {
        "id": str(row["id"]),
        "kind": str(row["kind"] or "char"),
        "name": str(row["name"] or ""),
        "price": max(0, int(row["price"] or 0)),
        "rarity": str(row["rarity"] or "common"),
        "desc": str(row["desc"] or ""),
        "image": str(row["image"] or ""),
        "season_tag": str(row["season_tag"] or ""),
        # DB 没有 slot 列：按 id 前缀猜，猜不出落 hat（穿戴槽由 equip 入参决定）
        "slot": _slot_of(row["id"]),
    }
    _apply_copy(item, copy_map)
    return item


def _slot_of(item_id):
    text = str(item_id or "")
    for slot in ("hat", "scarf", "hand", "bg", "effect"):
        if text.startswith(slot + "_") or ("_" + slot) in text:
            return slot
    return "hat"


def _apply_copy(item, copy_map):
    """缓存文案优先；库/种子预置兜底（绝不空）。"""
    name, desc = copy_map.get(item["id"], ("", ""))
    seed_name, seed_desc = pet_shop_seed.copy_of(item["id"])
    item["name"] = name or item.get("name") or seed_name or "神秘小物"
    item["desc"] = desc or item.get("desc") or seed_desc or "棉棉说它有点神秘。"


def _group_with_seed(db_group, seed_group):
    """同 kind：DB 行在前，种子补齐到 MIN_POOL_PER_KIND（按 id 去重）。"""
    out = list(db_group)
    seen = {it["id"] for it in out}
    for item in seed_group:
        if len(out) >= MIN_POOL_PER_KIND:
            break
        if item["id"] not in seen:
            out.append(dict(item))
            seen.add(item["id"])
    return out


def _rotate(group, week):
    """确定性轮换：按周号取模平移后取前 BATCH_PER_KIND 件（不随机）。"""
    n = len(group)
    if n == 0:
        return []
    offset = week % n
    return [group[(offset + i) % n] for i in range(min(BATCH_PER_KIND, n))]


def _active_db_items(conn, today):
    """活动商品：active_from <= 今天 <= active_to，NULL 端视为无界。"""
    try:
        rows = conn.execute(
            'SELECT id, kind, name, price, rarity, "desc", image, season_tag '
            'FROM pet_items WHERE '
            '(active_from IS NULL OR active_from = \'\' OR active_from <= ?) '
            'AND (active_to IS NULL OR active_to = \'\' OR active_to >= ?) '
            'ORDER BY id', (today, today)).fetchall()
        return list(rows)
    except Exception:
        _LOG.debug("活动商品读取失败，回落种子商品", exc_info=True)
        return []


def _pool(conn, today, copy_map):
    """返回 {kind: [item,...]}：优先 DB 活动行，不足补种子。

    节日商品（season_tag 命中 pet_lunar.FESTIVAL_TAGS）**不进**轮换池——
    它们走 `_seasonal_batch` 插队，平时不占每周 6–8 件的名额。
    """
    rows = _active_db_items(conn, today)
    rows = [r for r in rows
            if str(r["season_tag"] or "") not in pet_lunar.FESTIVAL_TAGS]
    char_db = [_db_item(r, copy_map) for r in rows if str(r["kind"] or "") == "char"]
    bg_db = [_db_item(r, copy_map) for r in rows if str(r["kind"] or "") in ("bg", "effect")]
    seed_char = [it for it in pet_shop_seed.by_kind("char")
                 if it["season_tag"] not in pet_lunar.FESTIVAL_TAGS]
    seed_bg = [it for it in pet_shop_seed.by_kind("bg")
               if it["season_tag"] not in pet_lunar.FESTIVAL_TAGS]
    return {
        "char": _group_with_seed(char_db, seed_char),
        "bg": _group_with_seed(bg_db, seed_bg),
    }


def _seasonal_batch(conn, now_date, copy_map):
    """节日窗口内的插队商品（不受每周轮换限制，最多 SEASONAL_MAX 件）。

    · 窗口来自 pet_lunar（公历固定 + 农历表推）；表缺年份 ⇒ 该节日静默不插；
    · 候选 = DB 活动行（节日 tag）+ 种子节日件，按窗口内标签过滤、去重；
    · 只读，不触网；出错降级为空批（商店照常卖轮换件）。
    """
    try:
        windows = {w["tag"]: w for w in pet_lunar.festival_windows(now_date)}
    except Exception:
        _LOG.debug("节日窗口计算失败，本批不插队", exc_info=True)
        return []
    candidates = [_db_item(r, copy_map) for r in _active_db_items(conn, now_date.isoformat())]
    for tag in windows:
        candidates.extend(pet_shop_seed.by_tag(tag))
    out, seen = [], set()
    for item in candidates:
        tag = str(item.get("season_tag") or "")
        if tag not in windows or item["id"] in seen:
            continue
        seen.add(item["id"])
        out.append(item)
    return out[:SEASONAL_MAX]


# ── 对外主入口 ─────────────────────────────────────────
def list_items(family_id, member_id, now=None, conn=None):
    """本周上架商品（含 owned / equipped 标记）；只读，不触网。"""
    own = conn is None
    conn = conn or db.connect()
    try:
        now_date = _as_date(now)
        today = now_date.isoformat()
        copy_map = _copy_map(conn)
        pools = _pool(conn, today, copy_map)
        week = week_key(now_date)
        batch = _rotate(pools["char"], week) + _rotate(pools["bg"], week)
        # 节日限定插队（不受每周轮换限制）；总批封顶 MAX_BATCH
        batch = (batch + _seasonal_batch(conn, now_date, copy_map))[:MAX_BATCH]
        owned_ids = _owned_ids(conn, member_id, "main")
        equipped = _equipped_map(conn, member_id, "main")
        out = []
        for item in batch:
            row = dict(item)
            row["owned"] = row["id"] in owned_ids
            row["equipped"] = equipped.get(row["id"], "")
            out.append(row)
        return out
    finally:
        if own:
            conn.close()


def active_festival(now=None):
    """今天命中的节日窗口（前端顶部横幅用）：{tag,name,emoji,start,end} | None。"""
    try:
        return pet_lunar.active_festival(_as_date(now))
    except Exception:
        _LOG.debug("节日窗口读取失败，横幅降级为无节日", exc_info=True)
        return None


def get_item(item_id, conn=None):
    """按 id 找商品：先 DB，再种子；找不到 → None（只读，不触网）。"""
    key = str(item_id or "")
    if not key:
        return None
    own = conn is None
    conn = conn or db.connect()
    try:
        row = conn.execute(
            'SELECT id, kind, name, price, rarity, "desc", image, season_tag '
            'FROM pet_items WHERE id = ?', (key,)).fetchone()
        if row is not None:
            return _db_item(row, _copy_map(conn))
    finally:
        if own:
            conn.close()
    return pet_shop_seed.find(key)


def _shells_of(conn, member_id, pet_id="main"):
    row = conn.execute(
        "SELECT shells FROM ai_pet_state WHERE member_id = ? AND pet_id = ? AND scope = ?",
        (str(member_id), str(pet_id), SCOPE)).fetchone()
    return max(0, int(row["shells"] or 0)) if row else 0


def _owned_ids(conn, member_id, pet_id="main"):
    try:
        rows = conn.execute(
            "SELECT item_id FROM pet_owned_items WHERE member_id = ? AND pet_id = ?",
            (str(member_id), str(pet_id))).fetchall()
        return {str(r["item_id"]) for r in rows}
    except Exception:
        return set()


def _equipped_map(conn, member_id, pet_id="main"):
    """item_id → slot（当前穿戴）。"""
    try:
        rows = conn.execute(
            "SELECT item_id, slot FROM pet_equip WHERE member_id = ? AND pet_id = ?",
            (str(member_id), str(pet_id))).fetchall()
        return {str(r["item_id"]): str(r["slot"]) for r in rows}
    except Exception:
        return {}


def buy(family_id, member_id, pet_id, item_id, conn=None):
    """买一件商品：同一事务扣铃 + owned + 流水；只减不增。"""
    from .helpers import ApiError

    pet_id = str(pet_id or "main")
    item_id = str(item_id or "")
    own = conn is None
    conn = conn or db.connect()
    item = get_item(item_id, conn)
    if item is None:
        if own:
            conn.close()
        raise ApiError(400, "E_ITEM_NOT_FOUND", "这件商品已经下架了")
    price = int(item["price"] or 0)

    try:
        with db.transaction(conn):
            if str(item_id) in _owned_ids(conn, member_id, pet_id):
                raise ApiError(400, "E_ALREADY_OWNED", "这件已经拥有啦，不能重复买")

            shells = _shells_of(conn, member_id, pet_id)
            if shells < price:
                raise ApiError(400, "E_NOT_ENOUGH_SHELLS",
                               "还差 %d 铃" % (price - shells))

            dedup = "buy:%s:%s:%s" % (member_id, pet_id, item_id)
            _, replay = agent_guard.idempotent(
                conn, family_id, dedup, "pet_shop_buy",
                {"item_id": item_id, "pet_id": pet_id})
            if replay:
                return {"shells": shells, "gained": 0,
                        "message": "这件已经买过啦"}

            ts = db.now_str()
            conn.execute(
                "INSERT INTO pet_owned_items "
                "(id, family_id, member_id, pet_id, item_id, price_paid, bought_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (uuid.uuid4().hex, str(family_id), str(member_id), pet_id,
                 item_id, price, ts))
            conn.execute(
                "INSERT INTO ai_pet_events "
                "(id, member_id, pet_id, kind, amount, dedup_key, created_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (uuid.uuid4().hex, str(member_id), pet_id, "buy", -price, dedup, ts))
            # 复用既有状态变更口径（余额增减 + 日次数回填都不另起实现）
            pet._upsert_state(conn, member_id, shells_delta=-price, ts=ts, pet_id=pet_id)
        return {"shells": _shells_of(conn, member_id, pet_id), "gained": -price,
                "message": "买下了「%s」，- %d 铃" % (item["name"], price)}
    finally:
        if own:
            conn.close()


def equip(family_id, member_id, pet_id, slot, item_id, conn=None):
    """穿上：必须已拥有；同槽位替换（旧件仍留在 owned）。"""
    from .helpers import ApiError

    pet_id = str(pet_id or "main")
    slot = str(slot or "")
    if slot not in ("hat", "scarf", "bg", "hand", "effect"):
        raise ApiError(400, "E_BAD_SLOT", "槽位不合法")
    item_id = str(item_id or "")
    own = conn is None
    conn = conn or db.connect()
    try:
        with db.transaction(conn):
            if item_id not in _owned_ids(conn, member_id, pet_id):
                raise ApiError(400, "E_NOT_OWNED", "还没有这件，先买再穿")
            conn.execute(
                "INSERT INTO pet_equip (pet_id, member_id, slot, item_id, equipped_at) "
                "VALUES (?,?,?,?,?) "
                "ON CONFLICT(member_id, pet_id, slot) DO UPDATE SET "
                "item_id=excluded.item_id, equipped_at=excluded.equipped_at",
                (pet_id, str(member_id), slot, item_id, db.now_str()))
        return {"slot": slot, "item_id": item_id}
    finally:
        if own:
            conn.close()


def unequip(family_id, member_id, pet_id, slot, conn=None):
    """脱下：只删 pet_equip，owned 不动、铃不变。"""
    from .helpers import ApiError

    pet_id = str(pet_id or "main")
    slot = str(slot or "")
    if slot not in ("hat", "scarf", "bg", "hand", "effect"):
        raise ApiError(400, "E_BAD_SLOT", "槽位不合法")
    own = conn is None
    conn = conn or db.connect()
    try:
        with db.transaction(conn):
            conn.execute(
                "DELETE FROM pet_equip WHERE member_id = ? AND pet_id = ? AND slot = ?",
                (str(member_id), pet_id, slot))
        return {"slot": slot, "item_id": ""}
    finally:
        if own:
            conn.close()


def owned(family_id, member_id, pet_id="main", conn=None):
    """已购清单（带穿戴槽标记）；商品详情从 DB/种子取，不藏任何余额字段。"""
    own = conn is None
    conn = conn or db.connect()
    try:
        rows = conn.execute(
            "SELECT item_id, price_paid, bought_at FROM pet_owned_items "
            "WHERE member_id = ? AND pet_id = ? ORDER BY bought_at DESC, item_id",
            (str(member_id), str(pet_id))).fetchall()
        copy_map = _copy_map(conn)
        equipped = _equipped_map(conn, member_id, pet_id)
        out = []
        for row in rows:
            item_id = str(row["item_id"])
            item = get_item(item_id, conn) or {"id": item_id, "kind": "char", "name": "神秘小物",
                                          "price": int(row["price_paid"] or 0),
                                          "rarity": "common", "desc": "", "image": "",
                                          "slot": _slot_of(item_id)}
            _apply_copy(item, copy_map)
            info = dict(item)
            info["price_paid"] = int(row["price_paid"] or 0)
            info["bought_at"] = str(row["bought_at"] or "")
            info["equipped"] = equipped.get(item_id, "")
            out.append(info)
        return out
    finally:
        if own:
            conn.close()
