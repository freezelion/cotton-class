<template>
  <view class="u-page page-me">
    <view class="u-hero page-me__hero">
      <view class="u-hero__text">
        <text class="u-hero__title">{{ familyName }}</text>
        <text class="u-hero__sub">账号 {{ maskedPhone }} · {{ activeMembers.length }} 位成员</text>
      </view>
      <pet-mascot :mood="petMood" :stage="petStage" :bubble="petBubble" :badge="petBadge" @open="onPetOpen" @dismiss="onPetDismiss" @pet="onPetPetted" />
    </view>

    <!-- Q9-3：今日总览条 -->
    <overview-bar />

    <!-- ── 成员管理 ─────────────────────────────── -->
    <view class="u-card">
      <view class="u-card__head">
        <text class="u-strong">成员管理</text>
        <button class="u-btn u-btn--soft page-me__small-btn" @click="openAddMember">＋ 新增</button>
      </view>

      <view class="page-me__filter">
        <view
          class="u-chip"
          :class="{ 'u-chip--on': showArchived }"
          @click="toggleArchived"
        >显示已归档</view>
      </view>

      <view v-for="(member, index) in visibleMembers" :key="member.id" class="u-rowitem page-me__member">
        <view class="u-rowitem__avatar page-me__avatar" :style="{ backgroundColor: avatarBg(index) }">
          <text
            class="page-me__avatar-text"
            :class="{ 'page-me__avatar-text--emoji': hasAvatar(member) }"
          >{{ avatarText(member) }}</text>
        </view>
        <view class="u-rowitem__body">
          <view class="page-me__member-title">
            <text class="u-rowitem__title">{{ member.name }}</text>
            <text class="u-badge page-me__relation">{{ relationLabel(member) }}</text>
            <text v-if="member.archived_at" class="u-badge u-badge--plain">已归档</text>
          </view>
          <text class="u-rowitem__sub">生日 {{ member.birth_date || '未设置' }}</text>
        </view>
        <view class="u-rowitem__aside page-me__member-actions">
          <text
            class="u-action page-me__action"
            @click="openEditMember(member)"
          >编辑</text>
          <text
            class="u-action page-me__action"
            :class="{ 'page-me__action--off': !canEditPin(member.id) }"
            @click="openPinDialog(member)"
          >改 PIN</text>
          <text
            class="u-action page-me__action page-me__action--danger"
            @click="archiveMember(member)"
          >{{ member.archived_at ? '取消归档' : '归档' }}</text>
        </view>
      </view>

      <view v-if="!visibleMembers.length" class="u-empty">
        <text class="u-empty__title">还没有成员</text>
        <text class="u-empty__desc">先添加一位家人吧。</text>
      </view>
    </view>

    <!-- ── AI 帮我做过什么（U2：懒加载，点开才拉审计）── -->
    <view class="u-card page-me__audit-card">
      <view
        class="u-card__head page-me__audit-toggle"
        role="button"
        :aria-label="'AI 帮我做过什么 ' + (auditOpen ? '收起' : '看看')"
        :aria-expanded="auditOpen ? 'true' : 'false'"
        @click="toggleAudit"
      >
        <text class="u-strong">AI 帮我做过什么</text>
        <text class="u-action">{{ auditOpen ? '收起' : '看看' }}</text>
      </view>

      <view v-if="auditOpen" class="page-me__audit-body" aria-live="polite">
        <!-- 只渲染白名单字段：动作中文 / 相对时间 / 影响条数 / 确认状态，绝不整段展示原始 JSON -->
        <view
          v-for="(item, index) in auditItems"
          :key="item.id || index"
          class="u-rowitem page-me__audit-row"
        >
          <view class="u-rowitem__body">
            <view class="page-me__audit-line">
              <text class="u-rowitem__title">{{ auditActionLabel(item.action) }}</text>
              <text
                class="u-badge"
                :class="auditConfirmed(item) ? 'u-badge--owner' : 'u-badge--plain'"
              >{{ auditConfirmed(item) ? '你确认过' : '只是建议' }}</text>
            </view>
            <view class="page-me__audit-meta">
              <text class="u-note">{{ relativeTime(item.created_at) }}</text>
              <text v-if="auditAffected(item) > 0" class="u-note">影响 {{ auditAffected(item) }} 条</text>
            </view>
          </view>
        </view>

        <view v-if="!auditItems.length" class="u-empty">
          <text class="u-empty__title">还没有 AI 操作记录</text>
          <text class="u-empty__desc">在班级页点「📷 拍课表 / 说一句」，AI 会先给你一份草稿，你确认后才建。</text>
        </view>
      </view>
    </view>

    <!-- ── 订阅日历 ─────────────────────────────── -->
    <view class="u-card">
      <view class="u-card__head">
        <text class="u-strong">订阅日历</text>
        <button class="u-btn u-btn--soft page-me__small-btn" @click="createSubscription">＋ 新建订阅</button>
      </view>

      <view v-for="item in subscriptions" :key="item.token" class="page-me__sub">
        <view class="u-col">
          <text class="u-strong">{{ item.name || '辅导班日历' }}</text>
          <text class="u-note page-me__sub-url">{{ absoluteUrl(item.subscription_url) }}</text>
        </view>
        <view class="page-me__sub-actions">
          <text class="page-me__action" @click="copyLink(item)">复制链接</text>
          <text class="page-me__action" @click="openWebcal(item)">webcal</text>
          <text
            v-if="item.is_valid"
            class="page-me__action page-me__action--danger"
            @click="revoke(item)"
          >撤销</text>
          <text v-else class="u-badge u-badge--plain">已撤销</text>
        </view>
      </view>
      <text v-if="!subscriptions.length" class="u-note">还没有订阅。建一个就能把课表加到系统日历。</text>
    </view>

    <!-- ── 设置（分组卡片：块间 ≥24px、行高 ≥64px）── -->
    <view class="page-me__settings">
      <view class="u-card page-me__settings-group">
        <text class="u-strong">设置</text>

        <view class="u-field page-me__settings-row">
          <text class="u-field__label">课时预警阈值</text>
          <view class="u-field__control page-me__inline">
            <input
              class="u-input page-me__num"
              type="number"
              :value="String(settings.warn_sessions_threshold)"
              @input="onSettingInput('warn_sessions_threshold', $event)" aria-label="课时预警阈值"/>
          </view>
          <text class="u-note page-me__warn-hint">剩余课时 ≤ 该数时提醒</text>
        </view>
      </view>

      <view class="u-card page-me__settings-group">
        <text class="u-strong">周起始日</text>

        <view class="page-me__setting-block">
          <view class="page-me__weekstart">
            <view
              v-for="(name, index) in WEEKDAY_NAMES"
              :key="index"
              class="u-chip"
              :class="{ 'u-chip--on': Number(settings.week_start) === index }"
              @click="setWeekStart(index)"
            >{{ name }}</view>
          </view>
        </view>
      </view>

      <view class="u-card page-me__settings-group">
        <view class="page-me__setting-actions">
          <!-- 主次分层：保存=唯一实心主操作；导出=低频工具，次级描边 -->
          <button class="u-btn u-btn--primary u-col" @click="saveSettings">保存设置</button>
          <button class="u-btn u-btn--ghost u-col" @click="exportData">导出 JSON</button>
        </view>

        <view v-if="exportText" class="page-me__export">
          <text class="u-note">H5 会直接下载文件；也可以复制下面的内容：</text>
          <textarea class="page-me__export-box" :value="exportText" />
          <button class="u-btn u-btn--ghost u-btn--block" @click="copyExport">复制这份 JSON</button>
        </view>
      </view>
    </view>

    <!-- ── 界面偏好（普通设置项；只列已有视图/间距档，不做 AI 专属面板）── -->
    <view class="u-card page-me__pref-card">
      <view class="u-card__head">
        <text class="u-strong">界面偏好</text>
        <text class="u-note">按当前「我是谁」保存，换人就换视图。</text>
      </view>

      <view v-for="(options, key) in prefOptions" :key="key" class="page-me__pref-row">
        <text class="page-me__pref-label">{{ prefLabels[key] || key }}</text>
        <view class="page-me__pref-chips">
          <view
            v-for="option in options"
            :key="option.value"
            class="u-chip page-me__pref-chip"
            :class="{ 'u-chip--on': prefIs(key, option.value) }"
            :aria-label="(prefLabels[key] || key) + '：' + option.label"
            @click="setPref(key, option.value)"
          >{{ option.label }}</view>
        </view>
      </view>
    </view>

    <!-- ── 反馈（表单 + 大家的反馈，全局公开）──────── -->
    <feedback-card ref="feedbackCard" />

    <!--
      ── 使用帮助（2026-12-13 用户原话：「长按抚摸不用显示出来，放到关于的文档或者帮助信息那里」）──
      说明从主界面挪到这里：主界面只留动作本身，说明集中一处。
      折叠式（照抄「AI 帮我做过什么」的模式），默认收起不占空间。
    -->
    <view class="u-card page-me__help-card">
      <view
        class="u-card__head page-me__audit-toggle"
        role="button"
        :aria-label="'使用帮助 ' + (helpOpen ? '收起' : '看看')"
        :aria-expanded="helpOpen ? 'true' : 'false'"
        @click="toggleHelp"
      >
        <text class="u-strong">使用帮助</text>
        <text class="u-action">{{ helpOpen ? '收起' : '看看' }}</text>
      </view>

      <view v-if="helpOpen" class="page-me__help-body" aria-live="polite">
        <view v-for="(sec, si) in helpSections" :key="si" class="page-me__help-sec">
          <text class="u-strong page-me__help-title">{{ sec.title }}</text>
          <view v-for="(line, li) in sec.lines" :key="li" class="page-me__help-line">
            <text class="u-note">{{ line }}</text>
          </view>
        </view>
      </view>
    </view>

    <!-- ── 关于 + 退出 ──────────────────────────── -->
    <view class="u-card">
      <text class="u-strong">关于</text>
      <text class="u-note page-me__about">
        棉花-辅导班管理 · v{{ appVersion }}
        一家人一个账号，登录后选「我是谁」，输入生日（PIN）开始记课时。
      </text>
      <!-- 危险操作降级：文字按钮，不占满卡片（避免比主操作更抢眼） -->
      <button class="u-btn u-btn--danger-text u-btn--block page-me__logout" @click="doLogout">退出登录</button>
    </view>

    <!-- 成员弹窗：必须 v-if 控制显示（曾无条件渲染 → 进页面就弹、取消关不掉） -->
    <member-dialog
      v-if="memberDialogOpen"
      :member="editingMember"
      @close="closeMemberDialog"
      @submit="submitMember"
    />

    <!-- 改 PIN 弹窗 -->
    <view v-if="pinMember" class="u-sheet__mask" @click="closePinDialog"></view>
    <view v-if="pinMember" class="u-sheet__panel page-me__pin-sheet">
      <view class="u-sheet__head">
        <text class="u-strong">修改 {{ pinMember.name }} 的 PIN</text>
        <text class="u-note">4~8 位数字，不能是 0000 / 123456 这类常见弱 PIN。</text>
      </view>
      <view class="u-sheet__body">
        <view class="u-field">
          <text class="u-field__label">新 PIN</text>
          <view class="u-field__control">
            <input
              class="u-input"
              password
              type="number"
              maxlength="6"
              placeholder="4~8 位数字"
              placeholder-class="u-field__value--placeholder"
              :value="pinValue"
              @input="onPinInput" aria-label="新 PIN"/>
          </view>
        </view>
        <text v-if="pinError" class="page-me__pin-error">{{ pinError }}</text>
      </view>
      <view class="u-sheet__foot">
        <button
          class="u-btn u-btn--primary u-btn--block"
          :class="{ 'u-btn--disabled': savingPin }"
          :disabled="savingPin"
          @click="savePin"
        >{{ savingPin ? '保存中…' : '保存新 PIN' }}</button>
      </view>
    </view>
  </view>
</template>

<script>
import {
  apiCreateSubscription, apiGetSettings, apiListClasses, apiListIntentAudit, apiListPayments,
  apiListSubscriptions, apiMe, apiRevokeSubscription, apiSetPin, apiSetSettings,
} from '../../api/index.js'
import { request } from '../../utils/request.js'
import { auth, canSetPin, logout, refreshMe } from '../../stores/auth.js'
import { absoluteUrl, downloadJson, openExternal } from '../../utils/platform.js'
import { CAPABILITIES, memberMutationError } from '../../utils/capabilities.js'
import { maskPhone } from '../../utils/validate.js'
import { confirm, toast } from '../../utils/notify.js'
import { WEEKDAY_NAMES } from '../../utils/date.js'
import { avatarColor } from '../../utils/palette.js'
import FeedbackCard from '../../components/feedback-card/feedback-card.vue'
import {
  loadPrefs, PREF_LABELS, PREF_OPTIONS, prefsFor, savePrefs,
} from '../../utils/prefs.js'
import { petMixin, setPetBubbleEnabled } from '../../utils/pet-suggestions.js'
import { refreshTodayOverview } from '../../utils/today-overview.js'

const APP_VERSION = '1.0.0'

/**
 * 关系英文枚举 → 中文（与后端 server/auth.py 的 _normalize_relation 保持一致）。
 * ⚠️ 兜底用途：库里可能已存着旧数据（parent/child…），显示层必须挡住。
 */
const RELATION_ZH = {
  parent: '家长', father: '爸爸', dad: '爸爸', mother: '妈妈', mom: '妈妈',
  child: '孩子', son: '儿子', daughter: '女儿', brother: '哥哥', sister: '姐姐',
  grandpa: '爷爷', grandma: '奶奶', maternal_grandpa: '外公',
  maternal_grandma: '外婆', student: '学生', guardian: '监护人', family: '家人',
}

/**
 * 审计 action → 中文。只显示映射后的文案；
 * 未知动作统一兜底，绝不把后端内部枚举原文露给用户。
 */
const AUDIT_ACTION_ZH = {
  draft_class: '拟了个建课方案',
  create_class: '建了班级',
}

export default {
  mixins: [petMixin],
  components: { FeedbackCard },
  data() {
    return {
      WEEKDAY_NAMES: WEEKDAY_NAMES,
      appVersion: APP_VERSION,
      prefOptions: PREF_OPTIONS,
      prefLabels: PREF_LABELS,
      showArchived: false,
      settings: { warn_sessions_threshold: 3, week_start: 0, reminder_minutes: 60 },
      subscriptions: [],
      editingMember: null,
      memberDialogOpen: false,
      pinMember: null,
      pinValue: '',
      pinError: '',
      savingPin: false,
      exportText: '',
      // U2：AI 活动流。点开才拉；拉取成功才缓存，失败下次点开可重试。
      auditOpen: false,
      helpOpen: false,
      // ★ 使用帮助内容（与真实功能一一对应；主界面不再挂手势说明，统一放这里）
      helpSections: [
        {
          title: '棉棉怎么玩',
          lines: [
            '点一下棉棉 → 进 AI 对话页，可以问课表、查余额、安排课。',
            '长按棉棉 → 抚摸，6 小时一次，每次 +1 棉铃。',
            '在 AI 页养成面板里可以喂它（-5 铃/次，每天最多 2 次）。',
            '喂食、抚摸、打卡都会算互动，互动天数够多它就长大换样子。',
          ],
        },
        {
          title: '棉铃是什么',
          lines: [
            '打卡、确认安排、抚摸都会给棉铃；喂它和买装扮要花棉铃。',
            '棉铃只能越花越少，不会凭空变多。',
            '装扮可以在「🛍 装饰商店」买，每周换一批，节日有限定款。',
          ],
        },
        {
          title: '成长与形象',
          lines: [
            '阶段：棉苗 → 棉朵 → 棉球 → 棉云 → 棉絮 → 棉花糖 → 棉绒王 → 棉星（不封顶）。',
            '阶段形象有 12 种表情，情绪会随你们的互动变化。',
            '好几天没人管它会先「生气」，再变成「虚弱」；超过 5 天会重生为棉苗（棉铃和装扮减半）。',
          ],
        },
        {
          title: '课与打卡',
          lines: [
            '「＋ 加一节临时课」可以加不属于任何现有班级的一次性课。',
            '在今天页点人名后面的圈就能直接打卡。',
            '取消打卡会退回那一次奖励的棉铃。',
          ],
        },
        {
          title: 'AI 助手',
          lines: [
            'AI 帮你做的事都会记在「AI 帮我做过什么」里，你确认过的才生效。',
            'AI 只读你家的数据，给建议不自己改；涉及写操作会先问你。',
          ],
        },
      ],
      auditLoaded: false,
      auditLoading: false,
      auditItems: [],
    }
  },
  computed: {
    familyName() {
      return (auth.family && auth.family.name) || '我们家'
    },
    maskedPhone() {
      return maskPhone(auth.user && auth.user.phone)
    },
    activeMembers() {
      return (auth.members || []).filter((member) => !member.archived_at)
    },
    visibleMembers() {
      const list = auth.members || []
      return this.showArchived ? list : list.filter((member) => !member.archived_at)
    },
  },
  async onShow() {
    await loadPrefs()
    this.load()
    setPetBubbleEnabled(true)
    this.onPetPageShow()
    refreshTodayOverview()
    // 反馈列表是全局公开的 no-store 列表：重进页面重新拉一次，状态改动能及时看到
    const card = this.$refs.feedbackCard
    if (card && typeof card.reload === 'function') card.reload()
  },
  methods: {
    async load() {
      try {
        const [settingRes, subRes] = await Promise.all([
          apiGetSettings(),
          apiListSubscriptions(),
        ])
        if (settingRes && settingRes.settings) {
          this.settings = Object.assign({}, this.settings, settingRes.settings)
        }
        this.subscriptions = (subRes && subRes.subscriptions) || []
      } catch (err) {
        // 请求层已提示
      }
    },
    toggleArchived() {
      this.showArchived = !this.showArchived
    },
    /* ── 成员头像（pastel 圆底 + emoji，无 avatar 回落首字）── */
    hasAvatar(member) {
      return !!(member && typeof member.avatar === 'string' && member.avatar.trim())
    },
    avatarText(member) {
      if (this.hasAvatar(member)) return String(member.avatar).trim()
      const name = String((member && member.name) || '').trim()
      return name ? name.slice(0, 1) : '?'
    },
    avatarBg(index) {
      return avatarColor(index)
    },
    /**
     * 关系标签文案：**只出中文**，绝不把后端 role/relation 字段（parent/child…）露给用户。
     * 优先级：自定义关系（中文）→ 英文枚举映射 → role 映射 → 「家人」。
     * ⚠️ 两层都做：后端 _normalize_relation 拦新数据，这里兜住库里已存在的脏数据。
     */
    relationLabel(member) {
      const custom = String((member && member.relation) || '').trim()
      if (custom) {
        const mapped = RELATION_ZH[custom.toLowerCase()]
        return mapped || custom
      }
      const byRole = { parent: '家长', child: '孩子', student: '学生', guardian: '监护人' }
      const role = String((member && member.role) || '').trim()
      if (byRole[role]) return byRole[role]
      if (member && member.is_owner) return '家长'
      return '家人'
    },
    /* ── 成员 ─────────────────────────────── */
    openAddMember() {
      this.editingMember = null
      this.memberDialogOpen = true
    },
    openEditMember(member) {
      this.editingMember = member
      this.memberDialogOpen = true
    },
    closeMemberDialog() {
      this.memberDialogOpen = false
      this.editingMember = null
    },
    async submitMember(payload) {
      const isEdit = !!payload.id
      try {
        if (isEdit) {
          await request('/api/members/' + encodeURIComponent(payload.id), {
            method: 'PUT',
            body: {
              name: payload.name,
              relation: payload.relation,
              birth_date: payload.birth_date,
              role: payload.role,
              avatar: payload.avatar || null,
            },
          })
        } else {
          await request('/api/members', {
            method: 'POST',
            body: {
              name: payload.name,
              relation: payload.relation,
              birth_date: payload.birth_date,
              role: payload.role,
              avatar: payload.avatar || null,
            },
          })
        }
        this.memberDialogOpen = false
        this.editingMember = null
        toast(isEdit ? '已保存' : '已添加')
        await refreshMe()
      } catch (err) {
        toast(memberMutationError(err, isEdit ? '编辑' : '新增'))
      }
    },
    async archiveMember(member) {
      const archiving = !member.archived_at
      const ok = await confirm(
        archiving
          ? '归档「' + member.name + '」？历史打卡会保留，只是不再出现在日常列表里。'
          : '把「' + member.name + '」恢复成正常成员？',
        { title: archiving ? '归档成员' : '取消归档', confirmText: archiving ? '归档' : '恢复', danger: archiving }
      )
      if (!ok) return
      if (!CAPABILITIES.memberMutations) {
        toast(memberMutationError({ statusCode: 404 }, archiving ? '归档' : '取消归档'))
        return
      }
      try {
        await request('/api/members/' + encodeURIComponent(member.id), {
          method: 'DELETE',
          body: archiving ? {} : { archived: false },
        })
        toast(archiving ? '已归档' : '已恢复')
        await refreshMe()
      } catch (err) {
        toast(memberMutationError(err, archiving ? '归档' : '取消归档'))
      }
    },
    /**
     * 能否改该成员的 PIN。
     * ⚠️ 必须在 methods 里包一层：canSetPin 是**模块级导入函数**，
     * 模板里直接写 canSetPin(...) 会因未定义而让整个节点渲染成 <!---->，
     * 表现为「成员行的操作按钮整排消失」（真出现过：编辑/改PIN/归档全不见）。
     */
    canEditPin(memberId) {
      return canSetPin(memberId)
    },
    /* ── PIN ─────────────────────────────── */
    openPinDialog(member) {
      if (!canSetPin(member.id)) {
        toast('改别人的 PIN 需要家长身份')
        return
      }
      this.pinMember = member
      this.pinValue = ''
      this.pinError = ''
    },
    closePinDialog() {
      this.pinMember = null
      this.pinValue = ''
      this.pinError = ''
    },
    onPinInput(event) {
      this.pinValue = String(event.detail.value || '').replace(/\D/g, '').slice(0, 6)
      this.pinError = ''
    },
    async savePin() {
      const pin = this.pinValue
      if (!/^\d{4,6}$/.test(pin)) {
        this.pinError = 'PIN 要是 4~8 位数字'
        return
      }
      this.savingPin = true
      try {
        // 本人改自己 → 带上本人视图票；管理员改别人 → 不带票（= 家庭账号身份）
        const isSelf = auth.currentMemberId === this.pinMember.id
        await apiSetPin(this.pinMember.id, { new_pin: pin }, isSelf ? auth.pinToken : '')
        this.closePinDialog()
        toast('PIN 已更新')
      } catch (err) {
        this.pinError = err && err.message ? err.message : '保存失败，请重试'
        if (!err || !err.handled) {
          toast(this.pinError)
        }
      } finally {
        this.savingPin = false
      }
    },
    /* ── 订阅 ─────────────────────────────── */
    absoluteUrl(path) {
      return absoluteUrl(path)
    },
    async createSubscription() {
      try {
        await apiCreateSubscription({ name: '辅导班日历' })
        toast('订阅已创建')
        this.load()
      } catch (err) {
        toast(err && err.message ? err.message : '创建失败，请重试')
      }
    },
    copyLink(item) {
      const url = absoluteUrl(item.subscription_url)
      uni.setClipboardData({
        data: url,
        success: () => toast('链接已复制'),
        fail: () => toast('复制失败，请手动复制'),
      })
    },
    openWebcal(item) {
      const url = absoluteUrl(item.subscription_url).replace(/^https?:\/\//, 'webcal://')
      openExternal(url)
    },
    async revoke(item) {
      const ok = await confirm('撤销这个订阅？日历 App 之后就收不到课表了。', {
        title: '撤销订阅', confirmText: '撤销', danger: true,
      })
      if (!ok) return
      try {
        await apiRevokeSubscription(item.token)
        toast('已撤销')
        this.load()
      } catch (err) {
        toast(err && err.message ? err.message : '撤销失败，请重试')
      }
    },
    /* ── 使用帮助（2026-12-13：说明从主界面挪到这里）────── */
    toggleHelp() {
      this.helpOpen = !this.helpOpen
    },
    /* ── AI 帮我做过什么（U2：懒加载 + 故障静默）────── */
    async toggleAudit() {
      this.auditOpen = !this.auditOpen
      if (!this.auditOpen || this.auditLoaded || this.auditLoading) return
      this.auditLoading = true
      try {
        const data = await apiListIntentAudit({ limit: 20 })
        const items = data && Array.isArray(data.items) ? data.items : []
        // 只挑白名单字段：原始 audit JSON（preview/result/channel…）绝不进页面状态。
        this.auditItems = items.map((item) => ({
          id: item && item.id,
          action: item && item.action,
          created_at: item && item.created_at,
          affected: item && item.affected,
          confirmed: item && item.confirmed,
        }))
        this.auditLoaded = true
      } catch (err) {
        // AI 故障不可见：失败 → 空态，不弹错、不转圈。
        this.auditItems = []
      } finally {
        this.auditLoading = false
      }
    },
    /** 审计动作 → 中文；未知值统一兜底，不回显原始枚举。 */
    auditActionLabel(action) {
      const key = String(action || '')
      return AUDIT_ACTION_ZH[key] || '做了一次操作'
    },
    /** 后端 confirmed 可能是 bool，也可能是 1/0；两种都认。 */
    auditConfirmed(item) {
      const value = item && item.confirmed
      return value === true || value === 1 || value === '1'
    },
    /** affected 仅在 >0 时显示，避免 0 / 空值也占一行。 */
    auditAffected(item) {
      const n = Number(item && item.affected)
      return Number.isFinite(n) && n > 0 ? Math.floor(n) : 0
    },
    /**
     * created_at → 相对时间。后端存的是本地时间字符串「YYYY-MM-DD HH:MM:SS」
     * （+08:00 语义），手工按本地时区解析，不交给 Date 的字符串构造。
     */
    relativeTime(text) {
      const matched = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?/.exec(String(text || ''))
      if (!matched) return ''
      const date = new Date(
        Number(matched[1]), Number(matched[2]) - 1, Number(matched[3]),
        Number(matched[4]), Number(matched[5]), Number(matched[6] || 0)
      )
      if (isNaN(date.getTime())) return ''
      const diff = Date.now() - date.getTime()
      if (diff < 0) return '刚刚'
      const minutes = Math.floor(diff / 60000)
      if (minutes < 1) return '刚刚'
      if (minutes < 60) return minutes + ' 分钟前'
      const hours = Math.floor(minutes / 60)
      if (hours < 24) return hours + ' 小时前'
      const days = Math.floor(hours / 24)
      if (days < 7) return days + ' 天前'
      return (date.getMonth() + 1) + '月' + date.getDate() + '日'
    },
    /* ── 界面偏好（chip 即时生效，prefs.js 内部保存 + 失败回滚）── */
    prefIs(key, value) {
      return prefsFor(key) === value
    },
    async setPref(key, value) {
      await savePrefs({ [key]: value })
      // 不弹 toast：偏好是普通设置项，点了就变，失败已静默回滚
    },
    /* ── 设置 ─────────────────────────────── */
    onSettingInput(key, event) {
      this.settings = Object.assign({}, this.settings, { [key]: event.detail.value })
    },
    setWeekStart(index) {
      this.settings = Object.assign({}, this.settings, { week_start: index })
      this.saveSettings()
    },
    async saveSettings() {
      const threshold = Number(this.settings.warn_sessions_threshold)
      if (!Number.isFinite(threshold) || threshold < 0) {
        toast('预警阈值要填一个不小于 0 的整数')
        return
      }
      try {
        const data = await apiSetSettings({
          warn_sessions_threshold: threshold,
          week_start: Number(this.settings.week_start) || 0,
        })
        if (data && data.settings) {
          this.settings = Object.assign({}, this.settings, data.settings)
        }
        toast('设置已保存')
      } catch (err) {
        toast(err && err.message ? err.message : '保存失败，请重试')
      }
    },
    async exportData() {
      try {
        const [me, classes, payments, settingRes, subs] = await Promise.all([
          apiMe(), apiListClasses({ include_archived: true }), apiListPayments(),
          apiGetSettings(), apiListSubscriptions(),
        ])
        const payload = {
          exported_at: new Date().toISOString(),
          app: '棉花-辅导班管理',
          version: APP_VERSION,
          user: me.user,
          family: me.family,
          members: me.members,
          classes: classes.classes,
          payments: payments.payments,
          settings: settingRes.settings,
          subscriptions: subs.subscriptions,
        }
        const text = JSON.stringify(payload, null, 2)
        this.exportText = text
        const filename = 'cotton-class-' + (me.family && me.family.name ? me.family.name : 'family') + '.json'
        if (downloadJson(filename, text)) {
          toast('已导出 JSON')
        } else {
          toast('已生成 JSON，可复制下面的内容')
        }
      } catch (err) {
        toast(err && err.message ? err.message : '导出失败，请重试')
      }
    },
    copyExport() {
      uni.setClipboardData({
        data: this.exportText,
        success: () => toast('已复制'),
        fail: () => toast('复制失败'),
      })
    },
    async doLogout() {
      const ok = await confirm('退出后要重新用手机号密码登录。', { title: '退出登录', confirmText: '退出' })
      if (!ok) return
      await logout()
      uni.reLaunch({ url: '/pages/login/login' })
    },
  },
}
</script>

<style scoped>
.page-me__small-btn {
  min-height: var(--cc-tap-sm);
  padding: 0 var(--cc-s-3);
  font-size: var(--cc-fs-sub);
}

.page-me__filter {
  margin-bottom: var(--cc-s-1);
}

/* AI 活动流：折叠头命中区 ≥44px，列表信息按「动作 / 相对时间 / 影响 / 确认」两行排 */
.page-me__audit-toggle {
  min-height: var(--cc-tap-md);
  margin-bottom: 0;
}

.page-me__audit-body {
  margin-top: var(--cc-s-3);
}

/* ── 使用帮助（2026-12-13）──────────────────────────── */
.page-me__help-card {
  margin-top: var(--cc-s-3);
}

.page-me__help-body {
  margin-top: var(--cc-s-3);
}

.page-me__help-sec + .page-me__help-sec {
  margin-top: var(--cc-s-4);
}

.page-me__help-title {
  display: block;
  margin-bottom: var(--cc-s-1);
}

.page-me__help-line {
  /* 命中区不要求（纯文字），但行距要够读 */
  line-height: 1.6;
}

.page-me__audit-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--cc-s-2);
}

.page-me__audit-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--cc-s-2);
  margin-top: var(--cc-s-1);
}

/* 成员行：头像 + 两行信息 + 右侧动作（u-rowitem 已定义骨架） */
.page-me__member {
  gap: var(--cc-s-3);
}

.page-me__avatar {
  flex: 0 0 44px;
  width: 44px;
  height: 44px;
  border-radius: 50%;
  border: 2px solid var(--cc-surface);
  display: flex;
  align-items: center;
  justify-content: center;
}

.page-me__avatar-text {
  font-size: 20px;
  font-weight: 700;
  color: var(--cc-text);
}

.page-me__avatar-text--emoji {
  font-size: 24px;
  font-weight: 400;
  line-height: 1;
}

/* 姓名行：姓名 + 关系徽标（不再把姓名关系生日挤成一行） */
.page-me__member-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--cc-s-2);
}

.page-me__relation {
  background-color: var(--cc-neutral);
  color: var(--cc-text-2);
}

.page-me__member-actions {
  display: flex;
  align-items: center;
  gap: var(--cc-s-1);
}

/* 动作文字：命中区由 u-action 提供（≥44px） */
.page-me__action {
  font-size: var(--cc-fs-sub);
  /* 清单#5（2026-12-13）：链接动作全站一个语义色 = 主绿。
     原 --cc-accent 蓝是「共享池」标记专用色，用在普通编辑/改PIN 上，
     导致班级卡「编辑」绿、成员行「编辑」蓝 —— 同词不同色。 */
  color: var(--cc-primary);
  margin-right: var(--cc-s-2);
  padding: 0;
}

.page-me__action--danger {
  color: var(--cc-danger);
}

.page-me__action--off {
  color: var(--cc-text-faint);
}

.page-me__sub {
  display: flex;
  align-items: center;
  padding: 10px 0;
  border-bottom: 1px solid var(--cc-line-strong);
}

.page-me__sub-url {
  display: block;
  word-break: break-all;
}

.page-me__sub-actions {
  display: flex;
  align-items: center;
  margin-left: 8px;
}

.page-me__inline {
  display: flex;
  align-items: center;
  gap: var(--cc-s-2);
}

/* 数值输入：固定宽度 + 右对齐，数字不跳动 */
.page-me__num {
  max-width: 72px;
  text-align: right;
}

/* 设置项：标签不再被挤成两行（label 允许收缩但 nowrap） */
.page-me__settings {
  display: flex;
  flex-direction: column;
  gap: var(--cc-s-6);
}

.page-me__settings-group {
  margin-bottom: 0;
}

.page-me__settings-row {
  min-height: 64px;
  flex-wrap: wrap;
  row-gap: var(--cc-s-1);
}

.page-me__settings-row .u-field__label {
  flex: 0 0 auto;
  white-space: nowrap;
}

/* 说明独占一行，不被数字输入挤压断字 */
.page-me__warn-hint {
  display: block;
  width: 100%;
  white-space: nowrap;
}

.page-me__setting-block {
  display: block;
  min-height: 64px;
  padding: var(--cc-s-3) 0;
}

.page-me__setting-block .u-field__label {
  display: block;
  margin-bottom: var(--cc-s-2);
}

.page-me__weekstart {
  display: flex;
  flex-wrap: wrap;
}

/* 界面偏好行：chip 复用 u-chip，命中区抬到 44px 硬底线 */
.page-me__pref-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--cc-s-2);
  min-height: var(--cc-tap-lg);
  padding: var(--cc-s-2) 0;
  border-bottom: 1px solid var(--cc-line);
}

.page-me__pref-row:last-child {
  border-bottom: none;
}

.page-me__pref-label {
  flex: 0 0 auto;
  font-size: var(--cc-fs-body);
  color: var(--cc-text-2);
}

.page-me__pref-chips {
  display: flex;
  flex-wrap: wrap;
}

.page-me__pref-chip {
  min-height: var(--cc-tap-md);
}

.page-me__setting-actions {
  display: flex;
  gap: var(--cc-s-2);
  margin-top: var(--cc-s-3);
}

.page-me__setting-actions .u-btn {
  margin: 0;
}

.page-me__export {
  margin-top: var(--cc-s-4);
}

.page-me__export-box {
  width: 100%;
  height: 130px;
  margin: var(--cc-s-2) 0;
  padding: var(--cc-s-2);
  background-color: var(--cc-bg);
  border-radius: var(--cc-r-sm);
  font-size: var(--cc-fs-note);
  color: var(--cc-text);
}

.page-me__about {
  display: block;
  margin-top: var(--cc-s-2);
}

/* 退出：文字按钮，视觉重量低于主操作 */
.page-me__logout {
  margin-top: var(--cc-s-3);
  justify-content: flex-start;
  padding-left: 0;
}

.page-me__pin-sheet {
  max-height: 70vh;
}

.page-me__pin-error {
  display: block;
  margin-top: var(--cc-s-2);
  color: var(--cc-danger);
  font-size: var(--cc-fs-sub);
}

/* ── 手机档命中区：小按钮 36 → 44px、输入框 28 → 44px；桌面档保持原值 ──
   注：uni-app 的 <input> 会渲染成内层 input.uni-input-input（无 data-v），
   外层 uni-input.u-input 带本页 data-v ⇒ 用 :deep 指定内层，并同时抬外层
   （内层 height:100%，外层 44 后内层自然 44）。 */
@media (max-width: 640px) {
  .u-btn { min-height: 44px !important; }
  .u-input { height: 44px !important; }
  :deep(input.uni-input-input) { min-height: 44px !important; }
}
</style>
