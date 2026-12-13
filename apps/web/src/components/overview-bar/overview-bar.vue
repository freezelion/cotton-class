<template>
  <!-- Q9-3：四个 tab 共用的今日总览条。数字全部来自真实数据，取不到显示「—」。 -->
  <view class="cc-overview" role="group" aria-label="今日总览">
    <!-- ★ 2026-12-13：补一个可见的「今天」标签 ——
         vision 复核指出「页面下方整月很多课，顶部却写 1 节课，用户不知道这是今日还是本月」。
         点它也能跳到今天（和整条统计一样可点）。 -->
    <view
      class="cc-overview__scope"
      role="button"
      tabindex="0"
      @click="goToday"
      @keydown="onKey(goToday, $event)"
    >今天</view>

    <view
      class="cc-overview__item"
      role="button"
      tabindex="0"
      @click="goToday"
      @keydown="onKey(goToday, $event)"
    >
      <text class="cc-overview__value">{{ counts.total }}</text>
      <text class="cc-overview__label">节课</text>
    </view>

    <view class="cc-overview__sep" aria-hidden="true"></view>

    <view
      class="cc-overview__item cc-overview__item--alert"
      role="button"
      tabindex="0"
      @click="goPending"
      @keydown="onKey(goPending, $event)"
    >
      <text class="cc-overview__value">{{ counts.pending }}</text>
      <text class="cc-overview__label">节没打卡</text>
    </view>

    <view class="cc-overview__sep" aria-hidden="true"></view>

    <view
      class="cc-overview__item"
      role="button"
      tabindex="0"
      @click="goConfirm"
      @keydown="onKey(goConfirm, $event)"
    >
      <text class="cc-overview__value">{{ counts.confirmations }}</text>
      <text class="cc-overview__label">条待确认</text>
    </view>
  </view>
</template>

<script>
import { overviewCounts } from '../../utils/ai-chat-logic.js'
import { pendingSuggestionCount } from '../../utils/pet-suggestions.js'
import { todayOverview } from '../../utils/today-overview.js'

export default {
  name: 'OverviewBar',
  computed: {
    /** 课次数据来自共享 todayOverview；待确认条数来自建议单例（按 kind 去重）。 */
    counts() {
      return overviewCounts(todayOverview.sessions, pendingSuggestionCount())
    },
  },
  methods: {
    onKey(action, event) {
      const key = event && event.key
      if (key === 'Enter' || key === ' ' || key === 'Spacebar') {
        if (event && event.preventDefault) event.preventDefault()
        action()
      }
    },
    goToday() {
      uni.switchTab({ url: '/pages/today/today' })
    },
    /** 点「未打卡」→ 回今天页并弹第一个未打卡课次的 session-dialog。 */
    goPending() {
      const open = () => uni.$emit('cotton:open-first-pending')
      uni.switchTab({
        url: '/pages/today/today',
        success: open,
        fail: open, // 已在今天页时某些端 switchTab 会走 fail，仍然发事件
      })
    },
    goConfirm() {
      uni.navigateTo({ url: '/pages/ai-chat/ai-chat?from=overview' })
    },
  },
}
</script>

<style scoped>
.cc-overview {
  display: flex;
  align-items: center;
  width: 100%;
  box-sizing: border-box;
  min-height: 52px;
  margin-bottom: var(--cc-s-3);
  padding: var(--cc-s-1) var(--cc-s-2);
  border-radius: var(--cc-r-lg);
  /* ★ 2026-12-13 全站液态玻璃改造：统计条浮在彩色渐变上 ⇒ 用玻璃
     （之前是纯下沉灰面，和下面白色卡片一个平面 ⇒ 整页看着平）。
     注意文字对比度：玻璃底 alpha 0.66，数字用深色（--cc-primary-deep / --cc-text）。 */
  background-color: rgba(255, 255, 255, 0.72);
  border: 1px solid rgba(255, 255, 255, 0.6);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.95),
    0 4px 16px rgba(60, 45, 30, 0.10);
}

@supports ((backdrop-filter: blur(14px)) or (-webkit-backdrop-filter: blur(14px))) {
  .cc-overview {
    /* ★ 白层再低一点（0.55→0.42）：背后有彩色光斑时才能透出色（玻璃成立的前提） */
    background-color: rgba(255, 255, 255, 0.42);
    backdrop-filter: blur(18px) saturate(1.9);
    -webkit-backdrop-filter: blur(18px) saturate(1.9);
  }
}

/* 「今天」范围标签（2026-12-13） */
.cc-overview__scope {
  flex: 0 0 auto;
  align-self: center;
  padding: 3px 8px;
  margin-right: 2px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 700;
  color: var(--cc-primary-deep);
  background-color: rgba(31, 122, 107, 0.10);
  border: 1px solid rgba(31, 122, 107, 0.22);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.8);
  min-height: 24px;
  line-height: 24px;
}

.cc-overview__item {
  display: flex;
  flex: 1 1 0;
  flex-direction: row;
  align-items: baseline;
  justify-content: center;
  gap: var(--cc-s-1);
  min-width: 0;
  min-height: var(--cc-tap-md);
  white-space: nowrap;
}

.cc-overview__sep {
  flex: 0 0 1px;
  width: 1px;
  height: 18px;
  background-color: var(--cc-line-border);
}

/* 层次靠字号 + 字重，不用 opacity（本项目铁律） */
.cc-overview__value {
  font-size: var(--cc-fs-body);
  font-weight: 700;
  color: var(--cc-primary-deep);
}

.cc-overview__item--alert .cc-overview__value {
  color: var(--cc-danger-ink);
}

.cc-overview__label {
  font-size: var(--cc-fs-note);
  font-weight: 400;
  color: var(--cc-text-2);
}
</style>
