<template>
  <!-- ⚠️ tabindex="-1"：本页内容比其它页长（会形成可滚动区域），
       键盘/读屏用户需要能聚焦进滚动区，否则 axe 判 scrollable-region-focusable。 -->
  <view class="u-page page-classes" tabindex="-1">
    <view class="u-hero page-classes__hero">
      <view class="u-hero__text">
        <text class="u-hero__title">班级</text>
        <text class="u-hero__sub">{{ classes.length }} 个班</text>
      </view>
      <pet-mascot :mood="petMood" :stage="petStage" :bubble="petBubble" :badge="petBadge" @open="onPetOpen" @dismiss="onPetDismiss" @pet="onPetPetted" />
    </view>

    <!-- Q9-3：今日总览条 -->
    <overview-bar />

    <view class="page-classes__filter">
      <view
        class="u-chip"
        :class="{ 'u-chip--on': showArchived }"
        @click="toggleArchived"
      >显示已归档</view>
      <view class="page-classes__filter-actions">
        <button class="u-btn u-btn--primary page-classes__add" @click="openWizard">＋ 新增</button>
        <!-- 意图入口：只产草案，确认权仍在建课向导手里 -->
        <button
          class="u-btn u-btn--ghost u-btn--sm page-classes__intent"
          aria-label="拍课表或说一句生成建课草案"
          @click="openIntent"
        >📷 拍课表 / 说一句</button>
      </view>
    </view>

    <!-- ── 意图入口小面板：可打字，也可 🎙 说话（结果只回填输入框）── -->
    <view v-if="intentVisible" class="u-sheet__mask" @click="closeIntent"></view>
    <view v-if="intentVisible" class="u-sheet__panel page-classes__intent-sheet">
      <view class="u-sheet__head">
        <text class="u-strong">📷 拍课表 / 说一句</text>
        <text class="u-note">写一句要建的课，或拍张课表；生成后还要在向导里点「完成，建课」才会保存。</text>
      </view>
      <view class="u-sheet__body">
        <textarea
          class="u-input page-classes__intent-input"
          :value="intentText"
          placeholder="篮球 每周二四 19:30 90分钟 小棉和小虎"
          placeholder-class="u-field__value--placeholder"
          aria-label="把课表描述出来，或说一句你要建什么课"
          @input="onIntentInput"
        />
        <text class="u-note page-classes__intent-hint">示例：篮球 每周二四 19:30 90分钟 小棉和小虎</text>
        <view class="page-classes__intent-actions">
          <button
            class="u-btn u-btn--ghost u-btn--sm page-classes__intent-pick"
            aria-label="选择课表图片"
            @click="chooseIntentImage"
          >📷 选图片</button>
          <!-- 🎙 说话：录音是独立动作，结果只回填输入框，不自动生成草案 -->
          <button
            class="u-btn u-btn--sm cc-intent-voice-btn"
            :class="recording ? 'u-btn--primary' : 'u-btn--ghost'"
            aria-label="说话录音，识别后填入输入框，最多 15 秒"
            @click="onRecordTap"
          >{{ recording ? '⏹ 停止 ' + recordTimeText : '🎙 说话' }}</button>
          <button
            class="u-btn u-btn--primary page-classes__intent-submit"
            :class="{ 'u-btn--disabled': drafting }"
            :disabled="drafting"
            aria-label="根据描述生成建课草案"
            @click="generateDraft"
          >{{ drafting ? '生成中…' : '生成草案' }}</button>
        </view>
        <!-- 录音状态：aria-live 告知读屏用户；提示用 u-note，不是 toast -->
        <text class="u-note cc-intent-record-status" aria-live="polite">{{ recording ? '正在录音，说完点停止（最多 15 秒）' : '也可以点「🎙 说话」，识别的文字会填进上面的输入框，可再修改。' }}</text>
      </view>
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
      @archive="archiveClass"
      @restore="restoreClass"
    />

    <!-- ── 建课向导 ─────────────────────────────── -->
    <view v-if="wizardVisible" class="u-sheet__mask" @click="closeWizard"></view>
    <view v-if="wizardVisible" class="u-sheet__panel page-classes__sheet">
      <view class="u-sheet__head">
        <text class="u-strong">新增班级</text>
        <text class="u-note">四步走完：名字 → 排课 → 默认成员 → 确认</text>
      </view>
      <view class="u-sheet__body">
        <class-wizard :members="members" :initial-draft="intentDraft" @done="onWizardDone" />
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
      <!-- 清单#4：详情头图同卡片，统一色块（原插画混排两套长相） -->
      <view class="page-classes__detail-banner" :style="{ backgroundColor: detailSoft }"></view>
      <view class="u-sheet__head">
        <view class="page-classes__detail-head">
          <view class="page-classes__detail-title">
            <text class="u-strong">{{ detail.name }}</text>
            <text class="u-note">{{ detail.institution || '未填机构' }}</text>
          </view>
          <!-- 🚨 2026-12-11 用户反馈 #6「在班级还是没有办法编辑课程」：
               卡片右上角那个小「编辑」太隐蔽，用户找不到 → 详情面板里给一个明确按钮。 -->
          <button class="u-btn u-btn--soft u-btn--sm" @click="openEdit(detail)">编辑这门课</button>
        </view>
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

        <!-- 课次：🚨 2026-12-11 用户反馈 #6「在班级还是没有办法编辑课程」——
             班级页原来只能改「这门课」，改不了「某一节课」（改时间/打卡）。
             这里列出该班最近课次，点开用同一个 session-dialog 改。 -->
        <text class="u-strong page-classes__section">最近课次</text>
        <text class="u-note page-classes__section-note">点某一节课可以改时间、补打卡。</text>
        <view class="page-classes__sessions">
          <view
            v-for="item in detailSessions"
            :key="item.id"
            class="page-classes__session"
            @click="openSession(item)"
          >
            <text class="u-strong">{{ item.plan_date }} {{ String(item.plan_time || '').slice(0, 5) }}</text>
            <text class="u-note">{{ item.attended_count ? '已打卡 ' + item.attended_count + ' 人次' : '还没打卡' }}</text>
          </view>
          <text v-if="!detailSessions.length" class="u-note">还没有课次</text>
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
                @input="onPayInput('amount', $event)" aria-label="金额（元）"/>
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
                @input="onPayInput('note', $event)" aria-label="备注"/>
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

        <!-- 补录表单抽成组件，今天页复用同一套；班级页固定到当前详情班 -->
        <quick-session
          v-if="manualFormOpen && detail"
          :classes="[detail]"
          :class-id="detail.id"
          @done="onManualDone"
        />
      </view>
      <view class="u-sheet__foot">
        <!-- ★ 2026-12-13 修复「归档以后没办法取消归档」：详情弹层也做双向按钮 -->
        <button
          v-if="detail.status === 'archived'"
          class="u-btn u-btn--soft u-btn--block"
          :class="{ 'u-btn--disabled': archiving }"
          :disabled="archiving"
          @click="restore"
        >{{ archiving ? '处理中…' : '恢复这个班' }}</button>
        <button
          v-else
          class="u-btn u-btn--danger u-btn--block"
          :class="{ 'u-btn--disabled': archiving }"
          :disabled="archiving"
          @click="archive"
        >{{ archiving ? '处理中…' : '归档这个班' }}</button>
        <text class="u-note page-classes__archive-note">{{ detail.status === 'archived' ? '恢复后这个班会重新出现在班级、日历和今天。' : '归档是软删除：历史打卡和缴费都留着，随时能查、也能恢复。' }}</text>
      </view>
    </view>

    <!-- 班级页里改课次：复用日历页同一个 session-dialog（改时间/补打卡） -->
    <session-dialog
      :session="activeSession"
      :color="activeSessionColor"
      @close="activeSession = null"
      @changed="load(); loadDetailSessions(detail)"
    />
  </view>
</template>

<script>
import {
  apiAddClassPayment, apiArchiveClass, apiRestoreClass, apiDraftIntent, apiListClassPayments,
  apiListClasses, apiListSessions, apiGetSettings, apiTranscribeAudio, apiUpdateClass,
} from '../../api/index.js'
import { auth } from '../../stores/auth.js'
import { classColor, softFill } from '../../utils/palette.js'
import { todayText, WEEKDAY_NAMES } from '../../utils/date.js'
import { confirm, toast } from '../../utils/notify.js'
import { isRecording, startRecording, stopRecording } from '../../utils/recorder.js'
import { petMixin, setPetBubbleEnabled } from '../../utils/pet-suggestions.js'
import { refreshTodayOverview } from '../../utils/today-overview.js'
import SessionDialog from '../../components/session-dialog/session-dialog.vue'

/**
 * 选中的图片 → base64（不含 data: 前缀）。
 * H5 的 chooseImage 返回临时 blob URL，用 FileReader 读；小程序用文件系统读。
 * 任何一步失败都由调用方静默清空，不影响文字提交。
 */
function readImageBase64(filePath) {
  // #ifdef H5
  return fetch(filePath)
    .then((res) => res.blob())
    .then((blob) => new Promise((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(String(reader.result || '').split(',')[1] || '')
      reader.onerror = () => reject(new Error('读取图片失败'))
      reader.readAsDataURL(blob)
    }))
  // #endif
  // #ifndef H5
  return new Promise((resolve, reject) => {
    uni.getFileSystemManager().readFile({
      filePath: filePath,
      encoding: 'base64',
      success: (res) => resolve(res.data || ''),
      fail: (err) => reject(err),
    })
  })
  // #endif
}

export default {
  mixins: [petMixin],
  data() {
    return {
      classes: [],
      showArchived: false,
      loading: false,
      warnThreshold: 3,
      wizardVisible: false,
      intentVisible: false,
      intentText: '',
      intentImage: '',       // base64（不含前缀）；读图失败即静默清空
      intentDraft: null,     // 只在草案成功后传给向导，degraded 恒为 null
      drafting: false,
      recording: false,      // 语音：录音中（按钮变「⏹ 停止」并显示计时）
      recordSeconds: 0,      // 录音计时（秒），最多 15
      recordTimer: null,     // 计时器句柄，离开/结束时清掉
      transcribing: false,   // 上传转写中，仅用于防重复；不转圈、不弹错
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
      // 班级详情里的「最近课次」（用户反馈 #6：在班级要能改某一节课）
      detailSessions: [],
      activeSession: null,
    }
  },
  components: { SessionDialog },
  computed: {
    members() {
      return auth.members || []
    },
    /** session-dialog 的 color 是 String prop → 必须给字符串色值（fill）。 */
    activeSessionColor() {
      if (!this.activeSession) return ''
      const index = this.classes.findIndex((item) => item.id === this.activeSession.class_id)
      return classColor(index >= 0 ? index : 0).fill
    },
    detailIndex() {
      if (!this.detail) return 0
      const index = this.classes.findIndex((item) => item.id === this.detail.id)
      return index >= 0 ? index : 0
    },
    detailSoft() {
      return softFill(this.detailIndex)
    },
    /** 录音计时：0:03 样式（不用 padStart，兼容小程序 JSCore）。 */
    recordTimeText() {
      const seconds = Math.max(0, Number(this.recordSeconds) || 0)
      return Math.floor(seconds / 60) + ':' + ('0' + (seconds % 60)).slice(-2)
    },
  },
  onShow() {
    this.load()
    setPetBubbleEnabled(true)
    this.onPetPageShow()
    refreshTodayOverview()
  },
  onUnload() {
    // 离开页面：停掉录音与计时器，不让回调在后台把文字填回来
    if (isRecording()) stopRecording()
    this.clearRecordTimer()
    this.recording = false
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
    /**
     * §3.4：旧「📷 拍课表 / 说一句」入口改为跳统一对话页（带上下文参数）。
     * 拍照/说话/打字三模态与草案确认能力全在对话页，功能没删；
     * 旧面板 markup 保留（录音按钮门禁仍检查它），但不再由此入口打开。
     */
    openIntent() {
      uni.navigateTo({ url: '/pages/ai-chat/ai-chat?from=classes' })
    },
    closeIntent() {
      // 关掉面板就放弃这次录音：结果不回填输入框
      if (isRecording()) stopRecording()
      this.clearRecordTimer()
      this.recording = false
      this.recordSeconds = 0
      this.intentVisible = false
    },
    onIntentInput(event) {
      this.intentText = event.detail.value
    },
    /** 🎙 说话 / ⏹ 停止：录音是独立动作，失败全程静默。 */
    onRecordTap() {
      if (this.recording) {
        stopRecording()
        return
      }
      if (this.transcribing) return
      this.recordSeconds = 0
      this.clearRecordTimer()
      const startedAt = Date.now()
      this.recording = true
      this.recordTimer = setInterval(() => {
        this.recordSeconds = Math.floor((Date.now() - startedAt) / 1000)
      }, 250)
      startRecording({
        maxSeconds: 15,
        onStop: (filePath) => {
          this.clearRecordTimer()
          this.recording = false
          this.recordSeconds = 0
          this.uploadTranscription(filePath)
        },
        onError: () => {
          // H5 拒绝录音权限 / 录不到：静默，输入框保持原样，打字照常
          this.clearRecordTimer()
          this.recording = false
          this.recordSeconds = 0
        },
      })
    },
    clearRecordTimer() {
      if (this.recordTimer) {
        clearInterval(this.recordTimer)
        this.recordTimer = null
      }
    },
    /** 上传录音 → 文字只回填同一个输入框；失败/未配置静默，不自动生成草案。 */
    async uploadTranscription(filePath) {
      if (!filePath) return
      this.transcribing = true
      try {
        const result = await apiTranscribeAudio(filePath)
        // 可编辑、不自动提交；生成草案仍需用户自己点按钮
        if (result && result.text && this.intentVisible) {
          this.intentText = result.text
        }
      } catch (err) {
        // apiTranscribeAudio 约定不 reject；兜底继续静默
      } finally {
        this.transcribing = false
      }
    },
    async chooseIntentImage() {
      try {
        const res = await new Promise((resolve, reject) => {
          uni.chooseImage({
            count: 1,
            sizeType: ['compressed'],
            success: resolve,
            fail: reject,
          })
        })
        const path = res && res.tempFilePaths && res.tempFilePaths[0]
        this.intentImage = path ? (await readImageBase64(path)) || '' : ''
      } catch (err) {
        this.intentImage = ''   // 选图/读图失败静默清空，文字仍可照常提交
      }
    },
    async generateDraft() {
      if (this.drafting) return
      this.drafting = true
      try {
        const data = await apiDraftIntent({
          input_type: this.intentImage ? 'photo' : 'text',
          text: String(this.intentText || '').trim(),
          image_base64: this.intentImage || null,
        })
        const draft = data && data.draft
        // 草案只进向导表单；落库仍靠用户在向导里点「完成，建课」
        this.intentDraft = draft && draft.source && draft.source !== 'degraded' ? draft : null
      } catch (err) {
        // 网络错 / 超时 / 服务端故障：静默降级为空白向导，不弹 toast、不等待
        this.intentDraft = null
      } finally {
        this.intentVisible = false
        this.wizardVisible = true
        this.drafting = false
      }
    },
    openWizard() {
      this.wizardVisible = true
    },
    closeWizard() {
      this.wizardVisible = false
      this.intentDraft = null   // 下次点「＋ 新增」必须是空白手填向导
    },
    onWizardDone() {
      this.wizardVisible = false
      this.intentDraft = null
      this.load()
    },
    openEdit(item) {
      this.detail = null
      this.editClass = item
    },
    /**
     * 拉这个班最近的课次（给详情面板「最近课次」列表）。
     * 🚨 2026-12-11 用户反馈 #6：班级页要能改【某一节课】。
     * 失败静默（列表空着即可），不打断详情面板。
     */
    async loadDetailSessions(item) {
      if (!item || !item.id) return
      try {
        const today = todayText()
        const res = await apiListSessions({ from: today, to: '', class_id: item.id })
        const list = (res && res.sessions) || []
        this.detailSessions = list.slice(0, 8)
      } catch (err) {
        this.detailSessions = []
      }
    },
    openSession(session) {
      this.activeSession = session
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
      this.detailSessions = []
      this.loadDetailSessions(item)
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
    /** quick-session 补录成功：收起表单并刷新（课次随即出现在日历/今天）。 */
    onManualDone() {
      this.manualFormOpen = false
      toast('已补录一节临时课')
      this.load()
    },
    /** 归档班级（★ 2026-12-13 卡片和详情弹层共用同一套确认+归档逻辑，不写两份）。
     *  item 由卡片 @archive 传入；详情弹层按钮则传 this.detail。 */
    async archiveClass(item) {
      const cls = item || this.detail
      if (!cls) return
      const ok = await confirm(
        '归档「' + cls.name + '」？历史打卡和缴费都会保留，只是这个班不再出现在日历和今天。',
        { title: '归档班级', confirmText: '归档', danger: true }
      )
      if (!ok) return
      this.archiving = true
      try {
        await apiArchiveClass(cls.id)
        toast('已归档')
        // 从详情触发时关掉弹层；从卡片触发时弹层本来就关着
        if (this.detail && this.detail.id === cls.id) this.closeDetail()
        this.load()
      } catch (err) {
        toast(err && err.message ? err.message : '归档失败，请重试')
      } finally {
        this.archiving = false
      }
    },
    /** 详情弹层的归档按钮（保留原入口，转调共用方法） */
    archive() {
      return this.archiveClass(this.detail)
    },
    /** 取消归档（恢复班级为 active）。★ 2026-12-13 修复「归档以后没办法取消归档」。
     *  非破坏性操作，确认框不标红；卡片 @restore 与详情按钮共用。 */
    async restoreClass(item) {
      const cls = item || this.detail
      if (!cls) return
      const ok = await confirm(
        '恢复「' + cls.name + '」？恢复后它会重新出现在班级、日历和今天。',
        { title: '恢复班级', confirmText: '恢复' }
      )
      if (!ok) return
      this.archiving = true
      try {
        await apiRestoreClass(cls.id)
        toast('已恢复')
        if (this.detail && this.detail.id === cls.id) this.closeDetail()
        this.load()
      } catch (err) {
        toast(err && err.message ? err.message : '恢复失败，请重试')
      } finally {
        this.archiving = false
      }
    },
    /** 详情弹层的取消归档按钮 */
    restore() {
      return this.restoreClass(this.detail)
    },
  },
}
</script>

<style scoped>
.page-classes__filter {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--cc-s-2);
  margin-bottom: 6px;
}

.page-classes__filter-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--cc-s-2);
}

.page-classes__add {
  min-width: 100px;
  padding: 0 14px;
  font-size: 16px;
}

.page-classes__intent {
  padding: 0 var(--cc-s-3);
  font-size: var(--cc-fs-sub);
  white-space: nowrap;
}

.page-classes__intent-sheet {
  max-height: 72vh;
}

/* textarea 覆盖 u-input 的固定高度（令牌色，无野生色） */
.page-classes__intent-input {
  width: 100%;
  height: auto;
  min-height: 96px;
  padding: var(--cc-s-3);
  border-radius: var(--cc-r-md);
  background-color: var(--cc-bg);
  color: var(--cc-text);
  font-size: var(--cc-fs-body);
  line-height: var(--cc-lh-base);
}

.page-classes__intent-hint {
  display: block;
  margin-top: var(--cc-s-2);
}

.page-classes__intent-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--cc-s-2);
  margin-top: var(--cc-s-3);
}

.page-classes__intent-pick {
  flex: 0 0 auto;
}

.page-classes__intent-submit {
  flex: 1;
  min-width: 120px;
}

/* 🎙 说话：u-btn--sm 已保证命中区 ≥44px（--cc-tap-md）；
   固定宽度避免「⏹ 停止 0:03」出现时按钮跳动。 */
.cc-intent-voice-btn {
  flex: 0 0 auto;
  min-width: 110px;
}

.cc-intent-record-status {
  display: block;
  margin-top: var(--cc-s-2);
}

/* ── 详情弹层头图（100px，同款 banner 放大）── */
.page-classes__detail-banner {
  flex: 0 0 auto;
  height: 100px;
  overflow: hidden;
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

/* 详情头：左边标题、右边明确的「编辑这门课」按钮（用户反馈 #6：编辑入口太隐蔽） */
.page-classes__detail-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--cc-s-2);
}

.page-classes__detail-title {
  flex: 1 1 auto;
  min-width: 0;
}

.page-classes__detail-title .u-strong {
  display: block;
}

.page-classes__detail-title .u-note {
  display: block;
}

/* 最近课次列表（用户反馈 #6：在班级要能改某一节课） */
.page-classes__sessions {
  display: block;
}

.page-classes__session {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--cc-s-2);
  padding: 10px 12px;
  border-radius: var(--cc-r-2, 10px);
  background-color: var(--cc-surface-sunken);
  margin-bottom: 6px;
  min-height: 44px;
}

.page-classes__session .u-strong {
  font-size: 15px;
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
