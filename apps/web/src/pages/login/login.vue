<template>
  <view class="u-page page-login">
    <view class="page-login__brand">
      <view class="page-login__logo">🌱</view>
      <text class="u-title">棉花-辅导班管理</text>
      <text class="u-sub page-login__slogan">一家一号 · 选人定操作</text>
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
            @input="onPhoneInput"
          />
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
            @confirm="submit"
          />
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
    </view>

    <text class="u-note page-login__foot">一家人一个账号，登录后选「我是谁」开始记课时。</text>
  </view>
</template>

<script>
import { login } from '../../stores/auth.js'
import { isPassword, isPhone } from '../../utils/validate.js'
import { toast } from '../../utils/notify.js'

export default {
  data() {
    return {
      form: { phone: '', password: '' },
      errorText: '',
      loading: false,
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
.page-login {
  padding-top: 80rpx;
}

.page-login__brand {
  display: flex;
  flex-direction: column;
  align-items: center;
  margin-bottom: 48rpx;
}

.page-login__logo {
  font-size: 88rpx;
  line-height: 1.2;
  margin-bottom: 12rpx;
}

.page-login__slogan {
  margin-top: 8rpx;
  color: #A8977E;
}

.page-login__error {
  margin-top: 20rpx;
  padding: 16rpx 20rpx;
  border-radius: 12rpx;
  background-color: #FDECEC;
  color: #A32020;
  font-size: 30rpx;
}

.page-login__actions {
  margin-top: 32rpx;
}

.page-login__secondary {
  margin-top: 20rpx;
}

.page-login__foot {
  display: block;
  margin-top: 40rpx;
  text-align: center;
}
</style>
