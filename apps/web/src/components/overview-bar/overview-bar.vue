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
  /* ★ 2026-12-13 review（用户「今天那一行有些过于宽了」）：
     手机窄屏上原来 width:100% 全宽 366px、只有三项数据 ⇒ 横向拉得很空。
     收紧到内容宽居中（最多 300px）。
     ⚠️ 仅手机档！桌面 1440 下页面卡片宽 1401px，这条若还锁 234px 会特别短
     ⇒ 下面的 @media (min-width:641px) 恢复全宽。 */
  width: fit-content;
  max-width: 300px;
  min-width: 0;
  box-sizing: border-box;
  min-height: 46px;
  margin-left: auto;
  margin-right: auto;
  margin-bottom: var(--cc-s-3);
  padding: var(--cc-s-1) var(--cc-s-2);
  border-radius: var(--cc-r-lg);
  /* ★ 2026-12-13（用户「美化不是花里胡哨」）：撤掉玻璃，回到干净纸面卡 ——
     实色白 + 细边 + 轻阴影，和页面其它卡片同一材质。 */
  background-color: var(--cc-surface);
  border: 1px solid var(--cc-line);
  box-shadow: var(--cc-shadow-card);
}

/* ★ 2026-12-13 用户反馈「今天那一行在电脑界面变得特别短」：
   桌面档恢复和下方卡片同宽（全宽），不再沿用手机的 fit-content 居中。 */

/* 「今天」范围标签（2026-12-13） */
.cc-overview__scope {
  flex: 0 0 auto;
  /* ★ 2026-12-13 用户「今天和几节课不在一条线」：
     原 align-self:center + padding:3px 8px ⇒ 文字中心 cy=147，
     而数字/标签走 align-items:baseline ⇒ cy=137/138，差 10px，肉眼明显不齐。
     ⇒ scope 也进 baseline 体系，去掉上下 padding（胶囊靠背景+描边+line-height 撑），
     实测三者 cy=138/138/137，一条线。 */
  align-self: baseline;
  padding: 0 8px;
  margin-right: 2px;
  border-radius: 999px;
  /* 清单 #7：11px 低于项目 13px 可读地板 */
  font-size: 13px;
  font-weight: 700;
  color: var(--cc-primary-deep);
  background-color: rgba(31, 122, 107, 0.10);
  border: 1px solid rgba(31, 122, 107, 0.22);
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

/* ★ 桌面档覆盖必须放在所有基础规则之后（同特异性靠后者胜），否则 flex:1 1 0 会盖回聚拢设置 */
@media (min-width: 641px) {
  .cc-overview {
    width: 100%;
    max-width: none;
    margin-left: 0;
    margin-right: 0;
    /* ★ 2026-12-13 用户「桌面这一行似乎两行、偏上、怪」：
       手机窄条里三项 flex:1 挤在一起没问题；桌面 1401px 还等分 ⇒
       每项 445px，数字被拉到 x≈271/717/1163 三个孤立位置，像散开的两行。
       ⇒ 桌面三项聚拢居中：item 取消等分、按内容宽 + 固定内距；整条 justify:center。 */
    justify-content: center;
  }

  .cc-overview__item {
    flex: 0 0 auto;
    min-width: 132px;
    justify-content: flex-start;
  }

  .cc-overview__scope {
    flex: 0 0 auto;
  }
}

</style>
