<script>
import { onSessionExpired } from './utils/events.js'
import { auth, restoreSession } from './stores/auth.js'

export default {
  onLaunch: function () {
    // 启动即恢复会话（token 在 storage，失败就当未登录）
    restoreSession()
    // 会话过期（请求层判定）→ 回登录页
    onSessionExpired(() => {
      const pages = getCurrentPages()
      const current = pages.length ? pages[pages.length - 1].route : ''
      if (current === 'pages/login/login') return
      uni.reLaunch({ url: '/pages/login/login' })
    })
  },
  onShow: function () {
    console.log('[app] show', auth.logged ? '已登录' : '未登录')
  },
  onHide: function () {
    console.log('[app] hide')
  },
}
</script>

<style>
/* ============================================================
   全局样式（唯一真相）。
   类名语义约定（同名 class 全站只允许一种语义）：
     u-*    全局工具类，一种名字只有一种意思
     cc-*   组件内类（cc-<组件>-<语义>）
     page-* 页面内类（page-<页面>-<语义>）
   ============================================================ */

page {
  background-color: #FDF8F0;
  color: #43382B;
  font-size: 32rpx;
  line-height: 1.5;
  font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB",
    "Microsoft YaHei", "Helvetica Neue", Helvetica, Arial, sans-serif;
}

view, text, button, input, textarea, scroll-view {
  box-sizing: border-box;
}

/* ── 页面骨架 ─────────────────────────────────── */
.u-page {
  min-height: 100vh;
  background-color: #FDF8F0;
  padding: 24rpx 24rpx 48rpx;
}

.u-page--flush {
  padding-left: 0;
  padding-right: 0;
}

/* ── 页头（§114「棉花糖天空」：每页顶部渐变天空 + 棉棉）── */
.u-hero {
  position: relative;
  display: flex;
  align-items: center;
  /* 吃掉 u-page 的内边距 → 满宽天空（页面自带 padding-top 亦同理抵消） */
  margin: -24rpx -24rpx 24rpx;
  padding: 40rpx 24rpx 44rpx;
  background-image: linear-gradient(180deg, #FCE8EF 0%, #FDF8F0 45%, #E9F5F1 100%);
}

/* 页头下缘点阵装饰：radial 圆点 48rpx 网格，透明度 6% */
.u-hero::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 48rpx;
  background-image: radial-gradient(#F2A0B5 2rpx, transparent 2.5rpx);
  background-size: 48rpx 48rpx;
  opacity: 0.06;
  pointer-events: none;
}

.u-hero__text {
  flex: 1;
  min-width: 0;
}

.u-hero__title {
  display: block;
  font-size: 64rpx;              /* 32px 大标题 */
  font-weight: 700;
  color: #43382B;
  line-height: 1.3;
}

.u-hero__sub {
  display: block;
  margin-top: 8rpx;
  font-size: 32rpx;              /* 16px 副标题 */
  color: #7A6C58;
}

.u-hero__mascot {
  flex: 0 0 120rpx;
  width: 120rpx;
  height: 120rpx;
}

/* ── 卡片 ─────────────────────────────────────── */
.u-card {
  background-color: #FFFFFF;
  border-radius: 28rpx;
  box-shadow: 0 8rpx 24rpx rgba(203, 161, 116, 0.1);
  padding: 24rpx;
  margin-bottom: 24rpx;
}

.u-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16rpx;
}

.u-card__foot {
  margin-top: 20rpx;
  padding-top: 20rpx;
  border-top: 2rpx solid #F0EDE7;
}

/* ── 文字 ─────────────────────────────────────── */
.u-title {
  font-size: 40rpx;
  font-weight: 700;
  color: #43382B;
  line-height: 1.35;
}

.u-sub {
  font-size: 30rpx;
  color: #7A6C58;
}

.u-muted {
  font-size: 28rpx;
  color: #A8977E;
}

.u-note {
  font-size: 26rpx;
  color: #A8977E;
  line-height: 1.6;
}

.u-key {
  font-size: 56rpx;
  font-weight: 700;
  line-height: 1.2;
  color: #43382B;
}

.u-strong {
  font-weight: 700;
  color: #43382B;
}

/* ── 按钮 ─────────────────────────────────────── */
.u-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 104rpx;          /* 52px 决策按钮 */
  margin: 0;
  padding: 0 32rpx;
  border-radius: 16rpx;
  font-size: 32rpx;
  font-weight: 600;
  line-height: 1.3;
  border: 2rpx solid transparent;
  background-color: #FFFFFF;
  color: #43382B;
}

/* uni-app button 的默认伪元素边框要清掉 */
.u-btn::after {
  border: none;
}

.u-btn--primary {
  min-height: 144rpx;          /* 72px 主操作 */
  background-color: #1F7A6B;
  /* §114：2° 微渐变 + 柔影（按钮浮起一档） */
  background-image: linear-gradient(180deg, #1F7A6B, #175E52);
  box-shadow: 0 6rpx 16rpx rgba(31, 122, 107, 0.25);
  color: #FFFFFF;
  font-size: 36rpx;
}

.u-btn--primary:active {
  background-color: #146054;
}

.u-btn--ghost {
  border-color: #D8D3C9;
  color: #7A6C58;
  background-color: #FFFFFF;
}

.u-btn--soft {
  background-color: #E3F2EC;
  color: #146054;
}

.u-btn--danger {
  background-color: #FDECEC;
  color: #C92A2A;
  border-color: #F6C9C9;
}

.u-btn--block {
  width: 100%;
}

.u-btn--disabled {
  opacity: 0.45;
}

/* ── 芯片（可选中标签）───────────────────────────── */
.u-chip {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 72rpx;
  padding: 0 24rpx;
  margin: 0 12rpx 12rpx 0;
  border-radius: 999rpx;
  background-color: #F5F3EE;
  color: #7A6C58;
  font-size: 30rpx;
  border: 2rpx solid transparent;
}

.u-chip--on {
  /* §114：选中态改棉花粉（底 #FCE8EF + 描边 #F2A0B5，字 #A94B66 ≥4.5:1） */
  background-color: #FCE8EF;
  color: #A94B66;
  border-color: #F2A0B5;
  font-weight: 600;
}

/* ── 表单行 ───────────────────────────────────── */
.u-field {
  display: flex;
  align-items: center;
  min-height: 104rpx;
  padding: 12rpx 0;
  border-bottom: 2rpx solid #F3EADC;
}

.u-field__label {
  flex: 0 0 180rpx;
  font-size: 32rpx;
  color: #7A6C58;
}

.u-field__control {
  flex: 1;
  min-width: 0;
}

.u-field__value {
  font-size: 32rpx;
  color: #43382B;
}

.u-field__value--placeholder {
  color: #B4B9C0;
}

.u-input {
  width: 100%;
  font-size: 32rpx;
  color: #43382B;
  height: 56rpx;
}

/* ── 底部弹层（内容可滚，小屏不截断）───────────── */
/* ⚠️ 层级：uni-app 的 tabBar / 导航栏是 z-index 998，弹出的 modal / toast 是 999。
   底部弹层必须**盖住 tabBar**（否则弹层底部的按钮点不到），所以取 999：
   同层级时后渲染的 DOM 盖在上面 —— 弹层先渲染，modal / toast 后渲染，所以它们仍在最上层。 */
.u-sheet__mask {
  position: fixed;
  left: 0;
  right: 0;
  top: 0;
  bottom: 0;
  background-color: rgba(31, 35, 40, 0.45);
  z-index: 999;
}

.u-sheet__panel {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 999;
  max-height: 86vh;
  display: flex;
  flex-direction: column;
  background-color: #FFFFFF;
  border-radius: 28rpx 28rpx 0 0;
  box-shadow: 0 -6rpx 24rpx rgba(31, 35, 40, 0.1);
  overflow: hidden;
}

.u-sheet__head {
  flex: 0 0 auto;
  padding: 28rpx 24rpx 16rpx;
  /* §114：弹层顶部浅粉头区（含标题），圆角 28rpx 由 panel 保留 */
  background-color: #FCE8EF;
  border-bottom: 2rpx solid #F3EADC;
}

/* 粉头区里的提示字加深到 ink-2（弱字 #A8977E 压粉底太浅） */
.u-sheet__head .u-note {
  color: #7A6C58;
}

.u-sheet__body {
  flex: 1 1 auto;
  min-height: 0;                /* 关键：允许内容区收缩 → 内部滚动 */
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  padding: 24rpx;
}

.u-sheet__foot {
  flex: 0 0 auto;
  padding: 16rpx 24rpx calc(16rpx + constant(safe-area-inset-bottom));
  padding-bottom: calc(16rpx + env(safe-area-inset-bottom));
  border-top: 2rpx solid #F3EADC;
  background-color: #FFFFFF;
}

/* ── 空态 ─────────────────────────────────────── */
.u-empty {
  padding: 64rpx 24rpx;
  text-align: center;
}

.u-empty__title {
  font-size: 36rpx;
  font-weight: 600;
  color: #43382B;
  margin-bottom: 12rpx;
}

.u-empty__desc {
  font-size: 30rpx;
  color: #A8977E;
  line-height: 1.6;
}

/* ── 预警条（只在真需要时出现）────────────────── */
.u-warn {
  display: flex;
  align-items: flex-start;
  padding: 20rpx 24rpx;
  border-radius: 16rpx;
  background-color: #FDF0D8;
  color: #8A5A12;
  font-size: 28rpx;
  line-height: 1.5;
}

.u-warn--danger {
  background-color: #FDECEC;
  color: #A32020;
}

/* ── 徽标 ─────────────────────────────────────── */
.u-badge {
  display: inline-flex;
  align-items: center;
  height: 44rpx;
  padding: 0 16rpx;
  border-radius: 999rpx;
  font-size: 24rpx;
  line-height: 1;
  background-color: #F5F3EE;
  color: #7A6C58;
}

.u-badge--owner {
  background-color: #E3F2EC;
  color: #146054;
}

.u-badge--shared {
  background-color: #E7F0FA;
  color: #1971C2;
}

.u-badge--danger {
  background-color: #FDECEC;
  color: #C92A2A;
}

.u-badge--plain {
  background-color: #F5F3EE;
  color: #A8977E;
}

/* ── 分隔线 ───────────────────────────────────── */
.u-divider {
  height: 2rpx;
  background-color: #F3EADC;
  margin: 20rpx 0;
}

/* ── 行布局 ───────────────────────────────────── */
.u-row {
  display: flex;
  align-items: center;
}

.u-row--between {
  justify-content: space-between;
}

.u-row--wrap {
  flex-wrap: wrap;
}

.u-col {
  flex: 1;
  min-width: 0;
}
</style>
