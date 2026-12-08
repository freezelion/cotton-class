<template>
  <view class="u-card cc-classcard" @click="$emit('open', item)">
    <!-- 头部：名称 + 徽标 -->
    <view class="cc-classcard__head">
      <view class="cc-classcard__title">
        <view class="cc-classcard__dot" :style="{ backgroundColor: color }"></view>
        <text class="u-strong cc-classcard__name">{{ item.name }}</text>
      </view>
      <view class="cc-classcard__badges">
        <text v-if="item.shared" class="u-badge u-badge--shared">⇄ 共享</text>
        <text v-if="item.status === 'archived'" class="u-badge u-badge--plain">已归档</text>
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

export default {
  props: {
    /** 班级对象（后端 /api/classes 返回的原始结构）。 */
    item: { type: Object, required: true },
    /** 该班在本家庭的序号色。 */
    color: { type: String, default: '#2E7D6F' },
    /** 课时预警阈值（settings.warn_sessions_threshold）。 */
    warnThreshold: { type: Number, default: 3 },
  },
  emits: ['open'],
  computed: {
    remaining() {
      const left = this.item.remaining ? this.item.remaining.sessions_left : null
      return typeof left === 'number' ? left : null
    },
    unlimited() {
      return this.item.remaining ? this.item.remaining.quota_text === '不限' : true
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
.cc-classcard__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.cc-classcard__title {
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
}

.cc-classcard__name {
  font-size: 36rpx;
}

.cc-classcard__badges {
  display: flex;
  align-items: center;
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
  color: #8B929C;
}

.cc-classcard__schedule {
  font-size: 28rpx;
  color: #5A6069;
  text-align: right;
  flex: 1;
  margin-left: 16rpx;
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
  color: #1F2328;
}

.cc-classcard__warn {
  margin-top: 16rpx;
}
</style>
