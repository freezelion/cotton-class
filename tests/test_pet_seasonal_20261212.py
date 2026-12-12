# -*- coding: utf-8 -*-
"""117 v2 / S5 节日限定 + 农历表 + 商店文案回归测试。

覆盖任务书 §2.5 点名的 6 条 + 降级与路由形状：

  1. 农历表覆盖 2026–2030，每年春节/元宵/端午/中秋（+除夕）都在
  2. lunar_to_gregorian 查得到返回合法日期串，查不到返回 ''（不抛异常）
  3. 12/25 时 list_items 里有 christmas 商品；7/25 时没有
  4. 春节窗口（按农历表推的公历区间）内有 spring_festival 商品
  5. 节日商品价格 ≤ 50 铃
  6. 轮换批次上限：单批 ≤ 12 件
"""
import datetime
import re

from tests.conftest import *  # noqa: F401,F403

from server import db, pet_lunar, pet_lunar_table, pet_shop, pet_shop_seed


def _tags(items):
    return [str(x.get("season_tag") or "") for x in items]


# ── 1. 农历表覆盖 2026–2030，每年关键节日都在 ─────────────
def test_lunar_table_covers_2026_to_2030():
    """五年一条不缺；春节/元宵/端午/中秋/除夕每年都查得到。"""
    years = {int(row["year"]) for row in pet_lunar_table.LUNAR_TABLE}
    assert years == {2026, 2027, 2028, 2029, 2030}
    for year in range(2026, 2031):
        names = {str(row["name"]) for row in pet_lunar_table.LUNAR_TABLE
                 if int(row["year"]) == year}
        assert {"春节", "元宵", "端午", "中秋", "除夕"} <= names, year


# ── 2. lunar_to_gregorian：命中合法串 / 落空返回 '' ─────────
def test_lunar_to_gregorian_hits_valid_date():
    """查得到：返回 YYYY-MM-DD 且是合法日期（表里人工校正过的锚点）。"""
    assert pet_lunar.lunar_to_gregorian(2027, 1, 1) == "2027-02-06"
    text = pet_lunar.lunar_to_gregorian(2027, "8", "15")
    assert re.match(r"^\d{4}-\d{2}-\d{2}$", text)
    datetime.date.fromisoformat(text)          # 不是合法日期串这里会炸


def test_lunar_to_gregorian_miss_returns_empty_without_raise():
    """查不到（年份缺/脏入参/不存在的月日）⇒ 返回 ''，绝不抛异常。"""
    for bad in ((2031, 1, 1),                 # 表外的年份 → 降级
                ("abc", 1, 1), (None, None, None),
                (2027, 13, 40), (2027, "", "")):
        assert pet_lunar.lunar_to_gregorian(*bad) == ""


# ── 3. 圣诞窗口：12/25 有，7/25 没有 ──────────────────────
def test_christmas_items_listed_on_dec25_not_jul25(db_env):
    """12/25 命中 12/20–12/26 窗口 ⇒ 插队 christmas；7/25 窗口外 ⇒ 不出现。"""
    conn = db.connect()
    try:
        dec25 = pet_shop.list_items("fam-a", "mem-a",
                                    now=datetime.datetime(2026, 12, 25, 10, 0, 0),
                                    conn=conn)
        jul25 = pet_shop.list_items("fam-a", "mem-a",
                                    now=datetime.datetime(2026, 7, 25, 10, 0, 0),
                                    conn=conn)
    finally:
        conn.close()
    assert "christmas" in _tags(dec25)
    assert "christmas" not in _tags(jul25)


# ── 4. 春节窗口（农历表推公历）内有 spring_festival 商品 ───
def test_spring_festival_items_inside_window_from_lunar_table(db_env):
    """窗口 = 除夕前 1 天（春节-2）到 初七（春节+6），公历区间按表算。"""
    cny = datetime.date.fromisoformat(pet_lunar.lunar_to_gregorian(2027, 1, 1))
    assert cny == datetime.date(2027, 2, 6)     # 表锚点本身也要对
    start = cny - datetime.timedelta(days=2)
    conn = db.connect()
    try:
        inside = pet_shop.list_items(
            "fam-a", "mem-a",
            now=datetime.datetime(start.year, start.month, start.day, 10, 0, 0),
            conn=conn)
        outside = pet_shop.list_items(
            "fam-a", "mem-a", now=datetime.datetime(2027, 3, 1, 10, 0, 0), conn=conn)
    finally:
        conn.close()
    assert "spring_festival" in _tags(inside)
    assert "spring_festival" not in _tags(outside)


# ── 5. 节日商品价格 ≤ 50 铃（Q10 拍板的上限）───────────────
def test_seasonal_seed_items_price_in_15_to_50():
    """节日限定 6 件全部 15~50 铃；tag 必须命中节日标签集合。"""
    seasonal = [it for it in pet_shop_seed.SEED_ITEMS
                if str(it["season_tag"] or "") in pet_lunar.FESTIVAL_TAGS]
    assert len(seasonal) >= 6, "节日限定至少 3 套 × 2 件"
    assert {it["season_tag"] for it in seasonal} >= {"christmas", "spring_festival"}
    for item in seasonal:
        assert 15 <= int(item["price"]) <= 50, item["id"]


# ── 6. 单批 ≤ 12 件（轮换 + 插队一起算）───────────────────
def test_batch_size_capped_at_max_batch(db_env):
    """节日插队也不破上限：窗口日 / 平日两批都 ≤ MAX_BATCH。"""
    conn = db.connect()
    try:
        for now in (datetime.datetime(2026, 12, 25, 10, 0, 0),
                    datetime.datetime(2026, 7, 25, 10, 0, 0)):
            items = pet_shop.list_items("fam-a", "mem-a", now=now, conn=conn)
            assert len(items) <= pet_shop.MAX_BATCH
            assert len(items) >= 6, "商店不能开天窗"
    finally:
        conn.close()


# ── 降级：农历表缺年份 ⇒ 农历节日静默消失、固定窗口照常 ────
def test_festival_windows_degrade_when_lunar_data_missing():
    """2031 不在表里 ⇒ 四个农历节日不出现（不抛异常）；公历窗口不受影响。"""
    windows = pet_lunar.festival_windows(datetime.date(2031, 2, 10))
    tags = [w["tag"] for w in windows]
    assert not ({"spring_festival", "lantern", "dragon_boat", "mid_autumn"} & set(tags))


def test_new_year_window_spans_year_boundary():
    """元旦 12/28–1/3 跨年：12/31 与 1/2 都命中，1/5 不命中。"""
    dec31 = pet_lunar.festival_windows(datetime.date(2026, 12, 31))
    jan2 = pet_lunar.festival_windows(datetime.date(2027, 1, 2))
    jan5 = pet_lunar.festival_windows(datetime.date(2027, 1, 5))
    assert "new_year" in [w["tag"] for w in dec31]
    assert "new_year" in [w["tag"] for w in jan2]
    assert "new_year" not in [w["tag"] for w in jan5]


def test_active_festival_shape(db_env):
    """active_festival：命中 → 字段齐全；拿圣诞日验证形状。"""
    season = pet_shop.active_festival(datetime.datetime(2026, 12, 25, 10, 0, 0))
    assert season and season["tag"] == "christmas"
    for key in ("tag", "name", "emoji", "start", "end"):
        assert key in season, key
    assert season["start"] == "2026-12-20" and season["end"] == "2026-12-26"
    assert pet_shop.active_festival(datetime.datetime(2026, 7, 25, 10, 0, 0)) is None


# ── 路由形状：shop 列表带 season 字段 ─────────────────────
def test_shop_list_route_returns_season_field(make_family):
    """GET /api/pet/shop ⇒ data 里多 season（null 或 {tag,name,emoji,start,end}）。"""
    fam = make_family(names=("甲",))
    resp = fam["client"].get("/api/pet/shop", headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert "season" in data
    if data["season"] is not None:
        for key in ("tag", "name", "emoji", "start", "end"):
            assert key in data["season"], key


def test_shop_list_route_seasonal_items_have_tag(make_family):
    """插队商品与轮换商品形状一致：season_tag / kind / slot 字段都在。"""
    fam = make_family(names=("甲",))
    resp = fam["client"].get("/api/pet/shop", headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    items = resp.json()["data"]["items"]
    assert items
    for item in items:
        for key in ("id", "name", "price", "rarity", "desc", "image",
                    "kind", "slot", "season_tag", "owned", "equipped"):
            assert key in item, key
