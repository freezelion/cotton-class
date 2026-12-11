<template>
  <view class="cc-feedback-card">
    <!-- ── 提交表单 ─────────────────────────────── -->
    <view class="u-card">
      <view class="u-card__head">
        <text class="u-strong">说说你的建议</text>
      </view>

      <view class="cc-feedback-card__rate">
        <text class="u-strong cc-feedback-card__label">打个分</text>
        <view class="u-row u-row--wrap">
          <text
            v-for="n in 5"
            :key="n"
            class="u-action cc-feedback-card__star"
            :class="{ 'cc-feedback-card__star--on': n <= rating }"
            @click="setRating(n)"
          >{{ n <= rating ? '★' : '☆' }}</text>
          <text class="u-note cc-feedback-card__rate-hint">{{ rating ? rating + ' 星' : '不想打分也没关系' }}</text>
        </view>
      </view>

      <view class="cc-feedback-card__text-row">
        <text class="u-strong cc-feedback-card__label">你的建议</text>
        <textarea
          v-model="text"
          class="u-input cc-feedback-card__textarea"
          maxlength="2000"
          placeholder="哪里用着不顺手？想加什么功能？写下来就行。"
          placeholder-class="u-field__value--placeholder" aria-label="联系方式"/>
      </view>

      <view class="u-field">
        <text class="u-field__label">联系方式</text>
        <view class="u-field__control">
          <input
            v-model="contact"
            class="u-input"
            maxlength="120"
            placeholder="选填，不会公开"
            placeholder-class="u-field__value--placeholder" aria-label="联系方式"/>
        </view>
      </view>

      <text class="u-note cc-feedback-card__notice">你的建议会公开出现在「大家的反馈」里（联系方式不会显示）</text>
      <text v-if="formError" class="u-note cc-feedback-card__error">{{ formError }}</text>

      <view class="cc-feedback-card__submit">
        <button
          class="u-btn u-btn--primary u-btn--block"
          :class="{ 'u-btn--disabled': !canSubmit }"
          :disabled="!canSubmit"
          @click="submit"
        >{{ submitting ? '提交中…' : '提交建议' }}</button>
      </view>
    </view>

    <!-- 🚨 2026-12-11 用户要求：反馈列表不再常驻本页占大量空间（数据越攒越多），
         改成一行小字链接，点开走独立页 pages/feedback-list。 -->
    <view class="cc-feedback-card__link-row" @click="openList">
      <!-- ⚠️ 必须用 <view> 不能用 <text>：uni-app 的 <text> 会套一层内联 span，
           那层 span 不带 scoped 的 data-v 属性，本页样式选不中它，
           它的盒子只按字体算（15px）→ a11y 门禁判 <24px 命中区（本项目已踩过两次）。 -->
      <view class="cc-feedback-card__link">
        {{ justSent ? '刚提的建议在这里看 ▸ 大家的反馈' : '大家的反馈 · 提过的建议都在这儿 ▸' }}
      </view>
    </view>

  </view>
</template>

<script>
import { apiSubmitFeedback } from '../../api/feedback.js'
import { toast } from '../../utils/notify.js'

export default {
  name: 'feedback-card',
  data() {
    return {
      rating: 0,
      text: '',
      contact: '',
      formError: '',
      submitting: false,
      justSent: false,
    }
  },
  computed: {
    canSubmit() {
      return !this.submitting && !!this.text.trim()
    },
  },
  methods: {
    /* ── 表单 ─────────────────────────────── */
    setRating(n) {
      this.rating = this.rating === n ? 0 : n
      this.formError = ''
    },
    async submit() {
      if (!this.text.trim()) {
        this.formError = '写点什么再提交吧'
        return
      }
      if (this.submitting) return
      this.submitting = true
      this.formError = ''
      const payload = {
        rating: this.rating || null,
        text: this.text.trim(),
        contact: this.contact.trim() || null,
      }
      try {
        await apiSubmitFeedback(payload)
        this.justSent = true
        this.rating = 0
        this.text = ''
        this.contact = ''
        this.fbError = ''
        toast('已收到，谢谢你的建议')
      } catch (err) {
        if (!err || !err.handled) toast(err && err.message ? err.message : '提交失败，请再试一次')
        // 失败不清空表单，家长可以改完再提交
      } finally {
        this.submitting = false
      }
    },
    /** 打开独立页看大家的反馈（表单页只留一行链接，不再常驻列表）。 */
    openList() {
      uni.navigateTo({ url: '/pages/feedback-list/feedback-list' })
    },
  },
}
</script>

<style scoped>
/* ── 表单 ─────────────────────────────────── */
.cc-feedback-card__rate {
  margin-bottom: var(--cc-s-3);
}

.cc-feedback-card__label {
  display: block;
  margin-bottom: var(--cc-s-2);
}

/* u-action 提供 44px 命中区；★/☆ 双通道（形状 + 颜色）区分选中 */
.cc-feedback-card__star {
  font-size: var(--cc-fs-title);
  color: var(--cc-text-3);
}

.cc-feedback-card__star--on {
  color: var(--cc-primary-deep);
}

.cc-feedback-card__rate-hint {
  margin-left: var(--cc-s-2);
}

.cc-feedback-card__text-row {
  margin-bottom: var(--cc-s-3);
}

.cc-feedback-card__textarea {
  width: 100%;
  min-height: calc(var(--cc-tap-xl) * 2);
  padding: var(--cc-s-2);
  background-color: var(--cc-surface-sunken);
  border-radius: var(--cc-r-sm);
  line-height: var(--cc-lh-base);
}

.cc-feedback-card__notice {
  display: block;
  margin-top: var(--cc-s-2);
}

.cc-feedback-card__error {
  display: block;
  margin-top: var(--cc-s-2);
  color: var(--cc-danger);
}

.cc-feedback-card__submit {
  margin-top: var(--cc-s-3);
}

/* ── 列表 ─────────────────────────────────── */

/* 状态徽标：沿用现有 token，不新增视觉体系（灰 / 橙 / 绿） */

/* 一行小字链接：视觉轻（u-note 级字号），但命中区保证 ≥44px 可点 */
.cc-feedback-card__link-row {
  display: flex;
  align-items: center;
  min-height: 44px;
  padding: var(--cc-s-2) 0;
  cursor: pointer;
}

.cc-feedback-card__link {
  font-size: 13px;
  line-height: 24px;
  color: var(--cc-primary-deep);
  font-weight: 600;
}
</style>
