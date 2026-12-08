"""通用小工具：JSON 读写、时间/日期校验、ID 列表解析、星期掩码、错误信封。

⚠️ **JSON 列铁律**（本项目历史事故点，必须守住）：
   所有 JSON 列（slots / skip_dates / default_attendee_ids / enrolled_student_ids）
   **必须先解析成 list 再用**——直接对原始字符串求 len 是事故根因
   （`len('["a","b"]')` = 8，不是 2；共享池判断会整片算错）。
   本模块的 `json_list` / `id_list` 是唯一入口，**永不返回字符串**。

约定：
  · 时间一律**本地时间字符串**（+08:00 语义）；日期一律 `YYYY-MM-DD`。
  · 星期用 **Python weekday**（Mon=0 … Sun=6），与 `date.weekday()` 对齐。
  · 金额整数元。
"""

import re
from datetime import date, datetime, timedelta

from . import db

# ── 部分更新哨兵 ──────────────────────────────────────────
UNSET = object()
"""「本字段未传」哨兵：**不传 = 保持原值**，显式 `null` = 清空。

与 `None` 的区别是本项目 PUT 端点的核心语义：
    fields = {"note": helpers.UNSET}   → 保持原 note
    fields = {"note": None}            → 清空 note
"""

_UNSET = UNSET
"""兼容别名（任务书里的写法 `_UNSET = object()`）。"""


class ApiError(Exception):
    """业务错误（带错误码）→ 由 app.py 的异常处理器转成统一错误信封。"""

    def __init__(self, status_code, code, message):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


# ── 时间 / 日期 ────────────────────────────────────────────
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
"""`HH:MM`（00:00 ~ 23:59）。"""

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
"""`YYYY-MM-DD`。"""


def today() -> date:
    """今天（本地时区）。"""
    return date.today()


def iso(value) -> str:
    """date/datetime → `YYYY-MM-DD`；其它 → str()。"""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def valid_time(value) -> bool:
    """`HH:MM` 合法吗？"""
    return bool(value is not None and TIME_RE.match(str(value).strip()))


def valid_date(value) -> bool:
    """`YYYY-MM-DD`（且是真日期）吗？"""
    if not value:
        return False
    text = str(value).strip()
    if not DATE_RE.match(text):
        return False
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def parse_date(value):
    """`YYYY-MM-DD` → date；不合法 → None（**不抛异常**）。"""
    if not value:
        return None
    try:
        return date.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None


def require_date(value, field="日期"):
    """`YYYY-MM-DD` → date；不合法 → ApiError(400)。"""
    parsed = parse_date(value)
    if parsed is None:
        raise ApiError(400, "E_BAD_DATE", "%s格式应为 YYYY-MM-DD" % field)
    return parsed


def require_time(value, field="时间"):
    """`HH:MM` 校验；不合法 → ApiError(400)。"""
    if not valid_time(value):
        raise ApiError(400, "E_BAD_TIME", "%s格式应为 HH:MM" % field)
    return str(value).strip()


def days_between(start: date, end: date) -> int:
    """天数差（end - start）。"""
    return (end - start).days


def add_days(value: date, days: int) -> date:
    """日期加天数。"""
    return value + timedelta(days=days)


# ── 星期掩码（7 bit：bit0=Mon … bit6=Sun）─────────────────
WEEKDAY_BIT = {0: 1, 1: 2, 2: 4, 3: 8, 4: 16, 5: 32, 6: 64}
"""Python weekday → bit。"""

WEEKDAY_NAMES_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def mask_from_days(days) -> int:
    """星期列表 → 7-bit 掩码。"""
    mask = 0
    for day in days or []:
        try:
            index = int(day)
        except (TypeError, ValueError):
            continue
        if 0 <= index <= 6:
            mask |= WEEKDAY_BIT[index]
    return mask


def days_from_mask(mask) -> list:
    """7-bit 掩码 → 星期列表（升序，Python weekday）。"""
    try:
        value = int(mask or 0)
    except (TypeError, ValueError):
        return []
    return [day for day in range(7) if value & WEEKDAY_BIT[day]]


def weekday_name(day) -> str:
    """星期序号 → 中文名。"""
    try:
        return WEEKDAY_NAMES_CN[int(day)]
    except (TypeError, ValueError, IndexError):
        return ""


# ── JSON（None-safe / 绝不返回字符串）─────────────────────
def json_loads(raw, default=None):
    """TEXT → Python 对象。

    脏值 / 空串 / None → `default`（默认 None）。
    底层复用 `db.json_loads`（不重复造轮子），只是多了默认值语义。
    """
    value = db.json_loads(raw)
    return default if value is None else value


def json_dumps(value):
    """Python 对象 → TEXT（None → None，不是字符串 'null'）。"""
    return db.json_dumps(value)


def json_list(raw):
    """JSON 数组 → `list`。

    ⚠️ **永不返回字符串**（见模块头「JSON 列铁律」）：
    脏值 / 非数组 → `[]`。
    """
    value = db.json_loads(raw)
    if isinstance(value, list):
        return list(value)
    return []


def id_list(raw):
    """JSON 数组 → **字符串** id 列表（去重保序）。

    成员 id 是 uuid4 TEXT；slots 里的默认参加人同理。
    """
    out = []
    for item in json_list(raw):
        text = str(item).strip()
        if text and text not in out:
            out.append(text)
    return out


def int_list(raw):
    """JSON 数组 → int 列表（去重保序；非数字丢弃）。"""
    out = []
    for item in json_list(raw):
        try:
            value = int(item)
        except (TypeError, ValueError):
            continue
        if value not in out:
            out.append(value)
    return out


def dedupe(values) -> list:
    """去重保序。"""
    out = []
    for value in values or []:
        if value not in out:
            out.append(value)
    return out


# ── 多时段 slots（纯函数，无 DB 依赖）─────────────────────
def normalize_slots(raw_slots, start_time="10:00", duration_min=90):
    """归一多时段配置 → `[{days, time, duration, default_attendee_ids}, ...]`。

    · `days` 用 **Python weekday**（Mon=0 … Sun=6），越界丢弃、去重升序。
    · 没有有效 `days` 的时段**整条丢弃**（宁缺毋滥）。
    · `time` 必须是 `HH:MM`，否则 ApiError(400)。
    · `default_attendee_ids` 归一成字符串 id 列表。
    """
    out = []
    for entry in raw_slots or []:
        if not isinstance(entry, dict):
            continue
        days = []
        for day in entry.get("days") or []:
            try:
                index = int(day)
            except (TypeError, ValueError):
                continue
            if 0 <= index <= 6:
                days.append(index)
        days = sorted(set(days))
        if not days:
            continue
        slot_time = str(entry.get("time") or start_time or "10:00").strip()
        if not valid_time(slot_time):
            raise ApiError(400, "E_BAD_TIME", "时段 time 格式应为 HH:MM")
        try:
            duration = int(entry.get("duration") or duration_min or 90)
        except (TypeError, ValueError):
            duration = int(duration_min or 90)
        if duration <= 0 or duration > 1440:
            raise ApiError(400, "E_BAD_DURATION", "时长需在 1-1440 分钟之间")
        out.append({
            "days": days,
            "time": slot_time,
            "duration": duration,
            "default_attendee_ids": id_list(entry.get("default_attendee_ids")),
        })
    return out


def _row_get(source, key, default=None):
    """dict / sqlite3.Row 通用的取值。"""
    if source is None:
        return default
    try:
        value = source[key]
    except (KeyError, IndexError, TypeError):
        return default
    return default if value is None else value


def effective_slots(class_row):
    """生效时段：`slots` 非空 → 用它；否则**回落** weekday_mask + start_time + duration_min。

    ⚠️ 回落分支会读 `weekday_mask` —— 所以**改 slots 必须同步重算掩码**
    （见 classes.update_class）。
    """
    raw = _row_get(class_row, "slots")
    slots = normalize_slots(
        json_list(raw),
        start_time=(_row_get(class_row, "start_time") or "10:00"),
        duration_min=(_row_get(class_row, "duration_min") or 90))
    if slots:
        return slots
    days = days_from_mask(_row_get(class_row, "weekday_mask"))
    if not days:
        return []
    return [{
        "days": days,
        "time": (_row_get(class_row, "start_time") or "10:00"),
        "duration": int(_row_get(class_row, "duration_min") or 90),
        "default_attendee_ids": [],
    }]

