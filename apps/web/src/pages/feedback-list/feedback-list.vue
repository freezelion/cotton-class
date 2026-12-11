<template>
  <view class="page-fblist">
    <view class="u-card">
      <!-- 导航栏已经写了「大家的反馈」，页内不再重复一遍大标题，只留说明 -->
      <view class="page-fblist__head">
        <text class="u-note">提过的建议都在这儿，包括我们改没改。</text>
      </view>

      <view v-if="error" class="page-fblist__error">
        <text class="u-note">{{ error }}</text>
        <text class="u-action u-action--danger" @click="load(true)">重新加载</text>
      </view>

      <block v-if="items.length">
        <view v-for="item in items" :key="item.id" class="page-fblist__item">
          <view class="page-fblist__row" @click="toggle(item)">
            <view class="u-col">
              <view class="u-row u-row--wrap page-fblist__meta">
                <text class="u-note">{{ item.date || '很早以前' }}</text>
                <text class="u-note page-fblist__stars">{{ ratingText(item.rating) }}</text>
                <text class="u-badge" :class="badgeClass(item.status)">{{ statusLabel(item.status) }}</text>
              </view>
              <text class="u-sub page-fblist__preview">{{ preview(item.text) }}</text>
            </view>
            <text class="u-action">{{ expandedId === item.id ? '收起' : '展开' }}</text>
          </view>

          <view v-if="expandedId === item.id" class="page-fblist__detail">
            <text class="u-sub page-fblist__full">{{ item.text || '（没有写正文）' }}</text>
            <view class="u-row u-row--wrap page-fblist__meta">
              <text class="u-badge" :class="badgeClass(item.status)">{{ statusLabel(item.status) }}</text>
              <text v-if="item.status_date" class="u-note">更新于 {{ item.status_date }}</text>
            </view>
            <view class="page-fblist__note">
              <text class="u-note">{{ item.note || '还没动过，先记下了。' }}</text>
            </view>
          </view>
        </view>
      </block>

      <view v-else-if="!loading && !error" class="u-empty">
        <text class="u-empty__title">还没有人提建议</text>
        <text class="u-empty__desc">回「我的」页写一条，第一条就是你。</text>
      </view>

      <view v-if="hasMore || exhausted" class="page-fblist__more">
        <button
          class="u-btn u-btn--ghost u-btn--sm u-btn--block"
          :class="{ 'u-btn--disabled': !hasMore || loading }"
          :disabled="!hasMore || loading"
          @click="load(false)"
        >{{ hasMore ? (loading ? '加载中…' : '加载更多') : '没有更多了' }}</button>
      </view>
    </view>

    <view class="page-fblist__foot">
      <button class="u-btn u-btn--soft u-btn--block" @click="goMe">去写一条建议</button>
    </view>
  </view>
</template>

<script>
/**
 * 大家的反馈 —— 独立页。
 * 🚨 2026-12-11 用户要求：反馈列表不要常驻「我的」页占大量空间，
 *   改成一行小字链接，点开单独成页（数据越攒越多也不影响主界面）。
 * 口径与后端一致：状态只有 received/working/done 三档，未知值一律回落「已收到」。
 */
import { apiListFeedback } from '../../api/feedback.js'
import { toast } from '../../utils/notify.js'

const STATUS_LABEL = { received: '已收到', working: '在调整', done: '已上线' }
const PAGE_SIZE = 20

export default {
  data() {
    return {
      items: [],
      nextBefore: 0,
      hasMore: false,
      exhausted: false,
      loading: false,
      error: '',
      expandedId: null,
    }
  },
  onLoad() {
    this.load(true)
  },
  methods: {
    async load(reset) {
      if (this.loading) return
      this.loading = true
      this.error = ''
      try {
        const res = await apiListFeedback({
          before: reset ? 0 : this.nextBefore,
          limit: PAGE_SIZE,
        })
        const items = (res && res.items) || []
        this.items = reset ? items : this.items.concat(items)
        this.nextBefore = (res && res.next_before) || 0
        this.hasMore = !!(res && res.has_more)
        this.exhausted = !this.hasMore && this.items.length > 0
        if (reset) this.expandedId = null
      } catch (err) {
        this.error = '列表没加载出来，刷新再试试'
        if (err && err.handled) this.error = '列表没加载出来'
        toast(this.error)
      } finally {
        this.loading = false
      }
    },
    statusLabel(status) {
      return STATUS_LABEL[status] || '已收到'
    },
    badgeClass(status) {
      if (status === 'done') return 'page-fblist__badge--done'
      if (status === 'working') return 'page-fblist__badge--working'
      return 'page-fblist__badge--received'
    },
    ratingText(rating) {
      const n = Number(rating)
      if (!Number.isInteger(n) || n < 1 || n > 5) return '未评分'
      return '★'.repeat(n) + '☆'.repeat(5 - n)
    },
    preview(text) {
      const s = String(text || '')
      return s.length > 60 ? s.slice(0, 60) + '…' : s
    },
    toggle(item) {
      this.expandedId = this.expandedId === item.id ? null : item.id
    },
    goMe() {
      uni.switchTab({ url: '/pages/me/me' })
    },
  },
}
</script>

<style scoped>
.page-fblist {
  padding: var(--cc-s-3);
}

.page-fblist__head {
  margin-bottom: var(--cc-s-2);
}

.page-fblist__head .u-strong {
  display: block;
  font-size: 17px;
}

.page-fblist__head .u-note {
  display: block;
  margin-top: 2px;
}

.page-fblist__error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--cc-s-2);
  padding: var(--cc-s-2);
  background-color: var(--cc-warn-soft, #FDF3E7);
  border-radius: 10px;
  margin-bottom: var(--cc-s-2);
}

.page-fblist__item {
  padding: var(--cc-s-3) 0;
  border-bottom: 1px solid var(--cc-line);
}

.page-fblist__item:last-child {
  border-bottom: none;
}

.page-fblist__row {
  display: flex;
  align-items: center;
  gap: var(--cc-s-2);
}

.page-fblist__meta {
  gap: var(--cc-s-2);
}

.page-fblist__stars {
  color: var(--cc-text-2);
}

.page-fblist__preview {
  display: block;
  margin-top: 4px;
}

.page-fblist__detail {
  margin-top: var(--cc-s-2);
  padding: var(--cc-s-2);
  background-color: var(--cc-surface-sunken);
  border-radius: 10px;
}

.page-fblist__full {
  display: block;
  white-space: pre-wrap;
  word-break: break-word;
}

.page-fblist__note {
  margin-top: var(--cc-s-2);
  padding-top: var(--cc-s-2);
  border-top: 1px dashed var(--cc-line);
}

.page-fblist__more {
  margin-top: var(--cc-s-3);
}

.page-fblist__foot {
  margin-top: var(--cc-s-3);
}

.page-fblist__badge--received {
  background-color: var(--cc-surface-sunken);
  color: var(--cc-text-2);
}

.page-fblist__badge--working {
  background-color: var(--cc-accent-soft, #FCF9EB);
  color: var(--cc-accent-deep, #7D6A12);
}

.page-fblist__badge--done {
  background-color: var(--cc-primary-soft);
  color: var(--cc-primary-deep);
}
</style>
