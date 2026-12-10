<template>
  <view class="u-page page-login">
    <view class="u-hero page-login__hero">
      <view class="u-hero__text">
        <text class="u-hero__title">🌱 棉花-辅导班管理</text>
        <text class="u-hero__sub">一家一号 · 选人定操作</text>
      </view>
      <image class="u-hero__mascot" src="/static/cotton/cotton_mascot_smile.webp" mode="aspectFit"  alt=""/>
    </view>

    <view class="u-card">
      <view class="u-field">
        <text class="u-field__label">手机号</text>
        <view class="u-field__control">
          <input
            class="u-input"
            type="number"
            maxlength="11"
            placeholder="请输入 11 位手机号"
            placeholder-class="u-field__value--placeholder"
            :value="form.phone"
            @input="onPhoneInput" aria-label="手机号"/>
        </view>
      </view>
      <view class="u-field">
        <text class="u-field__label">密码</text>
        <view class="u-field__control">
          <input
            class="u-input"
            password
            placeholder="至少 6 位"
            placeholder-class="u-field__value--placeholder"
            :value="form.password"
            @input="onPasswordInput"
            @confirm="submit" aria-label="密码"/>
        </view>
      </view>

      <view v-if="errorText" class="page-login__error">
        <text>{{ errorText }}</text>
      </view>
    </view>

    <view class="page-login__actions">
      <button
        class="u-btn u-btn--primary u-btn--block"
        :class="{ 'u-btn--disabled': loading }"
        :disabled="loading"
        @click="submit"
      >
        {{ loading ? '登录中…' : '登录' }}
      </button>
      <button class="u-btn u-btn--ghost u-btn--block page-login__secondary" @click="goRegister">
        还没有账号？去注册
      </button>
      <!-- 一键体验：访客不用先注册就能看到真实界面（演示家庭，含 3 个示例班） -->
      <button
        class="u-btn u-btn--soft u-btn--block page-login__demo"
        :class="{ 'u-btn--disabled': loading }"
        :disabled="loading"
        @click="enterDemo"
      >
        {{ demoLoading ? '正在进入…' : '🎈 一键体验演示' }}
      </button>
      <text class="u-note page-login__demo-hint">不用注册，先看看里面长什么样（演示数据，随时可退出）</text>
    </view>

    <text class="u-note page-login__foot">一家人一个账号，登录后选「我是谁」开始记课时。</text>
  </view>
</template>

<script>
import { login } from '../../stores/auth.js'
import { isPassword, isPhone } from '../../utils/validate.js'
import { toast } from '../../utils/notify.js'
import { DEMO_ACCOUNT } from '../../utils/demo.js'

export default {
  data() {
    return {
      form: { phone: '', password: '' },
      errorText: '',
      loading: false,
      demoLoading: false,
    }
  },
  async onLoad() {
    // 启动页就是登录页：先试着恢复会话（已登录直接进主界面）
    const { restoreSession, hasValidPin } = await import('../../stores/auth.js')
    const restored = await restoreSession()
    if (restored) {
      this.goMain(hasValidPin())
    }
  },
  methods: {
    onPhoneInput(event) {
      this.form.phone = event.detail.value
    },
    onPasswordInput(event) {
      this.form.password = event.detail.value
    },
    goRegister() {
      uni.navigateTo({ url: '/pages/register/register' })
    },
    /**
     * 一键体验演示：直接用演示账号登录并进入。
     * 目的：访客/推广者不用先注册就能看到真实界面（演示家庭含 3 个示例班）。
     * ⚠️ 演示账号是公共的，登录后进入的是**只读性质的演示家庭**；
     *    访客在这里的任何改动只影响演示数据，不影响真实用户。
     */
    async enterDemo() {
      if (this.demoLoading || this.loading) return
      this.demoLoading = true
      this.errorText = ''
      try {
        await login(DEMO_ACCOUNT.phone, DEMO_ACCOUNT.password)
        // 拿免 PIN 的个人视图票（后端只对演示家庭开放）
        const { enterDemoSession } = await import('../../stores/auth.js')
        await enterDemoSession()
        // 有票就直接进今天页，不再让访客选「我是谁」
        uni.switchTab({ url: '/pages/today/today' })
      } catch (err) {
        this.errorText = err && err.message ? err.message : '演示账号暂时不可用，请稍后再试'
        toast(this.errorText)
      } finally {
        this.demoLoading = false
      }
    },
    goMain(hasPin) {
      if (hasPin) {
        uni.switchTab({ url: '/pages/today/today' })
      } else {
        uni.redirectTo({ url: '/pages/whoami/whoami' })
      }
    },
    async submit() {
      if (this.loading) return
      const phone = String(this.form.phone || '').trim()
      const password = String(this.form.password || '')
      this.errorText = ''
      if (!isPhone(phone)) {
        this.errorText = '手机号格式不对'
        return
      }
      if (!isPassword(password)) {
        this.errorText = '密码至少 6 位'
        return
      }
      this.loading = true
      try {
        await login(phone, password)
        toast('登录成功')
        const { hasValidPin } = await import('../../stores/auth.js')
        this.goMain(hasValidPin())
      } catch (err) {
        // 错误文案原样展示（后端防枚举：手机号不存在与密码错是同一句）
        this.errorText = err && err.message ? err.message : '登录失败，请重试'
        if (!err || !err.handled) {
          toast(this.errorText)
        }
      } finally {
        this.loading = false
      }
    },
  },
}
</script>

<style scoped>
.page-login__error {
  margin-top: 10px;
  padding: 8px 10px;
  border-radius: 6px;
  background-color: var(--cc-danger-soft);
  color: var(--cc-danger-ink);
  font-size: 15px;
}

.page-login__actions {
  margin-top: 16px;
}

.page-login__secondary {
  margin-top: 10px;
}

/* 一键体验演示：比「去注册」更轻的入口，放在次要操作之后 */
.page-login__demo {
  margin-top: 10px;
}

.page-login__demo-hint {
  display: block;
  margin-top: 6px;
  text-align: center;
  color: var(--cc-text-3);
}

.page-login__foot {
  display: block;
  margin-top: 20px;
  text-align: center;
}
</style>
