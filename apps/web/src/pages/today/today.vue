<template>
  <view class="u-page page-today">
    <!-- ── 首课引导：没有任何班级时整页变向导 ──── -->
    <block v-if="wizardMode">
      <view class="page-today__guide-head">
        <text class="u-title">先建第一个班吧</text>
        <text class="u-sub page-today__guide-sub">
          建好之后，今天的课会自动出现在这里。
        </text>
      </view>
      <class-wizard :members="members" @done="onWizardDone" />
    </block>

    <block v-else>
      <view class="u-hero page-today__hero">
        <view class="u-hero__text">
          <view class="page-today__date-pill">
            <text class="page-today__date">{{ dateText }}</text>
          </view>
          <text class="u-hero__sub page-today__head-sub">{{ weekdayText }}</text>
        </view>
        <image class="u-hero__mascot" src="/static/cotton/cotton_mascot_smile.webp" mode="aspectFit" />
      </view>

      <!-- 页顶状态卡：未打完报剩余节数；全打完云朵卡 + 棉棉 celebrate -->
      <view
        v-if="sessions.length"
        class="page-today__status"
        :class="{ 'page-today__status--done': allDone }"
      >
        <image
          v-if="allDone"
          class="page-today__status-mian"
          src="/static/cotton/cotton_mascot_celebrate.webp"
          mode="aspectFit"
        />
        <text class="page-today__status-text">{{ statusText }}</text>
        <!-- reduced-motion 降级：不撒星，状态卡上淡入一个 ✓ -->
        <text v-if="reducedMark" class="page-today__status-check">✓</text>
        <!-- 近 30 天连续有打卡的天数（前端现算，N≥2 才显示） -->
        <text v-if="streak >= 2" class="page-today__streak">🔥×{{ streak }}</text>
      </view>

      <!-- 星星彩纸：定位在保存按钮中心，pointer-events:none 不挡点击 -->
      <view
        v-if="confetti"
        class="page-today__confetti"
        :style="{ left: confetti.x + 'px', top: confetti.y + 'px' }"
      >
        <view
          v-for="star in confetti.stars"
          :key="star.id"
          class="page-today__confetti-star"
          :style="{
            '--dx': star.dx + 'px',
            '--dy': star.dy + 'px',
            animationDelay: star.delay + 'ms'
          }"
        ></view>
      </view>

      <view v-if="!sessions.length" class="u-empty page-today__empty">
        <image
          class="page-today__empty-mian"
          src="/static/cotton/cotton_mascot_sleep.webp"
          mode="aspectFit"
        />
        <text class="u-empty__title">今天没有课呀～</text>
        <text class="u-empty__desc">歇一歇，或者去安排下一门课。</text>
        <button class="u-btn u-btn--soft page-today__quick" @click="goClasses">去班级页看看</button>
        <button class="u-btn u-btn--ghost page-today__quick" @click="goCalendar">看日历</button>
      </view>

      <view
        v-for="item in sessionCards"
        :key="item.session.id"
        class="u-card page-today__card"
      >
        <view class="page-today__card-head">
          <view class="page-today__card-title">
            <view class="page-today__dot" :style="{ backgroundColor: item.color }"></view>
            <text class="u-strong page-today__class-name">{{ item.session.class_name }}</text>
            <text v-if="item.session.source === 'manual'" class="u-badge page-today__manual">✎ 临时课</text>
          </view>
          <text class="page-today__time">{{ item.timeText }}</text>
        </view>

        <view class="page-today__chips">
          <view
            v-for="member in item.students"
            :key="member.id"
            class="u-chip"
            :class="{ 'u-chip--on': item.draft.indexOf(member.id) >= 0 }"
            @click="toggleAttendee(item, member.id)"
          >{{ member.name }}</view>
          <text v-if="!item.students.length" class="u-note">这个班还没有成员</text>
        </view>

        <view class="page-today__card-foot">
          <text class="u-note">默认应到已勾上，取消勾选就是没来。</text>
          <button
            :id="'cc-save-' + item.session.id"
            class="u-btn u-btn--primary page-today__save"
            :class="{ 'u-btn--disabled': savingId === item.session.id }"
            :disabled="savingId === item.session.id"
            @click="save(item)"
          >{{ savingId === item.session.id ? '保存中…' : '保存' }}</button>
        </view>
      </view>
    </block>
  </view>
</template>

<script>
import { apiListClasses, apiListSessions, apiSetAttendees } from '../../api/index.js'
import { auth } from '../../stores/auth.js'
import { classColor } from '../../utils/palette.js'
import {
  addDays, friendlyDateWithWeekday, toDateText, todayDate, todayText,
  weekdayIndex, WEEKDAY_NAMES,
} from '../../utils/date.js'
import { toast } from '../../utils/notify.js'

/** 12 颗星的固定迸射偏移（px，相对按钮中心）：纯 CSS 图案，不依赖动画库。 */
const STAR_BURST = [
  [-104, -64], [-72, -104], [-28, -124], [20, -120], [64, -100], [108, -60],
  [-116, -12], [116, -8], [-96, 34], [96, 40], [-56, 62], [58, 66],
]

/**
 * 近 30 天里「连续有打卡」的天数（前端从 sessions 现算，不落库）。
 * 今天还没打则从昨天往前数，避免一大早就把连胜清零。
 */
function attendedStreak(sessions) {
  const days = {}
  ;(sessions || []).forEach((session) => {
    if (!session || !session.plan_date) return
    const attended = Number(session.attended_count) > 0 ||
      !!(session.attendees && session.attendees.length)
    if (attended) days[String(session.plan_date).slice(0, 10)] = true
  })
  let cursor = todayDate()
  if (!days[todayText()]) cursor = addDays(cursor, -1)
  let count = 0
  for (let index = 0; index < 30; index++) {
    const key = toDateText(cursor)
    if (!days[key]) break
    count += 1
    cursor = addDays(cursor, -1)
  }
  return count
}

export default {
  data() {
    return {
      classes: [],
      sessions: [],
      recentSessions: [],
      drafts: {},
      savingId: 0,
      loading: false,
      confetti: null,
      reducedMark: false,
    }
  },
  onUnload() {
    if (this._confettiTimer) clearTimeout(this._confettiTimer)
    this._confettiTimer = 0
  },
  computed: {
    members() {
      return auth.members || []
    },
    /** 没有任何班级 → 整页变首课向导。 */
    wizardMode() {
      return !this.loading && this.classes.length === 0
    },
    dateText() {
      return friendlyDateWithWeekday(todayText())
    },
    weekdayText() {
      return WEEKDAY_NAMES[weekdayIndex(new Date())] + ' · 今天'
    },
    /** 今天还没打卡的课次数（attendees / attended_count 任一有值即算已打）。 */
    remainingCount() {
      return this.sessions.filter((session) => {
        const attended = Number(session && session.attended_count) > 0
        return !attended && !(session && session.attendees && session.attendees.length)
      }).length
    },
    /** 有课且全部打完 → 云朵卡。 */
    allDone() {
      return this.sessions.length > 0 && this.remainingCount === 0
    },
    /** 状态卡唯一新增文案（未打完报剩余，全打完报完成）。 */
    statusText() {
      return this.allDone ? '今日 ✓ 全部完成' : '今天还有 ' + this.remainingCount + ' 节课'
    },
    /** 近 30 天连续有打卡天数（不落库，N≥2 才显示）。 */
    streak() {
      return attendedStreak(this.recentSessions)
    },
    /** 课次卡片（含颜色、默认勾选草稿）。 */
    sessionCards() {
      return this.sessions.map((session) => {
        const index = this.classes.findIndex((item) => item.id === session.class_id)
        const attended = (session.attendees || []).map((entry) => entry.member_id)
        const draft = this.drafts[session.id] || (attended.length ? attended : (session.default_attendee_ids || []))
        const duration = Number(session.duration_min || 90)
        const start = String(session.plan_time || '').slice(0, 5)
        return {
          session: session,
          color: classColor(index >= 0 ? index : 0).fill,
          students: session.enrolled_students || [],
          draft: draft,
          timeText: start + '–' + addMinutes(start, duration),
        }
      })
    },
  },
  onShow() {
    this.load()
  },
  methods: {
    async load() {
      this.loading = true
      try {
        const today = todayText()
        // 连胜只用现有 sessions 接口多拉一次近 30 天，不新增接口、不落库
        const recentFrom = toDateText(addDays(todayDate(), -29))
        const [classRes, sessionRes, recentRes] = await Promise.all([
          apiListClasses(),
          apiListSessions({ from: today, to: today }),
          apiListSessions({ from: recentFrom, to: today }),
        ])
        this.classes = (classRes && classRes.classes) || []
        this.sessions = (sessionRes && sessionRes.sessions) || []
        this.recentSessions = (recentRes && recentRes.sessions) || []
        this.drafts = {}
      } catch (err) {
        // 请求层已处理登录态过期；其余错误不打断页面
      } finally {
        this.loading = false
      }
    },
    toggleAttendee(item, memberId) {
      const draft = item.draft.slice()
      const index = draft.indexOf(memberId)
      if (index >= 0) {
        draft.splice(index, 1)
      } else {
        draft.push(memberId)
      }
      this.drafts = Object.assign({}, this.drafts, { [item.session.id]: draft })
    },
    async save(item) {
      this.savingId = item.session.id
      try {
        await apiSetAttendees(item.session.id, item.draft)
        toast('已保存')
        this.burstFrom(item.session.id)
        await this.load()
      } catch (err) {
        toast(err && err.message ? err.message : '保存失败，请重试')
      } finally {
        this.savingId = 0
      }
    },
    /** 从对应保存按钮中心迸出 12 颗星；600ms 后清 DOM（reduced-motion 由 CSS 降级为 ✓）。 */
    burstFrom(sessionId) {
      // reduced-motion：完全不创建彩纸节点，只在状态卡淡入 ✓（CSS 兜底保留）
      const reduce = typeof window !== 'undefined' && window.matchMedia &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches
      if (reduce) {
        this.confetti = null
        this.reducedMark = true
        if (this._confettiTimer) clearTimeout(this._confettiTimer)
        this._confettiTimer = setTimeout(() => {
          this.reducedMark = false
          this._confettiTimer = 0
        }, 600)
        return
      }
      const emit = (x, y) => {
        this.confetti = {
          x: x,
          y: y,
          stars: STAR_BURST.map((offset, index) => ({
            id: index,
            dx: offset[0],
            dy: offset[1],
            delay: (index % 4) * 16,
          })),
        }
        this.reducedMark = true
        if (this._confettiTimer) clearTimeout(this._confettiTimer)
        this._confettiTimer = setTimeout(() => {
          this.confetti = null
          this.reducedMark = false
          this._confettiTimer = 0
        }, 600)
      }
      const fallback = () => {
        const info = uni.getSystemInfoSync ? uni.getSystemInfoSync() : {}
        emit((Number(info.windowWidth) || 375) - 110, (Number(info.windowHeight) || 667) - 90)
      }
      // H5：直接读按钮 DOM 的视口坐标（uni 包装事件的 target 不是 DOM 节点）
      if (typeof document !== 'undefined' && document.getElementById) {
        const el = document.getElementById('cc-save-' + sessionId)
        if (el && typeof el.getBoundingClientRect === 'function') {
          const rect = el.getBoundingClientRect()
          if (rect.width) {
            emit(rect.left + rect.width / 2, rect.top + rect.height / 2)
            return
          }
        }
      }
      // 小程序：用 selectorQuery 取按钮位置
      try {
        uni.createSelectorQuery().in(this).select('#cc-save-' + sessionId).boundingClientRect((rect) => {
          if (rect && rect.width) {
            emit(rect.left + rect.width / 2, rect.top + rect.height / 2)
          } else {
            fallback()
          }
        }).exec()
      } catch (err) {
        fallback()
      }
    },
    onWizardDone() {
      this.load()
    },
    goClasses() {
      uni.switchTab({ url: '/pages/classes/classes' })
    },
    goCalendar() {
      uni.switchTab({ url: '/pages/calendar/calendar' })
    },
  },
}

/** 'HH:MM' + 分钟 → 'HH:MM'。 */
function addMinutes(time, minutes) {
  const parts = String(time || '00:00').split(':')
  const base = Number(parts[0] || 0) * 60 + Number(parts[1] || 0) + Number(minutes || 0)
  const hour = Math.floor(base / 60) % 24
  const minute = base % 60
  return (hour < 10 ? '0' + hour : String(hour)) + ':' + (minute < 10 ? '0' + minute : String(minute))
}
</script>

<style scoped>
/* ── 页头日期云朵胶囊（白底 999rpx 柔影）── */
.page-today__date-pill {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  padding: 8rpx 32rpx;
  border-radius: 999rpx;
  background-color: #FFFFFF;
  box-shadow: 0 8rpx 24rpx rgba(203, 161, 116, 0.18);
}

.page-today__date {
  font-size: 64rpx;
  font-weight: 700;
  color: #43382B;
  line-height: 1.3;
  white-space: nowrap;
}

/* ── 页顶状态卡（§113 §4：未打报剩余 / 全打云朵印章） ── */
.page-today__status {
  display: flex;
  align-items: center;
  min-height: 96rpx;
  padding: 16rpx 24rpx;
  margin-bottom: 24rpx;
  background-color: #FFFFFF;
  border-radius: 28rpx;
  box-shadow: 0 8rpx 24rpx rgba(203, 161, 116, 0.1);
}

.page-today__status--done {
  position: relative;
  justify-content: center;
  background-color: #E3F2EC;
  border-radius: 96rpx 96rpx 28rpx 28rpx;
}

/* 云朵左右两团：与卡同色，冒出卡片上沿 */
.page-today__status--done::before,
.page-today__status--done::after {
  content: '';
  position: absolute;
  top: -20rpx;
  width: 96rpx;
  height: 96rpx;
  border-radius: 50%;
  background-color: #E3F2EC;
}

.page-today__status--done::before {
  left: 8rpx;
}

.page-today__status--done::after {
  right: 8rpx;
}

.page-today__status-mian {
  position: relative;
  z-index: 1;
  width: 112rpx;
  height: 112rpx;
  margin-right: 12rpx;
  flex-shrink: 0;
}

/* 空态：棉棉 sleep 大图 280rpx */
.page-today__empty-mian {
  display: block;
  width: 280rpx;
  height: 280rpx;
  margin: 0 auto 16rpx;
}

.page-today__status-text {
  position: relative;
  z-index: 1;
  font-size: 34rpx;
  color: #43382B;
  line-height: 1.4;
}

.page-today__status--done .page-today__status-text {
  color: #146054;
  font-weight: 700;
}

/* reduced-motion 时由 CSS 单独放出淡入 ✓；常规模式不显示 */
.page-today__status-check {
  display: none;
}

.page-today__streak {
  position: relative;
  z-index: 1;
  margin-left: auto;
  font-size: 32rpx;
  color: #8A5A12;
  white-space: nowrap;
}

/* ── 星星彩纸：520ms 动画 + ≤48ms 延迟 = ≤568ms，600ms 清 DOM ── */
.page-today__confetti {
  position: fixed;
  z-index: 9999;
  width: 0;
  height: 0;
  pointer-events: none;
}

.page-today__confetti-star {
  position: absolute;
  left: -14rpx;
  top: -14rpx;
  width: 28rpx;
  height: 28rpx;
  background-color: #F6BD16;
  clip-path: polygon(50% 0%, 61% 35%, 98% 35%, 68% 57%, 79% 91%, 50% 70%, 21% 91%, 32% 57%, 2% 35%, 39% 35%);
  pointer-events: none;
  animation: cc-star-pop 520ms ease-out both;
}

@keyframes cc-star-pop {
  0% {
    opacity: 1;
    transform: translate(0, 0) scale(0.4);
  }
  55% {
    opacity: 1;
    transform: translate(var(--dx), var(--dy)) scale(1);
  }
  100% {
    opacity: 0;
    transform: translate(var(--dx), calc(var(--dy) + 16px)) scale(0);
  }
}

@keyframes cc-check-fade {
  from { opacity: 0; }
  to { opacity: 1; }
}

@media (prefers-reduced-motion: reduce) {
  /* 不播迸射动画 */
  .page-today__confetti {
    display: none;
  }

  .page-today__status-check {
    display: block;
    position: relative;
    z-index: 1;
    margin-left: 12rpx;
    font-size: 40rpx;
    color: #146054;
    animation: cc-check-fade 300ms ease-out both;
  }
}

.page-today__head-sub {
  display: block;
  margin-top: 4rpx;
  color: #7A6C58;
}

.page-today__guide-head {
  margin-bottom: 24rpx;
}

.page-today__guide-sub {
  display: block;
  margin-top: 8rpx;
  color: #7A6C58;
}

.page-today__empty {
  background-color: #FFFFFF;
  border-radius: 20rpx;
  padding: 72rpx 24rpx;
}

.page-today__quick {
  margin: 16rpx auto 0;
  min-width: 320rpx;
}

.page-today__card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 20rpx;
}

.page-today__card-title {
  display: flex;
  align-items: center;
  flex: 1;
  min-width: 0;
}

.page-today__dot {
  width: 20rpx;
  height: 20rpx;
  border-radius: 50%;
  margin-right: 12rpx;
}

.page-today__class-name {
  font-size: 36rpx;
  margin-right: 12rpx;
}

.page-today__manual {
  background-color: #FDF0D8;
  color: #8A5A12;
}

.page-today__time {
  font-size: 32rpx;
  color: #7A6C58;
  margin-left: 12rpx;
}

.page-today__chips {
  display: flex;
  flex-wrap: wrap;
}

.page-today__card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 12rpx;
  padding-top: 20rpx;
  border-top: 2rpx solid #F0EDE7;
}

.page-today__save {
  min-width: 200rpx;
  padding: 0 24rpx;
  font-size: 32rpx;
}

/* 对比度 ≥4.5:1（§113 §7.5）：本页辅助文字加深到 ink-2 */
.page-today :deep(.u-note) {
  color: #7A6C58;
}
</style>
