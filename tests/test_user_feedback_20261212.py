"""用户反馈闭环的回归测试（2026-12-12 反馈 #4/#5：棉花 App）。

反馈原文要点：
  #4「今天和我的 TAB 里面依旧没有打卡按钮；今天的内容不应该收起来，
     应该可以直接选人进行打卡」
  #5「打卡很不显眼、没有仪式性；1) 今天页直接打卡（进弹窗也可以）
     2) 打卡要有仪式感：棉铃+1 飘字 / 棉棉反馈 / 撒彩带 / 随机特效动画」
  #5 补充「不要加文字，要有打卡图示、颜色区分，所有打卡统一；磨砂玻璃」

上线当天回修：庆祝浮层的 computed 漏写 `this.celebrateFx`（自由标识符），
打卡那一刻 Vue 渲染抛 ReferenceError → 整个今天页当次渲染变成空注释（白屏
2.2 秒）。已修并把「必须用 this.」写进源码注释；本文件锁住这条契约。

⚠️ uni-app 单文件组件没有单测基建，沿用 2026-12-11 的做法：
   断言**前端源码契约**，防止改版时把用户已反馈过的点改回去。
"""
import re
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "apps/web/src"

TODAY = (SRC / "pages/today/today.vue").read_text(encoding="utf-8")
DIALOG = (SRC / "components/session-dialog/session-dialog.vue").read_text(encoding="utf-8")
CSS = (SRC / "styles/global.css").read_text(encoding="utf-8")
FX = (SRC / "utils/checkin-fx.js").read_text(encoding="utf-8")


def test_today_has_direct_checkin_row():
    """今天页课程卡片要直接列出应到人，点一下就打卡，不用进弹窗。"""
    assert 'class="page-today__checkin-row"' in TODAY
    assert '@click.stop="toggleCheckin(item.session, m)"' in TODAY
    assert "apiAddAttendee" in TODAY and "apiRemoveAttendee" in TODAY


def test_checkin_mark_is_shared_not_duplicated():
    """统一图示：一处定义在 global.css（u-* 前缀），今天页与弹窗都复用。"""
    assert ".u-checkin-mark {" in CSS
    assert ".u-checkin-mark--on {" in CSS
    assert ".u-checkin-chip {" in CSS
    assert ".u-checkin-chip--on {" in CSS
    assert "u-checkin-mark" in TODAY
    assert "u-checkin-mark" in DIALOG
    # cc-* 只允许单文件；跨文件复用的类必须 u-* 前缀
    # （cc-checkin-stamp 是 @keyframes 动画名，不是 class，允许）
    assert ".cc-checkin-" not in CSS
    assert 'class="cc-checkin' not in TODAY
    assert 'class="cc-checkin' not in DIALOG


def test_celebrate_icon_must_use_this():
    """回归：computed 里漏 `this.` 会让打卡瞬间整页白屏（已在线上踩过）。"""
    assert re.search(r"celebrateIcon\(\)\s*\{\s*return\s+CHECKIN_FX_ICON\[this\.celebrateFx\]", TODAY)
    assert "CHECKIN_FX_ICON[celebrateFx]" not in TODAY


def test_celebrate_words_and_random_fx():
    """仪式感：随机鼓励语 + 随机特效类型，且本地随机不等模型。"""
    assert "export const CHECKIN_WORDS" in FX
    assert "export const CHECKIN_FX" in FX
    assert "export function randomCheckinFx" in FX
    assert "Math.random" in FX
    assert "onCheckinDone" in TODAY
    assert "apiPetAction({ kind: 'checkin' })" in TODAY


def test_done_state_is_shown_only_on_the_checkin_mark():
    """用户 #7（2026-12-12）：人名前面的勾就够了，不要下面再冒出一行「已打卡」。

    原来的整卡「✓ 已打卡」徽标已按 #7 撤掉；已打卡状态只由 chip 上的
    灰圈/绿实心勾表达，不再多一行文字。
    """
    assert 'class="page-today__done-badge"' not in TODAY
    assert "isSessionDone" not in TODAY
