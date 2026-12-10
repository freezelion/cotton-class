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

      <text class="u-note cc-feedback-card__notice">你的建议会出现在下方公开列表（不会显示联系方式）</text>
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

    <!-- ── 大家的反馈（表单下方独立区块）───────────── -->
    <view class="u-section">
      <text class="u-section__title">大家的反馈</text>
      <text class="u-section__meta">提过的建议都在这儿，包括我们改没改。</text>
    </view>

    <view class="u-card">
      <view v-if="fbError" class="cc-feedback-card__error-box">
        <text class="u-note">{{ fbError }}</text>
        <text class="u-action u-action--danger" @click="reload">重新加载</text>
      </view>

      <block v-if="fbItems.length">
        <view v-for="item in fbItems" :key="item.id" class="cc-feedback-card__item">
          <view class="cc-feedback-card__row" @click="toggle(item)">
            <view class="u-col">
              <view class="u-row u-row--wrap cc-feedback-card__meta">
                <text class="u-note">{{ item.date || '很早以前' }}</text>
                <text class="u-note cc-feedback-card__stars">{{ ratingText(item.rating) }}</text>
                <text class="u-badge" :class="badgeClass(item.status)">{{ statusLabel(item.status) }}</text>
              </view>
              <text class="u-sub cc-feedback-card__preview">{{ preview(item.text) }}</text>
            </view>
            <text class="u-action">{{ expandedId === item.id ? '收起' : '展开' }}</text>
          </view>

          <view v-if="expandedId === item.id" class="cc-feedback-card__detail">
            <text class="u-sub cc-feedback-card__full">{{ item.text || '（没有写正文）' }}</text>
            <view class="u-row u-row--wrap cc-feedback-card__meta">
              <text class="u-badge" :class="badgeClass(item.status)">{{ statusLabel(item.status) }}</text>
              <text v-if="item.status_date" class="u-note">更新于 {{ item.status_date }}</text>
            </view>
            <view class="cc-feedback-card__note">
              <text class="u-note">{{ item.note || '还没动过，先记下了。' }}</text>
            </view>
          </view>
        </view>
      </block>

      <view v-else-if="!fbLoading && !fbError" class="u-empty">
        <text class="u-empty__title">还没有人提建议</text>
        <text class="u-empty__desc">你有想说的？写在上面，第一条就是你。</text>
      </view>

      <view v-if="fbHasMore || fbExhausted" class="cc-feedback-card__more">
        <button
          class="u-btn u-btn--ghost u-btn--sm u-btn--block"
          :class="{ 'u-btn--disabled': !fbHasMore || fbLoading }"
          :disabled="!fbHasMore || fbLoading"
          @click="loadMore"
        >{{ fbHasMore ? (fbLoading ? '加载中…' : '加载更多') : '没有更多了' }}</button>
      </view>
    </view>
  </view>
</template>

<script>
import { apiListFeedback, apiSubmitFeedback } from '../../api/feedback.js'
import { toast } from '../../utils/notify.js'

/** 状态三档，对用户说人话；不认识的值一律回落「已收到」（与后端同一口径）。 */
const STATUS_LABEL = { received: '已收到', working: '在调整', done: '已上线' }

/** 本地插入时的第二道脱敏：与 server/feedback.py 的 redact 同口径（不用 lookbehind，兼容小程序）。 */
const RE_EMAIL = /[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}/g
const RE_PHONE = /\b1[3-9]\d{9}\b/g
const RE_LONGNUM = /\b\d{6,20}\b/g

function redact(text) {
  if (!text) return ''
  return String(text).replace(RE_EMAIL, '【已隐藏】')
    .replace(RE_PHONE, '【已隐藏】')
    .replace(RE_LONGNUM, '【已隐藏】')
}

function todayStr() {
  const d = new Date()
  const pad = (n) => (n < 10 ? '0' + n : String(n))
  return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate())
}

export default {
  name: 'feedback-card',
  data() {
    return {
      rating: 0,
      text: '',
      contact: '',
      formError: '',
      submitting: false,
      fbItems: [],
      fbNextBefore: 0,
      fbHasMore: false,
      fbExhausted: false,
      fbLoading: false,
      fbError: '',
      expandedId: null,
    }
  },
  computed: {
    canSubmit() {
      return !this.submitting && !!this.text.trim()
    },
  },
  mounted() {
    this.loadFeedback(true)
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
        const res = await apiSubmitFeedback(payload)
        // 乐观插顶：本条是自己刚写的，显示前按后端口径脱敏；不用等刷新/重进
        this.fbItems.unshift({
          id: (res && res.id) || 'local-' + Date.now(),
          date: todayStr(),
          rating: payload.rating,
          text: redact(payload.text),
          status: 'received',
          note: '',
          status_date: '',
        })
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
    /* ── 列表 ─────────────────────────────── */
    statusLabel(status) {
      return STATUS_LABEL[status] || '已收到'
    },
    badgeClass(status) {
      if (status === 'done') return 'cc-feedback-card__badge--done'
      if (status === 'working') return 'cc-feedback-card__badge--working'
      return 'cc-feedback-card__badge--received'
    },
    ratingText(rating) {
      const n = Number(rating)
      if (!Number.isInteger(n) || n < 1 || n > 5) return '未评分'
      return '★'.repeat(n) + '☆'.repeat(5 - n)
    },
    preview(text) {
      const s = String(text || '')
      return s.length > 40 ? s.slice(0, 40) + '…' : s
    },
    toggle(item) {
      this.expandedId = this.expandedId === item.id ? null : item.id
    },
    /** 供页面 onShow 调用：重进页面重新拉一次，状态改动能及时看到。 */
    reload() {
      this.loadFeedback(true)
    },
    loadMore() {
      if (this.fbLoading || !this.fbHasMore) return
      this.loadFeedback(false)
    },
    async loadFeedback(reset) {
      if (this.fbLoading) return
      this.fbLoading = true
      if (reset) {
        this.fbError = ''
        this.fbExhausted = false
      }
      try {
        const res = await apiListFeedback({
          before: reset ? 0 : this.fbNextBefore,
          limit: 10,
        })
        const items = (res && res.items) || []
        this.fbItems = reset ? items : this.fbItems.concat(items)
        this.fbNextBefore = (res && res.next_before) || 0
        this.fbHasMore = !!(res && res.has_more)
        // 首屏就没有更多 → 不显示按钮；是「加载更多」翻到底 → 换成禁用的「没有更多了」
        if (!reset && !this.fbHasMore && items.length) this.fbExhausted = true
        this.fbError = ''
      } catch (err) {
        // 列表挂了不影响上面的表单继续可用
        this.fbError = '列表没加载出来，刷新再试试'
      } finally {
        this.fbLoading = false
      }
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
.cc-feedback-card__error-box {
  display: flex;
  align-items: center;
  gap: var(--cc-s-2);
  padding: var(--cc-s-3);
  margin-bottom: var(--cc-s-3);
  background-color: var(--cc-danger-soft);
  border-radius: var(--cc-r-sm);
}

.cc-feedback-card__item {
  padding: var(--cc-s-3) 0;
  border-bottom: 1px solid var(--cc-line);
}

.cc-feedback-card__item:last-child {
  border-bottom: none;
}

.cc-feedback-card__row {
  display: flex;
  align-items: center;
  gap: var(--cc-s-2);
}

.cc-feedback-card__meta {
  gap: var(--cc-s-2);
}

.cc-feedback-card__stars {
  color: var(--cc-text-2);
}

.cc-feedback-card__preview {
  display: block;
  margin-top: var(--cc-s-1);
}

.cc-feedback-card__detail {
  margin-top: var(--cc-s-2);
  padding: var(--cc-s-3);
  background-color: var(--cc-surface-sunken);
  border-radius: var(--cc-r-sm);
}

.cc-feedback-card__full {
  display: block;
  white-space: pre-wrap;
  word-break: break-all;
  margin-bottom: var(--cc-s-2);
}

.cc-feedback-card__note {
  margin-top: var(--cc-s-2);
}

.cc-feedback-card__more {
  margin-top: var(--cc-s-3);
}

/* 状态徽标：沿用现有 token，不新增视觉体系（灰 / 橙 / 绿） */
.cc-feedback-card__badge--received {
  background-color: var(--cc-neutral);
  color: var(--cc-text-2);
}

.cc-feedback-card__badge--working {
  background-color: var(--cc-warn-soft);
  color: var(--cc-warn-ink);
}

.cc-feedback-card__badge--done {
  background-color: var(--cc-primary-soft);
  color: var(--cc-primary-deep);
}
</style>
