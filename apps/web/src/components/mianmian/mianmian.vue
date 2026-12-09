<template>
  <!-- 棉棉：单个内联 SVG 云朵。禁图片文件 / base64 / 外部动画库。 -->
  <svg
    class="cc-mianmian"
    :style="{ width: size + 'rpx', height: size + 'rpx' }"
    viewBox="0 0 200 200"
    xmlns="http://www.w3.org/2000/svg"
    role="img"
    :aria-label="'棉棉 ' + mood"
  >
    <!-- 奶油色底影：让白云在奶油白页面上有柔边 -->
    <g transform="translate(0 6)" fill="#F2E2CB">
      <ellipse cx="100" cy="132" rx="66" ry="30" />
      <circle cx="60" cy="116" r="34" />
      <circle cx="100" cy="96" r="40" />
      <circle cx="142" cy="116" r="32" />
    </g>

    <!-- 云朵身体（白 + 奶油填色） -->
    <g fill="var(--cc-surface)">
      <ellipse cx="100" cy="132" rx="66" ry="30" />
      <circle cx="60" cy="116" r="34" />
      <circle cx="100" cy="96" r="40" />
      <circle cx="142" cy="116" r="32" />
    </g>
    <ellipse cx="100" cy="150" rx="52" ry="12" fill="#FDF2E0" />

    <!-- 腮红 -->
    <ellipse cx="68" cy="124" rx="11" ry="6.5" fill="#F7C9D2" />
    <ellipse cx="132" cy="124" rx="11" ry="6.5" fill="#F7C9D2" />

    <!-- 表情：smile 双眼弯嘴 / wink 单眼眨眼 / sleepy 闭眼小嘴 -->
    <template v-if="mood === 'wink'">
      <ellipse cx="80" cy="110" rx="5.5" ry="8" fill="var(--cc-text)" />
      <path
        d="M 112 110 Q 120 118 128 110"
        fill="none"
        stroke="var(--cc-text)"
        stroke-width="3.5"
        stroke-linecap="round"
      />
      <path
        d="M 88 126 Q 100 140 112 126"
        fill="none"
        stroke="var(--cc-text)"
        stroke-width="3.5"
        stroke-linecap="round"
      />
    </template>
    <template v-else-if="mood === 'sleepy'">
      <path
        d="M 72 110 Q 80 118 88 110"
        fill="none"
        stroke="var(--cc-text)"
        stroke-width="3.5"
        stroke-linecap="round"
      />
      <path
        d="M 112 110 Q 120 118 128 110"
        fill="none"
        stroke="var(--cc-text)"
        stroke-width="3.5"
        stroke-linecap="round"
      />
      <ellipse cx="100" cy="128" rx="5" ry="4" fill="var(--cc-text)" />
    </template>
    <template v-else>
      <ellipse cx="80" cy="110" rx="5.5" ry="8" fill="var(--cc-text)" />
      <ellipse cx="120" cy="110" rx="5.5" ry="8" fill="var(--cc-text)" />
      <path
        d="M 90 128 Q 100 138 110 128"
        fill="none"
        stroke="var(--cc-text)"
        stroke-width="3.5"
        stroke-linecap="round"
      />
    </template>
  </svg>
</template>

<script>
export default {
  name: 'Mianmian',
  props: {
    /** 表情：smile / wink / sleepy。 */
    mood: {
      type: String,
      default: 'smile',
      validator: (value) => ['smile', 'wink', 'sleepy'].indexOf(value) >= 0,
    },
    /** 边长（rpx），默认 160。 */
    size: { type: Number, default: 160 },
  },
}
</script>

<style scoped>
.cc-mianmian {
  display: block;
  flex-shrink: 0;
}
</style>
