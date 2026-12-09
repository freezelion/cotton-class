<template>
  <view class="u-page page-me">
    <!-- ── 家庭信息 ─────────────────────────────── -->
    <view class="u-card page-me__family">
      <text class="u-strong page-me__family-name">{{ familyName }}</text>
      <text class="u-note">账号 {{ maskedPhone }} · {{ activeMembers.length }} 位成员</text>
    </view>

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

      <view v-for="(member, index) in visibleMembers" :key="member.id" class="page-me__member">
        <view class="page-me__avatar" :style="{ backgroundColor: avatarBg(index) }">
          <text
            class="page-me__avatar-text"
            :class="{ 'page-me__avatar-text--emoji': hasAvatar(member) }"
          >{{ avatarText(member) }}</text>
        </view>
        <view class="page-me__member-body">
          <view class="page-me__member-info">
            <text class="u-strong">{{ member.name }}</text>
            <text class="u-note">
              {{ member.relation || (member.role === 'parent' ? '家长' : '家人') }} ·
              生日 {{ member.birth_date || '未设置' }}
            </text>
            <text v-if="member.archived_at" class="u-badge u-badge--plain">已归档</text>
            <text v-if="member.is_owner" class="u-badge u-badge--owner">家长</text>
          </view>
          <view class="page-me__member-actions">
            <text
              class="page-me__action"
              @click="openEditMember(member)"
            >编辑</text>
            <text
              class="page-me__action"
              :class="{ 'page-me__action--off': !canSetPin(member.id) }"
              @click="openPinDialog(member)"
            >改 PIN</text>
            <text
              class="page-me__action page-me__action--danger"
              @click="archiveMember(member)"
            >{{ member.archived_at ? '取消归档' : '归档' }}</text>
          </view>
        </view>
      </view>

      <view v-if="!visibleMembers.length" class="u-empty">
        <text class="u-empty__title">还没有成员</text>
        <text class="u-empty__desc">先添加一位家人吧。</text>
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

    <!-- ── 设置（分组卡片：块间 ≥48rpx、行高 ≥128rpx）── -->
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
              @input="onSettingInput('warn_sessions_threshold', $event)"
            />
            <text class="u-note">剩 ≤ 这个数就提醒</text>
          </view>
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
          <button class="u-btn u-btn--ghost u-col" @click="saveSettings">保存设置</button>
          <button class="u-btn u-btn--ghost u-col" @click="exportData">导出 JSON</button>
        </view>

        <view v-if="exportText" class="page-me__export">
          <text class="u-note">H5 会直接下载文件；也可以复制下面的内容：</text>
          <textarea class="page-me__export-box" :value="exportText" />
          <button class="u-btn u-btn--ghost u-btn--block" @click="copyExport">复制这份 JSON</button>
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
      <button class="u-btn u-btn--danger u-btn--block page-me__logout" @click="doLogout">退出登录</button>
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
        <text class="u-note">4~6 位数字，不能是 0000 / 123456 这类常见弱 PIN。</text>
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
              placeholder="4~6 位数字"
              placeholder-class="u-field__value--placeholder"
              :value="pinValue"
              @input="onPinInput"
            />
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
  apiCreateSubscription, apiGetSettings, apiListClasses, apiListPayments,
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

const APP_VERSION = '1.0.0'

export default {
  data() {
    return {
      WEEKDAY_NAMES: WEEKDAY_NAMES,
      appVersion: APP_VERSION,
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
  onShow() {
    this.load()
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
        this.pinError = 'PIN 要是 4~6 位数字'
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
.page-me__family-name {
  display: block;
  font-size: 38rpx;
  margin-bottom: 6rpx;
}

.page-me__small-btn {
  min-height: 72rpx;
  padding: 0 24rpx;
  font-size: 28rpx;
}

.page-me__filter {
  margin-bottom: 8rpx;
}

.page-me__member {
  display: flex;
  align-items: center;
  padding: 20rpx 0;
  border-bottom: 2rpx solid #F0EDE7;
}

.page-me__avatar {
  flex: 0 0 96rpx;
  width: 96rpx;
  height: 96rpx;
  margin-right: 20rpx;
  border-radius: 50%;
  border: 2rpx solid #FFFFFF;
  display: flex;
  align-items: center;
  justify-content: center;
}

.page-me__avatar-text {
  font-size: 40rpx;
  font-weight: 700;
  color: #1F2328;
}

.page-me__avatar-text--emoji {
  font-size: 52rpx;
  font-weight: 400;
  line-height: 1;
}

.page-me__member-body {
  flex: 1;
  min-width: 0;
}

.page-me__member-info {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
}

.page-me__member-info .u-note {
  margin: 0 16rpx 0 0;
}

.page-me__member-actions {
  display: flex;
  margin-top: 12rpx;
}

.page-me__action {
  font-size: 30rpx;
  color: #1971C2;
  margin-right: 32rpx;
  padding: 8rpx 0;
}

.page-me__action--danger {
  color: #C92A2A;
}

.page-me__action--off {
  color: #C3C7CD;
}

.page-me__sub {
  display: flex;
  align-items: center;
  padding: 20rpx 0;
  border-bottom: 2rpx solid #F0EDE7;
}

.page-me__sub-url {
  display: block;
  word-break: break-all;
}

.page-me__sub-actions {
  display: flex;
  align-items: center;
  margin-left: 16rpx;
}

.page-me__inline {
  display: flex;
  align-items: center;
}

.page-me__num {
  max-width: 160rpx;
  margin-right: 16rpx;
}

.page-me__settings {
  display: flex;
  flex-direction: column;
  gap: 48rpx;
}

.page-me__settings-group {
  margin-bottom: 0;
}

.page-me__settings-row {
  min-height: 128rpx;
}

.page-me__setting-block {
  display: block;
  min-height: 128rpx;
  padding: 20rpx 0;
}

.page-me__setting-block .u-field__label {
  display: block;
  margin-bottom: 12rpx;
}

.page-me__weekstart {
  display: flex;
  flex-wrap: wrap;
}

.page-me__setting-actions {
  display: flex;
  margin-top: 16rpx;
}

.page-me__setting-actions .u-btn {
  margin: 0 8rpx;
}

.page-me__export {
  margin-top: 20rpx;
}

.page-me__export-box {
  width: 100%;
  height: 260rpx;
  margin: 12rpx 0;
  padding: 16rpx;
  background-color: #F7F5F1;
  border-radius: 12rpx;
  font-size: 24rpx;
  color: #1F2328;
}

.page-me__about {
  display: block;
  margin-top: 12rpx;
}

.page-me__logout {
  margin-top: 24rpx;
}

.page-me__pin-sheet {
  max-height: 70vh;
}

.page-me__pin-error {
  display: block;
  margin-top: 12rpx;
  color: #C92A2A;
  font-size: 30rpx;
}
</style>
