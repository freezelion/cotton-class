<template>
  <view class="cc-wizard">
    <!-- 步骤指示 -->
    <view class="cc-wizard__steps">
      <view
        v-for="(label, index) in STEP_LABELS"
        :key="label"
        class="cc-wizard__step"
        :class="{ 'cc-wizard__step--on': step === index + 1 }"
        @click="gotoStep(index + 1)"
      >
        <text class="cc-wizard__step-index">{{ index + 1 }}</text>
        <text class="cc-wizard__step-text">{{ label }}</text>
      </view>
    </view>

    <!-- ── 步骤 1：场景选择引导 + 名字 + 机构 ───────── -->
    <view v-if="step === 1" class="cc-wizard__panel">
      <!-- 草案预填提示：仅 rule/llm 显示；degraded 走空白向导，不出现任何 AI 字样 -->
      <text v-if="draftNotice" class="u-note cc-intent-note">AI 按你的描述填好了，改一改再点下一步。</text>
      <!-- 场景分类引导（用户明确要求：不同家庭情况不同，填法要分类说清） -->
      <view v-if="!isEdit" class="cc-wizard__scen">
        <view class="cc-wizard__scen-head" @click="showScenarios = !showScenarios">
          <text class="u-strong">不知道怎么填？看看你的情况</text>
          <text class="cc-wizard__scen-toggle">{{ showScenarios ? '收起' : '展开' }}</text>
        </view>
        <view v-if="showScenarios" class="cc-wizard__scen-list">
          <view class="cc-wizard__scen-row"><text class="u-strong">① 固定时间</text><text class="u-note">每周固定周几上课→选星期+时间；步骤3 勾孩子，填总节数。</text></view>
          <view class="cc-wizard__scen-row"><text class="u-strong">② 灵活次数</text><text class="u-note">按次上、时间不固定→步骤3「计课方式」选「不限次」，不用填总节数。</text></view>
          <view class="cc-wizard__scen-row"><text class="u-strong">③ 一周多个时段</text><text class="u-note">如周二19:00 + 周六10:00→时段区点「＋ 加一个时段」，各自选星期和时间。</text></view>
          <view class="cc-wizard__scen-row"><text class="u-strong">④ 两个孩子共上一门课</text><text class="u-note">步骤3 一次勾两个人＝共用同一个课时池（卡片显示 ⇄），不要建两门课。</text></view>
          <view class="cc-wizard__scen-row"><text class="u-strong">⑤ 两孩同课不同时段</text><text class="u-note">建一门课加两个时段即可（仍共池）；若两人课时必须分开算，才建两门课。</text></view>
          <view class="cc-wizard__scen-row"><text class="u-strong">⑥ 缴费与单价</text><text class="u-note">填总金额+总节数，确认页算单价；金额或节数不确定就留空（显示「不限」）。</text></view>
        </view>
      </view>
      <view class="u-field">
        <text class="u-field__label">班级名称</text>
        <view class="u-field__control">
          <input
            class="u-input"
            placeholder="例如「篮球」"
            placeholder-class="u-field__value--placeholder"
            :value="form.name"
            @input="onInput('name', $event)" aria-label="班级名称"/>
        </view>
      </view>
      <view class="u-field">
        <text class="u-field__label">机构</text>
        <view class="u-field__control">
          <input
            class="u-input"
            placeholder="选填，例如「星火篮球」"
            placeholder-class="u-field__value--placeholder"
            :value="form.institution"
            @input="onInput('institution', $event)" aria-label="机构"/>
        </view>
      </view>
      <text class="u-note cc-wizard__tip">下一步再排课：每周哪几天、几点、谁在上。</text>
    </view>

    <!-- ── 步骤 2：每周几 + 时间 ────────────────── -->
    <view v-else-if="step === 2" class="cc-wizard__panel">
      <view
        v-for="(slot, slotIndex) in form.slots"
        :key="slotIndex"
        class="cc-wizard__slot"
      >
        <view class="cc-wizard__slot-head">
          <text class="u-strong">时段 {{ slotIndex + 1 }}</text>
          <text
            v-if="form.slots.length > 1"
            class="cc-wizard__slot-remove"
            @click="removeSlot(slotIndex)"
          >删除</text>
        </view>

        <text class="cc-wizard__label">每周几</text>
        <view class="cc-wizard__days">
          <view
            v-for="(name, dayIndex) in WEEKDAY_NAMES"
            :key="dayIndex"
            class="u-chip"
            :class="{ 'u-chip--on': slot.days.indexOf(dayIndex) >= 0 }"
            @click="toggleDay(slotIndex, dayIndex)"
          >{{ name }}</view>
        </view>

        <view class="u-field">
          <text class="u-field__label">上课时间</text>
          <view class="u-field__control">
            <picker
              mode="time"
              :value="slot.time"
              class="cc-wizard__picker"
              @change="onTimeChange(slotIndex, $event)"
            >
              <view class="u-field__value">{{ slot.time }}</view>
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
              :value="String(slot.duration)"
              @input="onDurationInput(slotIndex, $event)" aria-label="时长（分钟）"/>
          </view>
        </view>

        <!-- 时段级默认应到人：共享课时池 + 每时段 1对1 -->
        <view class="cc-wizard__slot-attendees">
          <text class="cc-wizard__label">这个时段谁上</text>
          <text class="u-note">单独选人时，这个时段只有这几个人上课；留空就按班级默认成员来。</text>
          <view class="cc-wizard__attendee-chips">
            <view
              v-for="member in members"
              :key="member.id"
              class="u-chip"
              :class="{ 'u-chip--on': slot.defaultAttendeeIds.indexOf(member.id) >= 0 }"
              @click="toggleSlotAttendee(slotIndex, member.id)"
            >{{ member.name }}</view>
            <text v-if="!members.length" class="u-note">还没有成员，先去「我的」添加。</text>
          </view>
        </view>
      </view>

      <button class="u-btn u-btn--ghost u-btn--block" @click="addSlot">＋ 加一个时段</button>
      <text class="u-note cc-wizard__tip">比如时段1 19:30 只有哥哥、时段2 20:00 只有弟弟 —— 1对1 的课就这么填；留空的时段按班级默认成员来。</text>
    </view>

    <!-- ── 步骤 3：班级默认成员 + 课时 ────────────── -->
    <view v-else-if="step === 3" class="cc-wizard__panel">
      <text class="cc-wizard__label">班级默认成员（可以多选）</text>
      <text class="u-note">每个时段没单独指定人时，就按这里的人来；也可以留空，让每个时段各自决定。打卡时再按人勾出席。</text>
      <view class="cc-wizard__enrolled">
        <view
          v-for="member in members"
          :key="member.id"
          class="u-chip"
          :class="{ 'u-chip--on': form.enrolledIds.indexOf(member.id) >= 0 }"
          @click="toggleEnrolled(member.id)"
        >{{ member.name }}</view>
        <text v-if="!members.length" class="u-note">还没有成员，先去「我的」添加。</text>
      </view>

      <view class="u-field">
        <text class="u-field__label">计课方式</text>
        <view class="u-field__control">
          <view class="cc-wizard__modes">
            <view
              class="u-chip"
              :class="{ 'u-chip--on': form.mode === 'sessions' }"
              @click="setMode('sessions')"
            >按课时</view>
            <view
              class="u-chip"
              :class="{ 'u-chip--on': form.mode === 'unlimited' }"
              @click="setMode('unlimited')"
            >不限次</view>
          </view>
        </view>
      </view>

      <view v-if="form.mode === 'sessions'" class="u-field">
        <text class="u-field__label">共几节</text>
        <view class="u-field__control">
          <input
            class="u-input"
            type="number"
            placeholder="例如 41"
            placeholder-class="u-field__value--placeholder"
            :value="form.totalSessions"
            @input="onInput('totalSessions', $event)" aria-label="共几节"/>
        </view>
      </view>

      <view class="u-field">
        <text class="u-field__label">金额（元）</text>
        <view class="u-field__control">
          <input
            class="u-input"
            type="number"
            placeholder="选填，整数元"
            placeholder-class="u-field__value--placeholder"
            :value="form.priceCny"
            @input="onInput('priceCny', $event)" aria-label="金额（元）"/>
        </view>
      </view>
      <text class="u-note cc-wizard__tip">金额填了就能算出单价；不填就不显示单价。</text>

      <!-- 有效期：和「共几节」是两个独立限制（到期停课 / 次数用完停课），分开写清楚 -->
      <view class="cc-wizard__period">
        <text class="cc-wizard__label">有效期（选填）</text>
        <text class="u-note">到了结束日期就停课，和上面的「共几节」是两回事：次数用完也会停。结束日期留空就是长期有效。</text>
        <view class="u-field">
          <text class="u-field__label">开始日期</text>
          <view class="u-field__control">
            <picker
              mode="date"
              :value="form.startDate"
              class="cc-wizard__picker"
              @change="onStartDateChange"
            >
              <view class="u-field__value cc-wizard__date-value">{{ form.startDate }}</view>
            </picker>
          </view>
        </view>
        <view class="u-field">
          <text class="u-field__label">结束日期</text>
          <view class="u-field__control">
            <picker
              mode="date"
              :value="form.endDate"
              class="cc-wizard__picker"
              @change="onEndDateChange"
            >
              <view class="u-field__value cc-wizard__date-value">{{ form.endDate || '长期有效（不填）' }}</view>
            </picker>
          </view>
        </view>
        <view v-if="form.endDate" class="cc-wizard__period-clear">
          <text class="u-action" @click="clearEndDate">清空结束日期</text>
        </view>
      </view>
    </view>

    <!-- ── 步骤 4：确认 ────────────────────────── -->
    <view v-else class="cc-wizard__panel">
      <view class="u-card cc-wizard__confirm">
        <text class="u-strong cc-wizard__confirm-name">{{ form.name || '（未命名）' }}</text>
        <text v-if="form.institution" class="u-note">{{ form.institution }}</text>

        <view class="cc-wizard__confirm-line">
          <text class="u-sub">未来4周共</text>
          <text class="u-key">{{ futureCount }}</text>
          <text class="u-sub">节</text>
        </view>

        <view v-if="unitPriceText" class="cc-wizard__confirm-line">
          <text class="u-sub">单价</text>
          <text class="u-key">¥{{ unitPriceText }}</text>
          <text class="u-sub">/节</text>
        </view>

        <view class="cc-wizard__confirm-line">
          <text class="u-sub">上课时间</text>
          <text class="u-strong">{{ scheduleText }}</text>
        </view>

        <view class="cc-wizard__confirm-line">
          <text class="u-sub">班级默认成员</text>
          <text class="u-strong">{{ enrolledText }}</text>
        </view>

        <view v-if="slotAttendeeText" class="cc-wizard__confirm-line">
          <text class="u-sub">各时段谁上</text>
          <text class="u-strong">{{ slotAttendeeText }}</text>
        </view>

        <view class="cc-wizard__confirm-line">
          <text class="u-sub">课时</text>
          <text class="u-strong">{{ quotaText }}</text>
        </view>

        <view class="cc-wizard__confirm-line">
          <text class="u-sub">有效期</text>
          <text class="u-strong">{{ periodText }}</text>
        </view>
      </view>

      <text class="u-note cc-wizard__footnote">
        两个孩子上同一班课请勾两个人（共用课时池），不用建两门课；1对1 的课在排课那步给每个时段单独选人。
      </text>
    </view>

    <!-- 操作条 -->
    <view class="cc-wizard__actions">
      <button
        v-if="step > 1"
        class="u-btn u-btn--ghost u-btn--block cc-wizard__back"
        @click="step = step - 1"
      >上一步</button>
      <button
        class="u-btn u-btn--primary u-btn--block"
        :class="{ 'u-btn--disabled': submitting }"
        :disabled="submitting"
        @click="next"
      >{{ submitting ? '保存中…' : (step === 4 ? (isEdit ? '保存修改' : '完成，建课') : '下一步') }}</button>
    </view>
  </view>
</template>

<script>
import { apiCreateClass, apiUpdateClass } from '../../api/index.js'
import { countSessionsInWeeks, todayText, WEEKDAY_NAMES } from '../../utils/date.js'
import { toast } from '../../utils/notify.js'

const STEP_LABELS = ['名字', '排课', '默认成员', '确认']

/** 空时段：时段级默认人留空 = 沿用班级默认成员。 */
function emptySlot() {
  return { days: [], time: '16:00', duration: 90, defaultAttendeeIds: [] }
}

/** 空表单（建课态）：开始日期与后端默认一致取今天。 */
function emptyForm() {
  return {
    name: '',
    institution: '',
    slots: [emptySlot()],
    enrolledIds: [],
    mode: 'sessions',
    totalSessions: '',
    priceCny: '',
    startDate: todayText(),
    endDate: '',
  }
}

/** 班级 → 表单初值；list/PUT 返回已带 slots_parsed 与 enrolled_student_ids。 */
function formFromClass(cls) {
  if (!cls) return emptyForm()
  const parsed = cls.slots_parsed || []
  const slots = parsed.length
    ? parsed.map((slot) => ({
        days: (slot.days || []).slice(),
        time: slot.time || '16:00',
        duration: Number(slot.duration) || 90,
        defaultAttendeeIds: (slot.default_attendee_ids || []).slice(),
      }))
    : [emptySlot()]
  return {
    name: cls.name || '',
    institution: cls.institution || '',
    mode: cls.mode === 'unlimited' ? 'unlimited' : 'sessions',
    totalSessions: cls.total_sessions === null || cls.total_sessions === undefined
      ? '' : String(cls.total_sessions),
    priceCny: cls.price_cny === null || cls.price_cny === undefined
      ? '' : String(cls.price_cny),
    enrolledIds: (cls.enrolled_student_ids || []).slice(),
    startDate: cls.start_date || '',
    endDate: cls.end_date || '',
    slots: slots,
  }
}

function cloneForm(form) {
  return JSON.parse(JSON.stringify(form))
}

/** 表单 → 后端载荷（字段名与后端一致）；建课/编辑共用同一套映射。 */
function payloadFromForm(form) {
  // 「谁在这个班上课」= 班级默认成员 + 各时段单独指定的人的并集
  const enrolled = (form.enrolledIds || []).slice()
  const slots = form.slots || []
  slots.forEach((slot) => {
    (slot.defaultAttendeeIds || []).forEach((id) => {
      if (enrolled.indexOf(id) < 0) enrolled.push(id)
    })
  })
  const total = Number(form.totalSessions)
  return {
    name: String(form.name || '').trim(),
    institution: String(form.institution || '').trim(),
    mode: form.mode,
    total_sessions: form.mode === 'unlimited'
      ? null
      : (form.totalSessions === '' || !Number.isFinite(total) ? null : total),
    price_cny: form.priceCny === '' || form.priceCny === null
      ? null : Number(form.priceCny),
    slots: slots.map((slot) => ({
      days: (slot.days || []).slice(),
      time: slot.time,
      duration: slot.duration,
      default_attendee_ids: (slot.defaultAttendeeIds || []).slice(),
    })),
    enrolled_student_ids: enrolled,
    start_date: form.startDate || null,
    end_date: form.endDate || null,
  }
}

/** PUT 哨兵语义：只返回真正变了的键；没变的键不传，显式 null 才是清空。 */
function diffPayload(original, next) {
  const changes = {}
  Object.keys(next).forEach((key) => {
    if (JSON.stringify(original[key]) !== JSON.stringify(next[key])) {
      changes[key] = next[key]
    }
  })
  return changes
}

export default {
  props: {
    /** 家庭成员（供选择默认参加人 / 上课人）。 */
    members: { type: Array, default: () => [] },
    /** 编辑态：传入要改的班级；不传 = 建课（今天页首班向导走这条）。 */
    classItem: { type: Object, default: null },
    /** 意图草案（只读产物）：只在建课态首次收到时预填一次；不传 = 空白向导。 */
    initialDraft: { type: Object, default: null },
  },
  emits: ['done', 'cancel'],
  data() {
    const form = formFromClass(this.classItem)
    return {
      STEP_LABELS: STEP_LABELS,
      WEEKDAY_NAMES: WEEKDAY_NAMES,
      step: 1,
      showScenarios: true,   // 首次进入默认展开场景引导，用户可收起（不写流程状态）
      submitting: false,
      draftApplied: false,   // 草案只预填一次，之后用户手改不再被覆盖
      draftNotice: false,    // 仅 rule/llm 显示预填提示
      form: form,
      originalForm: cloneForm(form),  // 编辑态 diff 基线：只提交改动过的字段
    }
  },
  computed: {
    isEdit() {
      return !!this.classItem
    },
    /** 未来 4 周按排课规则能排出的节数（口径与后端 (date,time) 去重一致）。 */
    futureCount() {
      return countSessionsInWeeks(this.form.slots, 4)
    },
    /** 单价文本；没有单价就返回空串（整行不渲染，**不显示 ¥0**）。 */
    unitPriceText() {
      const price = Number(this.form.priceCny)
      const total = Number(this.form.totalSessions)
      if (!Number.isFinite(price) || price <= 0) return ''
      if (!Number.isFinite(total) || total <= 0) return ''
      const unit = price / total
      if (!(unit > 0)) return ''
      return Number.isInteger(unit) ? String(unit) : unit.toFixed(2)
    },
    scheduleText() {
      const parts = this.form.slots.map((slot) => {
        const days = (slot.days || []).map((day) => WEEKDAY_NAMES[day]).join('、') || '未定'
        return days + ' ' + slot.time
      })
      return parts.join('；')
    },
    enrolledText() {
      const names = this.form.enrolledIds
        .map((id) => {
          const member = this.members.find((item) => item.id === id)
          return member ? member.name : ''
        })
        .filter((text) => text)
      return names.length ? names.join('、') : '（每个时段各自决定）'
    },
    /** 确认页展示每个时段单独指定的人；没有就不显示这一行。 */
    slotAttendeeText() {
      const parts = []
      this.form.slots.forEach((slot, index) => {
        const names = (slot.defaultAttendeeIds || [])
          .map((id) => {
            const member = this.members.find((item) => item.id === id)
            return member ? member.name : ''
          })
          .filter((text) => text)
        if (names.length) parts.push('时段' + (index + 1) + ' ' + names.join('、'))
      })
      return parts.join('；')
    },
    quotaText() {
      if (this.form.mode === 'unlimited') return '不限次'
      const total = Number(this.form.totalSessions)
      return Number.isFinite(total) && total > 0 ? total + ' 节' : '（未填）'
    },
    /** 确认页有效期文案；结束日期留空 = 长期有效。 */
    periodText() {
      const start = this.form.startDate ? this.form.startDate + ' 起' : ''
      const end = this.form.endDate ? '至 ' + this.form.endDate : '长期有效'
      return (start ? start + '，' : '') + end
    },
  },
  watch: {
    // immediate：向导打开时 initialDraft 往往已有值，普通 watch 不会触发。
    initialDraft: {
      immediate: true,
      handler(draft) {
        if (draft) this.applyInitialDraft(draft)
      },
    },
  },
  methods: {
    /**
     * 草案 → 表单（只应用一次，且只在建课态）。
     * degraded / 字段非法一律跳过：空白向导不出现 AI 字样、也不产生任何等待。
     */
    applyInitialDraft(draft) {
      if (this.isEdit || this.draftApplied || !draft || typeof draft !== 'object') return
      this.draftApplied = true
      if (draft.source !== 'rule' && draft.source !== 'llm') return
      const form = this.form
      if (draft.name) form.name = String(draft.name)
      if (draft.institution) form.institution = String(draft.institution)
      if (draft.mode === 'sessions' || draft.mode === 'unlimited') form.mode = draft.mode
      if (draft.mode === 'sessions' && draft.total_sessions != null && Number(draft.total_sessions) > 0) {
        form.totalSessions = String(draft.total_sessions)
      }
      if (draft.price_cny != null && Number(draft.price_cny) > 0) form.priceCny = String(draft.price_cny)
      if (Array.isArray(draft.enrolledIds) && draft.enrolledIds.length) {
        form.enrolledIds = draft.enrolledIds.slice()
      }
      if (Array.isArray(draft.slots) && draft.slots.length) {
        form.slots = draft.slots.map((slot) => ({
          days: Array.isArray(slot && slot.days)
            ? slot.days.filter((day) => Number.isInteger(day) && day >= 0 && day <= 6)
            : [],
          time: slot && /^([01]\d|2[0-3]):[0-5]\d$/.test(slot.time) ? slot.time : '16:00',
          duration: slot && Number(slot.duration) > 0 ? Number(slot.duration) : 90,
          defaultAttendeeIds: Array.isArray(slot && slot.defaultAttendeeIds)
            ? slot.defaultAttendeeIds.slice() : [],
        }))
      }
      this.draftNotice = true
    },
    newSlot() {
      // 时段级默认人：留空 = 沿用班级默认成员（后端三级回落到 enrolled）；
      // 单独选人 = 51talk 那种每个时段 1对1。
      return emptySlot()
    },
    /** 编辑态可直接跳到想改的分区；建课态仍逐项校验，不给跳。 */
    gotoStep(target) {
      if (this.isEdit) this.step = target
    },
    onInput(key, event) {
      this.form[key] = event.detail.value
    },
    onTimeChange(slotIndex, event) {
      this.form.slots[slotIndex].time = event.detail.value
    },
    onStartDateChange(event) {
      this.form.startDate = event.detail.value
    },
    onEndDateChange(event) {
      this.form.endDate = event.detail.value
    },
    clearEndDate() {
      this.form.endDate = ''
    },
    onDurationInput(slotIndex, event) {
      const value = Number(event.detail.value)
      this.form.slots[slotIndex].duration = Number.isFinite(value) && value > 0 ? value : 90
    },
    toggleDay(slotIndex, dayIndex) {
      const slot = this.form.slots[slotIndex]
      const index = slot.days.indexOf(dayIndex)
      if (index >= 0) {
        slot.days.splice(index, 1)
      } else {
        slot.days.push(dayIndex)
        slot.days.sort((a, b) => a - b)
      }
    },

    toggleEnrolled(memberId) {
      const index = this.form.enrolledIds.indexOf(memberId)
      if (index >= 0) {
        this.form.enrolledIds.splice(index, 1)
      } else {
        this.form.enrolledIds.push(memberId)
      }
    },
    toggleSlotAttendee(slotIndex, memberId) {
      const slot = this.form.slots[slotIndex]
      if (!slot.defaultAttendeeIds) slot.defaultAttendeeIds = []
      const index = slot.defaultAttendeeIds.indexOf(memberId)
      if (index >= 0) {
        slot.defaultAttendeeIds.splice(index, 1)
      } else {
        slot.defaultAttendeeIds.push(memberId)
      }
    },
    setMode(mode) {
      this.form.mode = mode
    },
    addSlot() {
      this.form.slots.push(this.newSlot())
    },
    removeSlot(slotIndex) {
      this.form.slots.splice(slotIndex, 1)
    },
    validateStep() {
      if (this.step === 1) {
        if (!String(this.form.name || '').trim()) {
          toast('班级名称不能为空')
          return false
        }
        return true
      }
      if (this.step === 2) {
        for (let index = 0; index < this.form.slots.length; index++) {
          if (!this.form.slots[index].days.length) {
            toast('时段 ' + (index + 1) + ' 还没选「每周几」')
            return false
          }
        }
        return true
      }
      if (this.step === 3) {
        const hasSlotAttendees = this.form.slots.some(
          (slot) => (slot.defaultAttendeeIds || []).length > 0)
        if (!this.form.enrolledIds.length && !hasSlotAttendees) {
          toast('至少选一名班级默认成员，或给每个时段指定上课的人')
          return false
        }
        if (this.form.mode === 'sessions') {
          const total = Number(this.form.totalSessions)
          if (!Number.isFinite(total) || total <= 0) {
            toast('共几节要填一个大于 0 的整数')
            return false
          }
        }
        // YYYY-MM-DD 定长，字典序即日期序；后端也有同样校验，这里先拦一道
        if (this.form.endDate && this.form.startDate && this.form.endDate < this.form.startDate) {
          toast('结束日期不能早于开始日期')
          return false
        }
        return true
      }
      return true
    },
    next() {
      if (this.submitting) return
      if (this.step === 4) {
        this.submit()
        return
      }
      if (!this.validateStep()) return
      this.step = this.step + 1
    },
    async submit() {
      this.submitting = true
      try {
        const payload = payloadFromForm(this.form)
        let data
        if (this.isEdit) {
          // 哨兵语义：只提交改动过的字段；没传的保持原值，显式 null 才清空
          const changes = diffPayload(payloadFromForm(this.originalForm), payload)
          if (!Object.keys(changes).length) {
            toast('还没有改动')
            return
          }
          data = await apiUpdateClass(this.classItem.id, changes)
          toast('已保存修改')
        } else {
          data = await apiCreateClass(payload)
          toast('班级已建好')
        }
        this.$emit('done', data && data.class ? data.class : null)
      } catch (err) {
        toast(err && err.message ? err.message : (this.isEdit ? '保存失败，请重试' : '建课失败，请重试'))
      } finally {
        this.submitting = false
      }
    },
  },
}
</script>

<style scoped>
.cc-wizard {
  display: flex;
  flex-direction: column;
}

.cc-wizard__steps {
  display: flex;
  align-items: center;
  margin-bottom: 14px;
}

.cc-wizard__step {
  display: flex;
  align-items: center;
  color: var(--cc-text-3);
  font-size: 13px;
  margin-right: 4px;
}

.cc-wizard__step--on {
  color: var(--cc-primary-deep);
  font-weight: 700;
}

.cc-wizard__step-index {
  width: 20px;
  height: 20px;
  line-height: 20px;
  text-align: center;
  border-radius: 50%;
  background-color: var(--cc-neutral-3);
  color: var(--cc-text-2);
  font-size: 12px;
  margin-right: 4px;
}

.cc-wizard__step--on .cc-wizard__step-index {
  background-color: var(--cc-primary);
  color: var(--cc-surface);
}

.cc-wizard__panel {
  padding-bottom: 4px;
}

.cc-wizard__label {
  display: block;
  font-size: 15px;
  color: var(--cc-text-2);
  margin: 10px 0 6px;
}

.cc-wizard__days,
.cc-wizard__defaults,
.cc-wizard__enrolled,
.cc-wizard__modes,
.cc-wizard__attendee-chips {
  display: flex;
  flex-wrap: wrap;
}

.cc-wizard__slot {
  background-color: var(--cc-bg);
  border-radius: 8px;
  padding: 10px;
  margin-bottom: 10px;
}

.cc-wizard__slot-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.cc-wizard__slot-remove {
  font-size: 14px;
  color: var(--cc-danger);
  padding: 4px 6px;
}

.cc-wizard__slot-attendees {
  margin-top: var(--cc-s-2);
  padding-top: var(--cc-s-2);
  border-top: 1px solid var(--cc-line);
}

.cc-wizard__picker {
  width: 100%;
}

.cc-wizard__date-value {
  display: flex;
  align-items: center;
  min-height: var(--cc-tap-md);
}

.cc-wizard__period {
  margin-top: var(--cc-s-3);
  padding-top: var(--cc-s-2);
  border-top: 1px solid var(--cc-line);
}

.cc-wizard__period > .u-note {
  display: block;
  margin-bottom: var(--cc-s-2);
}

.cc-wizard__period-clear {
  display: flex;
  justify-content: flex-end;
}

.cc-wizard__tip {
  display: block;
  margin-top: 8px;
}

/* 草案预填提示（令牌色，不新建设计系统） */
.cc-intent-note {
  display: block;
  margin-bottom: var(--cc-s-2);
  color: var(--cc-primary-deep);
}

.cc-wizard__confirm {
  background-color: var(--cc-bg);
}

.cc-wizard__confirm-name {
  display: block;
  font-size: 19px;
  margin-bottom: 2px;
}

.cc-wizard__confirm-line {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  margin-top: 8px;
}

.cc-wizard__confirm-line .u-key {
  margin: 0 5px;
}

.cc-wizard__footnote {
  display: block;
  margin-top: 10px;
  padding: 8px 10px;
  border-radius: 6px;
  background-color: var(--cc-primary-soft-2);
  color: var(--cc-primary-deep);
}

.cc-wizard__actions {
  position: sticky;
  bottom: 0;
  background-color: var(--cc-surface);
  padding-top: 10px;
  margin-top: 10px;
  border-top: 1px solid var(--cc-line-strong);
}

.cc-wizard__back {
  margin-bottom: 8px;
}

/* ── 场景分类引导 ── */
.cc-wizard__scen {
  margin-bottom: 12px;
  background-color: var(--cc-warn-soft);
  border-radius: 12px;
  padding: 10px 12px;
}
.cc-wizard__scen-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.cc-wizard__scen-toggle {
  font-size: 13px;
  color: var(--cc-warn-ink);
}
.cc-wizard__scen-list {
  margin-top: 6px;
}
.cc-wizard__scen-row {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 6px 0;
  border-bottom: 1px solid var(--cc-line-warm);
}
.cc-wizard__scen-row:last-child {
  border-bottom: none;
}
</style>
