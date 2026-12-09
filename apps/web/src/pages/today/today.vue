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
      <view class="page-today__head">
        <text class="u-title">{{ dateText }}</text>
        <text class="u-sub page-today__head-sub">{{ weekdayText }}</text>
      </view>

      <view v-if="!sessions.length" class="u-empty page-today__empty">
        <text class="u-empty__title">今天没有课</text>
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
import { friendlyDateWithWeekday, todayText, weekdayIndex, WEEKDAY_NAMES } from '../../utils/date.js'
import { toast } from '../../utils/notify.js'

export default {
  data() {
    return {
      classes: [],
      sessions: [],
      drafts: {},
      savingId: 0,
      loading: false,
    }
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
        const [classRes, sessionRes] = await Promise.all([
          apiListClasses(),
          apiListSessions({ from: today, to: today }),
        ])
        this.classes = (classRes && classRes.classes) || []
        this.sessions = (sessionRes && sessionRes.sessions) || []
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
        await this.load()
      } catch (err) {
        toast(err && err.message ? err.message : '保存失败，请重试')
      } finally {
        this.savingId = 0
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
.page-today__head {
  margin-bottom: 24rpx;
}

.page-today__head-sub {
  display: block;
  margin-top: 4rpx;
  color: #8B929C;
}

.page-today__guide-head {
  margin-bottom: 24rpx;
}

.page-today__guide-sub {
  display: block;
  margin-top: 8rpx;
  color: #8B929C;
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
  background-color: #FDF3E0;
  color: #8A5A12;
}

.page-today__time {
  font-size: 32rpx;
  color: #5A6069;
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
</style>
