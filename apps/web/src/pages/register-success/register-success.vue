<template>
  <view class="u-page page-regsuccess">
    <!-- 3 颗静态星（纯 CSS 图形，无图片 / 无文案） -->
    <view class="page-regsuccess__stars">
      <view class="page-regsuccess__star"></view>
      <view class="page-regsuccess__star"></view>
      <view class="page-regsuccess__star"></view>
    </view>

    <!-- §114：棉棉 wink 插画（彩纸星保留） -->
    <image class="page-regsuccess__mian" src="/static/cotton/cotton_mascot_wink.webp" mode="aspectFit"  alt=""/>

    <!-- 复用注册页已有的成功文案，不新增文案 -->
    <text class="u-title page-regsuccess__title">注册成功，欢迎加入</text>

    <button class="u-btn u-btn--primary u-btn--block page-regsuccess__ok" @click="goWhoami">确定</button>
  </view>
</template>

<script>
export default {
  methods: {
    goWhoami() {
      uni.redirectTo({ url: '/pages/whoami/whoami' })
    },
  },
}
</script>

<style scoped>
.page-regsuccess {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding-top: 60px;
}

.page-regsuccess__mian {
  width: 120px;
  height: 120px;
}

.page-regsuccess__stars {
  display: flex;
  justify-content: center;
  margin-bottom: 12px;
}

.page-regsuccess__star {
  width: 24px;
  height: 24px;
  margin: 0 8px;
  background-color: var(--cc-cls-2-fill);
  clip-path: polygon(50% 0%, 61% 35%, 98% 35%, 68% 57%, 79% 91%, 50% 70%, 21% 91%, 32% 57%, 2% 35%, 39% 35%);
}

.page-regsuccess__title {
  margin-top: 16px;
  text-align: center;
}

.page-regsuccess__ok {
  margin-top: 32px;
}
</style>
