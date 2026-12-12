"""宠物阶段阶梯（117 v2 / S0）：阶段常量 + 天数→阶段 + 进度计算。

门槛来自设计稿 §9.5.1（友好化修订版，已拍板）：
    sprout 0 / puff 2 / ball 5 / cloud 10 / fluff 18 / candy 30 / royal 45
    star1 60，之后 starN = 60 + 30*(N-1)，不封顶。

本模块只做纯计算：不碰数据库、不碰前端、不实现商店/繁衍/重生业务。
"""

# 固定档位（key / 中文名 / 累计互动天数门槛 / 解锁说明）
STAGES = (
    {"key": "sprout", "name": "棉苗", "days": 0, "unlock": "初始形态"},
    {"key": "puff", "name": "棉朵", "days": 2, "unlock": "即时成长反馈"},
    {"key": "ball", "name": "棉球", "days": 5, "unlock": "即时成长反馈"},
    {"key": "cloud", "name": "棉云", "days": 10, "unlock": "解锁背景装饰商店"},
    {"key": "fluff", "name": "棉絮", "days": 18, "unlock": "解锁形象配件商店"},
    {"key": "candy", "name": "棉花糖", "days": 30, "unlock": "解锁节日限定商店"},
    {"key": "royal", "name": "棉绒王", "days": 45, "unlock": "解锁家园"},
)

STAR_BASE_DAYS = 60        # star1 门槛
STAR_STEP_DAYS = 30        # 每阶 +30 天，不封顶

STAGE_BY_KEY = {s["key"]: s for s in STAGES}


def _as_days(value):
    """脏值兜底：非数字/负数一律按 0 天。"""
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _star_no(days):
    return (days - STAR_BASE_DAYS) // STAR_STEP_DAYS + 1


def _star_threshold(no):
    return STAR_BASE_DAYS + STAR_STEP_DAYS * (no - 1)


def _stage_info(days):
    """返回 (key, 中文名, 本档门槛, 下一档门槛, 解锁说明)。"""
    current = STAGES[0]
    for stage in STAGES:
        if days < stage["days"]:
            break
        current = stage
    if days >= STAR_BASE_DAYS:
        no = _star_no(days)
        return ("star%d" % no, "棉星%d阶" % no, _star_threshold(no),
                _star_threshold(no + 1), "开放式成长，名字由 LLM 生成")
    idx = STAGES.index(current)
    nxt = STAGES[idx + 1]["days"] if idx + 1 < len(STAGES) else STAR_BASE_DAYS
    return (current["key"], current["name"], current["days"], nxt, current["unlock"])


def _info_at_threshold(days):
    """门槛天数 → (key, 中文名)；棉星档按阶梯算出 N。"""
    if days is None:
        return (None, None)
    if days >= STAR_BASE_DAYS:
        no = _star_no(days)
        return ("star%d" % no, "棉星%d阶" % no)
    for stage in STAGES:
        if stage["days"] == days:
            return (stage["key"], stage["name"])
    return (None, None)


def stage_of_days(days) -> str:
    """累计互动天数 → 阶段 key（0/2/5/10/18/30/45/60+30*(N-1)）。"""
    return _stage_info(_as_days(days))[0]


def stage_progress(days) -> dict:
    """阶段进度（供 S2 前端画进度条）。

    返回字段：key / name / days（当前天数）/ current_at（本档门槛）/
    next_key / next_name / next_at（下一档门槛）/ remaining（还差几天）/
    progress（0–100 百分比）/ unlock（本档解锁说明）。
    """
    value = _as_days(days)
    key, name, at, nxt, unlock = _stage_info(value)
    if nxt is None:
        progress = 100.0
    else:
        span = max(1, nxt - at)
        progress = round(max(0.0, min(100.0, (value - at) * 100.0 / span)), 1)
    next_key, next_name = _info_at_threshold(nxt)
    return {
        "key": key,
        "name": name,
        "days": value,
        "current_at": at,
        "next_key": next_key,
        "next_name": next_name,
        "next_at": nxt,
        "remaining": max(0, nxt - value) if nxt is not None else 0,
        "progress": progress,
        "unlock": unlock,
    }
