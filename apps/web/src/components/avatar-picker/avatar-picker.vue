<template>
  <view class="cc-avatar-picker">
    <!-- 预览：圆形 pastel 底 + emoji（与「我的」页成员头像同款形态） -->
    <view class="cc-avatar-picker__preview">
      <view class="cc-avatar-picker__bubble" :style="{ backgroundColor: previewBg }">
        <text v-if="value" class="cc-avatar-picker__emoji">{{ value }}</text>
        <text v-else class="cc-avatar-picker__fallback">{{ fallbackText }}</text>
      </view>
      <text class="u-note cc-avatar-picker__hint">{{ hintText }}</text>
    </view>

    <!-- 一排 emoji 候选：点选高亮沿用 u-chip--on（填充 + 对勾） -->
    <view class="cc-avatar-picker__options">
      <view
        v-for="emoji in AVATAR_OPTIONS"
        :key="emoji"
        class="u-chip cc-avatar-picker__chip"
        :class="{ 'u-chip--on': value === emoji }"
        @click="pick(emoji)"
      >{{ emoji }}</view>
    </view>
  </view>
</template>

<script>
import { avatarColor } from '../../utils/palette.js'

/**
 * 家庭场景 emoji 候选（任务书 F1 建议清单，去重）。
 * ⚠️ 全部用**单码位** emoji：后端 _normalize_avatar 只取第一个字符，
 *    像 ☀️（U+2600 + 变体选择符）存进去会被截成 ☀，和预览不一致。
 *    故太阳用单码位的 🌞 代替。
 * 再点一次已选中的 emoji = 取消选择，回落名字首字头像。
 */
const AVATAR_OPTIONS = [
  '🦄', '🐯', '👦', '👧', '🧒', '👶',
  '🧑', '👩', '👨', '👴', '👵', '🧓',
  '🐰', '🐻', '🐼', '🦊', '🐨', '🐵',
  '🌟', '⭐', '🌈', '🌞', '🍀', '🌸',
  '🎨', '⚽', '🎹', '🦁', '🐮', '🎓',
]

export default {
  props: {
    /** 当前选中的 emoji；空字符串 = 未选（后端回落首字头像）。 */
    value: { type: String, default: '' },
    /** 成员姓名，仅用于未选时预览「首字头像」的真实样子。 */
    name: { type: String, default: '' },
  },
  emits: ['change'],
  data() {
    return {
      AVATAR_OPTIONS: AVATAR_OPTIONS,
    }
  },
  computed: {
    /** 未选时预览名字首字；与「我的」页 avatarText(member) 口径一致。 */
    fallbackText() {
      const name = String(this.name || '').trim()
      return name ? name.slice(0, 1) : '?'
    },
    hintText() {
      return this.value ? '这就是 TA 的头像，点小图标可以换' : '不选也行，会用名字第一个字当头像'
    },
    /** 复用「我的」页同一套 pastel 色板，形态一致（圆形浅底 + emoji）。 */
    previewBg() {
      const index = this.value ? AVATAR_OPTIONS.indexOf(this.value) : 0
      return avatarColor(index < 0 ? 0 : index)
    },
  },
  methods: {
    pick(emoji) {
      this.$emit('change', this.value === emoji ? '' : emoji)
    },
  },
}
</script>

<style scoped>
.cc-avatar-picker__preview {
  display: flex;
  align-items: center;
  gap: var(--cc-s-3);
  margin-bottom: var(--cc-s-2);
}

.cc-avatar-picker__bubble {
  flex: 0 0 var(--cc-tap-lg);
  width: var(--cc-tap-lg);
  height: var(--cc-tap-lg);
  border-radius: 50%;
  border: 2px solid var(--cc-surface);
  display: flex;
  align-items: center;
  justify-content: center;
}

.cc-avatar-picker__emoji {
  font-size: var(--cc-fs-hero);
  line-height: 1;
}

.cc-avatar-picker__fallback {
  font-size: var(--cc-fs-lead);
  font-weight: 700;
  color: var(--cc-text);
}

.cc-avatar-picker__options {
  display: flex;
  flex-wrap: wrap;
}

/* 候选按文字动作的可点尺寸来：命中区 ≥44px */
.cc-avatar-picker__chip {
  min-width: var(--cc-tap-md);
  min-height: var(--cc-tap-md);
  font-size: var(--cc-fs-lead);
}
</style>
