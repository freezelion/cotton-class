<template>
  <view class="u-card cc-classcard" @click="$emit('open', item)">
    <!-- 头图 banner（§114）：命中关键词→插画铺满+白字浮层；未命中→马卡龙淡底色块（ink 字） -->
    <view class="cc-classcard__banner" :style="cover ? '' : { backgroundColor: soft }">
      <image v-if="cover" class="cc-classcard__banner-img" :src="cover" mode="aspectFill" :alt="(item.name || '') + ' 的课程封面'"/>
      <!-- 右上角文字动作：独立命中区，.stop 不吞掉整卡的「打开详情」 -->
      <view class="cc-classcard__edit" @click.stop="$emit('edit', item)">
        <text class="u-action">编辑</text>
      </view>
      <view class="cc-classcard__banner-row">
        <view class="cc-classcard__dot" :style="{ backgroundColor: cover ? 'var(--cc-surface)' : color }"></view>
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

    <!-- 有效期：和上面的课时限制相互独立（到期停课 / 次数用完停课） -->
    <view v-if="endText" class="cc-classcard__period">
      <text class="u-note cc-classcard__period-text">{{ endText }}</text>
      <text v-if="expired" class="u-badge u-badge--danger">已过期</text>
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
import { parseDate, todayDate, WEEKDAY_NAMES } from '../../utils/date.js'
import { matchCover } from '../../utils/covers.js'
import { DEFAULT_CLASS_COLOR } from '../../utils/palette.js'

export default {
  props: {
    /** 班级对象（后端 /api/classes 返回的原始结构）。 */
    item: { type: Object, required: true },
    /** 该班在本家庭的序号色。 */
    color: { type: String, default: DEFAULT_CLASS_COLOR },
    /** 未命中插画时的 banner 淡底（softFill：fill 压白 15%，保证 ink 字 ≥4.5:1）。 */
    soft: { type: String, default: 'var(--cc-line)' },
    /** 课时预警阈值（settings.warn_sessions_threshold）。 */
    warnThreshold: { type: Number, default: 3 },
  },
  emits: ['open', 'edit'],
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
    /** 有效期：结束日期为空 = 长期有效，整块不渲染（不给卡片添噪音）。 */
    endText() {
      return this.item.end_date ? '有效期至 ' + this.item.end_date : ''
    },
    /** 结束日期早于今天 = 已过期；与「课时用完」是两个独立限制。 */
    expired() {
      const end = parseDate(this.item.end_date)
      if (!end) return false
      return end.getTime() < todayDate().getTime()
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
/* ── 头图 banner：70px，顶到卡边（u-card 内边距 12px 用负 margin 抵消）── */
.cc-classcard__banner {
  position: relative;
  display: flex;
  align-items: flex-end;
  min-height: 70px;
  margin: -12px -12px 10px;
  padding: 8px 12px;
  border-radius: 14px 14px 0 0;   /* 卡面圆角 14px 不变，banner 只圆上角 */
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

/* 右上角编辑动作：白底胶囊托底，u-action 的青绿字压白底 ≥4.5:1；命中区由 .u-action 的 44px 保证 */
.cc-classcard__edit {
  position: absolute;
  top: var(--cc-s-2);
  right: var(--cc-s-2);
  z-index: 2;
  padding: 0 var(--cc-s-1);
  border-radius: var(--cc-r-pill);
  background-color: var(--cc-surface);
}

.cc-classcard__dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  margin-right: 6px;
  flex-shrink: 0;
}

.cc-classcard__name {
  font-size: 18px;
  font-weight: 700;
  color: var(--cc-text);
  flex: 1;
  min-width: 0;
}

/* 插画上白字浮层：深棕半透明胶囊兜底，白字对混合底 ≥4.5:1 */
.cc-classcard__name--cover {
  flex: 0 1 auto;
  padding: 3px 10px;
  border-radius: 499.5px;
  background-color: rgba(67, 56, 43, 0.75);
  color: var(--cc-surface);
}

.cc-classcard__badges {
  display: flex;
  align-items: center;
  flex-shrink: 0;
}

.cc-classcard__org {
  display: block;
  margin-top: 3px;
}

.cc-classcard__balance {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 9px;
}

.cc-classcard__quota {
  display: inline-block;
  padding: 4px 11px;
  border-radius: 499.5px;
  font-size: 16px;
  font-weight: 700;
}

.cc-classcard__quota--normal {
  background-color: var(--cc-primary-soft-2);
  color: var(--cc-primary-deep);
}

.cc-classcard__quota--danger {
  background-color: var(--cc-danger-soft);
  color: var(--cc-danger-ink);
}

.cc-classcard__quota--plain {
  background-color: var(--cc-neutral-2);
  color: var(--cc-text-2);
}

.cc-classcard__schedule {
  font-size: 14px;
  color: var(--cc-text-2);
  text-align: right;
  flex: 1;
  margin-left: 8px;
}

/* 果汁瓶：瓶口 + 圆角矩形瓶身 + 液面（纯 CSS，无图片/动画依赖） */
.cc-classcard__bottle-row {
  display: flex;
  align-items: flex-end;
  justify-content: flex-end;
  margin-top: 8px;
}

.cc-classcard__bottle {
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 28px;
  height: 52px;
}

.cc-classcard__bottle-neck {
  width: 12px;
  height: 8px;
  border: 1.5px solid var(--cc-primary-line);
  border-bottom: none;
  border-radius: 4px 4px 0 0;
  background-color: var(--cc-surface);
}

.cc-classcard__bottle-body {
  position: relative;
  width: 28px;
  height: 42px;
  overflow: hidden;
  border: 1.5px solid var(--cc-primary-line);
  border-radius: 6px 6px 9px 9px;
  background-color: var(--cc-bg);
}

.cc-classcard__bottle-liquid {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  background-color: var(--cc-cls-4-fill);
}

.cc-classcard__bottle--low .cc-classcard__bottle-neck,
.cc-classcard__bottle--low .cc-classcard__bottle-body {
  border-color: var(--cc-danger);
}

.cc-classcard__bottle--low .cc-classcard__bottle-liquid {
  background-color: var(--cc-danger);
}

.cc-classcard__bottle-flag {
  margin: 0 0 4px 6px;
  padding: 2px 7px;
  border-radius: 499.5px;
  background-color: var(--cc-danger-soft);
  color: var(--cc-danger-ink);
  font-size: 12px;
  line-height: 1.4;
}

.cc-classcard__progress {
  margin-top: 8px;
}

.cc-classcard__progress-bg {
  height: 7px;
  border-radius: 499.5px;
  background-color: var(--cc-line-strong);
  overflow: hidden;
}

.cc-classcard__progress-fill {
  height: 100%;
  background-color: var(--cc-primary);
  border-radius: 499.5px;
}

.cc-classcard__progress-fill--danger {
  background-color: var(--cc-danger);
}

.cc-classcard__progress-text {
  display: block;
  margin-top: 4px;
}

.cc-classcard__members {
  display: flex;
  flex-wrap: wrap;
  margin-top: 8px;
}

.cc-classcard__member {
  margin: 0 4px 4px 0;
}

.cc-classcard__period {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--cc-s-2);
  margin-top: var(--cc-s-2);
}

.cc-classcard__period-text {
  color: var(--cc-text-2);
}

.cc-classcard__money {
  display: flex;
  flex-wrap: wrap;
  margin-top: 6px;
}

.cc-classcard__money-item {
  margin-right: 16px;
}

.cc-classcard__money-value {
  display: block;
  font-size: 16px;
  font-weight: 600;
  color: var(--cc-text);
}

.cc-classcard__warn {
  margin-top: 8px;
}
</style>
