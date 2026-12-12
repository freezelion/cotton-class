# -*- coding: utf-8 -*-
"""农历节日查表与节日窗口（117 v2 / S5）。

拍板（任务书 §2.1）：**内置人工校正的数据表**（pet_lunar_table），不做运行时
农历推算。表里没有的年份 ⇒ 农历节日整体降级（不显示该节日、不抛异常）。

职责边界：
  · `lunar_to_gregorian`：农历 (year, month, day) 查公历，查不到返回 ''（不抛）；
  · `festival_windows` / `active_festival`：今天命中的节日窗口（横幅与插队共用）；
  · 商店插队逻辑在 `pet_shop`，本模块不碰库、不触网。
"""
import datetime
import logging

from . import pet_lunar_table

_LOG = logging.getLogger(__name__)

# 节日标签集合：pet_items.season_tag / 种子商品命中其一 ⇒ 节日商品，
# 插队上架（不受每周轮换限制），**不进**每周轮换池。
FESTIVAL_TAGS = ("christmas", "new_year", "spring_festival",
                 "lantern", "dragon_boat", "mid_autumn")

# 节日窗口定义：
#   fixed → 公历固定窗口（不依赖农历表）：start/end 为 "MM-DD"，元旦跨年（end < start
#           时自动进位到次年）；
#   lunar → 农历锚点 + 前后偏移（天）。任务书 §2.2：春节窗口 = 除夕前 1 天 到 初七，
#           除夕 = 春节 - 1 ⇒ 锚点(正月初一) before=2 / after=6。
#   表缺该年份 ⇒ 该节日静默跳过（降级），固定公历窗口不受影响。
FESTIVALS = (
    {"tag": "christmas", "name": "圣诞", "emoji": "🎄",
     "kind": "fixed", "start": "12-20", "end": "12-26"},
    {"tag": "new_year", "name": "元旦", "emoji": "🧧",
     "kind": "fixed", "start": "12-28", "end": "01-03"},      # 跨年窗口
    {"tag": "spring_festival", "name": "春节", "emoji": "🧨",
     "kind": "lunar", "anchor": ("1", "1"), "before": 2, "after": 6},
    {"tag": "lantern", "name": "元宵", "emoji": "🏮",
     "kind": "lunar", "anchor": ("1", "15"), "before": 1, "after": 1},
    {"tag": "dragon_boat", "name": "端午", "emoji": "🚣",
     "kind": "lunar", "anchor": ("5", "5"), "before": 1, "after": 1},
    {"tag": "mid_autumn", "name": "中秋", "emoji": "🌕",
     "kind": "lunar", "anchor": ("8", "15"), "before": 1, "after": 1},
)


def lunar_to_gregorian(year, month, day):
    """查表：农历 (year, month, day) → 'YYYY-MM-DD'；查不到返回 ''，绝不抛异常。

    `year` 取节日所在的**公历年**（春节 2027 → '2027-02-06'），与
    pet_lunar_table.LUNAR_TABLE 的记录口径一致。
    """
    try:
        key = "%d-%d" % (int(str(month).strip()), int(str(day).strip()))
        year = int(str(year).strip())
    except (TypeError, ValueError):
        return ""
    for row in pet_lunar_table.LUNAR_TABLE:
        try:
            if int(row.get("year", 0)) == year and str(row.get("lunar", "")) == key:
                text = str(row.get("gregorian", "")).strip()
                datetime.date.fromisoformat(text)      # 脏数据当作没有这条
                return text
        except (TypeError, ValueError):
            continue
    return ""


def _fixed_window(fest, today):
    """公历固定窗口 → (start, end)；"01-03" 这类 end < start 的跨年窗口双向进位：
    · 12 月下旬的日期（≥ start）→ 本年起、次年止；
    · 1 月初的日期（≤ end）→ 去年起、本年止。
    """
    start_md, end_md = fest["start"], fest["end"]
    if start_md <= end_md:                       # 普通窗口：同一年内
        return (datetime.date.fromisoformat("%04d-%s" % (today.year, start_md)),
                datetime.date.fromisoformat("%04d-%s" % (today.year, end_md)))
    # 跨年窗口（如元旦 12-28 → 01-03）
    if today.isoformat()[5:] <= end_md:          # 1 月初：窗口从去年 12 月起
        start = datetime.date.fromisoformat("%04d-%s" % (today.year - 1, start_md))
        end = datetime.date.fromisoformat("%04d-%s" % (today.year, end_md))
    else:                                        # 12 月下旬：窗口到次年 1 月止
        start = datetime.date.fromisoformat("%04d-%s" % (today.year, start_md))
        end = datetime.date.fromisoformat("%04d-%s" % (today.year + 1, end_md))
    return start, end


def _lunar_window(fest, today):
    """农历锚点推公历窗口；表缺该年份 → None（该节日降级不显示）。"""
    month, day = fest["anchor"]
    anchor = lunar_to_gregorian(today.year, month, day)
    if not anchor:
        return None
    base = datetime.date.fromisoformat(anchor)
    return (base - datetime.timedelta(days=int(fest["before"])),
            base + datetime.timedelta(days=int(fest["after"])))


def festival_windows(today=None):
    """今天命中的节日窗口列表：[{tag, name, emoji, start, end}]（ISO 串）。

    · 窗口含头含尾；农历表缺年份的节日静默跳过（降级、不崩）；
    · 顺序按 FESTIVALS 定义（`active_festival` 取第一个 = 最高优先级）。
    """
    day = today if isinstance(today, datetime.date) else datetime.date.today()
    out = []
    for fest in FESTIVALS:
        try:
            span = (_fixed_window(fest, day) if fest["kind"] == "fixed"
                    else _lunar_window(fest, day))
        except Exception:
            _LOG.debug("节日窗口计算失败：%s", fest.get("tag"), exc_info=True)
            continue
        if not span:
            continue
        start, end = span
        if start <= day <= end:
            out.append({
                "tag": str(fest["tag"]),
                "name": str(fest["name"]),
                "emoji": str(fest["emoji"]),
                "start": start.isoformat(),
                "end": end.isoformat(),
            })
    return out


def active_festival(today=None):
    """今天命中的第一个节日窗口（商店顶部横幅用）；没有 → None。"""
    windows = festival_windows(today)
    return windows[0] if windows else None
