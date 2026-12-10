<template>
  <view class="u-page page-whoami">
    <view class="u-hero page-whoami__hero">
      <view class="u-hero__text">
        <text class="u-hero__title">我是谁？</text>
        <text class="u-hero__sub">{{ familyName }} · 点一下头像，输生日就能进去</text>
      </view>
      <image class="u-hero__mascot" src="/static/cotton/cotton_mascot_smile.webp" mode="aspectFit"  alt=""/>
    </view>

    <view class="page-whoami__grid">
      <view
        v-for="(member, index) in members"
        :key="member.id"
        class="page-whoami__cell"
        @click="openPad(member)"
      >
        <view class="page-whoami__avatar" :style="{ backgroundColor: avatarBg(index) }">
          <text
            class="page-whoami__avatar-text"
            :class="{ 'page-whoami__avatar-text--emoji': hasAnimal(member) }"
          >{{ avatarText(member) }}</text>
          <text v-if="member.is_owner" class="page-whoami__owner">家长</text>
        </view>
        <text class="page-whoami__name">{{ member.name }}</text>
        <text class="page-whoami__relation">{{ member.relation || relationFallback(member) }}</text>
      </view>
    </view>

    <view v-if="!members.length" class="u-empty">
      <text class="u-empty__title">还没有家庭成员</text>
      <text class="u-empty__desc">请先在「我的」里添加成员。</text>
    </view>

    <view class="page-whoami__foot">
      <text class="u-note">默认 PIN = 出生日期（月日）；忘了可以让家长在「我的」里重设。</text>
      <text class="u-note page-whoami__skip" @click="enterAsFamily">先进去看看（不记录身份）</text>
    </view>

    <!-- ── PIN 键盘 ─────────────────────────────── -->
    <view v-if="padMember" class="u-sheet__mask" @click="closePad"></view>
    <view v-if="padMember" class="u-sheet__panel page-whoami__panel">
      <view class="u-sheet__head">
        <text class="u-strong">输入 {{ padMember.name }} 的 PIN</text>
        <text class="u-note">默认是出生日期（月日），可改。输完点「确定」进入。</text>
      </view>

      <view class="u-sheet__body page-whoami__pad-body">
        <view class="page-whoami__dots">
          <view
            v-for="index in 4"
            :key="index"
            class="page-whoami__dot"
            :class="{ 'page-whoami__dot--on': index <= pin.length }"
          ></view>
        </view>
        <text v-if="padError" class="page-whoami__error">{{ padError }}</text>
        <text v-else class="u-note page-whoami__tip">生日 4 位（月日，如 11 月 2 日 → 1102）</text>

        <view class="page-whoami__keys">
          <view
            v-for="key in KEYS"
            :key="key"
            class="page-whoami__key"
            :class="{ 'page-whoami__key--wide': key === '0' }"
            @click="pressKey(key)"
          >
            <text v-if="key === 'del'" class="page-whoami__key-text">⌫</text>
            <text v-else class="page-whoami__key-text">{{ key }}</text>
          </view>
        </view>
      </view>

      <view class="u-sheet__foot">
        <view class="page-whoami__pad-actions">
          <button class="u-btn u-btn--ghost u-col" @click="closePad">取消</button>
          <button
            class="u-btn u-btn--primary u-col page-whoami__pad-ok"
            :class="{ 'u-btn--disabled': submitting || pin.length < 4 }"
            :disabled="submitting || pin.length < 4"
            @click="submitPin"
          >
            {{ submitting ? '验证中…' : '确定' }}
          </button>
        </view>
      </view>
    </view>
  </view>
</template>

<script>
import { auth, currentMember, hasValidPin, verifyPin } from '../../stores/auth.js'
import { avatarColor } from '../../utils/palette.js'
import { toast } from '../../utils/notify.js'
import { PIN_MAX_LENGTH } from '../../utils/validate.js'

const KEYS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', 'del', '0', 'ok']

export default {
  data() {
    return {
      KEYS: KEYS,
      padMember: null,
      pin: '',
      padError: '',
      submitting: false,
    }
  },
  computed: {
    members() {
      return auth.members || []
    },
    familyName() {
      return (auth.family && auth.family.name) || '我们家'
    },
  },
  async onShow() {
    // 票还在有效期内 → 不用重输，直接进主界面
    if (auth.logged && hasValidPin()) {
      this.goMain()
      return
    }
    if (!auth.members.length && auth.logged) {
      const { refreshMe } = await import('../../stores/auth.js')
      try {
        await refreshMe()
      } catch (err) {
        // 失败由请求层处理
      }
    }
  },
  methods: {
    goMain() {
      uni.switchTab({ url: '/pages/today/today' })
    },
    /** 是否有可用的动物头像（没有就回落首字）。 */
    hasAnimal(member) {
      return !!(member && typeof member.avatar === 'string' && member.avatar.trim())
    },
    avatarText(member) {
      // 有动物头像就用头像，没有就回落首字（后端 avatar 可空）——首字兜底不能删
      if (this.hasAnimal(member)) return String(member.avatar).trim()
      const name = String((member && member.name) || '').trim()
      return name ? name.slice(0, 1) : '?'
    },
    avatarBg(index) {
      return avatarColor(index)
    },
    relationFallback(member) {
      return member.role === 'parent' ? '家长' : '家人'
    },
    openPad(member) {
      this.padMember = member
      this.pin = ''
      this.padError = ''
    },
    closePad() {
      this.padMember = null
      this.pin = ''
      this.padError = ''
    },
    pressKey(key) {
      if (this.submitting) return
      if (key === 'ok') {
        this.submitPin()
        return
      }
      if (key === 'del') {
        this.pin = this.pin.slice(0, -1)
        this.padError = ''
        return
      }
      if (this.pin.length >= PIN_MAX_LENGTH) return
      this.pin += key
      this.padError = ''
    },
    async submitPin() {
      if (this.submitting || !this.padMember) return
      if (this.pin.length < 4) {
        this.padError = 'PIN 至少 4 位'
        return
      }
      this.submitting = true
      this.padError = ''
      const memberName = this.padMember.name
      try {
        await verifyPin(this.padMember.id, this.pin)
        this.closePad()
        toast('已切换到 ' + memberName)
        this.goMain()
      } catch (err) {
        // 错误文案原样展示；锁定（423）由请求层提示
        this.padError = err && err.message ? err.message : 'PIN 不对'
        this.pin = ''
        if (err && err.statusCode === 423) {
          this.closePad()
        }
      } finally {
        this.submitting = false
      }
    },
    enterAsFamily() {
      // 家庭账号视角（不持有个人视图票）：PIN 相关操作会受限
      currentMember()
      this.goMain()
    },
  },
}
</script>

<style scoped>
.page-whoami__grid {
  display: flex;
  flex-wrap: wrap;
}

.page-whoami__cell {
  width: 50%;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 12px 0;
}

.page-whoami__avatar {
  position: relative;
  width: 88px;
  height: 88px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 2px solid var(--cc-surface);
  box-shadow: 0 3px 10px rgba(31, 35, 40, 0.1);
}

.page-whoami__avatar-text {
  font-size: 36px;
  font-weight: 700;
  color: var(--cc-text);
}

/* 动物 emoji 在大头像里放大、去掉首字的加粗 */
.page-whoami__avatar-text--emoji {
  font-size: 44px;
  font-weight: 400;
  line-height: 1;
}

.page-whoami__owner {
  position: absolute;
  right: -4px;
  bottom: -2px;
  padding: 2px 8px;
  border-radius: 499.5px;
  background-color: var(--cc-primary);
  color: var(--cc-surface);
  font-size: 12px;
  line-height: 1.6;
}

.page-whoami__name {
  margin-top: 8px;
  font-size: 17px;
  font-weight: 600;
  color: var(--cc-text);
}

.page-whoami__relation {
  font-size: 13px;
  color: var(--cc-text-3);
}

.page-whoami__foot {
  margin-top: 24px;
  text-align: center;
}

.page-whoami__skip {
  display: block;
  margin-top: 12px;
  color: var(--cc-accent);
  text-decoration: underline;
}

.page-whoami__panel {
  max-height: 92vh;
}

.page-whoami__pad-body {
  display: flex;
  flex-direction: column;
}

.page-whoami__dots {
  display: flex;
  justify-content: center;
  padding: 6px 0 10px;
}

.page-whoami__dot {
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background-color: var(--cc-neutral-3);
  margin: 0 5px;
}

.page-whoami__dot--on {
  background-color: var(--cc-primary);
}

.page-whoami__error {
  text-align: center;
  color: var(--cc-danger);
  font-size: 15px;
}

.page-whoami__tip {
  text-align: center;
}

.page-whoami__keys {
  margin-top: 10px;
  display: flex;
  flex-wrap: wrap;
}

.page-whoami__key {
  width: 33.33%;
  height: 52px;
  margin: 0.33% 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background-color: var(--cc-bg);
  border-radius: 8px;
}

.page-whoami__key-text {
  font-size: 22px;
  color: var(--cc-text);
}

.page-whoami__pad-actions {
  display: flex;
}

.page-whoami__pad-actions .u-btn {
  margin: 0 4px;
}

.page-whoami__pad-ok {
  margin-left: 8px !important;
}
</style>
