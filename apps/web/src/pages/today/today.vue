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
      <!-- ── AI 建议卡（顶部）：拉取失败/超时时 suggestions 为空，整段不渲染 ── -->
      <view v-if="suggestions.length" class="page-today__suggestions" aria-live="polite">
        <view
          v-for="card in suggestions"
          :key="card.kind"
          class="u-card page-today__suggestion"
        >
          <text class="u-strong page-today__suggestion-title">{{ card.title }}</text>
          <text class="u-note page-today__suggestion-detail">{{ card.detail }}</text>
          <text v-if="card.also > 0" class="u-note page-today__suggestion-also">还有 {{ card.also }} 条同类</text>
          <view class="page-today__suggestion-actions">
            <button
              class="u-btn u-btn--ghost u-btn--sm page-today__suggestion-btn"
              :aria-label="'知道了：' + card.title"
              @click="respondSuggestion(card, 'dismissed')"
            >知道了</button>
            <!-- route 由后端 action_json 给出才显示，没有就不显示 -->
            <button
              v-if="card.route"
              class="u-btn u-btn--soft u-btn--sm page-today__suggestion-btn"
              :aria-label="'去看：' + card.title"
              @click="respondSuggestion(card, 'adopted')"
            >去看</button>
          </view>
        </view>
      </view>

      <view class="u-hero page-today__hero">
        <view class="u-hero__text">
          <view class="page-today__date-pill">
            <text class="page-today__date">{{ dateText }}</text>
          </view>
          <text v-if="!sessionCards.length" class="u-hero__sub page-today__head-sub">{{ weekdayText }} · 今天没课</text>
        </view>
        <pet-mascot :mood="petMood" :bubble="petBubble" :badge="petBadge" @open="onPetOpen" @dismiss="onPetDismiss" @pet="onPetPetted" />
      </view>

      <!-- 页顶状态卡：未打完报剩余节数；全打完云朵卡 + 棉棉 celebrate -->
      <view
        v-if="sessions.length && allDone"
        class="page-today__status"
        :class="{ 'page-today__status--done': allDone }"
      >
        <image
          v-if="allDone"
          class="page-today__status-mian"
          src="/static/cotton/cotton_mascot_celebrate.webp"
          mode="aspectFit"
          alt=""
        />
        <text class="page-today__status-text">{{ statusText }}</text>
        <!-- reduced-motion 降级：不撒星，状态卡上淡入一个 ✓ -->
        <text v-if="reducedMark" class="page-today__status-check">✓</text>
        <!-- 近 30 天连续有打卡的天数（前端现算，N≥2 才显示） -->
        <text v-if="streak >= 2" class="page-today__streak">🔥×{{ streak }}</text>
      </view>

      <!-- 区块标题（轻量，不占卡片）：今日课程 · N 节 -->
      <view v-if="sessionCards.length" class="u-section page-today__section">
        <text class="u-section__title">今日课程</text>
        <text class="u-section__meta">{{ sessionCards.length }} 节</text>
        <text class="u-action page-today__add" @click="openQuickSession">＋ 加一节临时课</text>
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
          alt=""
        />
        <text class="u-empty__title">今天没有课呀～</text>
        <text class="u-empty__desc">歇一歇，或者去安排下一门课。</text>
        <button class="u-btn u-btn--soft u-btn--sm page-today__quick" @click="openQuickSession">＋ 加一节临时课</button>
        <button class="u-btn u-btn--soft page-today__quick" @click="goClasses">去班级页看看</button>
        <button class="u-btn u-btn--ghost page-today__quick" @click="goCalendar">看日历</button>
      </view>

      <view
        v-for="item in sessionCards"
        :key="item.session.id"
        class="u-card page-today__card"
        :class="{ 'page-today__card--compact': compactCards }"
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
          <text class="page-today__chips-label">打卡</text>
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
          <text v-if="detailLevel !== 'concise'" class="u-note page-today__card-note">{{ detailNote }}</text>
          <button
            :id="'cc-save-' + item.session.id"
            class="u-btn u-btn--primary u-btn--sm page-today__save"
            :class="{ 'u-btn--disabled': savingId === item.session.id }"
            :disabled="savingId === item.session.id"
            @click="save(item)"
          >{{ saveLabel(item.session.id) }}</button>
        </view>
      </view>
    </block>

    <!-- ── 加一节临时课：和班级页共用同一个 quick-session 组件 ── -->
    <view v-if="quickVisible" class="u-sheet__mask" @click="closeQuick"></view>
    <view v-if="quickVisible" class="u-sheet__panel page-today__sheet">
      <view class="u-sheet__head">
        <text class="u-strong">加一节临时课</text>
        <text class="u-note">临时课也算课时，加完马上出现在今天的列表里。</text>
      </view>
      <view class="u-sheet__body">
        <quick-session :classes="classes" @done="onQuickDone" />
      </view>
    </view>
  </view>
</template>

<script>
import {
  apiListClasses, apiListSessions, apiSetAttendees,
  apiMarkSuggestionShown, apiRespondSuggestion,
} from '../../api/index.js'
import { auth } from '../../stores/auth.js'
import { classColor } from '../../utils/palette.js'
import {
  addDays, friendlyDateWithWeekday, toDateText, todayDate, todayText,
  weekdayIndex, WEEKDAY_NAMES,
} from '../../utils/date.js'
import { toast } from '../../utils/notify.js'
import { loadPrefs, prefsFor } from '../../utils/prefs.js'
import { expectedStudents } from '../../utils/attendees.js'
import {
  ensureSuggestions, getSuggestionItems, petMixin,
} from '../../utils/pet-suggestions.js'

/** 12 颗星的固定迸射偏移（px，相对按钮中心）：纯 CSS 图案，不依赖动画库。 */
const STAR_BURST = [
  [-104, -64], [-72, -104], [-28, -124], [20, -120], [64, -100], [108, -60],
  [-116, -12], [116, -8], [-96, 34], [96, 40], [-56, 62], [58, 66],
]

/**
 * 建议动作里的 route（后端在线列表给 `action` 对象，落库列是 `action_json` 字符串）。
 * 两种形态都兼容；拿不到 route 就不显示「去看」。
 */
function suggestionRoute(item) {
  const raw = item && item.action_json !== undefined ? item.action_json : (item && item.action)
  let action = raw
  if (typeof raw === 'string') {
    try { action = JSON.parse(raw) } catch (err) { action = null }
  }
  const route = action && typeof action === 'object' ? action.route : ''
  return typeof route === 'string' ? route.trim() : ''
}

/** 后端条目 → 卡片可见字段（不把 evidence_json 等内部字段透给用户）。 */
function normalizeSuggestion(item) {
  return {
    kind: String((item && item.kind) || ''),
    title: String((item && item.title) || ''),
    detail: String((item && item.detail) || ''),
    also: Number((item && item.also) || 0),
    route: suggestionRoute(item),
  }
}

/** tabBar 页不能 navigateTo，必须 switchTab。 */
const TAB_PAGES = [
  '/pages/today/today', '/pages/calendar/calendar',
  '/pages/classes/classes', '/pages/me/me',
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
  mixins: [petMixin],
  data() {
    return {
      classes: [],
      sessions: [],
      recentSessions: [],
      drafts: {},
      savingId: 0,
      savedId: 0,      // 刚保存成功的课次 id（按钮原位显示 ✓ 已保存）
      loading: false,
      confetti: null,
      reducedMark: false,
      quickVisible: false,
      suggestions: [],          // AI 建议卡；空数组 = 整段不渲染
      suggestionsFetched: false, // 建议只拉一次，不随 onShow 重复拉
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
      return WEEKDAY_NAMES[weekdayIndex(new Date())]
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
    /** 状态卡文案（卡片只在「全部完成」时出现，故为完成态）。 */
    statusText() {
      return '今日 ✓ 全部完成'
    },
    /** 近 30 天连续有打卡天数（不落库，N≥2 才显示）。 */
    streak() {
      return attendedStreak(this.recentSessions)
    },
    /** 文案详略：concise 隐藏次要说明；verbose 把保存口径也展开。 */
    detailLevel() {
      return prefsFor('detail_level')
    },
    detailNote() {
      return this.detailLevel === 'verbose'
        ? '点名字＝这节课算他到了；取消勾选＝没来。点「打卡」保存，计入这节课的课时。'
        : '点名字＝算他到了，取消勾选＝没来，再点「打卡」保存。'
    },
    /** 卡片密度：紧凑档用令牌里更小一档间距，不新造间距值。 */
    compactCards() {
      return prefsFor('today_card_density') === 'compact'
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
          // ★ 2026-12-11 用户反馈 #2：打卡的人选必须按【时段级应到人】取，
          //   不能用班级级 enrolled_students（永远两个都显示 → 用户以为「两个都选了」）。
          //   时段级为空（没单独指定）时才退回班级级全员。
          students: expectedStudents(session),
          draft: draft,
          timeText: start + '–' + addMinutes(start, duration),
        }
      })
    },
  },
  async onShow() {
    // 偏好拉取失败由 prefs.js 兜底，这里照常拉课次，不打断页面。
    await loadPrefs()
    this.load()
    this.onPetPageShow()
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
        // 班级就绪后再拉建议（内部有一次性开关）：空班级=整页向导时不拉，避免白计频控
        this.loadSuggestions()
      } catch (err) {
        // 请求层已处理登录态过期；其余错误不打断页面
      } finally {
        this.loading = false
      }
    },
    /** 建议只拉一次；失败/超时静默不渲染（不弹错、不转圈、不空卡片）。 */
    async loadSuggestions() {
      if (this.suggestionsFetched || !this.classes.length) return
      this.suggestionsFetched = true
      try {
        // 复用单例数据源：全会话只 GET 一次，四个页面（含本页旧建议卡）共用
        await ensureSuggestions()
        const cards = (getSuggestionItems() || [])
          .map(normalizeSuggestion)
          .filter((card) => !!card.kind)
          .slice(0, 3)
        if (!cards.length) return
        this.suggestions = cards
        // 只有真的渲染出来才算「展示」：nextTick 后再 fire-and-forget 计频控
        this.$nextTick(() => {
          cards.forEach((card) => {
            apiMarkSuggestionShown({ kind: card.kind }).catch(() => {})
          })
        })
      } catch (err) {
        // AI 故障不可见：拉取失败/超时 → 建议区不出现
        this.suggestions = []
      }
    },
    /** 「知道了」/「去看」：先本地移除这张卡（不刷新整页），再静默上报。 */
    respondSuggestion(card, action) {
      this.suggestions = this.suggestions.filter((item) => item !== card)
      apiRespondSuggestion({ kind: card.kind, action: action }).catch(() => {})
      if (action === 'adopted' && card.route) this.goSuggestionRoute(card.route)
    },
    /** route 指向 tabBar 页用 switchTab，其余用 navigateTo；失败静默。 */
    goSuggestionRoute(route) {
      const raw = String(route || '')
      if (!raw) return
      const path = raw.charAt(0) === '/' ? raw : '/' + raw
      const qIndex = path.indexOf('?')
      const clean = qIndex >= 0 ? path.slice(0, qIndex) : path
      try {
        if (TAB_PAGES.indexOf(clean) >= 0) {
          uni.switchTab({ url: clean })
        } else {
          uni.navigateTo({ url: path })
        }
      } catch (err) {
        // 跳转失败静默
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
    /**
     * 打卡按钮三态文案：打卡中 / ✓ 已打卡（1.6s）/ 打卡。
     * 🚨 2026-12-11 用户反馈 #4「今天 TAB 也没有打卡，只有保存」——
     *   原来按钮写「保存」，用户不知道点它是在打卡。改成「打卡」并把说明写清。
     */
    saveLabel(sessionId) {
      if (this.savingId === sessionId) return '打卡中…'
      if (this.savedId === sessionId) return '✓ 已打卡'
      return '打卡'
    },
    async save(item) {
      this.savingId = item.session.id
      try {
        await apiSetAttendees(item.session.id, item.draft)
        // ✅ 不弹 toast：uni 的 toast 是居中浮层，会盖住旁边的成员 chip
        //    （chip 的「✓ 已选」态是本页最需要看清的东西）。
        //    改成**按钮原位**变成「✓ 已保存」，1.6s 后复原。
        this.savedId = item.session.id
        if (this._savedTimer) clearTimeout(this._savedTimer)
        this._savedTimer = setTimeout(() => { this.savedId = 0; this._savedTimer = 0 }, 1600)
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
    openQuickSession() {
      this.quickVisible = true
    },
    closeQuick() {
      this.quickVisible = false
    },
    async onQuickDone() {
      this.quickVisible = false
      await this.load()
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
/* ── 页头日期云朵胶囊（白底 499.5px 柔影）── */
.page-today__date-pill {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  padding: 3px 14px;
  border-radius: var(--cc-r-pill);
  background-color: var(--cc-surface);
  box-shadow: var(--cc-shadow-card);
}

.page-today__date {
  font-size: var(--cc-fs-hero);
  font-weight: 700;
  color: var(--cc-text);
  line-height: var(--cc-lh-tight);
  white-space: nowrap;
}

/* ── 页顶状态卡（§113 §4：未打报剩余 / 全打云朵印章） ── */
.page-today__status {
  display: flex;
  align-items: center;
  min-height: 56px;
  padding: var(--cc-s-3) var(--cc-s-4);
  margin-bottom: var(--cc-s-2);
  background-color: var(--cc-primary-soft);
  border-radius: var(--cc-r-lg);
}

.page-today__status--done {
  position: relative;
  justify-content: center;
  background-color: var(--cc-primary-soft);
  border-radius: var(--cc-r-pill) var(--cc-r-pill) var(--cc-r-lg) var(--cc-r-lg);
}

/* 云朵左右两团：与卡同色，冒出卡片上沿 */
.page-today__status--done::before,
.page-today__status--done::after {
  content: '';
  position: absolute;
  top: -10px;
  width: 48px;
  height: 48px;
  border-radius: 50%;
  background-color: var(--cc-primary-soft);
}

.page-today__status--done::before {
  left: 4px;
}

.page-today__status--done::after {
  right: 4px;
}

.page-today__status-mian {
  position: relative;
  z-index: 1;
  width: 56px;
  height: 56px;
  margin-right: var(--cc-s-2);
  flex-shrink: 0;
}

/* 空态：棉棉 sleep 大图 140px */
.page-today__empty-mian {
  display: block;
  width: 140px;
  height: 140px;
  margin: 0 auto 8px;
}

.page-today__status-text {
  position: relative;
  z-index: 1;
  font-size: var(--cc-fs-body);
  color: var(--cc-text);
  line-height: var(--cc-lh-base);
}

.page-today__status--done .page-today__status-text {
  color: var(--cc-primary-deep);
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
  font-size: var(--cc-fs-sub);
  color: var(--cc-warn-ink);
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
  left: -7px;
  top: -7px;
  width: 14px;
  height: 14px;
  background-color: var(--cc-cls-2-fill);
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
    margin-left: 6px;
    font-size: 20px;
    color: var(--cc-primary-deep);
    animation: cc-check-fade 300ms ease-out both;
  }
}

.page-today__head-sub {
  display: block;
  margin-top: 2px;
  color: var(--cc-text-2);
}

.page-today__guide-head {
  margin-bottom: 12px;
}

.page-today__guide-sub {
  display: block;
  margin-top: 4px;
  color: var(--cc-text-2);
}

.page-today__empty {
  background-color: var(--cc-surface);
  border-radius: var(--cc-r-xl);
  padding: var(--cc-s-10) var(--cc-s-3);
}

.page-today__quick {
  margin: 8px auto 0;
  min-width: 160px;
}

/* 今日课程标题右侧的临时课入口：推到行尾，命中区由 .u-action 的 44px 保证 */
.page-today__add {
  margin-left: auto;
}

/* 临时课弹层：内容比空态多，限高可滚 */
.page-today__sheet {
  max-height: 88vh;
}

/* 卡片密度：紧凑档只换已有的间距令牌，不改字号/命中区/对比度 */
.page-today__card--compact {
  padding: var(--cc-s-2);
  margin-bottom: var(--cc-s-2);
}

.page-today__card--compact .page-today__card-head {
  margin-bottom: var(--cc-s-2);
}

.page-today__card-note {
  color: var(--cc-text-2);
}

.page-today__card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: var(--cc-s-3);
}

.page-today__card-title {
  display: flex;
  align-items: center;
  flex: 1;
  min-width: 0;
}

.page-today__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-right: var(--cc-s-2);
}

.page-today__class-name {
  font-size: var(--cc-fs-lead);
  margin-right: var(--cc-s-2);
}

.page-today__manual {
  background-color: var(--cc-warn-soft);
  color: var(--cc-warn-ink);
}

.page-today__time {
  font-size: var(--cc-fs-sub);
  color: var(--cc-text-2);
  margin-left: var(--cc-s-2);
}

.page-today__chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
}

/* 「成员」前缀：把 chip 降级为元数据，避免被误读成筛选器 */
.page-today__chips-label {
  font-size: var(--cc-fs-note);
  color: var(--cc-text-3);
  margin-right: var(--cc-s-2);
  margin-bottom: var(--cc-s-2);
}

.page-today__card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--cc-s-3);
  margin-top: var(--cc-s-3);
  padding-top: var(--cc-s-3);
  border-top: 1px solid var(--cc-line-strong);
}

/* 保存按钮：44px 决策档（不再 72px 压过课程名） */
.page-today__save {
  flex: 0 0 auto;
  min-width: 76px;
}

/* 对比度 ≥4.5:1：脚注用 ink-2，不用 ink-3（米白底上 #A8977E 只有 2.6:1） */
.page-today :deep(.u-note) {
  color: var(--cc-text-2);
}

/* ── AI 建议卡（顶部，复用 u-card；失败时整段不渲染）── */
.page-today__suggestion {
  position: relative;
  overflow: hidden;
}

/* 左侧竖条：任务书指定 3px，颜色只用令牌色 */
.page-today__suggestion::before {
  content: '';
  position: absolute;
  left: 0;
  top: var(--cc-s-3);
  bottom: var(--cc-s-3);
  width: 3px;
  background-color: var(--cc-primary);
  border-radius: var(--cc-r-sm);
}

.page-today__suggestion-title {
  display: block;
  font-size: var(--cc-fs-lead);
  line-height: var(--cc-lh-tight);
}

.page-today__suggestion-detail {
  display: block;
  margin-top: var(--cc-s-1);
}

.page-today__suggestion-also {
  display: block;
  margin-top: var(--cc-s-1);
}

/* 按钮沿用 u-btn--sm 的 44px 命中区 */
.page-today__suggestion-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--cc-s-2);
  margin-top: var(--cc-s-3);
}
</style>
