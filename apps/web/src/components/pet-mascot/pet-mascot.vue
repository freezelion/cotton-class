<template>
  <!-- 🚨 可点元素一律 <view>：<text> 会套一层不带 data-v 的内联 span，样式选不中 → 命中区掉到 15px。 -->
  <view class="cc-pet">
    <!-- 气泡：只在有文案时渲染；本体只有「知道了」可点，其余 pointer-events:none 防误触 -->
    <view
      v-if="bubbleShown"
      class="cc-pet__bubble"
      :class="{ 'cc-pet__bubble--out': bubbleClosing }"
      role="status"
      aria-live="polite"
    >
      <view class="cc-pet__bubble-card">
        <view class="cc-pet__bubble-text">{{ displayBubble }}</view>
        <view
          v-if="badge > 0"
          class="cc-pet__badge"
          role="img"
          :aria-label="'还有 ' + badge + ' 条提醒'"
        >{{ badge > 9 ? '9+' : badge }}</view>
        <view
          class="cc-pet__ok"
          role="button"
          tabindex="0"
          aria-label="知道了，收起这条提醒"
          @click="onDismiss"
          @keydown="onDismissKeydown"
        >知道了</view>
      </view>
    </view>

    <!-- 棉棉本体：60×60 圆形命中区；呼吸只动 transform；长按 400ms → pet，短按 → open -->
    <view
      class="cc-pet__body"
      :class="{
        'cc-pet__body--breath': !hopping,
        'cc-pet__body--hop': hopping,
        'cc-pet__body--still': !interactive
      }"
      :role="interactive ? 'button' : 'img'"
      :tabindex="interactive ? 0 : -1"
      :aria-label="interactive
        ? ('棉棉 ' + moodLabel + '，点击互动，长按抚摸')
        : ('棉棉 ' + moodLabel)"
      @touchstart="onPressStart"
      @touchend="onPressEnd"
      @touchcancel="onPressCancel"
      @mousedown="onPressStart"
      @mouseup="onPressEnd"
      @mouseleave="onPressCancel"
      @keydown="onKeydown"
    >
      <view
        class="cc-pet__img-wrap"
        :role="interactive ? 'img' : 'presentation'"
        :aria-label="interactive ? ('棉棉 ' + moodLabel) : null"
      >
        <!--
          ★ 2026-12-11 分层改造（用户原话「把形象和背景分开，背景的动画和形象的动画能做一个区分」）：
            · 背景层：独立一张，慢速横向漂移（视差）→ 感觉像在风景里
            · 形象层：独立一张，按 mood 切换（表情图）→ 感觉像有表情
          两层各自动、各自可换（换背景不影响形象，换表情不影响背景）。
        -->
        <image class="cc-pet__layer cc-pet__layer--bg" :src="bgSrc" mode="aspectFill" aria-hidden="true" />
        <image class="cc-pet__layer cc-pet__layer--char" :src="charSrc" mode="aspectFit" aria-hidden="true" />
      </view>
    </view>
  </view>
</template>

<script>
import { nowMs } from '../../utils/date.js'
import { bubbleText, resolvePress } from '../../utils/pet-logic.js'

const MOOD_SRC = {
  smile: '/static/cotton/cotton_mascot_smile.webp',
  wink: '/static/cotton/cotton_mascot_wink.webp',
  sleep: '/static/cotton/cotton_mascot_sleep.webp',
  celebrate: '/static/cotton/cotton_mascot_celebrate.webp',
}

/**
 * ★ 2026-12-11 分层改造：形象层按 mood 切换（千问 Image 2.1 生成，抠透明后统一落位）。
 * 后端 mood 词表：celebrate > happy > sleepy > hungry > smile（server/pet.py mood_of）
 * 前端瞬时状态：wink（眨眼）/ surprise（惊讶）/ angry（生气）/ curious（疑惑）
 */
const CHAR_SRC = {
  smile: '/static/cotton/pet_char_happy.webp',
  happy: '/static/cotton/pet_char_happy.webp',
  wink: '/static/cotton/pet_char_wink.webp',
  sleep: '/static/cotton/pet_char_sleep_zzz.webp',
  sleepy: '/static/cotton/pet_char_sleep_zzz.webp',
  celebrate: '/static/cotton/pet_char_cheer_fist.webp',
  cheer: '/static/cotton/pet_char_cheer_fist.webp',
  hungry: '/static/cotton/pet_char_sad.webp',
  sad: '/static/cotton/pet_char_sad.webp',
  surprise: '/static/cotton/pet_char_surprise.webp',
  angry: '/static/cotton/pet_char_angry.webp',
  curious: '/static/cotton/pet_char_curious.webp',
  default: '/static/cotton/pet_char_happy.webp',
}
const BG_SRC = '/static/cotton/pet_bg.webp'

const MOOD_LABEL = {
  smile: '开心',
  happy: '开心',
  wink: '眨眼',
  sleep: '睡着了',
  sleepy: '困了',
  celebrate: '开心',
  cheer: '加油',
  hungry: '饿了',
  sad: '委屈',
  surprise: '惊讶',
  angry: '生气',
  curious: '疑惑',
}

export default {
  name: 'PetMascot',
  props: {
    mood: { type: String, default: 'smile' },
    bubble: { type: String, default: '' },
    interactive: { type: Boolean, default: true },
    badge: { type: Number, default: 0 },
  },
  emits: ['open', 'dismiss', 'pet'],
  data() {
    return {
      pressed: false,
      pressedAt: 0,
      hopping: false,
      // 首屏就带 bubble 时 watch 不会触发，这里直接按 prop 初始化
      bubbleShown: !!this.bubble,
      bubbleClosing: false,
      // 眨眼：用现成的 wink 图，不花钱不占素材
      blinking: false,
    }
  },
  computed: {
    /** 形象层：按 mood 切换的表情图（分层后与背景层互相独立）。 */
    charSrc() {
      // 待机眨眼：只在「开心」表情时短暂换成眨眼形象图（其它表情是语义状态，不该被覆盖）
      if (this.blinking && (this.mood === 'smile' || this.mood === 'happy')) return CHAR_SRC.wink
      return CHAR_SRC[this.mood] || CHAR_SRC.default
    },
    /** 背景层：独立一张，慢速漂移。 */
    bgSrc() {
      return BG_SRC
    },
    moodSrc() {
      // 旧字段保留（外部可能还在引用）：指向形象层
      return this.charSrc
    },
    moodLabel() {
      return MOOD_LABEL[this.mood] || MOOD_LABEL.smile
    },
    /** 组件边界再截一次：即使父组件传超长文案也不会换行溢出。 */
    displayBubble() {
      return bubbleText(this.bubble)
    },
  },
  watch: {
    bubble(next) {
      if (next) {
        this.bubbleShown = true
        this.bubbleClosing = false
      } else if (this.bubbleShown) {
        // 收回动画 180ms，动画结束才移除节点（不阻塞父组件清状态）
        this.bubbleClosing = true
        if (this._bubbleTimer) clearTimeout(this._bubbleTimer)
        this._bubbleTimer = setTimeout(() => {
          this.bubbleShown = false
          this.bubbleClosing = false
          this._bubbleTimer = 0
        }, 180)
      }
    },
  },
  beforeUnmount() {
    if (this._petTimer) clearTimeout(this._petTimer)
    if (this._bubbleTimer) clearTimeout(this._bubbleTimer)
    if (this._hopTimer) clearTimeout(this._hopTimer)
    if (this._blinkTimer) clearTimeout(this._blinkTimer)
    if (this._blinkOffTimer) clearTimeout(this._blinkOffTimer)
    this._petTimer = 0
    this._bubbleTimer = 0
    this._hopTimer = 0
    this._blinkTimer = 0
    this._blinkOffTimer = 0
  },
  mounted() {
    this.startBlinkLoop()
  },
  methods: {
    /**
     * 待机眨眼循环：随机 2.6–6.5s 眨一次，眨眼持续 150ms。
     * ★ 2026-12-11：用户原话「我怎么没看到有动画呀」——原来只有 3% 的呼吸缩放，肉眼看不出来。
     *   眨眼用现成的 wink.webp，零新素材、零成本。
     * 系统开了「减少动态效果」时不开眨眼（CSS 那边也已把动画关掉）。
     */
    startBlinkLoop() {
      if (this._blinkTimer) return
      if (this.prefersReducedMotion()) return
      const tick = () => {
        const wait = 2600 + Math.floor(Math.random() * 3900)
        this._blinkTimer = setTimeout(() => {
          this.blinking = true
          this._blinkOffTimer = setTimeout(() => {
            this.blinking = false
            this._blinkOffTimer = 0
          }, 150)
          tick()
        }, wait)
      }
      tick()
    },
    prefersReducedMotion() {
      try {
        return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches)
      } catch (e) {
        return false
      }
    },
    /* ── 长按 / 点击：touch 与 mouse 都挂，pressed 标志吞掉触摸后合成的鼠标事件 ── */
    onPressStart() {
      if (!this.interactive || this.pressed) return
      this.pressed = true
      this.pressedAt = nowMs()
      if (this._petTimer) clearTimeout(this._petTimer)
      this._petTimer = setTimeout(() => {
        if (!this.pressed) return
        this.pressed = false
        this._petTimer = 0
        this.hop()
        this.$emit('pet')
      }, 400)
    },
    onPressEnd() {
      if (!this.pressed) return
      const endAt = nowMs()
      this.pressed = false
      if (this._petTimer) {
        clearTimeout(this._petTimer)
        this._petTimer = 0
      }
      // 纯函数判据：<400ms = open；≥400ms 已由定时器发过 pet，这里不能再发 open
      if (resolvePress(this.pressedAt, endAt) === 'open') this.$emit('open')
    },
    onPressCancel() {
      this.pressed = false
      if (this._petTimer) {
        clearTimeout(this._petTimer)
        this._petTimer = 0
      }
    },
    /** 抚摸/打招呼的一次性轻跳（A3/A6 的 P0 降级）：只动 transform。 */
    hop() {
      this.hopping = true
      if (this._hopTimer) clearTimeout(this._hopTimer)
      this._hopTimer = setTimeout(() => {
        this.hopping = false
        this._hopTimer = 0
      }, 500)
    },
    /* ── 键盘：Enter / Space 等价于短按 open ── */
    onKeydown(event) {
      if (!this.interactive) return
      const key = event && event.key
      if (key === 'Enter' || key === ' ' || key === 'Spacebar') {
        if (event && event.preventDefault) event.preventDefault()
        this.$emit('open')
      }
    },
    onDismiss() {
      // 收回动画交给 bubble watcher；这里立刻告诉父组件去标记「已展示」
      this.$emit('dismiss')
    },
    onDismissKeydown(event) {
      const key = event && event.key
      if (key === 'Enter' || key === ' ' || key === 'Spacebar') {
        if (event && event.preventDefault) event.preventDefault()
        this.onDismiss()
      }
    },
  },
}
</script>

<style scoped>
/* ── 容器：与全局 .u-hero__mascot 完全同尺寸/同形态，不依赖全局类 ── */
.cc-pet {
  position: relative;
  display: flex;
  flex: 0 0 60px;
  align-items: center;
  justify-content: flex-end;
  width: 60px;
  height: 60px;
}

.cc-pet__body {
  display: flex;
  flex: 0 0 60px;
  align-items: center;
  justify-content: center;
  width: 60px;
  height: 60px;
  border: 2px solid var(--cc-surface);
  border-radius: 50%;
  box-shadow: var(--cc-shadow-card);
  overflow: hidden;
  cursor: pointer;
  will-change: transform;
}

.cc-pet__body--still {
  cursor: default;
}

.cc-pet__img-wrap {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  border-radius: 50%;
  overflow: hidden;
}

/* ── 分层：背景层 + 形象层（★ 2026-12-11 形象与背景分离）── */
.cc-pet__layer {
  position: absolute;
  top: 0;
  left: 0;
  display: block;
  width: 100%;
  height: 100%;
}

/* 背景层：慢速横向漂移（视差）—— 只动 transform，不触发重排 */
.cc-pet__layer--bg {
  animation: cc-pet-drift 18s var(--cc-ease) infinite alternate;
}

@keyframes cc-pet-drift {
  0%   { transform: translate3d(-5%, 0, 0) scale(1.14); }
  100% { transform: translate3d(5%, 0, 0) scale(1.14); }
}

/* 形象层：呼吸/轻跳作用在**这一层**，背景层不跟着动 ⇒ 两层动画真正独立 */
.cc-pet__body--breath .cc-pet__layer--char {
  animation: cc-pet-breath 2.6s var(--cc-ease) infinite;
}

/* A1 呼吸：2.6s 循环，只动 transform（不动 width/height/top，避免重排掉帧）
   ★ 2026-12-11 改（用户原话「我怎么没看到有动画呀」）：原来是 scale(1)→scale(1.03) / 3.2s，
     3% 的缩放肉眼根本看不出来 ⇒ 等于没有动画。改成 scale 1→1.07 + 轻微上浮 + 一点点左右摆，
     像布偶在呼吸。仍只动 transform（不触发重排、不掉帧）。 */
.cc-pet__body--breath {
  /* 呼吸动画已挪到形象层（见上），body 自身不再缩放 ⇒ 背景层不跟着呼吸 */
}

@keyframes cc-pet-breath {
  0%, 100% { transform: scale(1) translateY(0) rotate(0deg); }
  25%      { transform: scale(1.035) translateY(-1px) rotate(-1.2deg); }
  50%      { transform: scale(1.07) translateY(-3px) rotate(0deg); }
  75%      { transform: scale(1.035) translateY(-1px) rotate(1.2deg); }
}

/* A3/A6 轻跳：覆盖呼吸，500ms 后回到底噪（同样作用在形象层） */
.cc-pet__body--hop .cc-pet__layer--char {
  animation: cc-pet-hop 500ms var(--cc-ease) both;
}

@keyframes cc-pet-hop {
  0% { transform: translateY(0) scale(1); }
  40% { transform: translateY(-6px) scale(1.06); }
  100% { transform: translateY(0) scale(1); }
}

.cc-pet__body:focus-visible,
.cc-pet__ok:focus-visible {
  outline: 2px solid var(--cc-primary);
  outline-offset: 2px;
}

/* ── 气泡：圆角卡 + 尾部指向棉棉；出现 220ms / 收回 180ms ── */
.cc-pet__bubble {
  position: absolute;
  top: 50%;
  right: 68px;
  z-index: 2;
  transform: translateY(-50%);
  pointer-events: none;
}

.cc-pet__bubble-card {
  position: relative;
  display: flex;
  align-items: center;
  gap: var(--cc-s-2);
  max-width: calc(100vw - 116px);
  padding: var(--cc-s-2) var(--cc-s-3);
  border: 1px solid var(--cc-line);
  border-radius: var(--cc-r-md);
  background-color: var(--cc-surface);
  box-shadow: var(--cc-shadow-card);
  transform-origin: right center;
  animation: cc-pet-bubble-in 220ms var(--cc-ease) both;
}

.cc-pet__bubble-card::after {
  content: '';
  position: absolute;
  right: -6px;
  top: 50%;
  width: 10px;
  height: 10px;
  transform: translateY(-50%) rotate(45deg);
  background-color: var(--cc-surface);
  border-top: 1px solid var(--cc-line);
  border-right: 1px solid var(--cc-line);
}

.cc-pet__bubble--out .cc-pet__bubble-card {
  animation: cc-pet-bubble-out 180ms var(--cc-ease) both;
}

@keyframes cc-pet-bubble-in {
  from { transform: translateX(10px) scale(0.96); }
  to { transform: translateX(0) scale(1); }
}

@keyframes cc-pet-bubble-out {
  from { transform: translateX(0) scale(1); }
  to { transform: translateX(10px) scale(0.96); }
}

.cc-pet__bubble-text {
  min-width: 0;
  font-size: var(--cc-fs-note);
  font-weight: 600;
  color: var(--cc-text);
  line-height: var(--cc-lh-tight);
  /* 20 字上限 + 单行省略：绝不换行溢出 */
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.cc-pet__badge {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  min-width: 22px;
  height: 22px;
  padding: 0 var(--cc-s-1);
  border-radius: var(--cc-r-pill);
  background-color: var(--cc-primary-deep);
  color: var(--cc-surface);
  font-size: var(--cc-fs-badge);
  font-weight: 700;
  line-height: 1;
}

/* 唯一可点的气泡区域：44px 命中区；浅底深字过对比度 */
.cc-pet__ok {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  min-height: var(--cc-tap-md);
  padding: 0 var(--cc-s-2);
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-primary-soft);
  color: var(--cc-primary-deep);
  font-size: var(--cc-fs-note);
  font-weight: 600;
  cursor: pointer;
  pointer-events: auto;
}

/* 尊重系统减弱动效：全部关掉，只保留换图（情绪仍可读） */
@media (prefers-reduced-motion: reduce) {
  .cc-pet__body,
  .cc-pet__bubble-card,
  .cc-pet__layer--bg,
  .cc-pet__layer--char {
    animation: none !important;
  }
}
</style>
