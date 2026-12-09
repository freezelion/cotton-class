<template>
  <view class="u-card cc-classcard" @click="$emit('open', item)">
    <!-- 头图 banner（§114）：命中关键词→插画铺满+白字浮层；未命中→马卡龙淡底色块（ink 字） -->
    <view class="cc-classcard__banner" :style="cover ? '' : { backgroundColor: soft }">
      <image v-if="cover" class="cc-classcard__banner-img" :src="cover" mode="aspectFill" />
      <view class="cc-classcard__banner-row">
        <view class="cc-classcard__dot" :style="{ backgroundColor: cover ? '#FFFFFF' : color }"></view>
        <text
          class="cc-classcard__name"
          :class="{ 'cc-classcard__name--cover': !!cover }"
        >{{ item.name }}</text>
        <view class="cc-classcard__badges">
          <text v-if="item.shared" class="u-badge u-badge--shared">⇄ 共享</text>
          <text v-if="item.status === 'archived'" class="u-badge u-badge--plain">已归档</text>
        </view>
      </view>
    </view>

    <text v-if="item.institution" class="u-note cc-classcard__org">{{ item.institution }}</text>

    <!-- 余额胶囊 + 进度条 -->
    <view class="cc-classcard__balance">
      <text
        class="cc-classcard__quota"
        :class="quotaClass"
      >{{ quotaText }}</text>
      <text class="cc-classcard__schedule">{{ scheduleText }}</text>
    </view>

    <!-- 果汁瓶：已用课时=液面高度；剩≤阈值转红+角标；「不限」态不画瓶 -->
    <view v-if="showBottle" class="cc-classcard__bottle-row">
      <view class="cc-classcard__bottle" :class="{ 'cc-classcard__bottle--low': bottleLow }">
        <view class="cc-classcard__bottle-neck"></view>
        <view class="cc-classcard__bottle-body">
          <view class="cc-classcard__bottle-liquid" :style="{ height: bottleFill }"></view>
        </view>
      </view>
      <text v-if="bottleLow" class="cc-classcard__bottle-flag">快见底啦</text>
    </view>

    <view v-if="progressPct !== null" class="cc-classcard__progress">
      <view class="cc-classcard__progress-bg">
        <view
          class="cc-classcard__progress-fill"
          :class="{ 'cc-classcard__progress-fill--danger': progressPct >= 90 }"
          :style="{ width: progressWidth }"
        ></view>
      </view>
      <text class="u-note cc-classcard__progress-text">已用 {{ progressText }}</text>
    </view>

    <!-- 成员 -->
    <view class="cc-classcard__members">
      <text
        v-for="student in item.enrolled_students"
        :key="student.id"
        class="u-badge cc-classcard__member"
      >{{ student.name }}</text>
      <text v-if="!item.enrolled_students.length" class="u-note">暂无成员</text>
    </view>

    <!-- 派生指标：null 的整块不渲染 -->
    <view v-if="hasMoney" class="cc-classcard__money">
      <view v-if="item.metrics.unit_price !== null" class="cc-classcard__money-item">
        <text class="u-note">单价</text>
        <text class="cc-classcard__money-value">¥{{ item.metrics.unit_price }}</text>
      </view>
      <view v-if="item.metrics.invested !== null" class="cc-classcard__money-item">
        <text class="u-note">已投入</text>
        <text class="cc-classcard__money-value">¥{{ item.metrics.invested }}</text>
      </view>
      <view v-if="item.metrics.remaining_value !== null" class="cc-classcard__money-item">
        <text class="u-note">剩余价值</text>
        <text class="cc-classcard__money-value">¥{{ item.metrics.remaining_value }}</text>
      </view>
    </view>

    <!-- 异常才高亮 -->
    <view v-if="warningText" class="u-warn u-warn--danger cc-classcard__warn">
      <text>{{ warningText }}</text>
    </view>
  </view>
</template>

<script>
import { WEEKDAY_NAMES } from '../../utils/date.js'
import { matchCover } from '../../utils/covers.js'

export default {
  props: {
    /** 班级对象（后端 /api/classes 返回的原始结构）。 */
    item: { type: Object, required: true },
    /** 该班在本家庭的序号色。 */
    color: { type: String, default: '#2E7D6F' },
    /** 未命中插画时的 banner 淡底（softFill：fill 压白 15%，保证 ink 字 ≥4.5:1）。 */
    soft: { type: String, default: '#F3EADC' },
    /** 课时预警阈值（settings.warn_sessions_threshold）。 */
    warnThreshold: { type: Number, default: 3 },
  },
  emits: ['open'],
  computed: {
    /** 班级名 → 插画封面；未命中 null → 马卡龙色块 banner。 */
    cover() {
      return matchCover(this.item.name)
    },
    remaining() {
      const left = this.item.remaining ? this.item.remaining.sessions_left : null
      return typeof left === 'number' ? left : null
    },
    unlimited() {
      return this.item.remaining ? this.item.remaining.quota_text === '不限' : true
    },
    /** 果汁瓶只在「有限课时」且 total_sessions 是有效数字时出现；None=不限态不画瓶。 */
    bottleTotal() {
      const total = this.item.total_sessions
      return typeof total === 'number' && total > 0 ? total : null
    },
    showBottle() {
      return !this.unlimited && this.bottleTotal !== null
    },
    /** 液面高度 = 已用 / 总数（0~100%）。 */
    bottleFill() {
      if (!this.showBottle) return '0%'
      const used = Number(this.item.used_sessions) || 0
      const pct = Math.round(used * 1000 / this.bottleTotal) / 10
      return Math.min(100, Math.max(0, pct)) + '%'
    },
    /** 剩≤预警阈值（默认 3 节）→ 红色液面 + 角标。 */
    bottleLow() {
      return this.showBottle && this.remaining !== null && this.remaining <= this.warnThreshold
    },
    /** 余额胶囊文案。 */
    quotaText() {
      if (this.unlimited) return '不限'
      const used = this.item.used_sessions
      return '剩 ' + (this.remaining === null ? '—' : this.remaining) + ' / ' + this.item.quota_text + ' 节'
    },
    /** ≤阈值 红；≤90% 用满 红。 */
    quotaClass() {
      if (this.unlimited) return 'cc-classcard__quota--plain'
      if (this.remaining === null) return 'cc-classcard__quota--plain'
      if (this.remaining <= this.warnThreshold) return 'cc-classcard__quota--danger'
      if (this.progressPct !== null && this.progressPct >= 90) return 'cc-classcard__quota--danger'
      return 'cc-classcard__quota--normal'
    },
    progressPct() {
      const pct = this.item.metrics ? this.item.metrics.progress_pct : null
      return typeof pct === 'number' ? pct : null
    },
    progressWidth() {
      const pct = this.progressPct
      if (pct === null) return '0%'
      return Math.min(100, Math.max(0, pct)) + '%'
    },
    progressText() {
      const pct = this.progressPct
      if (pct === null) return '—'
      return pct + '%'
    },
    hasMoney() {
      const metrics = this.item.metrics || {}
      return metrics.unit_price !== null || metrics.invested !== null || metrics.remaining_value !== null
    },
    scheduleText() {
      const slots = this.item.slots_parsed || []
      if (!slots.length) return '未排课'
      return slots.map((slot) => {
        const days = (slot.days || []).map((day) => WEEKDAY_NAMES[day]).join('、')
        return days + ' ' + slot.time
      }).join('；')
    },
    warningText() {
      const warning = this.item.remaining ? this.item.remaining.warning : null
      if (warning === 'expired') return '课时已经用完了'
      if (warning === 'sessions') return '只剩 ' + this.remaining + ' 节了，注意续课'
      return ''
    },
  },
}
</script>

<style scoped>
/* ── 头图 banner：140rpx，顶到卡边（u-card 内边距 24rpx 用负 margin 抵消）── */
.cc-classcard__banner {
  position: relative;
  display: flex;
  align-items: flex-end;
  min-height: 140rpx;
  margin: -24rpx -24rpx 20rpx;
  padding: 16rpx 24rpx;
  border-radius: 28rpx 28rpx 0 0;   /* 卡面圆角 28rpx 不变，banner 只圆上角 */
  overflow: hidden;
}

.cc-classcard__banner-img {
  position: absolute;
  left: 0;
  top: 0;
  width: 100%;
  height: 100%;
}

.cc-classcard__banner-row {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  flex: 1;
  min-width: 0;
}

.cc-classcard__dot {
  width: 20rpx;
  height: 20rpx;
  border-radius: 50%;
  margin-right: 12rpx;
  flex-shrink: 0;
}

.cc-classcard__name {
  font-size: 36rpx;
  font-weight: 700;
  color: #43382B;
  flex: 1;
  min-width: 0;
}

/* 插画上白字浮层：深棕半透明胶囊兜底，白字对混合底 ≥4.5:1 */
.cc-classcard__name--cover {
  flex: 0 1 auto;
  padding: 6rpx 20rpx;
  border-radius: 999rpx;
  background-color: rgba(67, 56, 43, 0.75);
  color: #FFFFFF;
}

.cc-classcard__badges {
  display: flex;
  align-items: center;
  flex-shrink: 0;
}

.cc-classcard__org {
  display: block;
  margin-top: 6rpx;
}

.cc-classcard__balance {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 18rpx;
}

.cc-classcard__quota {
  display: inline-block;
  padding: 8rpx 22rpx;
  border-radius: 999rpx;
  font-size: 32rpx;
  font-weight: 700;
}

.cc-classcard__quota--normal {
  background-color: #E6F2EF;
  color: #146054;
}

.cc-classcard__quota--danger {
  background-color: #FDECEC;
  color: #A32020;
}

.cc-classcard__quota--plain {
  background-color: #F2EFE9;
  color: #7A6C58;
}

.cc-classcard__schedule {
  font-size: 28rpx;
  color: #7A6C58;
  text-align: right;
  flex: 1;
  margin-left: 16rpx;
}

/* 果汁瓶：瓶口 + 圆角矩形瓶身 + 液面（纯 CSS，无图片/动画依赖） */
.cc-classcard__bottle-row {
  display: flex;
  align-items: flex-end;
  justify-content: flex-end;
  margin-top: 16rpx;
}

.cc-classcard__bottle {
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 56rpx;
  height: 104rpx;
}

.cc-classcard__bottle-neck {
  width: 24rpx;
  height: 16rpx;
  border: 3rpx solid #B9C7C0;
  border-bottom: none;
  border-radius: 8rpx 8rpx 0 0;
  background-color: #FFFFFF;
}

.cc-classcard__bottle-body {
  position: relative;
  width: 56rpx;
  height: 84rpx;
  overflow: hidden;
  border: 3rpx solid #B9C7C0;
  border-radius: 12rpx 12rpx 18rpx 18rpx;
  background-color: #FDF8F0;
}

.cc-classcard__bottle-liquid {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  background-color: #61C3A5;
}

.cc-classcard__bottle--low .cc-classcard__bottle-neck,
.cc-classcard__bottle--low .cc-classcard__bottle-body {
  border-color: #C92A2A;
}

.cc-classcard__bottle--low .cc-classcard__bottle-liquid {
  background-color: #C92A2A;
}

.cc-classcard__bottle-flag {
  margin: 0 0 8rpx 12rpx;
  padding: 4rpx 14rpx;
  border-radius: 999rpx;
  background-color: #FDECEC;
  color: #A32020;
  font-size: 24rpx;
  line-height: 1.4;
}

.cc-classcard__progress {
  margin-top: 16rpx;
}

.cc-classcard__progress-bg {
  height: 14rpx;
  border-radius: 999rpx;
  background-color: #F0EDE7;
  overflow: hidden;
}

.cc-classcard__progress-fill {
  height: 100%;
  background-color: #1F7A6B;
  border-radius: 999rpx;
}

.cc-classcard__progress-fill--danger {
  background-color: #C92A2A;
}

.cc-classcard__progress-text {
  display: block;
  margin-top: 8rpx;
}

.cc-classcard__members {
  display: flex;
  flex-wrap: wrap;
  margin-top: 16rpx;
}

.cc-classcard__member {
  margin: 0 8rpx 8rpx 0;
}

.cc-classcard__money {
  display: flex;
  flex-wrap: wrap;
  margin-top: 12rpx;
}

.cc-classcard__money-item {
  margin-right: 32rpx;
}

.cc-classcard__money-value {
  display: block;
  font-size: 32rpx;
  font-weight: 600;
  color: #43382B;
}

.cc-classcard__warn {
  margin-top: 16rpx;
}
</style>
