"""意图草案（P1-A / U1）：**AI 只产草案，绝不落库**。

三条硬约束（见 design-docs/115-ai-native-agent-layer.md §15.1 与 P1-A 任务书 §0）：

1. 本模块是纯函数集合：输入文本 + 当前家庭真实成员，输出一个 dict 草案。
   **不碰数据库、不写任何表**；唯一写路径仍是用户点「确定」后的 POST /api/classes。
2. 故障不可见：模型未配置 / 超时 / 坏 JSON / 字段缺失 → 一律返回 `degraded`，
   **绝不向上抛异常**；主链路（手填）零依赖模型、零新增等待。
3. 成员 id 只能来自传入的 `members`（已由路由按 family_id 取好的真实成员）；
   模型编造的 id 在 `call_llm` 与 `build_draft` 两处都会被剔除 + warning。

不引入新依赖：只用标准库 `urllib.request` / `json` / `re` / `os`。
所有模型调用硬超时 1.5 秒（`urllib.request.urlopen(..., timeout=1.5)`）。
"""
import json
import os
import re
import socket
import urllib.error
import urllib.request

from .ui_prefs import ALLOWED as _UI_ALLOWED  # U3 白名单单一真相（纯常量，零 IO）
from . import agent_context, memory  # §17 上下文/工具 · §19.3 长期记忆

# 模型调用硬超时（秒）——任务书 §0.3，绝不放宽。
# ★ 2026-12-11 修正：原值 1.5 是为「LLM 没配」的假想场景设的（没配时根本不发网络）。
#   真配了模型后 1.5s 必然超时 → call_llm 静默返回 None → 草案永远 degraded ⇒ **LLM 形同没配**。
#   实测（152 oMLX，Qwen3.5-4B-MLX-4bit）：热 3.9–8.8s；**冷启动（模型刚加载）更久**。
#   ⇒ 超时改为可配置，默认 45s（覆盖冷启动）；没配 LLM 时依然零网络零等待。
#   前端同步放宽到 60s（见 apps/web/src/api/index.js 的 apiDraftIntent），否则前端先超时。
LLM_TIMEOUT = float(str(os.environ.get("COTTON_LLM_TIMEOUT") or "45").strip() or 45)

# ── 星期词表（Python weekday：Mon=0 … Sun=6）──────────────
_WEEK_CHARS = "一二三四五六日天"
_WEEK_MAP = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}

# 带前缀的星期：`每周二四` / `周一和周三` / `星期一三五`
_WEEK_PREFIX_RE = re.compile(r"(?:每周|每星期|周|星期)([%s1-7和、与及]+)" % _WEEK_CHARS)
# 裸星期串：`二四` / `一三五`（前面不能是「周/每/数字/第十」等，避免误吞）
# ⚠️ 2026-12-12：`天` 也是「周日」的同义词 ⇒ 「今天天气不错」被读成【周日】。
#    但「今/明/昨/前/后 + 天」是时间词，不是星期 ⇒ 加负向前瞻。
_WEEK_BARE_RE = re.compile(
    r"(?<![周每\d第十])(?<![今明昨前后])[%s]{1,3}(?:[和、与及][%s]{1,3})*"
    % (_WEEK_CHARS, _WEEK_CHARS))

# 班级名引号：「篮球」/『英语阅读』/"创意美术"/'钢琴'
_NAME_QUOTE_RE = re.compile(r"[「『“\"']([^」』”\"']{1,30})[」』”\"']")

# 非班级名的高频噪声词（避免把「两个孩子」「每周」当成班名）
_STOPWORDS = {
    "孩子", "两个", "三个", "几个", "小孩", "儿童", "学生", "家长", "老师",
    "每周", "每天", "不限次", "按次", "分钟", "小时", "上课", "班级", "课程",
    "课时", "时间", "晚上", "上午", "下午", "中午", "和", "与", "及", "的",
    "在", "有", "要", "想", "请", "帮", "我", "们", "个", "节", "次",
}
# 常见课程名词：只用于抑制「X和Y」误报为成员名，**不能**当噪声词——
# 否则「篮球」「英语阅读」这类合法班级名会被解析掉（主用例会挂）。
_SCHEDULE_WORDS = {
    "篮球", "足球", "英语", "阅读", "美术", "创意", "钢琴", "舞蹈", "数学",
    "语文", "游泳", "画画", "写字", "围棋", "编程",
}
# 名字样式：小棉 / 大虎 / 阿宝 —— 这类 token 一律不做班级名
_NAME_LIKE_RE = re.compile(r"(?:小|大|阿)[\u4e00-\u9fff]")


# ── 公共骨架 ──────────────────────────────────────────────
def empty_draft():
    """DRAFT 全字段空壳（字段集合与建课向导 form 对齐，见任务书 §U1）。"""
    return {
        "name": "",
        "institution": "",
        "mode": "sessions",
        "total_sessions": None,
        "price_cny": None,
        "enrolledIds": [],
        "slots": [],
        "confidence": 0.0,
        "source": "degraded",
        "warnings": [],
    }


def degraded_draft():
    """故障 / 解析不出时的草案：空名字 + source=degraded（前端静默开空白向导）。"""
    draft = empty_draft()
    draft["warnings"] = ["未能生成草案，请手动填写"]
    return draft


def _is_stopword(token):
    if not token:
        return True
    if token in _STOPWORDS or token.isdigit():
        return True
    if "孩子" in token or "课时" in token or "分钟" in token or "小时" in token:
        return True
    if token[0] in _WEEK_CHARS:
        return True
    return False


def valid_member_ids(members):
    """当前 family 的真实 member id 集合（唯一可信来源）。"""
    out = set()
    for member in members or []:
        if not isinstance(member, dict):
            continue
        mid = member.get("id")
        if mid is not None and str(mid).strip():
            out.add(str(mid).strip())
    return out


def sanitize_draft(draft, members):
    """最后一道校验：剔除任何不在 `members` 里的 id + 留 warning。

    `enrolledIds` 与每个 slot 的 `defaultAttendeeIds` 都要过这一关。
    幂等：同一 id 剔除一次只写一条 warning。
    """
    if not isinstance(draft, dict):
        return degraded_draft()
    valid = valid_member_ids(members)
    warnings = []
    for warning in draft.get("warnings") or []:
        if warning:
            warnings.append(str(warning))

    def _clean(values):
        out = []
        for value in values or []:
            mid = str(value).strip() if value is not None else ""
            if not mid or mid not in valid:
                if mid:
                    warnings.append("已剔除无效成员 id：%s" % mid)
                continue
            if mid not in out:
                out.append(mid)
        return out

    draft["enrolledIds"] = _clean(draft.get("enrolledIds"))
    for slot in draft.get("slots") or []:
        if isinstance(slot, dict):
            slot["defaultAttendeeIds"] = _clean(slot.get("defaultAttendeeIds"))
    draft["warnings"] = warnings
    return draft


# ── L0 纯规则解析（零 token / 零网络）─────────────────────
def _chars_to_days(chunk):
    """`一三五` / `二和四` / `1、3` → [0,2,4] / [1,3]。"""
    out = []
    for char in chunk:
        if char in "和、与及":
            continue
        if char in _WEEK_MAP:
            day = _WEEK_MAP[char]
        elif char.isdigit():
            day = int(char) - 1          # `1`=周一 … `7`=周日
        else:
            continue
        if 0 <= day <= 6 and day not in out:
            out.append(day)
    return sorted(out)


def _find_days(text):
    days, spans = set(), []
    for match in _WEEK_PREFIX_RE.finditer(text):
        days.update(_chars_to_days(match.group(1)))
        spans.append((match.start(), match.end()))
    for match in _WEEK_BARE_RE.finditer(text):
        chunk = match.group(0)
        if sum(1 for ch in chunk if ch in _WEEK_MAP) >= 2:
            days.update(_chars_to_days(chunk))
            spans.append((match.start(), match.end()))
    return sorted(days), spans


def _apply_ampm(hour, ampm):
    ampm = (ampm or "").lower().replace(".", "")
    if "p" in ampm and hour < 12:
        hour += 12
    if "a" in ampm and hour == 12:
        hour = 0
    return hour


# ── 中文数字 ──────────────────────────────────────────────
# 🚨 2026-12-11 实测：语音输入产出的是「上午十点」「六十分钟」这种中文数字，
#   而旧正则只认阿拉伯数字 → 匹配不上 → 静默落到默认值（16:00 / 90 分钟），
#   用户却以为系统听懂了。**语音是主场景，中文数字必须原生支持。**
_CN_DIGIT_MAP = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
                 "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_NUM_CHARS = "零〇一二两三四五六七八九十"


def _cn_to_int(text):
    """中文数字 → int（支持 0–99：十=10 十一=11 二十=20 二十三=23）；不支持返回 None。"""
    if not text:
        return None
    if "十" in text:
        left, _, right = text.partition("十")
        tens = _CN_DIGIT_MAP.get(left, 1) if left else 1
        ones = _CN_DIGIT_MAP.get(right, 0) if right else 0
        value = tens * 10 + ones
        return value if 0 <= value <= 99 else None
    if len(text) == 1:
        return _CN_DIGIT_MAP.get(text)
    return None


def _find_time(text):
    """→ ("HH:MM", start, end) | None；支持 24h / 12h am-pm / 中文点制（含中文数字）。"""
    match = re.search(r"(\d{1,2}):([0-5]\d)\s*([ap]\.?m\.?)?", text, re.I)
    if match:
        hour = _apply_ampm(int(match.group(1)), match.group(3))
        minute = int(match.group(2))
        if 0 <= hour <= 23:
            return "%02d:%02d" % (hour, minute), match.start(), match.end()

    # 中文点制：阿拉伯数字（上午10点）与中文数字（上午十点）都要认
    match = re.search(
        r"(上午|下午|晚上|中午)?\s*(\d{1,2})\s*点\s*(半|([0-5]?\d)\s*分?)?", text)
    if match:
        period, hour = match.group(1) or "", int(match.group(2))
        if match.group(3) == "半":
            minute = 30
        elif match.group(4):
            minute = int(match.group(4))
        else:
            minute = 0
        return _finish_time(period, hour, minute, match.start(), match.end())

    # 中文数字点制：上午十点 / 晚上七点半 / 中午十二点
    match = re.search(
        r"(上午|下午|晚上|中午)?\s*([%s]{1,3})\s*点\s*(半|([%s]{1,3})\s*分?)?"
        % (_CN_NUM_CHARS, _CN_NUM_CHARS), text)
    if match:
        period = match.group(1) or ""
        hour = _cn_to_int(match.group(2))
        if hour is None:
            return None
        if match.group(3) == "半":
            minute = 30
        elif match.group(4):
            minute = _cn_to_int(match.group(4))
            if minute is None:
                minute = 0
        else:
            minute = 0
        return _finish_time(period, hour, minute, match.start(), match.end())
    return None


def _finish_time(period, hour, minute, start, end):
    """把「时段词 + 小时 + 分钟」折算成 HH:MM（时段规则只在这里一份）。"""
    if period in ("下午", "晚上") and hour < 12:
        hour += 12
    elif period == "中午" and hour < 12:
        hour = 12
    elif period == "上午" and hour == 12:
        hour = 0
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return "%02d:%02d" % (hour, minute), start, end
    return None


def _find_duration(text):
    match = re.search(r"(\d+(?:\.\d+)?)\s*(个小时|小时|分钟|h)", text, re.I)
    if match:
        value = float(match.group(1))
        unit = match.group(2).lower()
        if "小时" in unit or unit == "h":
            value *= 60
        duration = int(round(value))
        if 0 < duration <= 1440:
            return duration, match.start(), match.end()
        return None
    # 中文数字时长：六十分钟 / 一个半小时（半不支持）/ 两个小时
    match = re.search(r"([%s]{1,3})\s*(个小时|小时|分钟)" % _CN_NUM_CHARS, text)
    if match:
        value = _cn_to_int(match.group(1))
        if value is None:
            return None
        unit = match.group(2)
        if "小时" in unit:
            value *= 60
        duration = int(round(value))
        if 0 < duration <= 1440:
            return duration, match.start(), match.end()
    return None


def _find_plan(text):
    """不限次 / 总节数 → (mode, total_sessions, spans)。"""
    spans, mode, total = [], "sessions", None
    match = re.search(r"不限次|不限制次数|按次(?:收费|计费)?", text)
    if match:
        mode = "unlimited"
        spans.append((match.start(), match.end()))
    match = re.search(r"(\d+)\s*(节|次|课时|堂课)", text)
    if match:
        value = int(match.group(1))
        if value > 0:
            total = value
            spans.append((match.start(), match.end()))
    if mode == "unlimited":
        total = None
    return mode, total, spans


def _find_people(text, members):
    """成员名 → 真实 id；匹配不到留空 + warning；返回名字样式 token 的 span。"""
    by_name = {}
    for member in members or []:
        if not isinstance(member, dict):
            continue
        name = str(member.get("name") or "").strip()
        mid = str(member.get("id") or "").strip()
        if name and mid:
            by_name.setdefault(name, mid)

    enrolled, warnings, spans = [], [], []
    warned_tokens = set()
    for name, mid in by_name.items():
        index = text.find(name)
        if index >= 0:
            spans.append((index, index + len(name)))
            if mid not in enrolled:
                enrolled.append(mid)

    def _warn_name(token):
        if token in by_name or token in warned_tokens:
            return
        warned_tokens.add(token)
        warnings.append("未找到成员「%s」，已留空" % token)

    # 小X / 大X / 阿X：无论是否匹配到成员，都不该被当成班级名
    for match in _NAME_LIKE_RE.finditer(text):
        token = match.group(0)
        spans.append((match.start(), match.end()))
        _warn_name(token)

    # 「张三和李四」这类 2–3 字人名（已知成员上面已处理，这里只补警告）
    for match in re.finditer(
            r"[\u4e00-\u9fff]{2,3}(?:\s*[和、与及]\s*[\u4e00-\u9fff]{2,3})+", text):
        for token in re.split(r"\s*[和、与及]\s*", match.group(0)):
            if _is_stopword(token) or token in _SCHEDULE_WORDS:
                continue
            if any(word in token for word in _SCHEDULE_WORDS):
                continue                  # 「语阅读」「美术课」这类课程词误报
            _warn_name(token)
    return enrolled, warnings, spans


# ★ 2026-12-12：班名必须**像课程名**（含课程/班级类词，或本身就是常见课程名）。
#   否则「今天天气不错」→「气不错」、「帮我看看小棉下周的课」→「看看」
#   都会被当成班名造出一张假课卡（用户点了「就这样」就会写脏数据）。
_CLASS_WORD_RE = re.compile(
    r"课|班|培训|辅导|课程|兴趣|教程|实验|教研|研修|工作坊|俱乐部|社团|"
    r"钢琴|英语|数学|语文|美术|奥数|作文|书法|围棋|象棋|舞蹈|游泳|篮球|足球|"
    r"羽毛球|乒乓|跆拳|机器人|编程|乐高|声乐|合唱|乐器|物理|化学|生物|地理|历史|"
    r"国学|亲子|托育|早教|蒙氏"
)


def _looks_like_class_name(name):
    """像课程名吗？引号里用户自己写的名字一律算数（用户明确指定）。"""
    if not name:
        return False
    return bool(_CLASS_WORD_RE.search(name))


def _extract_name(text, spans):
    """引号内文字优先；否则从剥掉时段/成员后的残句里取第一个非噪声 token。"""
    quoted = _NAME_QUOTE_RE.search(text)
    if quoted:
        name = quoted.group(1).strip()
        if name:
            return name

    residual = text
    for start, end in sorted(set(spans), reverse=True):
        residual = residual[:start] + " " + residual[end:]
    residual = re.sub(r"^[和、与及和的在上课请帮我我要想\s]+", "", residual)
    for token in re.findall(r"[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9·]{1,19}", residual):
        if not _is_stopword(token):
            return token
    return None


def parse_rule(text, members):
    """纯规则 L0：解析不出班级名 → None（让上层降级，绝不瞎编）。

    命中槽位（含班级名）≥3 → confidence 0.9；2 → 0.7；1 → 0.5。
    """
    text = str(text or "").strip()
    if not text:
        return None

    enrolled, warnings, name_spans = _find_people(text, members)
    days, day_spans = _find_days(text)
    found_time = _find_time(text)
    time_spans = [(found_time[1], found_time[2])] if found_time else []
    found_duration = _find_duration(text)
    duration_spans = [(found_duration[1], found_duration[2])] if found_duration else []
    mode, total, plan_spans = _find_plan(text)

    name = _extract_name(text, name_spans + day_spans + time_spans
                         + duration_spans + plan_spans)
    if not name:
        return None
    # ★ 2026-12-12：残句里随便一个词不算班名（避免「看看」「气不错」造出假课卡）
    #   但**用户自己用引号指定的班名一律算数**（「「速算」每周二上午十点」不该被拦）。
    if not _NAME_QUOTE_RE.search(text) and not _looks_like_class_name(name):
        return None
    # ★ 必须有课次线索（星期/时间/时长）才允许规则层出草案：
    #   否则只会得到一张「只有名字、没有时间」的空壳卡。
    if not (days or found_time or found_duration):
        return None

    hits = sum((
        1 if name else 0,
        1 if days else 0,
        1 if found_time else 0,
        1 if found_duration else 0,
        1 if enrolled else 0,
        1 if (mode == "unlimited" or total is not None) else 0,
    ))
    confidence = 0.9 if hits >= 3 else (0.7 if hits == 2 else (0.5 if hits == 1 else 0.0))

    draft = empty_draft()
    draft["name"] = name
    draft["mode"] = mode
    draft["total_sessions"] = total
    draft["enrolledIds"] = list(enrolled)
    draft["source"] = "rule"
    draft["confidence"] = confidence
    draft["warnings"] = warnings
    if days or found_time or found_duration:
        draft["slots"] = [{
            "days": days,
            "time": found_time[0] if found_time else "16:00",
            "duration": found_duration[0] if found_duration else 90,
            "defaultAttendeeIds": list(enrolled),
        }]
    return draft


# ── L1 模型调用（带 1.5s 硬超时，任何异常吞掉）────────────
def _llm_config():
    """每次调用时读 env（与 config.py 一致，便于测试 monkeypatch）。"""
    return (
        str(os.environ.get("COTTON_LLM_URL") or "").strip(),
        str(os.environ.get("COTTON_LLM_MODEL") or "").strip(),
        str(os.environ.get("COTTON_LLM_KEY") or "").strip(),
    )


def _coerce_slots(raw_slots):
    """把模型给的 slots 收敛成 DRAFT 形状；非法项丢弃（不抛异常）。"""
    out = []
    for raw in raw_slots or []:
        if not isinstance(raw, dict):
            continue
        days = []
        for day in raw.get("days") or []:
            try:
                index = int(day)
            except (TypeError, ValueError):
                continue
            if 0 <= index <= 6 and index not in days:
                days.append(index)
        if not days:
            continue
        slot_time = str(raw.get("time") or "16:00").strip()
        if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", slot_time):
            slot_time = "16:00"
        try:
            duration = int(raw.get("duration") or 90)
        except (TypeError, ValueError):
            duration = 90
        if not (0 < duration <= 1440):
            duration = 90
        attendees = raw.get("defaultAttendeeIds")
        if attendees is None:
            attendees = raw.get("default_attendee_ids")
        out.append({
            "days": sorted(days),
            "time": slot_time,
            "duration": duration,
            "defaultAttendeeIds": [str(x) for x in (attendees or []) if x is not None],
        })
    return out


def _parse_llm_content(content):
    """从模型 content 解析草案；缺关键字段 / 坏 JSON → None。"""
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict))
    if isinstance(content, dict):
        raw = content                     # 有的兼容端点直接回对象
    else:
        content = str(content or "").strip()
        if content.startswith("```"):
            content = re.sub(r"^```(?:json)?\s*", "", content)
            content = re.sub(r"\s*```$", "", content)
        try:
            raw = json.loads(content)
        except Exception:
            return None                  # 坏 JSON → 视为无建议（重构后兜底内移到这里）
    if not isinstance(raw, dict):
        return None
    if not str(raw.get("name") or "").strip():
        return None
    if "enrolledIds" not in raw or "slots" not in raw:
        return None                      # 字段缺失 → 视为无建议

    draft = empty_draft()
    draft["name"] = str(raw.get("name")).strip()
    draft["institution"] = str(raw.get("institution") or "").strip()
    mode = str(raw.get("mode") or "sessions").strip().lower()
    draft["mode"] = mode if mode in ("sessions", "unlimited") else "sessions"
    if draft["mode"] == "unlimited":
        draft["total_sessions"] = None
    else:
        total = raw.get("total_sessions")
        try:
            draft["total_sessions"] = int(total) if total is not None else None
        except (TypeError, ValueError):
            draft["total_sessions"] = None
    price = raw.get("price_cny")
    try:
        draft["price_cny"] = float(price) if price is not None else None
    except (TypeError, ValueError):
        draft["price_cny"] = None
    draft["enrolledIds"] = [str(x) for x in (raw.get("enrolledIds") or [])
                            if x is not None]
    draft["slots"] = _coerce_slots(raw.get("slots"))
    try:
        confidence = float(raw.get("confidence") if raw.get("confidence") is not None else 0.7)
    except (TypeError, ValueError):
        confidence = 0.7
    draft["confidence"] = max(0.0, min(1.0, confidence))
    draft["source"] = "llm"              # 不信模型的 source 字段
    draft["warnings"] = [str(w) for w in (raw.get("warnings") or []) if w]
    return draft


# ════════════════════════════════════════════════════════════════
# §14B 图片第一步：纯文字 OCR（照搬健康文档/饮食 App 的 OCR 提示词口径）
#   · 只读看到的文字，不推断、不补充、不纠正错别字
#   · 看不清用 □，按排版顺序，数字单位原样
#   · 不判断这是什么、不填任何业务字段
# ════════════════════════════════════════════════════════════════
OCR_TEXT_PROMPT = (
    "你是【课表文字识别器】。请把这张照片上【所有可见的文字】原样读出来。\n"
    "\n"
    "# 要求（严格遵守）\n"
    "- 【只读你看到的文字】，不要推断、不要补充、不要纠正错别字、不要翻译\n"
    "- 看不清的字用 □ 代替（不要猜）\n"
    "- 按照片上的排版顺序输出（从上到下、从左到右）\n"
    "- 保留数字和单位的原样（如「每周六 10:00」「90分钟」）\n"
    "- 【不要】把数字换算成其他单位\n"
    "- 【不要】判断这是不是课表、【不要】填任何业务字段、【不要】给建议\n"
    "- 没有可辨认文字时 text 返回空字符串\n"
    "\n"
    "返回严格 JSON（不要 markdown 围栏）：\n"
    '{"text": "全部文字，用 \\n 分行", "lines": ["第一行原文", "第二行原文"], '
    '"has_legible_text": true或false}\n'
)

# 判据（不是例子）：三类信号同时出现才判为课表，缺一即 fail-closed 为 read_text。
_CYCLE_RE = re.compile(r'每周|每星期|周[一二三四五六日天1-7]|星期[一二三四五六日天1-7]')
_TIME_RE = re.compile(
    r'\d{1,2}\s*[:：]\s*\d{2}'
    r'|[零一二三四五六七八九十百]{1,3}\s*[点时]'
    r'|(?:上午|下午|晚上|早上)\s*[零一二三四五六七八九十百\d]{1,3}'
)
_DURATION_RE = re.compile(
    r'\d+\s*(?:分钟|小时|课时|节)'
    r'|[零一二三四五六七八九十百]{1,3}\s*(?:分钟|小时|节课)'
)
_CLASS_RE = re.compile(r'课|班|培训|辅导|课程|兴趣|钢琴|英语|美术|奥数|篮球|舞蹈|书法|围棋|游泳')


def classify_ocr_intent(text):
    """L0 纯规则判意图，零 token。每类必须带判据，不给模型例子防穷举。"""
    t = str(text or '')
    has_class = bool(_CLASS_RE.search(t))
    has_cycle = bool(_CYCLE_RE.search(t))
    has_when = bool(_TIME_RE.search(t) or _DURATION_RE.search(t))
    if has_class and has_cycle and has_when:
        return {"intent": "create_class",
                "reason": "文字里同时有课程/班级、每周周期、时间或时长三类线索"}
    missing = []
    if not has_class:
        missing.append("课程/班级线索")
    if not has_cycle:
        missing.append("每周周期线索")
    if not has_when:
        missing.append("时间/时长线索")
    return {"intent": "read_text",
            "reason": "缺少" + "、".join(missing) + "，不足以判断为课表"}


def _llm_raw_content(messages):
    """底层模型调用：返回 (content, error)。

    error 是**可区分的失败原因**（供上层决定要不要告诉用户）：
      · "unconfigured" —— 没配模型（本地离线开发）
      · "unreachable"  —— 连不上/超时（家里的模型机器关机或网络断了）⇒ **要提示用户**
      · "bad_response" —— 模型回了非 200 / 坏 JSON
      · None            —— 成功
    """
    url, model, key = _llm_config()
    if not url or not model:
        return None, "unconfigured"
    endpoint = url if url.rstrip("/").endswith("/chat/completions") else url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "messages": messages,
        "response_format": {"type": "json_object"},
        "temperature": 0,
    }
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer %s" % key
    try:
        request = urllib.request.Request(
            endpoint, data=json.dumps(payload).encode("utf-8"),
            headers=headers, method="POST")
        response = urllib.request.urlopen(request, timeout=LLM_TIMEOUT)
        try:
            status = getattr(response, "status", None)
            if status is None:
                code = getattr(response, "getcode", None)
                status = code() if callable(code) else code
            if status is not None and int(status) != 200:
                return None, "bad_response"
            body = response.read()
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()
        if isinstance(body, bytes):
            body = body.decode("utf-8", "replace")
        outer = json.loads(body)
        try:
            return outer["choices"][0]["message"]["content"], None
        except (KeyError, IndexError, TypeError):
            if isinstance(outer, dict):
                return outer, None
            return None, "bad_response"
    except (urllib.error.URLError, OSError):
        # 连不上 / 超时 / DNS 失败 ⇒ 模型服务不可达（**要提示用户**）
        return None, "unreachable"
    except Exception:
        return None, "bad_response"


def ocr_image(image_b64):
    """照片 → 纯文字 OCR。失败 / 没模型 → {'text': '', 'lines': []}（静默）。"""
    if not image_b64:
        return {"text": "", "lines": []}
    content, error = _llm_raw_content([
        {"role": "system", "content": OCR_TEXT_PROMPT},
        {"role": "user", "content": [
            {"type": "image_url",
             "image_url": {"url": "data:image/jpeg;base64,%s" % image_b64}},
        ]},
    ])
    if error:
        return {"text": "", "lines": [], "error": error}
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict))
    raw = None
    if isinstance(content, dict):
        raw = content
    elif isinstance(content, str):
        try:
            raw = json.loads(content.strip())
        except Exception:
            raw = None
    if not isinstance(raw, dict):
        return {"text": "", "lines": [], "error": "bad_response"}
    text = str(raw.get("text") or "").strip()
    lines = [str(x) for x in (raw.get("lines") or []) if str(x).strip()]
    if not text and lines:
        text = "\n".join(lines)
    return {"text": text, "lines": lines}


def _fix_days_from_source(draft, source_text):
    """★ 星期坐标系纠偏：模型常按 JS 习惯给 0=周日 ⇒ 「每周六」被写成 days=[6]（=周日）。
    应用约定是 0=周一…6=周日（六=5）。**原文里的星期词才是权威** ⇒ 原文有明确星期时直接纠正。
    只在能确凿对上时改，并在 warnings 里记一笔（不静默改写）。"""
    if not isinstance(draft, dict):
        return draft
    days, spans = _find_days(str(source_text or ""))
    if not days:
        return draft
    slots = draft.get("slots") or []
    changed = False
    for slot in slots:
        if not isinstance(slot, dict):
            continue
        model_days = slot.get("days")
        if not isinstance(model_days, list) or not model_days:
            continue
        if sorted(int(d) for d in model_days if isinstance(d, int)) == days:
            continue
        slot["days"] = list(days)
        changed = True
    if changed:
        warnings = draft.get("warnings")
        if not isinstance(warnings, list):
            warnings = []
        warnings.append("星期按原文校正为 %s" % ("、".join(
            ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][d] for d in days)))
        draft["warnings"] = warnings
    return draft


def _normalize_history(raw, max_turns=8, max_chars=2000):
    """§19 有限记忆：只收文字、最终严格 user/assistant 交替、总量封顶。"""
    out = []
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "")
        if role not in ("user", "assistant"):
            continue
        text = str(item.get("text") or "")[:500].strip()
        if not text:
            continue
        if out and out[-1]["role"] == role:
            out[-1]["text"] += "\n" + text
        else:
            out.append({"role": role, "text": text})
    out = out[-max_turns * 2:]
    total = 0
    kept = []
    for item in reversed(out):
        if total + len(item["text"]) > max_chars:
            break
        total += len(item["text"])
        kept.append(item)
    return list(reversed(kept))


def call_llm_envelope(text, members, family_id=None, history=None):
    """★ §15/§17：LLM 优先 —— 一次调用拿回**规定格式的信封**。

    · family_id 给了 ⇒ 把**家庭真实上下文**（今天几点/谁/今天几节课/还剩多少/待缴）
      拼进提示词 ⇒ AI 不用编就能答。
    · history 给了 ⇒ 工具结果回喂（助手问过什么、工具查到了什么）。
    返回 envelope（含 action）；失败时 action=error + error 字段。"""
    url, model, key = _llm_config()
    if not url or not model:
        return {"action": "error", "error": "unconfigured", "reply": "",
                "draft": _empty_envelope_draft()}

    by_name = {}
    for member in members or []:
        if not isinstance(member, dict):
            continue
        name = str(member.get("name") or "").strip()
        mid = str(member.get("id") or "").strip()
        if name and mid:
            by_name[mid] = name
    roster = "; ".join("%s=%s" % (mid, name) for mid, name in by_name.items())
    if roster:
        roster = ("\n\n# 当前家庭真实成员（id=名字）：" + roster
                  + "。enrolledIds / defaultAttendeeIds 只能使用这些 id。")
    else:
        roster = "\n\n# 当前家庭没有已知成员，enrolledIds 必须是空数组。"

    system = AGENT_SYSTEM_PROMPT + roster
    # 工具清单 + 家庭上下文（真实数据）
    manifest = agent_context.tool_manifest()
    if manifest:
        system += "\n".join("- %s：%s" % (t["name"], t["description"]) for t in manifest)
    if family_id:
        try:
            mem_text = memory.as_prompt(family_id)
        except Exception:
            mem_text = ""
        if mem_text:
            system += ("\n\n# 这个家庭长期记忆（用户自己要求记住的）\n" + mem_text
                       + "\n（记忆**可能过时**，具体安排仍以工具查到的为准）")
    if family_id:
        try:
            ctx_text = agent_context.build_context(family_id, members)
        except Exception:
            ctx_text = ""
        if ctx_text:
            system += "\n\n# 这个家庭的真实情况（据此回答，不要编）\n" + ctx_text

    # 把"最近对话"显式写进系统提示词：解决「它 / 那个 / 刚才」的指代
    if history:
        recent = "\n".join(
            ("用户" if h.get("role") == "user" else "你") + "：" + str(h.get("text") or "")[:160]
            for h in history[-6:] if isinstance(h, dict) and h.get("text"))
        if recent:
            system += ("\n\n# 最近对话（理解「它/那个/刚才/改成…」时**优先指这里**，"
                       "不要默认查今天）\n" + recent)

    messages = [{"role": "system", "content": system}]
    for h in (history or []):
        messages.append(h)
    messages.append({"role": "user", "content": str(text or "").strip() or "（用户没有说话）"})

    content, error = _llm_raw_content(messages)
    if error:
        return {"action": "error", "error": error, "reply": "",
                "draft": _empty_envelope_draft()}
    envelope = _parse_llm_envelope(content)
    if envelope is None:
        return {"action": "error", "error": "bad_response", "reply": "",
                "draft": _empty_envelope_draft()}
    return envelope


def call_llm(text, members, image_b64=None):
    """建课草案（**只用文字**，图像先经 ocr_image 转成文字）。
    模型未配 → None（不发网络）；调用失败 → None（不抛异常）。"""
    url, model, key = _llm_config()
    if not url or not model:
        return None

    by_name = {}
    for member in members or []:
        if not isinstance(member, dict):
            continue
        name = str(member.get("name") or "").strip()
        mid = str(member.get("id") or "").strip()
        if name and mid:
            by_name[mid] = name
    roster = "; ".join("%s=%s" % (mid, name) for mid, name in by_name.items())
    if roster:
        roster = "当前家庭真实成员（id=名字）：" + roster + "。enrolledIds / defaultAttendeeIds 只能使用这些 id，严禁编造；按名字匹配不到就留空并在 warnings 说明。"
    else:
        roster = "当前家庭没有已知成员，enrolledIds 必须是空数组。"

    system = (
        "你是班级建课助手。只输出一个 JSON 对象，不要解释文字、不要 markdown 代码块。"
        "字段：name(字符串), institution(字符串), mode(sessions 或 unlimited), "
        "total_sessions(整数或 null), price_cny(数字或 null), "
        "enrolledIds(字符串数组), slots(数组，元素含 days(整数数组，★坐标系 0=周一、1=周二、"
        "2=周三、3=周四、4=周五、5=周六、6=周日；不要用 0=周日的 JS 习惯), "
        "time(HH:MM 字符串), duration(整数分钟), defaultAttendeeIds(字符串数组)), "
        "confidence(0 到 1 的数字), source(固定 llm), warnings(字符串数组)。"
        + roster
    )
    user_text = str(text or "").strip() or "（没有文字描述）"
    content, _err = _llm_raw_content([
        {"role": "system", "content": system},
        {"role": "user", "content": user_text},
    ])
    draft = _parse_llm_content(content)
    if draft is None:
        return None
    draft = _fix_days_from_source(draft, text)
    return sanitize_draft(draft, members)


# ════════════════════════════════════════════════════════════════
# §15 LLM 优先（AI 智能体）：LLM 是唯一语义裁判，代码只校验与执行
#   · LLM 输出**规定格式的信封**：{action, reply, ...建课字段}
#   · action=create_class ⇒ 出草案卡（仍不落库）；action=reply ⇒ 直接显示它的话
#   · 规则层**降级为兜底**：只在 LLM 不可用时用
# ════════════════════════════════════════════════════════════════

# ★ 模型服务不可达时给用户的话（别让他以为是自己没说清）
UNREACHABLE_MSG = (
    "我暂时连不上模型服务（家里的那台模型机器可能关机或断网了），"
    "所以这条还没处理。你稍后再发一次试试。"
)

AGENT_SYSTEM_PROMPT = (
    "你是「棉花·辅导班管理」App 里的 AI 助手（叫棉棉），是这个家庭的**记账管家 + 陪聊**。\n"
    "用户会用文字、语音或照片跟你说话，你要判断他想做什么，"
    "**只输出一个 JSON 对象**，不要解释文字、不要 markdown 代码块、不要反问用户。\n"
    "\n"
    "# 输出格式（严格）\n"
    "{\n"
    '  "action": "create_class" | "reply",\n'
    '  "reply": "给用户看的一句话（action=reply 时必填；action=create_class 时可为空字符串）",\n'
    '  "name": "课程名",\n'
    '  "institution": "机构/老师（没有就空字符串）",\n'
    '  "mode": "sessions" | "unlimited",\n'
    '  "total_sessions": 整数或 null,\n'
    '  "price_cny": 数字或 null,\n'
    '  "enrolledIds": ["成员 id"],\n'
    '  "slots": [{"days": [0], "time": "HH:MM", "duration": 90, "defaultAttendeeIds": []}],\n'
    '  "confidence": 0 到 1 的数字,\n'
    '  "warnings": ["需要告诉用户的提醒"]\n'
    "}\n"
    "\n"
    "# 什么时候用哪个 action\n"
    "- 用户要**登记/新建一门课**（能说出课程名 + 什么时候上）⇒ action=create_class\n"
    "- **其它一切**（闲聊、问今天有什么课、只说了班名没说时间、照片里不是课表、"
    "问打卡/缴费/进度等）⇒ action=reply，并在 reply 里**直接回话**\n"
    "- **拿不准就选 action=reply**：宁可回话，也不要瞎编一张课卡\n"
    "- **陪聊也可以**：讲笑话、聊家常、说今天几号今天星期几、问今天要做什么，"
    "都直接回话（action=reply），别板着脸说做不到\n"
    "- 需要查家里的真实数据（课表 / 班级 / 缴费）⇒ 用下面的工具，"
    "**不要凭空编数据**；工具查不到就照实说查不到\n"
    "- **问「过去/以后有什么课」「上周/前天/上个月」「最近有什么安排」⇒ 必须调 list_schedule**，"
    "并把时间范围放进 scope（昨天/前天/上周/上周/上月/过去一周/最近N天/具体日期）。"
    "**时间范围不在你脑子里 ⇒ 先查再答**，别猜、也别拿『不知道』草草收尾\n"
    "- **天气/新闻要真去查**：用 get_weather / get_news 工具拿真实结果再回答，"
    "**绝对不许凭印象编天气和新闻**（工具查不到就说暂时查不到）\n"
    "\n"
    "# 字段口径\n"
    "- days：**0=周一、1=周二、2=周三、3=周四、4=周五、5=周六、6=周日**"
    "（不要用 0=周日的 JS 习惯）\n"
    "- time 用 24 小时制 HH:MM；duration 是分钟数\n"
    "- enrolledIds / defaultAttendeeIds **只能用下面给到的成员 id**，"
    "严禁编造；按名字对不上就留空并写进 warnings\n"
    "- 没提到的字段用 null / 空数组 / 空字符串，**不要编**\n"
    "- reply 用一句家常中文，短的像说话，别像客服模板\n"
    "- **绝对不许编**：没查到的、不确定的、上下文里没有的，就直说"
    "「我不知道」「我没查到」「这个我还不会」。**瞎编比说不知道糟糕得多**"
    "—— 这是硬要求，不是建议\n"
    "\n"
    "# 需要工具时（查真实数据 / 执行操作）\n"
    "输出：{\"action\":\"tool\", \"tool\":\"工具名\", \"args\":{...}}\n"
    "可用工具：\n"
    "# 长期记忆（§19.3）\n"
    "- 用户明说「记住…」「以后都…」「别忘了…」⇒ 输出 "
    "{\"action\":\"remember\", \"args\":{\"fact\":\"要记住的一句话\"}}\n"
    "- 用户说「忘掉…」⇒ 输出 {\"action\":\"forget\", \"args\":{\"keyword\":\"关键词\"}}\n"
    "- 记忆只存**稳定事实**（名字、偏好、常问的班）；"
    "**不要**把课表/打卡/余额这类实时数据写进记忆（那些要用工具查）\n"
    "- **绝不记**密码、验证码、身份证、银行卡、健康/病历内容\n"
    "# 写操作（会改家里的数据）\n"
    "- checkin：给课次打卡（绿档，直接执行）args: {session_id: 课次id, member_id?: 成员id}\n"
    "- update_class：改班级（黄档，先预览再确认）args: {class_id, 字段名: 新值}\n"
    "- archive_class：归档班级（红档，明确确认，历史保留）args: {class_id}\n"
    "- **写操作必须能识别出是谁在做**：如果提示词里说「现在没有验过 PIN」，"
    "就先输出 {\"action\":\"need_pin\", \"pending\":\"你想做的操作\"}，"
    "让用户输完 PIN 再发一次 —— **不要假装已经做了**\n"
)


def _extract_json_object(text):
    """从可能带散文/围栏的文本里**抢救**出第一个 JSON 对象（逐条抢救，不整份作废）。"""
    s = str(text or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    if not s:
        return None
    try:
        obj = json.loads(s)
        return obj if isinstance(obj, dict) else None
    except Exception:
        pass
    # 带散文：截取第一个 '{' 到与之匹配的 '}'
    start = s.find("{")
    while start != -1:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(s)):
            ch = s[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(s[start:i + 1])
                        if isinstance(obj, dict):
                            return obj
                    except Exception:
                        break
        start = s.find("{", start + 1)
    return None


def _coerce_slots_lenient(raw_slots):
    """slots 结构宽松解析：days/day、time/start、duration/minutes 都认；坏项跳过不整份作废。"""
    out = []
    for raw in raw_slots or []:
        if not isinstance(raw, dict):
            continue
        days = raw.get("days")
        if days is None:
            days = raw.get("day")
        if isinstance(days, (int, float)):
            days = [int(days)]
        elif isinstance(days, str):
            days = [int(x) for x in re.findall(r"\d", days)]
        elif isinstance(days, list):
            days = [int(x) for x in days if isinstance(x, (int, float))]
        else:
            days = []
        days = sorted({d for d in days if 0 <= d <= 6})
        time_val = raw.get("time") or raw.get("start") or raw.get("start_time") or ""
        time_val = str(time_val).strip()
        m = re.match(r"^(\d{1,2})\s*[:：]\s*(\d{2})", time_val)
        time_val = ("%02d:%s" % (int(m.group(1)), m.group(2))) if m else ""
        duration = raw.get("duration")
        if duration is None:
            duration = raw.get("minutes")
        try:
            duration = int(duration) if duration is not None else None
        except (TypeError, ValueError):
            duration = None
        att = raw.get("defaultAttendeeIds")
        if not isinstance(att, list):
            att = raw.get("attendee_ids") if isinstance(raw.get("attendee_ids"), list) else []
        slot = {
            "days": days,
            "time": time_val,
            "duration": duration,
            "defaultAttendeeIds": [str(x) for x in att if x is not None],
        }
        # 一条课次至少要有一点可用信息，否则是坏项 ⇒ 丢掉（不整份作废）
        if not (days or time_val or duration):
            continue
        out.append(slot)
    return out


def _empty_envelope_draft():
    """信封里的空 draft（失败时用；字段与正常路径一致）。"""
    return {"name": "", "institution": "", "mode": "sessions",
            "total_sessions": None, "price_cny": None, "enrolledIds": [],
            "slots": [], "confidence": None, "warnings": []}


def _parse_llm_envelope(content):
    """把 LLM 的 content 解析成信封；坏 JSON → 抢救 → 仍不行返回 None。"""
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict))
    raw = None
    if isinstance(content, dict):
        raw = content
    else:
        raw = _extract_json_object(content)
    if not isinstance(raw, dict):
        return None

    action = str(raw.get("action") or "").strip().lower()
    reply = str(raw.get("reply") or raw.get("message") or raw.get("text") or "").strip()

    # 两种形状都吃：① 信封 {"action","reply","draft":{...}} ② 平铺草案 {"name","slots",...}
    src = raw.get("draft")
    if not isinstance(src, dict):
        src = raw

    name = str(src.get("name") or "").strip()
    slots = _coerce_slots_lenient(src.get("slots"))
    enrolled = src.get("enrolledIds")
    if not isinstance(enrolled, list):
        enrolled = src.get("enrolled_ids") if isinstance(src.get("enrolled_ids"), list) else []

    tool = str(raw.get("tool") or "").strip()
    args = raw.get("args")
    if not isinstance(args, dict):
        args = {}
    if action not in ("create_class", "reply", "tool", "need_pin",
                      "remember", "forget"):
        # 说了要用工具但没写 action ⇒ 当工具调用处理
        if tool:
            action = "tool"
        else:
            # 没给 action 就按证据推断：有名字 + 有课次才算建课，其余一律当回话
            action = "create_class" if (name and slots) else "reply"
    if action == "reply" and not reply:
        reply = "我没太明白你这句话，可以说：钢琴课每周六上午十点，90分钟。"
    if action == "create_class" and not name:
        # 说要建课却没给名字 → 当回话，别造卡
        action = "reply"
        reply = reply or "你要登记哪门课？说一句「课程名 + 每周几 + 几点」就行。"

    envelope = {
        "action": action,
        "reply": reply,
        "tool": tool,
        "args": args,
        "draft": {
            "name": name,
            "institution": str(src.get("institution") or "").strip(),
            "mode": str(src.get("mode") or "sessions").strip().lower(),
            "total_sessions": src.get("total_sessions"),
            "price_cny": src.get("price_cny"),
            "enrolledIds": [str(x) for x in enrolled if x is not None],
            "slots": slots,
            "confidence": src.get("confidence"),
            "warnings": [str(w) for w in (src.get("warnings") or []) if w],
        },
    }
    return envelope


# 事实性回话护栏（用户红线：**不知道就不能编**）
# 代码**不写死回答**（那会变成制式回复、把 AI 变笨）；只守流程：
# 发现"事实性回话却没有任何工具/上下文凭据" ⇒ **打回给模型重写**，
# 让它用家常话老实说不知道、并给一个可行的下一步 —— 话术始终是 LLM 自己的。
_FACT_Q = re.compile(
    r"(打卡|有没有|几节|几点|什么时候|哪天|多少|还剩|报了|上没上|哪门|哪个班)")


def _reply_has_unbacked_fact(reply_text, tool_results, context_text):
    """只判"有没有凭据"，不替模型写回答。"""
    text = str(reply_text or "").strip()
    if not text or not _FACT_Q.search(text):
        return False
    evidence = "\n".join([str(context_text or "")] +
                         [str(x or "") for x in (tool_results or [])])
    if not evidence.strip():
        return True
    # 回话里出现证据里没有的时刻或星期 ⇒ 视为无据
    bad_time = [t for t in re.findall(r"\d{1,2}[:：]\d{2}", text)
                if t.replace("：", ":") not in evidence.replace("：", ":")]
    bad_week = [w for w in re.findall(r"周[一二三四五六日天]", text) if w not in evidence]
    return bool(bad_time or bad_week)


# "已完成"声明只能来自工具返回值（115 §5 / Hermes）
_WRITE_CLAIM = re.compile(r"已(经)?(帮你|为你|给您|在)?(改|建|打卡|执行|完成|安排|记下|设置了|加好了)")
_REASK_WRITE = (
    "你上一条说『已经做了某事』，但你这一轮**没有调用任何工具、也没有执行结果**——"
    "那是你在谎称完成。\n"
    "请重写：老实说这件事还没执行，并给用户一个**能真正完成它的下一步**"
    "（比如让他确认、或要 PIN、或让他去相应页面操作）。"
    "不许再说已经做了。只输出 {\"action\":\"reply\", \"reply\":\"...\"}。"
)

_REASK_MEMORY = (
    "用户想让你记住一条内容，但你**不能记**：%s\n"
    "请用你自己的家常话告诉他为什么不能记，并给个可行的替代"
    "（比如换个说法、或这条不用记、你查一下就行）。"
    "只输出 {\"action\":\"reply\", \"reply\":\"...\"}。"
)

_REASK_PROMPT = (
    "你上一条回答里说了具体事实，但工具并**没有查到这些数据**——那是你在编。\n"
    "请重写：用你自己的家常话老实告诉用户「这个我没查到/我不知道」，"
    "再给一个**能真正解决问题的下一步**（比如让用户说清是哪一天、"
    "或让他去日历/课表看一眼、或让你换个工具再查）。\n"
    "**不许再编任何时间、班名、打卡状态**。只输出 {\"action\":\"reply\", \"reply\":\"...\"}。"
)


def _reply_claims_write_without_execution(reply_text, executed):
    """写了"已完成"但本轮没有任何工具执行结果 ⇒ 谎称完成。"""
    if executed:
        return False
    return bool(_WRITE_CLAIM.search(str(reply_text or "")))


def reply_draft(reply_text, ocr_text="", ocr_lines=None, reason="", **extra):
    """「回话型」草案：前端显示成一句话，**不出卡、不写库**。
    extra 可带 action / pending / pending_args / tier 等（PIN 闸门与确认分档用）。"""
    draft = empty_draft()
    draft["source"] = "llm"
    draft["action"] = "reply"
    draft["reply"] = str(reply_text or "")
    draft["name"] = ""
    draft["slots"] = []
    draft["warnings"] = []
    if ocr_text:
        draft["ocrText"] = ocr_text
        draft["ocrLines"] = list(ocr_lines or [])
    if reason:
        draft["reason"] = reason
    draft.update(extra)
    return draft


# ── 编排：规则优先 → 模型 → degraded ──────────────────────
def build_draft(body, members, family_id=None, principal=None):
    """★ §15 LLM 优先编排：

    照片 ⇒ ① 视觉 LLM 纯 OCR（只读文字，不判断）→ ② 文字进入同一个 LLM 判断
    文字/语音转写 ⇒ 直接进 LLM 判断
    LLM 返回 action=create_class ⇒ 出草案卡（**仍不落库**，用户点「就这样」才写）
    LLM 返回 action=reply ⇒ 直接显示它的话（**不出卡、不写库**）
    LLM 不可用 ⇒ 才回退规则层（有把握才出卡），再不行才 degraded
    """
    body = body if isinstance(body, dict) else {}
    text = body.get("text")
    if text is None:
        text = body.get("input")
    text = str(text or "").strip()
    image_b64 = body.get("image_base64") or body.get("image_b64") or body.get("photo")
    image_b64 = str(image_b64) if image_b64 else None

    ocr_text = ""
    ocr_lines = []
    _llm_url, _llm_model, _ = _llm_config()
    has_llm = bool(_llm_url and _llm_model)

    if image_b64:
        if not has_llm:
            return degraded_draft()
        ocr = ocr_image(image_b64)
        ocr_error = str(ocr.get("error") or "")
        if ocr_error == "unreachable":
            # ★ 模型服务连不上 ⇒ 明确告诉用户（别让他以为是自己没说清）
            return reply_draft(UNREACHABLE_MSG,
                               reason="模型服务不可达")
        ocr_text = str(ocr.get("text") or "").strip()
        ocr_lines = [str(x) for x in (ocr.get("lines") or []) if str(x).strip()]
        if not ocr_text:
            # 读不到字 ⇒ **不建课**（fail-closed），直说
            return reply_draft("照片上没读到可辨认的文字，我没有建课。",
                               reason="照片上没有读到可辨认的文字")
        prompt_text = "照片上的文字（OCR 原文）：\n" + ocr_text
        if text:
            prompt_text += "\n用户补充：" + text
    else:
        prompt_text = text

    # ★ §17 工具回路：模型要查数据 ⇒ 执行只读工具 ⇒ 结果回喂 ⇒ 让它最终答复
    history = []
    tool_results = []
    chat_history = _normalize_history(body.get("history"))
    envelope = None
    for _round in range(3):
        envelope = call_llm_envelope(prompt_text, members,
                                     family_id=family_id,
                                     history=chat_history + history)
        if not isinstance(envelope, dict):
            break
        # ★ remember/forget 是 **action**（实测模型放这里），不是 tool ⇒ 也要进回路处理
        if envelope.get("action") not in ("tool", "remember", "forget"):
            break
        tool_name = str(envelope.get("tool") or "")
        tool_args = envelope.get("args") or {}
        # ★ §19.3 长期记忆：模型可能把 remember/forget 放在 action 或 tool 字段
        #   （实测它放 action）⇒ 两个都认
        mem_action = str(envelope.get("action") or "")
        if mem_action in ("remember", "forget") or tool_name in ("remember", "forget"):
            tool_name = mem_action if mem_action in ("remember", "forget") else tool_name
            if not principal:
                return reply_draft("要记住这件事得先确认是你 —— 请先输 PIN，再发一次。",
                                   action="need_pin", pending=tool_name,
                                   pending_args=tool_args)
            try:
                if tool_name == "remember":
                    fact = memory.check_text(tool_args.get("fact"))
                    dup = any(i["text"] == fact
                              for i in memory.list_facts(family_id))
                    if dup:
                        return reply_draft("这条已经记着了。", action="done",
                                           tier="green", pending=tool_name)
                    return reply_draft("要记的是：%s —— 确认就存下来。" % fact,
                                       action="confirm", tier="yellow",
                                       pending=tool_name, pending_args=tool_args)
                kw = str(tool_args.get("keyword") or "").strip()
                if not kw:
                    return reply_draft("要说忘掉哪一条。", action="reply")
                return reply_draft("要忘掉跟「%s」有关的记忆 —— 确认就删。" % kw,
                                   action="confirm", tier="yellow",
                                   pending=tool_name, pending_args=tool_args)
            except memory.MemoryError as err:
                # 校验不通过 ⇒ **回喂模型自己解释**（话术不写死）
                note = _REASK_MEMORY % err.message
                re_envelope = call_llm_envelope(
                    note, members, family_id=family_id,
                    history=[{"role": "user", "content": note}])
                if isinstance(re_envelope, dict) and re_envelope.get("action") == "reply":
                    return reply_draft(str(re_envelope.get("reply") or "").strip())
                return reply_draft(err.message)
        write_spec = agent_context.write_tool(tool_name)
        if write_spec:
            # ★ 写操作：**没有 Principal 就先要 PIN**（用户拍板），绝不代执行
            if not principal:
                return reply_draft("这个操作要先确认是你本人 —— 请先输 PIN，再发一次。",
                                   action="need_pin", pending=tool_name,
                                   pending_args=tool_args)
            tier = write_spec["tier"]
            if tier in ("yellow", "red"):
                ok, result = agent_context.run_write_tool(
                    tool_name, tool_args, family_id, principal)
                return reply_draft(
                    "先给你看清楚：%s。确认无误就回复「确认执行」。" % result
                    if ok else result,
                    action="confirm", tier=tier, pending=tool_name,
                    pending_args=tool_args)
            ok, result = agent_context.run_write_tool(
                tool_name, tool_args, family_id, principal)
            return reply_draft(result, action="done", tier="green",
                               pending=tool_name)
        ok, result = agent_context.run_tool(tool_name, tool_args, family_id, members)
        if ok:
            tool_results.append(result)
        history = [{"role": "assistant",
                    "content": json.dumps({"action": "tool",
                                           "tool": tool_name,
                                           "args": tool_args},
                                          ensure_ascii=False)},
                   {"role": "user",
                    "content": "工具结果：\n%s" % (result if ok else "查不到：" + result)}]
        if not ok:
            break
    llm_error = str((envelope or {}).get("error") or "")

    if envelope is None or envelope.get("action") == "error":
        if llm_error == "unreachable":
            # ★ 模型服务不可达（家里的机器关机/网络断）⇒ **明确提示用户**
            return reply_draft(UNREACHABLE_MSG, reason="模型服务不可达")
        # 其余（没配模型 / 模型回了坏内容）⇒ 回退规则层（有把握才出卡）
        rule = parse_rule(prompt_text, members)
        if rule and rule.get("confidence", 0) >= 0.8:
            return rule
        return degraded_draft()

    if envelope.get("action") == "create_class" and not str(
            (envelope.get("draft") or {}).get("name") or "").strip():
        # 说要建课却没给名字 ⇒ 不造卡，当回话（解析层已降级，这里再兜一层）
        envelope = dict(envelope)
        envelope["action"] = "reply"
        envelope["reply"] = str(envelope.get("reply") or "").strip() or \
            "你要登记哪门课？说一句「课程名 + 每周几 + 几点」就行。"

    if envelope.get("action") == "reply":
        reply = str(envelope.get("reply") or "").strip()
        # ★ 事实性回话必须有据；没有依据的具体说法一律改"不知道"
        ctx_text = ""
        if family_id:
            try:
                ctx_text = agent_context.build_context(family_id, members)
            except Exception:
                ctx_text = ""
        executed = bool(tool_results) or str((envelope or {}).get("action")) in ("done", "confirm")
        # 会话记忆也是合法依据（"它几点"要能从上文答），一并进证据集
        history_evidence = [str(h.get("text") or "") for h in chat_history
                            if isinstance(h, dict) and h.get("text")]
        bad_fact = _reply_has_unbacked_fact(
            reply, tool_results + history_evidence, ctx_text)
        bad_write = _reply_claims_write_without_execution(reply, executed)
        if bad_fact or bad_write:
            # 打回重写：让模型自己说"没查到/还没执行"并给下一步（话术不写死）
            reask = _REASK_WRITE if bad_write else _REASK_PROMPT
            for _retry in range(2):
                re_envelope = call_llm_envelope(
                    reask, members, family_id=family_id,
                    history=[
                        {"role": "assistant", "content": reply},
                        {"role": "user", "content": reask},
                    ])
                if isinstance(re_envelope, dict) and re_envelope.get("action") == "reply":
                    candidate = str(re_envelope.get("reply") or "").strip()
                    if candidate and not _reply_has_unbacked_fact(
                            candidate, tool_results + history_evidence, ctx_text) and not \
                            _reply_claims_write_without_execution(candidate, executed):
                        reply = candidate
                        break
        head = ""
        if ocr_text:
            head = "我先读一下照片上的文字：\n" + ocr_text + "\n"
        return reply_draft(head + reply, ocr_text=ocr_text, ocr_lines=ocr_lines)

    # action=create_class ⇒ 走既有 sanitize（成员 id 属实、字段合法）
    raw = envelope.get("draft") or {}
    draft = empty_draft()
    draft["name"] = str(raw.get("name") or "").strip()
    draft["institution"] = str(raw.get("institution") or "").strip()
    mode = str(raw.get("mode") or "sessions").strip().lower()
    draft["mode"] = mode if mode in ("sessions", "unlimited") else "sessions"
    try:
        total = raw.get("total_sessions")
        draft["total_sessions"] = int(total) if total is not None else None
    except (TypeError, ValueError):
        draft["total_sessions"] = None
    try:
        price = raw.get("price_cny")
        draft["price_cny"] = float(price) if price is not None else None
    except (TypeError, ValueError):
        draft["price_cny"] = None
    draft["enrolledIds"] = [str(x) for x in (raw.get("enrolledIds") or []) if x is not None]
    draft["slots"] = _coerce_slots(raw.get("slots"))
    try:
        conf = float(raw.get("confidence")) if raw.get("confidence") is not None else 0.8
    except (TypeError, ValueError):
        conf = 0.8
    draft["confidence"] = max(0.0, min(1.0, conf))
    draft["source"] = "llm"
    draft["warnings"] = [str(w) for w in (raw.get("warnings") or []) if w]
    draft = sanitize_draft(draft, members)
    draft["action"] = "create_class"
    if ocr_text:
        draft["ocrText"] = ocr_text
        draft["ocrLines"] = ocr_lines
    return draft


# ── U3：界面偏好 patch（L0 纯规则，零 token / 零网络）──────────
# 设计依据：P4-A 任务书 §U3。这里**只做编排**：把自然语言映射到
# ui_prefs.ALLOWED 里已有的维度值；解析不出返回 {}（不瞎猜），绝不生成
# 代码 / 自由 HTML / 新组件，也绝不碰字号、命中区、对比度、缩放等硬底线。

# 语境词：视图类偏好必须有对应页面语境，避免「按周上课」之类误伤。
_UI_CTX = {
    "calendar": re.compile(r"日历|月历|课表|日程"),
    "home": re.compile(r"首页|主页|主界面|一打开|打开后先"),
    "class_detail": re.compile(r"班级详情|班级页|班级信息"),
}

# (语境名或 None, 命中正则, 白名单键, 白名单值)
# 顺序即优先级：同一键先命中者胜出，避免一句话里自相矛盾时瞎猜。
_UI_PATCH_RULES = (
    ("calendar", re.compile(r"按周|周视图|周显示|切周|用周"), "calendar_view", "week"),
    ("calendar", re.compile(r"按月|月视图|整月|切月|用月"), "calendar_view", "month"),
    ("calendar", re.compile(r"按列表|列表视图|日程视图|清单视图|agenda|按日看", re.I),
     "calendar_view", "agenda"),
    ("home", re.compile(r"积分|奖励|金币|星星"), "home_focus", "rewards"),
    ("home", re.compile(r"提醒|待办|待处理|倒数"), "home_focus", "reminders"),
    ("home", re.compile(r"今天|今日|当日"), "home_focus", "today"),
    (None, re.compile(r"话少|少说|简洁|简略|精简|简短|别啰嗦|少点说明"),
     "detail_level", "concise"),
    (None, re.compile(r"详细一点|说详细|详细些|多说|啰嗦一点|说明详细|详尽"),
     "detail_level", "verbose"),
    (None, re.compile(r"详略正常|详略适中|正常详略"), "detail_level", "normal"),
    (None, re.compile(r"紧凑|密集|卡片小|间距小"), "today_card_density", "compact"),
    (None, re.compile(r"宽松|舒适|间距大|松一点"), "today_card_density", "comfortable"),
    ("class_detail", re.compile(r"列表|清单"), "class_detail_layout", "list"),
    ("class_detail", re.compile(r"卡片"), "class_detail_layout", "card"),
    (None, re.compile(r"语气亲切|亲切一点|温暖|温柔|暖一点|热情"), "tone", "warm"),
    (None, re.compile(r"语气平淡|平实|朴素|别太亲切|冷一点"), "tone", "plain"),
)


def parse_ui_patch(text: str) -> dict:
    """从自然语言解析界面偏好 patch（**纯规则 / 零 token / 零网络**）。

    例：「日历按周看」→ {"calendar_view":"week"}
        「首页先看积分」→ {"home_focus":"rewards"}
        「话少一点」→ {"detail_level":"concise"}
    解析不出 → {}（**不瞎猜**）。

    返回值只含 ui_prefs.ALLOWED 的键与值，最后一律再过一遍白名单；
    字号下限 / 命中区 ≥44px / 对比度 ≥4.5:1 / 允许缩放是硬底线，
    白名单里根本没有这些维度，AI 无从突破。命中直接用规则、不调模型，
    因此 patch 里不放 confidence 之类的非白名单字段。
    """
    text = str(text or "").strip()
    if not text:
        return {}
    patch = {}
    for ctx, hit, key, value in _UI_PATCH_RULES:
        if key in patch:
            continue
        if ctx is not None and not _UI_CTX[ctx].search(text):
            continue
        if hit.search(text):
            patch[key] = value
    return {k: v for k, v in patch.items()
            if k in _UI_ALLOWED and v in _UI_ALLOWED[k]}
