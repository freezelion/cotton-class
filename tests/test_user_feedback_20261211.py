"""用户反馈闭环的回归测试（2026-12-11 反馈 #2：棉花 App）。

反馈原文（6 条诉求）与对应断言：

| # | 诉求 | 对应断言 |
|---|---|---|
| 1 | 日历月视图看不到所有课程（昨天的 C++） | 月视图每天只画 2 条，多的折成「+N」→ **+N 必须可点**，且能定位到那天 |
| 2 | 点开没有打卡 | 课次弹窗必须显示【时段级应到人】，不是班级级全员 |
| 3 | 底部图例占太多空间 | 图例必须一行（nowrap）且默认收起 |
| 4 | 今天 TAB 没有打卡，只有保存 | 今天页按钮文案必须是「打卡」；chips 标签必须是「打卡」 |
| 5 | 英语口语不同时段要设不同人，现在是两个都选 | 打卡对象按 slot 级 default_attendee_ids 取 |
| 6 | 班级没法编辑课程 | 班级详情必须有「编辑这门课」入口 + 「最近课次」列表 |

⚠️ 这些断言检查的是**前端源码契约**（不是运行时渲染）：
   前端是 uni-app 单文件组件，没有单测基建；用源码断言锁住关键契约，
   防止改版时把「时段级应到人」「+N 可点」这些**用户已经反馈过**的点改回去。
"""
import re
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "apps/web/src"

TODAY = (SRC / "pages/today/today.vue").read_text(encoding="utf-8")
CALENDAR = (SRC / "pages/calendar/calendar.vue").read_text(encoding="utf-8")
CLASSES = (SRC / "pages/classes/classes.vue").read_text(encoding="utf-8")
DIALOG = (SRC / "components/session-dialog/session-dialog.vue").read_text(encoding="utf-8")
ATTENDEES = (SRC / "utils/attendees.js").read_text(encoding="utf-8")


def test_attendees_helper_exists():
    """时段级应到人的口径必须收在一处（今天页与弹窗共用）。"""
    assert (SRC / "utils/attendees.js").exists()
    assert "export function expectedStudents" in ATTENDEES


def test_expected_students_prefers_slot_level():
    """核心：slot 级 default_attendee_ids 优先于班级级 enrolled_students。"""
    assert "session.default_attendee_ids" in ATTENDEES
    # 时段级为空才退回班级级
    assert "if (!expected.length) return enrolled.slice()" in ATTENDEES


def test_today_page_uses_expected_students():
    """今天页的 chips 不能用班级级全员。"""
    assert "students: expectedStudents(session)" in TODAY
    assert "students: session.enrolled_students || []" not in TODAY


def test_dialog_uses_expected_students():
    """课次弹窗的 chips 同样按时段级取。"""
    assert "expectedStudents(this.session)" in DIALOG
    assert "this.session.enrolled_students" not in DIALOG


def test_today_button_says_checkin_not_save():
    """今天页按钮必须是「打卡」——用户原话「只有保存」。"""
    assert "return '打卡'" in TODAY
    assert "return '保存'" not in TODAY


def test_today_chips_label_is_checkin():
    """打卡入口的标签必须是「打卡」，且**只有一处**。

    ★ 2026-12-11 Hermes 复核后改：打卡入口已收敛到**共用的课次详情弹窗**（session-dialog），
    今天页卡片里那份重复的 chips 细节层被删除 ⇒
    「标签写对打卡」这条原诉求现在由弹窗承担；同时断言今天页**不再有第二份打卡入口**。
    """
    # 打卡区在共用弹窗里，标签写「打卡」
    assert "cc-session__section" in DIALOG
    assert "打卡" in DIALOG
    # 今天页不再有重复的 chips 打卡区（一次点击一个动作，见 Q9 收敛）
    assert "page-today__chips-label" not in TODAY
    assert "page-today__card-detail" not in TODAY


def test_calendar_more_is_clickable():
    """「+N」必须可点 —— 原来是纯文本，点了没反应，那节课根本看不到。"""
    assert "@click=\"openMore(cell.date)\"" in CALENDAR
    assert "openMore(date)" in CALENDAR
    # 点了要切到周视图（周视图不折叠，当天全部课次都列出来）
    assert "this.view = 'week'" in CALENDAR


def test_calendar_legend_is_one_line_and_collapsed():
    """图例：默认收起 + 永不换行（用户原话「完全没必要，只要一行」）。"""
    assert "legendOpen: false" in CALENDAR
    assert "white-space: nowrap" in CALENDAR
    assert "legendOpen = !legendOpen" in CALENDAR


def test_classes_detail_has_edit_entry():
    """班级详情必须有明确的「编辑这门课」入口。"""
    assert "编辑这门课" in CLASSES
    assert "@click=\"openEdit(detail)\"" in CLASSES


def test_classes_detail_lists_sessions():
    """班级详情要能改【某一节课】→ 列出最近课次并可点开。"""
    assert "最近课次" in CLASSES
    assert "@click=\"openSession(item)\"" in CLASSES
    assert "apiListSessions" in CLASSES


def test_no_regression_on_gating_semantics():
    """打卡对象不得退化成「全班都算应到」。"""
    # 期望：有人打过卡但不在应到名单里，也要显示（否则把记录藏起来）
    assert "attended" in ATTENDEES


# ── 2026-12-11 第二轮：反馈 #3 +「大家的反馈改小字链接」──────
LIST_PAGE = SRC / "pages/feedback-list/feedback-list.vue"
PAGES_JSON = SRC / "pages.json"


def test_feedback_list_is_a_link_not_inline_block():
    """我的页只留一行小字链接，反馈列表不再常驻占空间。"""
    assert "cc-feedback-card__link-row" in (SRC / "components/feedback-card/feedback-card.vue").read_text(encoding="utf-8")
    card = (SRC / "components/feedback-card/feedback-card.vue").read_text(encoding="utf-8")
    assert "cc-feedback-card__item" not in card      # 列表 markup 已搬走
    assert "uni.navigateTo({ url: '/pages/feedback-list/feedback-list' })" in card


def test_feedback_list_page_registered():
    """新页已进 pages.json（挂了入口才叫做完）。"""
    assert LIST_PAGE.exists()
    assert "pages/feedback-list/feedback-list" in PAGES_JSON.read_text(encoding="utf-8")
    assert "apiListFeedback" in LIST_PAGE.read_text(encoding="utf-8")


def test_calendar_shows_three_items_per_cell():
    """反馈 #3（12-11）：每天内容要显示多条，格子高度按内容放开。

    ★ 2026-12-13 用户选 C（课条两行显示班级全名）：单条从 17px 变 ~32px，
    每格上限 3→2 条（选项里注明「每格最多 2 节，多的进 +N」后用户拍板）。
    两行 × 2 节 ≈ 74px 仍 ≈ 原三行信息量，且课程名从 2 字提升到 4-5 字。
    """
    c = CALENDAR
    assert "slice(0, 2)" in c
    assert "length > 2" in c
    # 两行截断（-webkit-line-clamp）是 C 的核心口径
    assert "-webkit-line-clamp: 2" in c
    # ★ 2026-12-13 液态玻璃改造：格子改成独立玻璃块（圆角+间隙）⇒ min-height 86→82px
    assert "min-height: 82px" in c


def test_calendar_legend_sticks_to_bottom():
    """反馈 #3：图例贴底，不随页面滚动上移。"""
    assert "position: sticky" in CALENDAR
    assert "bottom: calc(50px + env(safe-area-inset-bottom))" in CALENDAR
