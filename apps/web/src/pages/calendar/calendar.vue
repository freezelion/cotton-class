<template>
  <view class="u-page page-calendar">
    <view class="u-hero page-calendar__hero">
      <view class="u-hero__text">
        <text class="u-hero__title">日历</text>
        <text class="u-hero__sub">{{ rangeText }}</text>
      </view>
      <image class="u-hero__mascot" src="/static/cotton/cotton_mascot_smile.webp" mode="aspectFit"  alt=""/>
    </view>

    <!-- 视图切换 -->
    <view class="page-calendar__bar">
      <view class="page-calendar__switch">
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
      <view class="page-calendar__nav-btn" @click="shift(-1)">‹ {{ prevLabel }}</view>
      <view class="page-calendar__nav-btn" @click="goToday">今天</view>
      <view class="page-calendar__nav-btn" @click="shift(1)">{{ nextLabel }} ›</view>
    </view>

    <!-- 星期表头 -->
    <view class="page-calendar__head">
      <view
        v-for="(name, index) in headLabels"
        :key="index"
        class="page-calendar__head-cell"
      >{{ name }}</view>
    </view>

    <!-- 月视图：6 周网格 -->
    <view v-if="view === 'month'" class="page-calendar__grid">
      <view
        v-for="(cell, index) in monthCells"
        :key="index"
        class="page-calendar__cell"
        :class="{
          'page-calendar__cell--out': !cell.inMonth,
          'page-calendar__cell--today': cell.isToday
        }"
      >
        <text class="page-calendar__day">{{ cell.day }}</text>
        <view class="page-calendar__items">
          <view
            v-for="session in visibleOf(cell.date)"
            :key="session.id"
            class="page-calendar__item"
            :class="{ 'page-calendar__item--manual': session.source === 'manual' }"
            :style="itemStyle(session)"
            @click="openSession(session)"
          >
            <text class="page-calendar__item-text">{{ session.class_name }}</text>
            <text v-if="session.source === 'manual'" class="page-calendar__item-pen">✎</text>
          </view>
          <text v-if="sessionsOf(cell.date).length > 2" class="page-calendar__more">
            +{{ sessionsOf(cell.date).length - 2 }}
          </text>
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

    <text class="u-note page-calendar__legend">
      颜色 = 班级（同一家庭内区分）· 虚线 ✎ = 临时补录的课
    </text>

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

export default {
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
    itemStyle(session) {
      const pair = this.colorOf(session)
      // S5a 双值：格底 = fill 淡底（raw fill 上 ink 字只有 2.28~3.74:1，故用 softFill），
      // 文字 = ink，描边 = fill；临时课仅靠 CSS 虚线 + ✎ 区分，底色口径与正式课一致。
      return {
        backgroundColor: softFill(this.classIndex(session)),
        color: pair.ink,
        borderColor: pair.fill,
      }
    },
    openSession(session) {
      this.activeSession = session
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

.page-calendar__switch {
  display: flex;
  background-color: var(--cc-line-muted);
  border-radius: 499.5px;
  padding: 2px;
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
  background-color: var(--cc-surface);
  border-radius: 8px;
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

.page-calendar__grid {
  display: flex;
  flex-wrap: wrap;
  background-color: var(--cc-surface);
  border-radius: 10px;
  overflow: hidden;
}

.page-calendar__cell {
  width: 14.28%;
  height: 58px;
  padding: 3px;
  border-right: 1px solid var(--cc-line-strong);
  border-bottom: 1px solid var(--cc-line-strong);
  overflow: hidden;
}

.page-calendar__cell--out {
  background-color: var(--cc-surface-sunken);
}

.page-calendar__cell--today {
  background-color: var(--cc-primary-soft);
  /* 今日格：主色描边（inset 不改变格子尺寸） */
  box-shadow: inset 0 0 0 1px var(--cc-primary);
}

.page-calendar__day {
  display: block;
  font-size: 13px;
  color: var(--cc-text-2);
  margin-bottom: 2px;
}

.page-calendar__cell--today .page-calendar__day {
  color: var(--cc-primary-deep);
  font-weight: 700;
}

.page-calendar__items {
  display: flex;
  flex-direction: column;
}

.page-calendar__item {
  display: flex;
  align-items: center;
  height: 16px;
  border-radius: 3px;
  padding: 0 3px;
  margin-bottom: 2px;
  border: 1px solid transparent;
  overflow: hidden;
}

.page-calendar__item--manual {
  border-style: dashed;
}

.page-calendar__item-text {
  /* ⚠️ 日历格窄，中文课程名放不下曾被压到 10px（低于可读底线）。
     现在抬到 12px + 超出省略：完整名靠点击课次弹窗查看，不靠缩字塞。 */
  font-size: 12px;
  line-height: 1.25;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 100%;
}

.page-calendar__item-pen {
  font-size: 12px;
  line-height: 1.25;
  margin-left: 1px;
}

.page-calendar__more {
  font-size: 12px;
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
  font-size: 12px;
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
  font-size: 12px;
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
  margin-top: 10px;
  text-align: center;
}
</style>
