<template>
  <view class="u-page page-calendar">
    <view class="u-hero page-calendar__hero">
      <view class="u-hero__text">
        <text class="u-hero__title">日历</text>
        <text class="u-hero__sub">{{ rangeText }}</text>
      </view>
      <pet-mascot :mood="petMood" :stage="petStage" :bubble="petBubble" :badge="petBadge" @open="onPetOpen" @dismiss="onPetDismiss" @pet="onPetPetted" />
    </view>

    <!-- Q9-3：今日总览条 -->
    <overview-bar />

    <!-- 视图切换 -->
    <view class="page-calendar__bar">
      <view class="page-calendar__switch u-glass--control">
        <view
          class="page-calendar__switch-item"
          :class="{ 'page-calendar__switch-item--on': view === 'month' }"
          @click="switchView('month')"
        >月</view>
        <view
          class="page-calendar__switch-item"
          :class="{ 'page-calendar__switch-item--on': view === 'week' }"
          @click="switchView('week')"
        >周</view>
      </view>
    </view>

    <view class="page-calendar__nav">
      <view class="page-calendar__nav-btn u-glass--control" @click="shift(-1)">‹ {{ prevLabel }}</view>
      <view class="page-calendar__nav-btn u-glass--control page-calendar__nav-btn--today" @click="goToday">今天</view>
      <view class="page-calendar__nav-btn u-glass--control" @click="shift(1)">{{ nextLabel }} ›</view>
    </view>

    <!-- 星期表头 -->
    <view class="page-calendar__head">
      <view
        v-for="(name, index) in headLabels"
        :key="index"
        class="page-calendar__head-cell"
      >{{ name }}</view>
    </view>

    <!-- 月视图：6 周网格（★ 2026-12-13：套彩色底衬，玻璃格才有得糊） -->
    <view v-if="view === 'month'" class="page-calendar__grid-wrap">
    <view class="page-calendar__grid">
      <view
        v-for="(cell, index) in monthCells"
        :key="index"
        class="page-calendar__cell"
        :class="{
          'page-calendar__cell--out': !cell.inMonth,
          'page-calendar__cell--today': cell.isToday
        }"
      >
        <view class="page-calendar__day-wrap">
          <text class="page-calendar__day">{{ cell.day }}</text>
        </view>
        <view class="page-calendar__items">
          <view
            v-for="session in visibleOf(cell.date)"
            :key="session.id"
            class="page-calendar__item"
            :class="{
              'page-calendar__item--manual': session.source === 'manual',
              'page-calendar__item--none': checkState(session).state === 'none',
              'page-calendar__item--partial': checkState(session).state === 'partial'
            }"
            :style="itemStyle(session)"
            :aria-label="itemAria(session)"
            @click="openSession(session)"
          >
            <text class="page-calendar__item-text">{{ session.class_name }}</text>
            <text v-if="session.source === 'manual'" class="page-calendar__item-pen">✎</text>
            <!-- ★ 2026-12-13（用户清单 #1）：去掉圆点角标。
                 原因：① 圆点里插的 checkBadge 文案（'未'/'半'）继承 16px 字号，
                 在 7×7 盒里撑成 16×18、溢出被 overflow:hidden 切成「横竖残笔」；
                 ② 就算去掉文字，圆点仍占 7+4=11px ⇒ 班名只剩 21px，
                 「篮球」两个 12px 汉字（24px）还是显示不全。
                 而左侧 inset 色条表达的是**同一个状态**（重复编码）且不占横向空间
                 ⇒ 合并为一条：**粗细 + 颜色**双编码（红粗=全未打，橙细=部分打），
                 11px 全部还给班名。可访问性改用 aria-label 读出状态。 -->
          </view>
          <view
            v-if="sessionsOf(cell.date).length > 2"
            class="page-calendar__more"
            @click="openMore(cell.date)"
          >+{{ sessionsOf(cell.date).length - 2 }} 项</view>
        </view>
      </view>
    </view>
    </view>

    <!-- 周视图：7 天 -->
    <view v-else class="page-calendar__week">
      <view
        v-for="(cell, index) in weekCellsList"
        :key="index"
        class="page-calendar__day-col"
        :class="{ 'page-calendar__day-col--today': cell.isToday }"
      >
        <text class="page-calendar__day-col-week">{{ weekdayLabels[index] }}</text>
        <text class="page-calendar__day-col-num">{{ cell.day }}</text>
        <view class="page-calendar__day-col-items">
          <view
            v-for="session in sessionsOf(cell.date)"
            :key="session.id"
            class="page-calendar__week-item"
            :class="{ 'page-calendar__week-item--manual': session.source === 'manual' }"
            :style="itemStyle(session)"
            @click="openSession(session)"
          >
            <text class="page-calendar__item-text">{{ session.class_name }}</text>
            <text class="page-calendar__week-time">{{ String(session.plan_time || '').slice(0, 5) }}</text>
            <text v-if="session.source === 'manual'" class="page-calendar__item-pen">✎</text>
          </view>
          <text v-if="!sessionsOf(cell.date).length" class="u-note page-calendar__day-col-empty">—</text>
        </view>
      </view>
    </view>

    <!-- 图例：🚨 2026-12-11 用户反馈 #3「颜色和虚线解释占了很高的一部分空间，
         完全没必要，只要一行就可以了」→ 压成一行，且默认收起、点标题才展开。
         换行是因为 320px 窄屏下会折 2 行（实测 42px），日历格因此被挤小。 -->
    <view class="page-calendar__legend">
      <!-- 用 <view> 而不是 <text>：uni-app 的 <text> 会渲染一层内联 <span>，
           它的盒子高度只按字体算（15px），且**不带 scoped 的 data-v 属性**
           ⇒ 本页样式（含 > span 这类选择器）根本匹配不到它，
           而 cursor:pointer 又会被它继承 → a11y 门禁永远报 <24px 命中区。 -->
      <view class="u-note page-calendar__legend-line" @click="legendOpen = !legendOpen">
        图例：颜色=班级 · 虚线✎=临时课{{ legendOpen ? '' : ' ▾' }}
      </view>
      <view v-if="legendOpen" class="u-note page-calendar__legend-detail">
        颜色 = 班级（同一家庭内区分）· 虚线 ✎ = 临时补录的课
      </view>
    </view>

    <!-- 课次状态弹窗 -->
    <session-dialog
      :session="activeSession"
      :color="activeColor"
      @close="activeSession = null"
      @changed="load"
    />
  </view>
</template>

<script>
import { apiGetSettings, apiListClasses, apiListSessions } from '../../api/index.js'
import { classColor, softFill, DEFAULT_CLASS_COLOR } from '../../utils/palette.js'
import {
  monthGrid, weekCells, weekStartOf, WEEKDAY_NAMES, WEEKDAY_SHORT,
} from '../../utils/date.js'
import { loadPrefs, prefsFor } from '../../utils/prefs.js'
import { petMixin, setPetBubbleEnabled } from '../../utils/pet-suggestions.js'
import { refreshTodayOverview } from '../../utils/today-overview.js'
import { expectedStudents } from '../../utils/attendees.js'
import { checkinState } from '../../utils/calendar-checkin.js'

export default {
  mixins: [petMixin],
  data() {
    return {
      // 视图只从已有月/周视图里选；prefsFor 已把 agenda 等未知值回落 month。
      view: prefsFor('calendar_view'),
      viewTouched: false,   // 用户本页手动切过就不再被后端偏好覆盖
      cursor: new Date(),
      weekStart: 0,
      sessions: [],
      classes: [],
      activeSession: null,
      loading: false,
      // 图例默认收起（用户反馈：图例占太多空间，日历显示不下内容）
      legendOpen: false,
    }
  },
  computed: {
    headLabels() {
      const labels = []
      for (let index = 0; index < 7; index++) {
        labels.push('周' + WEEKDAY_SHORT[(this.weekStart + index) % 7])
      }
      return labels
    },
    weekdayLabels() {
      const labels = []
      for (let index = 0; index < 7; index++) {
        labels.push(WEEKDAY_NAMES[(this.weekStart + index) % 7])
      }
      return labels
    },
    monthCells() {
      return monthGrid(this.cursor.getFullYear(), this.cursor.getMonth(), this.weekStart)
    },
    weekCellsList() {
      return weekCells(this.cursor, this.weekStart)
    },
    rangeText() {
      const cells = this.view === 'month' ? this.monthCells : this.weekCellsList
      const first = cells[0]
      const last = cells[cells.length - 1]
      const title = this.view === 'month'
        ? this.cursor.getFullYear() + ' 年 ' + (this.cursor.getMonth() + 1) + ' 月'
        : (first ? first.date.slice(5) + ' – ' + last.date.slice(5) : '')
      return title
    },
    prevLabel() {
      return this.view === 'month' ? '上月' : '上周'
    },
    nextLabel() {
      return this.view === 'month' ? '下月' : '下周'
    },
  },
  async onShow() {
    // 偏好读失败也在 prefs.js 内部兜底，这里照常 load，不影响日历功能。
    await loadPrefs()
    if (!this.viewTouched) {
      this.view = prefsFor('calendar_view')
    }
    this.load()
    setPetBubbleEnabled(true)   // 本页没有建议卡，气泡是唯一主动通道
    this.onPetPageShow()
    refreshTodayOverview()
  },
  methods: {
    async load() {
      this.loading = true
      try {
        const settings = await apiGetSettings()
        if (settings && settings.settings) {
          this.weekStart = Number(settings.settings.week_start) || 0
        }
      } catch (err) {
        // 设置拉不到就用默认周一起始
      }
      const cells = this.view === 'month' ? this.monthCells : this.weekCellsList
      const from = cells.length ? cells[0].date : ''
      const to = cells.length ? cells[cells.length - 1].date : ''
      try {
        const [sessionRes, classRes] = await Promise.all([
          apiListSessions({ from: from, to: to }),
          apiListClasses(),
        ])
        this.sessions = (sessionRes && sessionRes.sessions) || []
        this.classes = (classRes && classRes.classes) || []
      } catch (err) {
        // 请求层已提示
      } finally {
        this.loading = false
      }
    },
    /** 切视图 → **按新范围重拉数据**。 */
    switchView(view) {
      if (this.view === view) return
      this.view = view
      this.viewTouched = true
      this.load()
    },
    shift(step) {
      if (this.view === 'month') {
        this.cursor = new Date(this.cursor.getFullYear(), this.cursor.getMonth() + step, 1)
      } else {
        this.cursor = new Date(weekStartOf(this.cursor, this.weekStart).getTime())
        this.cursor.setDate(this.cursor.getDate() + step * 7)
      }
      this.load()
    },
    goToday() {
      const now = new Date()
      this.cursor = this.view === 'month'
        ? new Date(now.getFullYear(), now.getMonth(), 1)
        : now
      this.load()
    },
    sessionsOf(date) {
      return this.sessions.filter((session) => session.plan_date === date)
    },
    visibleOf(date) {
      return this.sessionsOf(date).slice(0, 2)
    },
    colorOf(session) {
      return classColor(this.classIndex(session))
    },
    classIndex(session) {
      const index = this.classes.findIndex((item) => item.id === session.class_id)
      return index >= 0 ? index : 0
    },
    /** 今天的日期文本（本地时区 YYYY-MM-DD）—— 判断"这节课该不该显示没打卡" */
    todayText() {
      const d = new Date()
      const pad = (n) => (n < 10 ? '0' + n : '' + n)
      return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate())
    },
    /** 这节课的打卡状态（all/partial/none/future）—— 复用今天的应到人口径 */
    checkState(session) {
      const expected = expectedStudents(session)
      const enriched = Object.assign({}, session, { expected_students: expected })
      return checkinState(enriched, this.todayText)
    },
    /** 课条的可访问名称：圆点角标去掉后，状态改由 aria-label 读出（清单 #1） */
    itemAria(session) {
      const st = this.checkState(session).state
      const suffix =
        st === 'none' ? '，未打卡' : st === 'partial' ? '，部分已打卡' : ''
      const manual = session.source === 'manual' ? '，临时课' : ''
      return `${session.class_name}${manual}${suffix}`
    },
    itemStyle(session) {
      const pair = this.colorOf(session)
      // ★ 2026-12-13（用户「日历每节课的设计不好看」+ 已否定玻璃方向）：
      //   这是全站最后一处液态玻璃残留 —— 半透明彩底(glassFill .5) + 彩色描边。
      //   现在全站已回归「干净纸面」（班级卡/统计条/日历格都是实色淡底+细边），
      //   课条还留着玻璃感 ⇒ 不协调。改成同一套语言：**淡底色块 + 细边 + ink 字**。
      //   颜色仍是班级色，编码不丢；内联 borderColor 保留（班级色是数据真相）。
      return {
        backgroundColor: softFill(this.classIndex(session)),
        color: pair.ink,
        borderColor: pair.fill,
      }
    },
    openSession(session) {
      this.activeSession = session
    },
    /**
     * 月视图每天只画 3 条，多的折成「+N」。
     * 🚨 2026-12-11 用户反馈 #1：「月视图看不到所有的课程，比如昨天的 C++」——
     *   原来的 "+N" 是纯文本、点了没反应，那节课在月视图里**根本看不到**。
     *   现在点 "+N" → 切到周视图并把光标移到那天（周视图不折叠，当天全部课次都列出来）。
     */
    openMore(date) {
      const parts = String(date || '').split('-').map((n) => parseInt(n, 10))
      if (parts.length !== 3 || parts.some((n) => Number.isNaN(n))) return
      this.cursor = new Date(parts[0], parts[1] - 1, parts[2])
      this.view = 'week'
      this.viewTouched = true
      this.load()
    },
    activeColor() {
      // session-dialog 的 color 是 String prop → 必须传字符串色值（fill），不能传色对对象
      return this.activeSession ? this.colorOf(this.activeSession).fill : DEFAULT_CLASS_COLOR
    },
  },
}
</script>

<style scoped>
.page-calendar__bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

/* ★ 2026-12-13 全站液态玻璃改造：切换器 = 玻璃控件 */
.page-calendar__switch {
  display: flex;
  background-color: rgba(255, 255, 255, 0.6);
  border-radius: 499.5px;
  padding: 2px;
  border: 1px solid rgba(255, 255, 255, 0.6);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.9),
    0 2px 10px rgba(60, 45, 30, 0.10);
}

.page-calendar__switch-item {
  min-width: 48px;
  height: 36px;
  line-height: 36px;
  text-align: center;
  border-radius: 499.5px;
  font-size: 15px;
  color: var(--cc-text-2);
}

.page-calendar__switch-item--on {
  background-color: var(--cc-surface);
  color: var(--cc-primary-deep);
  font-weight: 700;
  box-shadow: 0 1px 3px rgba(67, 56, 43, 0.08);
}

.page-calendar__nav {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.page-calendar__nav-btn {
  min-height: 48px;
  min-width: 80px;
  line-height: 48px;
  text-align: center;
  font-size: 15px;
  color: var(--cc-text-2);
  border-radius: 14px;
}

/* 「今天」是主操作：实心主色 + 光晕，不做玻璃（玻璃是导航层用的） */
.page-calendar__nav-btn--today {
  color: #FFFFFF;
  font-weight: 700;
  background-color: var(--cc-primary);
  border-color: transparent;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.45),
    0 6px 16px rgba(31, 122, 107, 0.30);
}

.page-calendar__head {
  display: flex;
  margin-bottom: 4px;
}

.page-calendar__head-cell {
  flex: 1;
  text-align: center;
  font-size: 13px;
  color: var(--cc-text-3);
}

/* ★ 2026-12-13：原来整月是**连成一块的白板**（只有细线分隔）⇒ 显得普通。
   改成「分离的玻璃格阵」：格子有间隙、有圆角、透出背后的彩色底。 */
.page-calendar__grid {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  background-color: transparent;
  padding: 2px;
}

/* ★ 2026-12-13：玻璃要浮在**彩色区**上才有东西可糊 ⇒ 给日历主体加一层
   柔和的彩色底衬（粉→奶油→薄荷，和全站天空色一致）。
   不是「换配色」，是给玻璃一个可折射的背景。 */
.page-calendar__grid-wrap {
  position: relative;
  margin: 0 calc(var(--cc-s-3) * -1);
  /* ★ 2026-12-13：底部多留一段 —— 图例是 sticky 贴底（用户 2026-12-11 要求），
     会盖住最后一行（vision 复核：28 日以后被截）。留白让最后一行能滚出来。 */
  padding: var(--cc-s-2) var(--cc-s-3) calc(var(--cc-s-6) + 34px);
  /* ★ 2026-12-13（用户「美化不是花里胡哨」）：撤掉彩色底衬，
     日历回到干净的奶油白底。格子仍是分离圆角块（保留信息层级）。 */
  background-color: var(--cc-bg);
}

/* ★ 2026-12-13：格子是分离圆角块（圆角 + 间隙 + 实色白底），
   保留信息层级但不用玻璃材质。 */
.page-calendar__cell {
  width: calc(14.28% - 4px);
  background-color: var(--cc-surface);
  border: 1px solid var(--cc-line);
  /* 🚨 用户反馈 #3「日历每天的内容显示不全」：原来固定 58px + overflow:hidden，
     日号(≈16) + 每条(≈15)，只放得下 2 条，第 3 条被裁掉看不见。
     ⇒ 放开高度按内容走（min-height 兜住空的格子），并留出「+N」那一行。 */
  height: auto;
  min-height: 82px;
  padding: 3px 2px 4px;
  border-radius: 10px;
  overflow: hidden;
}

/* 上下月：只淡化日号文字，不整格降 opacity ——
   整格 opacity 会让格内所有文字（含课条）一起变淡，压在白底上对比度不达标（axe 20 处）。 */
.page-calendar__cell--out .page-calendar__day {
  color: var(--cc-text-3);
}

.page-calendar__cell--out {
  background-color: var(--cc-surface-sunken);
}

/* 今日格：玻璃 + 主色描边 + 光晕 */
.page-calendar__cell--today {
  box-shadow:
    inset 0 0 0 1.5px var(--cc-primary),
    0 4px 14px rgba(31, 122, 107, 0.22);
}

/* 日号：今天是**实心圆点**（比整格染色更有焦点） */
.page-calendar__day-wrap {
  display: flex;
  justify-content: center;
  margin-bottom: 2px;
}

.page-calendar__day {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 20px;
  padding: 0 4px;
  border-radius: 999px;
  font-size: 13px; /* 清单#7：13px 可读地板 */
  color: var(--cc-text-2);
}

.page-calendar__cell--today .page-calendar__day {
  color: #FFFFFF;
  font-weight: 700;
  background-color: var(--cc-primary);
  box-shadow: 0 2px 6px rgba(31, 122, 107, 0.35);
}

.page-calendar__items {
  display: flex;
  flex-direction: column;
}

/* ★ 2026-12-13：描边小条在窄格里只显出「创…」「英…」⇒ 改成**胶囊**，
   底色是班级淡色（softFill），ink 字压在上面 ≥4.5:1。 */
.page-calendar__item {
  display: flex;
  align-items: center;
  /* ★ 2026-12-13 用户选 C（课条两行，能显示 4-5 个字）：
     单行 17px 死高 → min-height，名字短占一行、长自动撑两行。 */
  min-height: 17px;
  padding-top: 1px;
  padding-bottom: 1px;
  /* ★ 2026-12-13（用户「每门课文字前面都有一个红色的月牙，和文字非常接近」）：
     原胶囊 999px 圆角把左侧 inset 状态条裁成了「月牙」。改小圆角 ⇒ 状态条是直边小条；
     左内距 8px ⇒ 状态条与文字之间留出空隙，不再贴字。 */
  border-radius: 4px;
  position: relative;
  padding: 0 3px 0 8px;
  margin-bottom: 3px;
  border: 1px solid transparent;
  overflow: hidden;
}

/* 临时课：虚线描边 + 右上角 ✎ 角标（底色口径与正式课一致，区分靠形状）。
   ✎ 绝对定位在右上角 ⇒ 右内距留 12px，两行文字不会被角标压字。 */
.page-calendar__item--manual {
  border-style: dashed;
  padding-right: 12px;
  /* ✎ 已是绝对定位（右上角），不再挤占文字宽度 ⇒ 右内边距和正式课一致。
     之前 13px 是 ✎ 还在文字流里时的遗留，白扣 7px 班名空间（清单 #1）。 */
  padding-right: 5px;
}

.page-calendar__item-pen {
  position: absolute;
  top: -1px;
  right: 2px;
  /* 清单 #7：9px 低于可读下限（axe 也报） */
  font-size: 10px;
  line-height: 1;
  color: var(--cc-text-3);
  transform: scale(0.92);
  transform-origin: top right;
  pointer-events: none;
}

/* ★ 2026-12-13（清单 #1）：圆点角标 .page-calendar__item-state 已删除 ——
   它与左侧 inset 色条重复编码同一状态，且占掉班名 11px。
   状态改为「粗细 + 颜色」双编码，见下面 --none / --partial 的 inset 条。 */

/* ★ 2026-12-13 review：月视图课条上的状态标记全部去掉。
   原用 inset 4px 红条（未打卡）/ 2px 橙条（部分打），但 vision 复核
   「每门课文字前都有红色月牙、紧贴文字」—— 小圆角也仍是弧形条，观感差。
   状态信息不丢：今天页课程卡有打卡按钮、顶部统计条有「N 节没打卡」、
   课条 aria-label 也读得出；月视图只负责「哪天有什么课」，保持干净。
   （--none / --partial 类保留给 aria 计算，不再有视觉样式。） */

.page-calendar__item-text {
  /* ⚠️ 日历格窄，中文课程名放不下曾被压到 10px（低于可读底线）。
     清单#1 腾出空间 + 清单#7 抬到 13px 地板（两字 26px ≤ 内容盒 32px，实测不截断）；
     超出仍省略，完整名靠点击课次弹窗查看，不靠缩字塞。 */
  font-size: 13px;
  line-height: 1.15;
  /* ★ 2026-12-13 选 C：允许换行、最多两行，第二行行尾省略号。
     44px 格宽下「临时奥数辅导」可显示「临时奥数辅…」≈5 字。 */
  white-space: normal;
  word-break: break-all;
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  max-width: 100%;
}



.page-calendar__more {
  font-size: 13px; /* 清单#7 地板 */
  line-height: 1.25;
  color: var(--cc-text-3);
}

.page-calendar__week {
  display: flex;
  background-color: var(--cc-surface);
  border-radius: 10px;
  padding: 6px 3px;
}

.page-calendar__day-col {
  flex: 1;
  min-width: 0;
  padding: 4px 2px;
  border-right: 1px solid var(--cc-line-strong);
}

.page-calendar__day-col:last-child {
  border-right: none;
}

.page-calendar__day-col--today {
  background-color: var(--cc-primary-soft);
  border-radius: 6px;
  box-shadow: inset 0 0 0 1px var(--cc-primary);
}

.page-calendar__day-col-week {
  display: block;
  font-size: 13px; /* 清单#7：13px 可读地板 */
  color: var(--cc-text-3);
  text-align: center;
}

.page-calendar__day-col-num {
  display: block;
  font-size: 16px;
  font-weight: 700;
  text-align: center;
  color: var(--cc-text);
  margin-bottom: 4px;
}

.page-calendar__day-col-items {
  display: flex;
  flex-direction: column;
}

.page-calendar__week-item {
  display: flex;
  flex-direction: column;
  border-radius: 4px;
  padding: 3px;
  margin-bottom: 4px;
  border: 1px solid transparent;
  overflow: hidden;
}

.page-calendar__week-item--manual {
  border-style: dashed;
}

.page-calendar__week-time {
  font-size: 13px; /* 清单#7：13px 可读地板 */
  line-height: 1.25;
  /* ⚠️ 2026-12-11 a11y 回归修：原来用 opacity:0.9 做弱化，
   *   但 opacity 会把 ink 文字与底色【混合】——算出来的对比度掉到 3.94:1
   *   （12px 需 ≥4.5:1，axe 判 color-contrast serious）。
   *   ⇒ 改用【字号+字重】做层次，不用透明度；颜色继承 ink（palette 保证 ≥4.63:1）。 */
  font-weight: 600;
}

.page-calendar__day-col-empty {
  text-align: center;
  display: block;
}

.page-calendar__legend {
  display: block;
  margin-top: 6px;
  text-align: center;
  /* 🚨 用户反馈 #3「图例在页面下滚的时候最好贴底边，不要跟随滚动上移，
     也就是仅仅滚动日历页面」⇒ 粘在视口底部（tabBar 之上），不跟着内容跑。
     50px = uni-app tabBar 默认高度（pages.json 未覆写）。 */
  position: sticky;
  bottom: calc(50px + env(safe-area-inset-bottom));
  z-index: 5;
  /* ★ 2026-12-13（清单#8 用户「可以，但也希望贴底」）：
     保留贴底（这是 12-11 用户明确要的），但把外层上下 padding 4px 去掉，
     整条从 32px 压到 24px ⇒ 少遮一行格子上沿 8px。
     顶部分隔线让「悬浮贴在格子上」有明确边界，不糊成一片。 */
  padding: 0 var(--cc-s-3);
  border-top: 1px solid var(--cc-line);
  background-color: var(--cc-bg);
}

/* 图例压成一行：永不换行（窄屏实测原本会折 2 行，白白吃掉日历格的高度）。
   ⚠️ 选择器要用【后代】形式 `.page-calendar__legend .page-calendar__legend-line`：
     写成 `.page-calendar__legend.page-calendar__legend-line`（同一元素两个类）
     是不匹配的 —— legend 是父级 view、legend-line 是子 text，两类不在同一元素上，
     结果整条规则失效、样式回退（实测门禁因此"假绿"：元素没被算作可点就不报了）。
   用后代选择器后特异性 (0,2,0)，能压住全局 .u-note 的 line-height（同为单类时按样式表先后被覆盖）。 */
.page-calendar__legend .page-calendar__legend-line {
  display: block;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px; /* 清单#7：13px 可读地板 */
  /* 行盒 ≥24px：cursor:pointer 会被内层文字继承，内层 text 的盒子太矮会被
     a11y 门禁判成 <24px 命中区（实测引入后 calendar 冒出 2 处）。 */
  line-height: 24px;
  min-height: 24px;
  color: var(--cc-primary-deep);
  padding: 0;
  cursor: pointer;
}

.page-calendar__legend-detail {
  display: block;
  margin-top: 2px;
  font-size: 13px; /* 清单#7：13px 可读地板 */
  line-height: 1.3;
}

/* 「+N 更多」要看起来能点、也要真的点得中：
   视觉保持紧凑（用户明确要省空间），用 ::after 把【真实触达区】扩到 44px，
   不占布局高度（getBoundingClientRect 量的是元素盒子，扩出来的伪元素量不到）。 */
.page-calendar__more {
  position: relative;
  display: inline-block;
  font-size: 13px; /* 清单#7 地板 */
  /* 同上：内层文字盒子也要 ≥24px，否则 a11y 门禁判 <24px 命中区 */
  line-height: 24px;
  min-height: 24px;
  color: var(--cc-primary-deep);
  font-weight: 600;
  padding: 0 2px;
  cursor: pointer;
}

.page-calendar__more::after {
  content: '';
  position: absolute;
  left: -6px;
  right: -6px;
  top: -8px;
  bottom: -8px;
}

/* ⚠️ uni-app 的 <text> 会渲染一层内联 <span>：它的盒子高度只按【字体】算，
   不受外层 line-height 影响（实测外层 24px、内层仍 15px），
   而且这层 span **不带 scoped 的 data-v 属性** ⇒ 本页样式根本选不中它，
   而 cursor:pointer 又会被它继承 → a11y 门禁报 <24px 命中区。
   ⇒ 图例行与「+N」一律用 <view>（不产生内层 span），无需额外兜底规则。 */

/* ── 手机档命中区：「+N 项」24 → 44px；桌面档仍 24px，盒高不变 ── */
@media (max-width: 640px) {
  .page-calendar__more {
    min-height: 44px !important;
    /* 实测盒宽 42px：<44 门禁按宽高双向判，故宽也抬到 44（仍在格 padding 内，不裁切）。 */
    min-width: 44px !important;
    display: flex;
    align-items: center;
    justify-content: center;
  }
}
</style>
