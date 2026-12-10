<template>
  <view class="u-card u-card--flat cc-quick-session">
    <view class="u-field">
      <text class="u-field__label">上哪个班</text>
      <view class="u-field__control">
        <picker
          v-if="!lockedClass"
          mode="selector"
          :range="classNames"
          :value="classIndex"
          class="cc-quick-session__picker"
          @change="onClassChange"
        >
          <view class="u-field__value">{{ selectedClass ? selectedClass.name : '请选择班级' }}</view>
        </picker>
        <text v-else class="u-field__value">{{ selectedClass ? selectedClass.name : '' }}</text>
      </view>
    </view>

    <view class="u-field">
      <text class="u-field__label">上课日期</text>
      <view class="u-field__control">
        <picker mode="date" :value="form.planDate" class="cc-quick-session__picker" @change="onDateChange">
          <view class="u-field__value">{{ form.planDate }}</view>
        </picker>
      </view>
    </view>

    <view class="u-field">
      <text class="u-field__label">上课时间</text>
      <view class="u-field__control">
        <picker mode="time" :value="form.planTime" class="cc-quick-session__picker" @change="onTimeChange">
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
          placeholder="默认按班级排课"
          placeholder-class="u-field__value--placeholder"
          :value="form.durationMin"
          @input="onDurationInput" aria-label="时长（分钟）"/>
      </view>
    </view>

    <view class="u-field cc-quick-session__who">
      <text class="u-field__label">谁来上</text>
      <view class="cc-quick-session__chips">
        <view
          v-for="member in attendeeOptions"
          :key="member.id"
          class="u-chip"
          :class="{ 'u-chip--on': form.attendeeIds.indexOf(member.id) >= 0 }"
          @click="toggleAttendee(member.id)"
        >{{ member.name }}</view>
        <text v-if="!attendeeOptions.length" class="u-note">这个班还没加成员，先去班级页加人。</text>
      </view>
    </view>
    <text class="u-note cc-quick-session__hint">不选人就按这个班的默认应到人，打卡时再逐个确认。</text>

    <view class="u-field">
      <text class="u-field__label">备注</text>
      <view class="u-field__control">
        <input
          class="u-input"
          placeholder="选填"
          placeholder-class="u-field__value--placeholder"
          :value="form.note"
          @input="onNoteInput" aria-label="备注"/>
      </view>
    </view>

    <button
      class="u-btn u-btn--primary u-btn--block"
      :class="{ 'u-btn--disabled': saving }"
      :disabled="saving"
      @click="submit"
    >{{ saving ? '保存中…' : '加这一节' }}</button>
  </view>
</template>

<script>
import { apiCreateSession } from '../../api/index.js'
import { todayText } from '../../utils/date.js'
import { toast } from '../../utils/notify.js'

export default {
  props: {
    /** 可选班级列表（/api/classes 返回的班级对象，含 enrolled_students）。 */
    classes: { type: Array, default: () => [] },
    /** 预选班级 id：班级页详情里固定到当前班，今天页不传则由用户选。 */
    classId: { type: [Number, String], default: null },
  },
  emits: ['done'],
  data() {
    return {
      saving: false,
      form: {
        classId: '',
        planDate: todayText(),
        planTime: '16:00',
        durationMin: 90,
        attendeeIds: [],
        note: '',
      },
    }
  },
  computed: {
    lockedClass() {
      return this.classId !== null && this.classId !== undefined && this.classId !== ''
    },
    selectedClass() {
      const id = this.form.classId
      return this.classes.find((item) => String(item.id) === String(id)) || null
    },
    classNames() {
      return this.classes.map((item) => item.name || '未命名班级')
    },
    classIndex() {
      const id = this.form.classId
      const index = this.classes.findIndex((item) => String(item.id) === String(id))
      return index >= 0 ? index : 0
    },
    /** 「谁来上」候选 = 所选班级的成员（后端只认本班成员，不会误加外人）。 */
    attendeeOptions() {
      return this.selectedClass ? (this.selectedClass.enrolled_students || []) : []
    },
  },
  watch: {
    classes: { immediate: true, handler() { this.init() } },
    classId: { immediate: true, handler() { this.init() } },
  },
  methods: {
    init() {
      const wanted = this.lockedClass ? this.classId : (this.classes[0] && this.classes[0].id)
      this.form.classId = wanted === null || wanted === undefined ? '' : wanted
      const cls = this.selectedClass
      this.form.durationMin = (cls && cls.duration_min) || 90
      // 换班后原先选的人可能不属于新班 → 清空，避免后端 E_NOT_ENROLLED
      this.form.attendeeIds = []
    },
    onClassChange(event) {
      const cls = this.classes[Number(event.detail.value)]
      if (!cls) return
      this.form.classId = cls.id
      this.form.durationMin = cls.duration_min || 90
      this.form.attendeeIds = []
    },
    onDateChange(event) {
      this.form.planDate = event.detail.value
    },
    onTimeChange(event) {
      this.form.planTime = event.detail.value
    },
    onDurationInput(event) {
      this.form.durationMin = event.detail.value
    },
    onNoteInput(event) {
      this.form.note = event.detail.value
    },
    toggleAttendee(id) {
      const ids = this.form.attendeeIds.slice()
      const index = ids.indexOf(id)
      if (index >= 0) {
        ids.splice(index, 1)
      } else {
        ids.push(id)
      }
      this.form.attendeeIds = ids
    },
    async submit() {
      if (!this.form.classId) {
        toast('先选一个班吧')
        return
      }
      if (!this.form.planDate || !this.form.planTime) {
        toast('把上课日期和时间选好')
        return
      }
      const duration = Number(this.form.durationMin)
      if (!Number.isFinite(duration) || duration <= 0) {
        toast('时长要填一个大于 0 的数')
        return
      }
      this.saving = true
      try {
        await apiCreateSession({
          class_id: this.form.classId,
          plan_date: this.form.planDate,
          plan_time: this.form.planTime,
          duration_min: duration,
          attendee_ids: this.form.attendeeIds,
          // 后端实际认的字段名是 member_ids：两个都带，前端契约与后端能力对齐
          member_ids: this.form.attendeeIds,
          note: this.form.note,
        })
        this.form.note = ''
        this.form.attendeeIds = []
        this.$emit('done')
      } catch (err) {
        toast(err && err.message ? err.message : '补录失败，请重试')
      } finally {
        this.saving = false
      }
    },
  },
}
</script>

<style scoped>
.cc-quick-session {
  margin-bottom: 0;
}

.cc-quick-session__picker {
  width: 100%;
}

/* 芯片行：u-field 默认同行布局放不下多个 chip，这里改成上下排 */
.cc-quick-session__who {
  display: block;
  min-height: 0;
  padding: var(--cc-s-2) 0;
  border-bottom: 1px solid var(--cc-line);
}

.cc-quick-session__who .u-field__label {
  display: block;
  margin-bottom: var(--cc-s-2);
}

.cc-quick-session__chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
}

.cc-quick-session__hint {
  display: block;
  margin: var(--cc-s-2) 0;
  color: var(--cc-text-2);
}
</style>
