<template>
  <view v-if="session" class="u-sheet__mask" @click="close"></view>
  <view v-if="session" class="u-sheet__panel cc-session">
    <view class="u-sheet__head">
      <view class="cc-session__title">
        <view class="cc-session__dot" :style="{ backgroundColor: color }"></view>
        <text class="u-strong cc-session__name">{{ session.class_name }}</text>
        <text v-if="session.source === 'manual'" class="u-badge cc-session__manual">✎ 临时课</text>
        <text v-if="session.is_modified" class="u-badge u-badge--owner cc-session__adjusted">已调整</text>
      </view>
      <text class="u-note">{{ dateText }} · {{ timeText }}</text>
    </view>

    <view class="u-sheet__body">
      <!--
        ★ 出席（用户反馈 #5，2026-12-12）：
        「我的建议不是增加文字，而是增加打卡的图示，颜色也做区分。
          所有的打卡都统一，方便理解和定位。」
        ⇒ 与今天页卡片**用同一套图示**（.u-checkin-mark / .u-checkin-chip）：
          灰圈浅勾 = 未打卡，绿实心白勾 = 已打卡。语义靠形状+颜色，不靠文字。
      -->
      <text class="u-strong cc-session__section">打卡</text>
      <view class="cc-session__chips">
        <view
          v-for="member in students"
          :key="member.id"
          class="u-checkin-chip"
          :class="{ 'u-checkin-chip--on': attendedIds.indexOf(member.id) >= 0 }"
          role="button"
          tabindex="0"
          :aria-label="member.name + (attendedIds.indexOf(member.id) >= 0 ? ' 已打卡，点一下取消' : ' 未打卡，点一下打卡')"
          @click="toggle(member.id)"
        >
          <view
            class="u-checkin-mark"
            :class="{ 'u-checkin-mark--on': attendedIds.indexOf(member.id) >= 0 }"
          >✓</view>
          <text>{{ member.name }}</text>
        </view>
        <text v-if="!students.length" class="u-note">这个班还没有成员</text>
      </view>
      <text class="u-note cc-session__hint">已打卡 {{ attendedIds.length }} 人次</text>

      <!-- 备注 -->
      <text class="u-strong cc-session__section">备注</text>
      <view class="cc-session__note">
        <text v-if="session.note">{{ session.note }}</text>
        <text v-else class="u-note">这节课没有备注</text>
      </view>

      <!-- 调整这节课：日期 / 时间 / 时长（按钮原位反馈，不用居中 toast） -->
      <view class="cc-session__adjust">
        <text class="u-strong cc-session__section">调整这节课</text>
        <view class="u-field">
          <text class="u-field__label">上课日期</text>
          <view class="u-field__control">
            <picker mode="date" :value="form.planDate" class="cc-session__picker" @change="onDateChange">
              <view class="u-field__value">{{ form.planDate }}</view>
            </picker>
          </view>
        </view>
        <view class="u-field">
          <text class="u-field__label">上课时间</text>
          <view class="u-field__control">
            <picker mode="time" :value="form.planTime" class="cc-session__picker" @change="onTimeChange">
              <view class="u-field__value">{{ form.planTime }}</view>
            </picker>
          </view>
        </view>
        <view class="u-field">
          <text class="u-field__label">时长（分钟）</text>
          <view class="u-field__control">
            <input
              class="u-input"
              type="number"
              maxlength="3"
              placeholder="填大于 0 的分钟数"
              placeholder-class="u-field__value--placeholder"
              :value="form.durationMin"
              @input="onDurationInput" aria-label="时长（分钟）"/>
          </view>
        </view>
        <view class="cc-session__save-row">
          <button
            class="u-btn u-btn--primary u-btn--sm"
            :class="{ 'u-btn--disabled': savingAdjust }"
            :disabled="savingAdjust"
            @click="saveAdjust"
          >{{ savingAdjust ? '保存中…' : '保存调整' }}</button>
          <text
            v-if="saveHint"
            class="u-note cc-session__save-hint"
            :class="{ 'cc-session__save-hint--error': saveError }"
          >{{ saveHint }}</text>
        </view>
        <text class="u-note cc-session__hint">改完会标记「已调整」，日历和今天页都会跟着变。</text>
      </view>

      <!-- 删除临时课（只有手动补录的课能删） -->
      <view v-if="session.source === 'manual'" class="cc-session__danger">
        <button
          class="u-btn u-btn--danger u-btn--block"
          :class="{ 'u-btn--disabled': removing }"
          :disabled="removing"
          @click="remove"
        >{{ removing ? '删除中…' : '删除这节临时课' }}</button>
        <text class="u-note cc-session__hint">排课生成的课不能删（删了下次会重新出现）。</text>
      </view>
    </view>

    <view class="u-sheet__foot">
      <button class="u-btn u-btn--ghost u-btn--block" @click="close">关闭</button>
    </view>
  </view>
</template>

<script>
import { apiAddAttendee, apiDeleteSession, apiRemoveAttendee, apiUpdateSession } from '../../api/index.js'
import { friendlyDateWithWeekday } from '../../utils/date.js'
import { confirm, toast } from '../../utils/notify.js'
import { DEFAULT_CLASS_COLOR } from '../../utils/palette.js'
import { expectedStudents } from '../../utils/attendees.js'

export default {
  props: {
    /** 课次对象（/api/sessions 返回的结构）。 */
    session: { type: Object, default: null },
    /** 该课次所属班级的颜色。 */
    color: { type: String, default: DEFAULT_CLASS_COLOR },
  },
  emits: ['close', 'changed'],
  data() {
    return {
      attendedIds: [],
      removing: false,
      formSessionId: null,
      form: { planDate: '', planTime: '16:00', durationMin: 90 },
      savingAdjust: false,
      saveHint: '',
      saveError: false,
    }
  },
  computed: {
    students() {
      // ★ 2026-12-11 用户反馈 #2：按【时段级应到人】取（口径与今天页共用 utils/attendees.js）
      if (!this.session) return []
      return expectedStudents(this.session)
    },
    dateText() {
      return this.session ? friendlyDateWithWeekday(this.session.plan_date) : ''
    },
    timeText() {
      if (!this.session) return ''
      const start = String(this.session.plan_time || '').slice(0, 5)
      const duration = Number(this.session.duration_min || 90)
      const parts = start.split(':')
      const base = Number(parts[0] || 0) * 60 + Number(parts[1] || 0) + duration
      const hour = Math.floor(base / 60) % 24
      const minute = base % 60
      const end = (hour < 10 ? '0' + hour : String(hour)) + ':' + (minute < 10 ? '0' + minute : String(minute))
      return start + '–' + end
    },
  },
  watch: {
    session: {
      immediate: true,
      handler(value) {
        this.attendedIds = value
          ? (value.attendees || []).map((entry) => entry.member_id)
          : []
      },
    },
  },
  methods: {
    close() {
      this.$emit('close')
    },
    async toggle(memberId) {
      if (!this.session) return
      const attended = this.attendedIds.indexOf(memberId) >= 0
      const before = this.attendedIds.slice()
      // 先本地更新，失败再回滚（点起来要跟手）
      if (attended) {
        this.attendedIds = before.filter((id) => id !== memberId)
      } else {
        this.attendedIds = before.concat([memberId])
      }
      try {
        if (attended) {
          await apiRemoveAttendee(this.session.id, memberId)
        } else {
          await apiAddAttendee(this.session.id, memberId, {})
        }
        this.$emit('changed')
      } catch (err) {
        this.attendedIds = before
        toast(err && err.message ? err.message : '操作失败，请重试')
      }
    },
    async remove() {
      if (!this.session) return
      const ok = await confirm('删除这节临时课？打卡记录会一起消失。', {
        title: '删除临时课', confirmText: '删除', danger: true,
      })
      if (!ok) return
      this.removing = true
      try {
        await apiDeleteSession(this.session.id)
        toast('已删除')
        this.$emit('changed')
        this.close()
      } catch (err) {
        toast(err && err.message ? err.message : '删除失败，请重试')
      } finally {
        this.removing = false
      }
    },
  },
}
</script>

<style scoped>
.cc-session__title {
  display: flex;
  align-items: center;
}

.cc-session__dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  margin-right: 6px;
}

.cc-session__name {
  font-size: 18px;
  margin-right: 6px;
}

.cc-session__manual {
  background-color: var(--cc-warn-soft);
  color: var(--cc-warn-ink);
}

.cc-session__section {
  display: block;
  font-size: 16px;
  margin: 4px 0 6px;
}

.cc-session__chips {
  display: flex;
  flex-wrap: wrap;
}

.cc-session__hint {
  display: block;
  margin-top: 4px;
}

.cc-session__note {
  background-color: var(--cc-bg);
  border-radius: 8px;
  padding: 10px;
  font-size: 15px;
  color: var(--cc-text);
}

.cc-session__danger {
  margin-top: 16px;
}
</style>
