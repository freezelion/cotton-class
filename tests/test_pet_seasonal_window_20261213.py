# -*- coding: utf-8 -*-
"""节日窗口插队验证（2026-12-13 用户要求先验一次圣诞窗口）

用**注入时间**验证，不改线上时钟：
  · 12-19（窗口前）：商店只有日常轮换件，**无** christmas 商品
  · 12-20 ~ 12-26（窗口内）：christmas 商品**插队**上架
  · 12-27（窗口后）：又回到日常件
另外验跨年窗口（new_year 12-28~01-03）和三个农历节日（元宵/端午/中秋）。
"""
import datetime
import time

from server import db, pet_shop, pet_lunar


def _family(conn):
    row = conn.execute("SELECT id FROM families LIMIT 1").fetchone()
    return str(row["id"]) if row else "fam-x"


def _member(conn):
    row = conn.execute("SELECT id FROM members LIMIT 1").fetchone()
    return str(row["id"]) if row else "mem-x"


def _items_on(conn, day_str):
    at = time.mktime(time.strptime(day_str, "%Y-%m-%d"))
    return pet_shop.list_items(_family(conn), _member(conn), now=at)


def test_christmas_window_inserts_seasonal_items(db_env):
    """圣诞窗口 12-20~12-26：窗口内插队，前后不插。"""
    conn = db.connect()
    try:
        before = _items_on(conn, "2026-12-19")
        during = _items_on(conn, "2026-12-22")
        after = _items_on(conn, "2026-12-27")

        tags_before = {i.get("season_tag") for i in before}
        tags_during = {i.get("season_tag") for i in during}
        tags_after = {i.get("season_tag") for i in after}

        assert "christmas" not in tags_before, "窗口前不该有圣诞商品"
        assert "christmas" in tags_during, "窗口内必须有圣诞商品"
        assert "christmas" not in tags_after, "窗口后不该有圣诞商品"

        # 圣诞那两件确实在窗口内，且都有图（否则前端裂图）
        xmas = [i for i in during if i.get("season_tag") == "christmas"]
        assert len(xmas) >= 2, "圣诞商品应 ≥2 件（角色 + 背景）"
        for it in xmas:
            assert it.get("image"), "节日商品缺图：%s" % it.get("id")
    finally:
        conn.close()


def test_all_six_festival_windows_fire(db_env):
    """6 个节日窗口都要能命中（含新增的元宵/端午/中秋）。"""
    conn = db.connect()
    try:
        cases = [
            ("2026-12-22", "christmas"),
            ("2026-12-30", "new_year"),
            ("2027-02-06", "spring_festival"),
            ("2027-02-20", "lantern"),
            ("2027-06-09", "dragon_boat"),
            ("2027-09-15", "mid_autumn"),
        ]
        for day_str, tag in cases:
            items = _items_on(conn, day_str)
            tags = {i.get("season_tag") for i in items}
            assert tag in tags, "%s 在 %s 没插队（实际 %s）" % (tag, day_str, tags)
    finally:
        conn.close()


def test_festival_window_edges_are_inclusive(db_env):
    """窗口含头含尾：12-20 第一天有、12-26 最后一天有。"""
    conn = db.connect()
    try:
        for day_str in ("2026-12-20", "2026-12-26"):
            items = _items_on(conn, day_str)
            assert "christmas" in {i.get("season_tag") for i in items}, \
                "圣诞窗口边界 %s 应命中" % day_str
    finally:
        conn.close()


def test_lunar_festival_missing_year_degrades_quietly(db_env):
    """农历表缺年份 ⇒ 静默跳过，不崩、不插队。"""
    conn = db.connect()
    try:
        # 2035 年不在人工校正表范围内（表只到 2030）
        items = _items_on(conn, "2035-02-08")
        tags = {i.get("season_tag") for i in items}
        assert "spring_festival" not in tags
    finally:
        conn.close()


def test_new_year_window_crosses_year_boundary(db_env):
    """元旦窗口跨年：12-28~01-03 连续命中。"""
    conn = db.connect()
    try:
        for day_str in ("2026-12-28", "2026-12-31", "2027-01-01", "2027-01-03"):
            items = _items_on(conn, day_str)
            assert "new_year" in {i.get("season_tag") for i in items}, \
                "元旦窗口 %s 应命中" % day_str
    finally:
        conn.close()
