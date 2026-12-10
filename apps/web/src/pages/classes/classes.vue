<template>
  <view class="u-page page-classes">
    <view class="u-hero page-classes__hero">
      <view class="u-hero__text">
        <text class="u-hero__title">班级</text>
        <text class="u-hero__sub">{{ classes.length }} 个班</text>
      </view>
      <image class="u-hero__mascot" src="/static/cotton/cotton_mascot_smile.webp" mode="aspectFit" />
    </view>

    <view class="page-classes__filter">
      <view
        class="u-chip"
        :class="{ 'u-chip--on': showArchived }"
        @click="toggleArchived"
      >显示已归档</view>
      <button class="u-btn u-btn--primary page-classes__add" @click="openWizard">＋ 新增</button>
    </view>

    <view v-if="!classes.length && !loading" class="u-empty page-classes__empty">
      <text class="u-empty__title">还没有班级</text>
      <text class="u-empty__desc">建一门课，开始记课时。</text>
      <button class="u-btn u-btn--soft page-classes__quick" @click="openWizard">＋ 新增班级</button>
    </view>

    <class-card
      v-for="(item, index) in classes"
      :key="item.id"
      :item="item"
      :color="colorOf(index)"
      :soft="softOf(index)"
      :warn-threshold="warnThreshold"
      @open="openDetail"
      @edit="openEdit"
    />

    <!-- ── 建课向导 ─────────────────────────────── -->
    <view v-if="wizardVisible" class="u-sheet__mask" @click="closeWizard"></view>
    <view v-if="wizardVisible" class="u-sheet__panel page-classes__sheet">
      <view class="u-sheet__head">
        <text class="u-strong">新增班级</text>
        <text class="u-note">四步走完：名字 → 排课 → 默认成员 → 确认</text>
      </view>
      <view class="u-sheet__body">
        <class-wizard :members="members" @done="onWizardDone" />
      </view>
    </view>

    <!-- ── 编辑班级：复用建课向导表单，保存时只提交改动字段 ── -->
    <view v-if="editClass" class="u-sheet__mask" @click="closeEdit"></view>
    <view v-if="editClass" class="u-sheet__panel page-classes__sheet">
      <view class="u-sheet__head">
        <text class="u-strong">编辑「{{ editClass.name }}」</text>
        <text class="u-note">想改哪块点哪块，保存时只提交改过的内容。</text>
      </view>
      <view class="u-sheet__body">
        <class-wizard
          :members="members"
          :class-item="editClass"
          @done="onEditDone"
        />
      </view>
    </view>

    <!-- ── 班级详情 ─────────────────────────────── -->
    <view v-if="detail" class="u-sheet__mask" @click="closeDetail"></view>
    <view v-if="detail" class="u-sheet__panel page-classes__sheet">
      <!-- 详情头图：同款 banner 放大 100px（命中→插画；未命中→马卡龙淡底色块） -->
      <view class="page-classes__detail-banner" :style="detailCover ? '' : { backgroundColor: detailSoft }">
        <image v-if="detailCover" class="page-classes__detail-banner-img" :src="detailCover" mode="aspectFill" />
      </view>
      <view class="u-sheet__head">
        <text class="u-strong">{{ detail.name }}</text>
        <text class="u-note">{{ detail.institution || '未填机构' }}</text>
      </view>
      <view class="u-sheet__body">
        <!-- 课表 -->
        <text class="u-strong page-classes__section">课表</text>
        <view class="page-classes__schedule">
          <view v-for="(slot, index) in detail.slots_parsed || []" :key="index" class="page-classes__slot">
            <text class="u-strong">{{ daysText(slot.days) }}</text>
            <text class="u-sub">{{ slot.time }} · {{ slot.duration }} 分钟</text>
            <text class="u-note" v-if="(slot.default_attendee_ids || []).length">
              默认：{{ namesOf(slot.default_attendee_ids) }}
            </text>
            <text class="u-note" v-else>默认：全部上课的人</text>
          </view>
          <text v-if="!(detail.slots_parsed || []).length" class="u-note">还没有排课</text>
        </view>

        <!-- 有效期：和课时是两回事（到期停课 / 次数用完停课），单独一块可改 -->
        <text class="u-strong page-classes__section">有效期</text>
        <text class="u-note page-classes__section-note">结束日期到了就停课，和「共几节」的次数限制分开算；留空就是长期有效。</text>
        <view class="u-card page-classes__period-form">
          <view class="u-field">
            <text class="u-field__label">开始日期</text>
            <view class="u-field__control">
              <picker
                mode="date"
                :value="periodForm.startDate"
                class="page-classes__picker"
                @change="onPeriodDateChange('startDate', $event)"
              >
                <view class="u-field__value page-classes__date-value">{{ periodForm.startDate }}</view>
              </picker>
            </view>
          </view>
          <view class="u-field">
            <text class="u-field__label">结束日期</text>
            <view class="u-field__control">
              <picker
                mode="date"
                :value="periodForm.endDate"
                class="page-classes__picker"
                @change="onPeriodDateChange('endDate', $event)"
              >
                <view class="u-field__value page-classes__date-value">{{ periodForm.endDate || '长期有效（不填）' }}</view>
              </picker>
            </view>
          </view>
          <view class="page-classes__period-actions">
            <text v-if="periodForm.endDate" class="u-action" @click="clearPeriodEnd">清空结束日期</text>
            <button
              class="u-btn u-btn--primary u-btn--sm"
              :class="{ 'u-btn--disabled': savingPeriod }"
              :disabled="savingPeriod"
              @click="savePeriod"
            >{{ savingPeriod ? '保存中…' : '保存有效期' }}</button>
          </view>
        </view>

        <!-- 缴费流水 -->
        <text class="u-strong page-classes__section">缴费流水</text>
        <view class="page-classes__pay-summary">
          <text class="u-sub">共 {{ paymentSummary.payment_count || 0 }} 笔 · 合计 ¥{{ paymentSummary.total_amount || 0 }}</text>
        </view>
        <view v-for="payment in payments" :key="payment.id" class="page-classes__pay">
          <view class="u-col">
            <text class="u-strong">¥{{ payment.amount_cny }}</text>
            <text class="u-note">{{ payment.paid_at }}{{ payment.note ? ' · ' + payment.note : '' }}</text>
          </view>
        </view>
        <text v-if="!payments.length" class="u-note">还没有缴费记录。</text>

        <button
          class="u-btn u-btn--ghost u-btn--block page-classes__pay-add"
          @click="payFormOpen = !payFormOpen"
        >{{ payFormOpen ? '收起' : '＋ 记一笔' }}</button>

        <view v-if="payFormOpen" class="u-card page-classes__pay-form">
          <view class="u-field">
            <text class="u-field__label">金额（元）</text>
            <view class="u-field__control">
              <input
                class="u-input"
                type="number"
                placeholder="整数元"
                placeholder-class="u-field__value--placeholder"
                :value="payForm.amount"
                @input="onPayInput('amount', $event)"
              />
            </view>
          </view>
          <view class="u-field">
            <text class="u-field__label">缴费日期</text>
            <view class="u-field__control">
              <picker
                mode="date"
                :value="payForm.paidAt"
                class="page-classes__picker"
                @change="onPayDateChange"
              >
                <view class="u-field__value">{{ payForm.paidAt }}</view>
              </picker>
            </view>
          </view>
          <view class="u-field">
            <text class="u-field__label">备注</text>
            <view class="u-field__control">
              <input
                class="u-input"
                placeholder="选填"
                placeholder-class="u-field__value--placeholder"
                :value="payForm.note"
                @input="onPayInput('note', $event)"
              />
            </view>
          </view>
          <button
            class="u-btn u-btn--primary u-btn--block"
            :class="{ 'u-btn--disabled': savingPayment }"
            :disabled="savingPayment"
            @click="savePayment"
          >{{ savingPayment ? '保存中…' : '保存这一笔' }}</button>
        </view>

        <!-- 补录临时课 -->
        <text class="u-strong page-classes__section">补录临时课</text>
        <text class="u-note page-classes__section-note">
          临时补录的一节课也会算课时，日历上显示为虚线 ✎，可以单独删掉。
        </text>
        <button
          class="u-btn u-btn--ghost u-btn--block page-classes__pay-add"
          @click="manualFormOpen = !manualFormOpen"
        >{{ manualFormOpen ? '收起' : '＋ 补录一节临时课' }}</button>

        <view v-if="manualFormOpen" class="u-card page-classes__pay-form">
          <view class="u-field">
            <text class="u-field__label">上课日期</text>
            <view class="u-field__control">
              <picker
                mode="date"
                :value="manualForm.planDate"
                class="page-classes__picker"
                @change="onManualDateChange"
              >
                <view class="u-field__value">{{ manualForm.planDate }}</view>
              </picker>
            </view>
          </view>
          <view class="u-field">
            <text class="u-field__label">上课时间</text>
            <view class="u-field__control">
              <picker
                mode="time"
                :value="manualForm.planTime"
                class="page-classes__picker"
                @change="onManualTimeChange"
              >
                <view class="u-field__value">{{ manualForm.planTime }}</view>
              </picker>
            </view>
          </view>
          <view class="u-field">
            <text class="u-field__label">备注</text>
            <view class="u-field__control">
              <input
                class="u-input"
                placeholder="选填"
                placeholder-class="u-field__value--placeholder"
                :value="manualForm.note"
                @input="onManualInput('note', $event)"
              />
            </view>
          </view>
          <button
            class="u-btn u-btn--primary u-btn--block"
            :class="{ 'u-btn--disabled': savingManual }"
            :disabled="savingManual"
            @click="saveManual"
          >{{ savingManual ? '保存中…' : '补录这一节' }}</button>
        </view>
      </view>
      <view class="u-sheet__foot">
        <button
          class="u-btn u-btn--danger u-btn--block"
          :class="{ 'u-btn--disabled': archiving }"
          :disabled="archiving"
          @click="archive"
        >{{ archiving ? '处理中…' : '归档这个班' }}</button>
        <text class="u-note page-classes__archive-note">归档是软删除：历史打卡和缴费都留着，随时能查。</text>
      </view>
    </view>
  </view>
</template>

<script>
import {
  apiAddClassPayment, apiArchiveClass, apiCreateSession, apiListClassPayments,
  apiListClasses, apiGetSettings, apiUpdateClass,
} from '../../api/index.js'
import { auth } from '../../stores/auth.js'
import { classColor, softFill } from '../../utils/palette.js'
import { matchCover } from '../../utils/covers.js'
import { todayText, WEEKDAY_NAMES } from '../../utils/date.js'
import { confirm, toast } from '../../utils/notify.js'

export default {
  data() {
    return {
      classes: [],
      showArchived: false,
      loading: false,
      warnThreshold: 3,
      wizardVisible: false,
      editClass: null,
      detail: null,
      payments: [],
      paymentSummary: {},
      payFormOpen: false,
      savingPayment: false,
      archiving: false,
      payForm: { amount: '', paidAt: todayText(), note: '' },
      savingPeriod: false,
      periodForm: { startDate: todayText(), endDate: '' },
      manualFormOpen: false,
      savingManual: false,
      manualForm: { planDate: todayText(), planTime: '16:00', note: '' },
    }
  },
  computed: {
    members() {
      return auth.members || []
    },
    /** 详情弹层头图：按班级名匹配插画；未命中回落该班序号淡底色块。 */
    detailCover() {
      return this.detail ? matchCover(this.detail.name) : null
    },
    detailIndex() {
      if (!this.detail) return 0
      const index = this.classes.findIndex((item) => item.id === this.detail.id)
      return index >= 0 ? index : 0
    },
    detailSoft() {
      return softFill(this.detailIndex)
    },
  },
  onShow() {
    this.load()
  },
  methods: {
    async load() {
      this.loading = true
      try {
        const [classRes, settingRes] = await Promise.all([
          apiListClasses(this.showArchived ? { include_archived: true } : {}),
          apiGetSettings(),
        ])
        this.classes = (classRes && classRes.classes) || []
        if (settingRes && settingRes.settings) {
          this.warnThreshold = Number(settingRes.settings.warn_sessions_threshold)
        }
      } catch (err) {
        // 请求层已提示
      } finally {
        this.loading = false
      }
    },
    colorOf(index) {
      // class-card 的 color 是 String prop → 传 fill（色点/色带用鲜色）
      return classColor(index).fill
    },
    softOf(index) {
      // banner 未命中插画时的淡底（fill 压白 15%，ink 字 ≥4.5:1）
      return softFill(index)
    },
    toggleArchived() {
      this.showArchived = !this.showArchived
      this.load()
    },
    openWizard() {
      this.wizardVisible = true
    },
    closeWizard() {
      this.wizardVisible = false
    },
    onWizardDone() {
      this.wizardVisible = false
      this.load()
    },
    openEdit(item) {
      this.detail = null
      this.editClass = item
    },
    closeEdit() {
      this.editClass = null
    },
    onEditDone() {
      this.editClass = null
      this.load()
    },
    async openDetail(item) {
      this.detail = item
      this.payments = []
      this.paymentSummary = item.payment_summary || {}
      this.payFormOpen = false
      this.manualFormOpen = false
      this.payForm = { amount: '', paidAt: todayText(), note: '' }
      this.periodForm = {
        startDate: item.start_date || todayText(),
        endDate: item.end_date || '',
      }
      try {
        const data = await apiListClassPayments(item.id)
        this.payments = (data && data.payments) || []
        this.paymentSummary = (data && data.summary) || this.paymentSummary
      } catch (err) {
        // 拉不到流水不挡住其它内容
      }
    },
    closeDetail() {
      this.detail = null
      this.payments = []
    },
    daysText(days) {
      return (days || []).map((day) => WEEKDAY_NAMES[day]).join('、') || '未定'
    },
    namesOf(ids) {
      return (ids || []).map((id) => {
        const member = this.members.find((item) => item.id === id)
        return member ? member.name : ''
      }).filter((text) => text).join('、')
    },
    onPeriodDateChange(key, event) {
      this.periodForm[key] = event.detail.value
    },
    clearPeriodEnd() {
      this.periodForm.endDate = ''
    },
    async savePeriod() {
      if (!this.detail) return
      const start = this.periodForm.startDate || ''
      const end = this.periodForm.endDate || ''
      if (end && start && end < start) {
        toast('结束日期不能早于开始日期')
        return
      }
      // 哨兵语义：只提交改动过的字段；没传的保持原值，end_date 传 null = 清空
      const payload = {}
      if (start !== (this.detail.start_date || '')) payload.start_date = start || null
      if (end !== (this.detail.end_date || '')) payload.end_date = end || null
      if (!Object.keys(payload).length) {
        toast('有效期没有改动')
        return
      }
      this.savingPeriod = true
      try {
        const data = await apiUpdateClass(this.detail.id, payload)
        const updated = data && data.class ? data.class : null
        if (updated) this.detail = updated
        toast(updated && updated.end_date ? '有效期已保存' : '已改为长期有效')
        this.load()
      } catch (err) {
        toast(err && err.message ? err.message : '保存失败，请重试')
      } finally {
        this.savingPeriod = false
      }
    },
    onPayInput(key, event) {
      this.payForm[key] = event.detail.value
    },
    onPayDateChange(event) {
      this.payForm.paidAt = event.detail.value
    },
    async savePayment() {
      const amount = Number(this.payForm.amount)
      if (!Number.isFinite(amount) || amount < 0) {
        toast('金额要填一个不小于 0 的整数')
        return
      }
      this.savingPayment = true
      try {
        const data = await apiAddClassPayment(this.detail.id, {
          amount_cny: amount,
          paid_at: this.payForm.paidAt,
          note: this.payForm.note,
        })
        this.payments = (data && data.payments) || this.payments
        this.paymentSummary = (data && data.summary) || this.paymentSummary
        this.payFormOpen = false
        this.payForm = { amount: '', paidAt: todayText(), note: '' }
        toast('已记一笔')
        this.load()
      } catch (err) {
        toast(err && err.message ? err.message : '保存失败，请重试')
      } finally {
        this.savingPayment = false
      }
    },
    onManualInput(key, event) {
      this.manualForm[key] = event.detail.value
    },
    onManualDateChange(event) {
      this.manualForm.planDate = event.detail.value
    },
    onManualTimeChange(event) {
      this.manualForm.planTime = event.detail.value
    },
    async saveManual() {
      if (!this.detail) return
      this.savingManual = true
      try {
        await apiCreateSession({
          class_id: this.detail.id,
          plan_date: this.manualForm.planDate,
          plan_time: this.manualForm.planTime,
          note: this.manualForm.note,
        })
        this.manualFormOpen = false
        this.manualForm = { planDate: todayText(), planTime: '16:00', note: '' }
        toast('已补录一节临时课')
        this.load()
      } catch (err) {
        toast(err && err.message ? err.message : '补录失败，请重试')
      } finally {
        this.savingManual = false
      }
    },
    async archive() {
      if (!this.detail) return
      const ok = await confirm(
        '归档「' + this.detail.name + '」？历史打卡和缴费都会保留，只是这个班不再出现在日历和今天。',
        { title: '归档班级', confirmText: '归档', danger: true }
      )
      if (!ok) return
      this.archiving = true
      try {
        await apiArchiveClass(this.detail.id)
        toast('已归档')
        this.closeDetail()
        this.load()
      } catch (err) {
        toast(err && err.message ? err.message : '归档失败，请重试')
      } finally {
        this.archiving = false
      }
    },
  },
}
</script>

<style scoped>
.page-classes__filter {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.page-classes__add {
  min-width: 100px;
  padding: 0 14px;
  font-size: 16px;
}

/* ── 详情弹层头图（100px，同款 banner 放大）── */
.page-classes__detail-banner {
  flex: 0 0 auto;
  height: 100px;
  overflow: hidden;
}

.page-classes__detail-banner-img {
  display: block;
  width: 100%;
  height: 100px;
}

.page-classes__empty {
  background-color: var(--cc-surface);
  border-radius: 10px;
  padding: 36px 12px;
}

.page-classes__quick {
  margin: 8px auto 0;
  min-width: 150px;
}

.page-classes__sheet {
  max-height: 88vh;
}

.page-classes__section {
  display: block;
  margin: 12px 0 6px;
  font-size: 16px;
}

.page-classes__section-note {
  display: block;
  margin-bottom: 6px;
}

.page-classes__schedule {
  background-color: var(--cc-bg);
  border-radius: 8px;
  padding: 10px;
}

.page-classes__slot {
  display: flex;
  flex-direction: column;
  padding: 5px 0;
}

.page-classes__pay-summary {
  margin-bottom: 6px;
}

.page-classes__pay {
  display: flex;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid var(--cc-line-strong);
}

.page-classes__pay-add {
  margin-top: 12px;
}

.page-classes__pay-form {
  background-color: var(--cc-bg);
  margin-top: 8px;
}

.page-classes__picker {
  width: 100%;
}

.page-classes__date-value {
  display: flex;
  align-items: center;
  min-height: var(--cc-tap-md);
}

.page-classes__period-form {
  background-color: var(--cc-bg);
}

.page-classes__period-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--cc-s-3);
  margin-top: var(--cc-s-2);
}

.page-classes__archive-note {
  display: block;
  text-align: center;
  margin-top: 6px;
}

/* 对比度 ≥4.5:1（§113 §7.5）：本页及其卡片内提示字/徽标统一加深 */
.page-classes :deep(.u-note) {
  color: var(--cc-text-2);
}

.page-classes :deep(.u-badge--plain) {
  color: var(--cc-text-2);
}

.page-classes :deep(.u-badge--shared) {
  color: var(--cc-accent-deep);
}
</style>
