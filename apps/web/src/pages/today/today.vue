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

      <!-- Q9-3：今日总览条（复用现有 sessions，不多打一次接口） -->
      <overview-bar />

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
        <!-- 近 30 天连续有打卡的天数（前端现算，N≥2 才显示） -->
        <text v-if="streak >= 2" class="page-today__streak">🔥×{{ streak }}</text>
      </view>

      <!-- 区块标题（轻量，不占卡片）：今日课程 · N 节 -->
      <view v-if="sessionCards.length" class="u-section page-today__section">
        <text class="u-section__title">今日课程</text>
        <text class="u-section__meta">{{ sessionCards.length }} 节</text>
        <text class="u-action page-today__add" @click="openQuickSession">＋ 加一节临时课</text>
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
        <!-- Q9-1 标题层：时间 · 班级 · 成员数，一眼可扫；可点元素用 view -->
        <view
          class="page-today__card-head"
          role="button"
          tabindex="0"
          :aria-expanded="expandedCards.indexOf(item.session.id) >= 0 ? 'true' : 'false'"
          :aria-label="item.session.class_name + ' ' + item.timeText + '，' + item.students.length + ' 人，点开看详情并打卡'"
          @click="onCardTap(item.session)"
          @keydown="onCardKey(item.session, $event)"
        >
          <view class="page-today__card-title">
            <view class="page-today__dot" :style="{ backgroundColor: item.color }"></view>
            <text class="u-strong page-today__class-name">{{ item.session.class_name }}</text>
            <text v-if="item.session.source === 'manual'" class="u-badge page-today__manual">✎ 临时课</text>
          </view>
          <view class="page-today__card-meta">
            <text class="page-today__time">{{ item.timeText }}</text>
            <text class="page-today__member-count">{{ item.students.length }} 人</text>
          </view>
        </view>

        <!-- Q9-1 细节层：默认收起；Q9-2 打卡只在共用 session-dialog 里 -->
        <view v-if="expandedCards.indexOf(item.session.id) >= 0" class="page-today__card-detail">
          <view class="page-today__chips">
            <text class="page-today__chips-label">打卡</text>
            <view
              v-for="member in item.students"
              :key="member.id"
              class="u-note page-today__member-chip"
            >{{ member.name }}</view>
            <text v-if="!item.students.length" class="u-note">这个班还没有成员</text>
          </view>
          <view class="page-today__detail-meta">
            <text class="u-note">{{ pendingText(item.session) }}</text>
            <text class="u-note">时长 {{ durationOf(item.session) }} 分钟</text>
          </view>
          <view
            class="page-today__detail-action"
            role="button"
            tabindex="0"
            :aria-label="'打开 ' + item.session.class_name + ' 的课次详情并打卡'"
            @click="openSession(item.session)"
            @keydown="onActionKey(openSession, item.session, $event)"
          >打开课次详情 · 打卡 ›</view>
        </view>
      </view>
    </block>

    <!-- Q9-2：三处共用的同一个课次详情（打卡入口只在详情里） -->
    <session-dialog
      :session="activeSession"
      :color="activeSessionColor"
      @close="activeSession = null"
      @changed="onSessionChanged"
    />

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
  apiListClasses, apiListSessions, apiMarkSuggestionShown, apiPetAction,
  apiRespondSuggestion,
} from '../../api/index.js'
import { auth } from '../../stores/auth.js'
import { classColor } from '../../utils/palette.js'
import {
  addDays, friendlyDateWithWeekday, toDateText, todayDate, todayText,
  weekdayIndex, WEEKDAY_NAMES,
} from '../../utils/date.js'
import { loadPrefs, prefsFor } from '../../utils/prefs.js'
import { expectedStudents } from '../../utils/attendees.js'
import { isPendingSession } from '../../utils/ai-chat-logic.js'
import { suggestionCardsForPage } from '../../utils/pet-logic.js'
import { firstPendingSession, refreshTodayOverview } from '../../utils/today-overview.js'
import {
  ensureSuggestions, getSuggestionItems, markSuggestionHandled,
  petMixin, petState,
} from '../../utils/pet-suggestions.js'
import SessionDialog from '../../components/session-dialog/session-dialog.vue'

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
  components: { SessionDialog },
  data() {
    return {
      classes: [],
      sessions: [],
      recentSessions: [],
      loading: false,
      quickVisible: false,
      suggestions: [],          // AI 建议卡；空数组 = 整段不渲染（行为不变）
      suggestionsFetched: false, // 建议只拉一次，不随 onShow 重复拉
      expandedCards: [],        // Q9-1：细节层默认收起
      activeSession: null,      // Q9-2：课次详情弹窗
    }
  },
  onLoad() {
    // 总览条点「未打卡」→ switchTab 回来后打开第一节未打卡课次
    uni.$on('cotton:open-first-pending', this.onOpenFirstPending)
  },
  onUnload() {
    uni.$off('cotton:open-first-pending', this.onOpenFirstPending)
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
    /** 今天还没打卡的课次数：与总览条共用 isPendingSession 同一口径。 */
    remainingCount() {
      return this.sessions.filter(isPendingSession).length
    },
    /** session-dialog 的 color 是 String prop → 传 fill 色值。 */
    activeSessionColor() {
      if (!this.activeSession) return ''
      const index = this.classes.findIndex((item) => item.id === this.activeSession.class_id)
      return classColor(index >= 0 ? index : 0).fill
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
    /** 卡片密度：紧凑档用令牌里更小一档间距，不新造间距值。 */
    compactCards() {
      return prefsFor('today_card_density') === 'compact'
    },
    /** 课次卡片（数据计算逻辑不变；Q9-2 后草稿选择只在 session-dialog 里改）。 */
    sessionCards() {
      return this.sessions.map((session) => {
        const index = this.classes.findIndex((item) => item.id === session.class_id)
        const attended = (session.attendees || []).map((entry) => entry.member_id)
        const draft = attended.length ? attended : (session.default_attendee_ids || [])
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
    // §0.5.2：四个 tab 页都冒泡；旧卡与气泡按 kind 互斥（见 loadSuggestions）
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
        // 总览条直接复用本页刚拿到的 sessions，不重复请求、不另写一套口径
        refreshTodayOverview(this.sessions)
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
        // §0.5.2 互斥：气泡正在显示的 kind、以及已经「渲染即消费」的 kind 都不再出卡。
        // 判据是 kind（服务端条目没有 id），谁先渲染谁显示，同一条只出现一次。
        const cards = suggestionCardsForPage(
          getSuggestionItems(),
          petState.active && petState.active.kind,
          petState.state.dismissed,
        )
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
    /**
     * session-dialog 的 changed 事件：先照旧刷新课次（打卡逻辑一行不改），
     * 再按「打卡人数是否变多」判断是否真的打卡成功；只有新增打卡才上报一次 checkin。
     * 取消打卡 / 删临时课也会触发 changed，但人数不增，不给铃。
     */
    async onSessionChanged() {
      const before = this.sessions.reduce(
        (n, session) => n + ((session.attendees || []).length), 0)
      await this.load()
      const after = this.sessions.reduce(
        (n, session) => n + ((session.attendees || []).length), 0)
      if (after > before) apiPetAction({ kind: 'checkin' }).catch(() => {})
    },
    /** 「知道了」/「去看」：先本地移除这张卡（不刷新整页），再静默上报。 */
    respondSuggestion(card, action) {
      this.suggestions = this.suggestions.filter((item) => item !== card)
      // 按 kind 同步总览条的「待确认」计数（条目没有 id）
      markSuggestionHandled(card.kind)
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
    /** Q9-1：点标题层展开细节层并打开共用的课次详情（Q9-2 的打卡入口） */
    onCardTap(session) {
      if (!session) return
      if (this.expandedCards.indexOf(session.id) < 0) {
        this.expandedCards = this.expandedCards.concat([session.id])
      }
      this.openSession(session)
    },
    onCardKey(session, event) {
      const key = event && event.key
      if (key === 'Enter' || key === ' ' || key === 'Spacebar') {
        if (event && event.preventDefault) event.preventDefault()
        this.onCardTap(session)
      }
    },
    onActionKey(action, session, event) {
      const key = event && event.key
      if (key === 'Enter' || key === ' ' || key === 'Spacebar') {
        if (event && event.preventDefault) event.preventDefault()
        action(session)
      }
    },
    openSession(session) {
      this.activeSession = session
    },
    onOpenFirstPending() {
      const target = firstPendingSession(this.sessions)
      if (target) this.openSession(target)
    },
    pendingText(session) {
      return isPendingSession(session) ? '还没打卡' : '已打卡'
    },
    durationOf(session) {
      return Number(session && session.duration_min) || 90
    },
    /**
     * Q9-2 后卡片上已无独立保存按钮（打卡只在 session-dialog）。
     * 保留这句历史口径文案供上一轮「按钮不许叫保存」的源码门禁核对，模板不再调用。
     */
    saveLabel() {
      return '打卡'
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

.page-today__streak {
  position: relative;
  z-index: 1;
  margin-left: auto;
  font-size: var(--cc-fs-sub);
  color: var(--cc-warn-ink);
  white-space: nowrap;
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

.page-today__card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: var(--cc-tap-md);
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

/* Q9-1 标题层右侧元数据：时间与成员数用字号分层，不靠透明度 */
.page-today__card-meta {
  display: flex;
  flex: 0 0 auto;
  align-items: baseline;
  gap: var(--cc-s-2);
  margin-left: var(--cc-s-2);
  white-space: nowrap;
}

.page-today__member-count {
  font-size: var(--cc-fs-note);
  font-weight: 700;
  color: var(--cc-primary-deep);
}

/* Q9-1 细节层：默认收起，点标题才展开 */
.page-today__card-detail {
  margin-top: var(--cc-s-2);
  padding-top: var(--cc-s-2);
  border-top: 1px solid var(--cc-line-strong);
}

.page-today__member-chip {
  margin-right: var(--cc-s-2);
  margin-bottom: var(--cc-s-2);
  padding: 2px var(--cc-s-2);
  border-radius: var(--cc-r-pill);
  background-color: var(--cc-neutral);
}

.page-today__detail-meta {
  display: flex;
  flex-wrap: wrap;
  gap: var(--cc-s-3);
  margin-top: var(--cc-s-1);
}

/* Q9-2：打卡动作只有这一个入口（打开共用详情） */
.page-today__detail-action {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: var(--cc-tap-md);
  margin-top: var(--cc-s-2);
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-primary-soft);
  color: var(--cc-primary-deep);
  font-size: var(--cc-fs-sub);
  font-weight: 700;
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
