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
        <view class="cc-pet__bubble-text" aria-live="polite">{{ displayBubble }}</view>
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

    <!--
      ★ 2026-12-13（用户原话「长按抚摸不用显示出来， 放到关于的文档或者帮助信息那里」）：
      明示入口文字**从主界面撤掉** —— 圆形下面挂一句「长按抚摸」是噪音，
      而且用户已经知道怎么玩。说明统一放到「我的 → 关于 → 使用帮助」。
      下面这行保留 aria-label（读屏用户仍能知道可长按），不影响视觉。
    -->

    <!-- ★ S2 抚摸即时反馈：沿用今天页 page-today__celebrate 的浮层样式 -->
    <view v-if="careFeedback" class="cc-pet__toast u-glass" role="status" aria-live="polite">
      <view class="cc-pet__toast-icon">✨</view>
      <view class="cc-pet__toast-body">
        <text class="cc-pet__toast-text">{{ careFeedback }}</text>
        <text class="cc-pet__toast-sub">{{ careFeedbackSub }}</text>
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
          ★ 2026-12-11 用户原话：「在主界面，圆形应该像一个窗口，形象应该更大一些，背景不重要，
            不然看不清」⇒ 主界面圆形位 = **只放形象**，放大到占满圆（背景层在 AI 界面才用）。
          形象层按 mood 切换（表情图）；圆内放大显示，底边略微出一点 ⇒ 像个「探头看」的窗口。
        -->
        <image class="cc-pet__layer cc-pet__layer--char" :src="charSrc" mode="aspectFit" aria-hidden="true" />
      </view>
    </view>
  </view>
</template>

<script>
import { nowMs } from '../../utils/date.js'
import { apiPetAction, apiPetSay } from '../../api/index.js'
import {
  bubbleText, fallbackFor, feedbackText, petActionHint, petActionReason, resolvePress,
} from '../../utils/pet-logic.js'
/* ★ 2026-12-11 分层改造：mood→形象图 与背景层路径统一取自 utils/pet-care.js
   （全站唯一真相；旧 cotton_mascot_*.webp 是角色+场景焊死的合并图，已弃用） */
import { PET_BG, moodImage, stageImage, moodLabel as petMoodLabel } from '../../utils/pet-care.js'

export default {
  name: 'PetMascot',
  props: {
    mood: { type: String, default: 'smile' },
    // ★ 2026-12-13：阶段（成长阶段）。传了就走阶段形象（pet_stage_<stage>_<mood>.webp），
    //   没传/该阶段没这张图则自动回落通用 pet_char_*（stageImage 内部已处理，不裂图）。
    //   之前主界面永远用通用图 ⇒ 「成长」只在 AI 页看得见，这里统一。
    stage: { type: String, default: '' },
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
      // ★ S2 抚摸即时反馈
      careFeedback: '',
      careFeedbackSub: '',
      feedbackMood: '',      // 反馈期间覆盖父组件 mood，保证显示 happy 形象
    }
  },
  computed: {
    /** 形象层：按 mood 切换的表情图（分层后与背景层互相独立）。 */
    charSrc() {
      // ★ 2026-12-13：优先走**阶段形象**（随成长变化），没这档就回落通用图。
      //   stageImage 内部已按静态清单判定，没命中自动回落 moodImage ⇒ 不裂图。
      if (this.stage) {
        // 待机眨眼：只在「开心」时短暂换成眨眼（其它表情是语义状态，不该被覆盖）
        const moodKey = this.feedbackMood
          || (this.blinking && (this.mood === 'smile' || this.mood === 'happy') ? 'wink' : this.mood)
        const byStage = stageImage(this.stage, moodKey)
        if (byStage) return byStage
      }
      // ★ S2：抚摸反馈期间优先显示 happy 形象（复用 MOOD_IMAGE.happy）
      if (this.feedbackMood) return moodImage(this.feedbackMood)
      // 待机眨眼：只在「开心」时短暂换成眨眼形象图（其它表情是语义状态，不该被覆盖）
      if (this.blinking && (this.mood === 'smile' || this.mood === 'happy')) return moodImage('wink')
      return moodImage(this.mood)
    },
    /** 背景层：独立一张，慢速漂移。 */
    bgSrc() {
      return PET_BG
    },
    moodSrc() {
      // 旧字段保留（外部可能还在引用）：指向形象层
      return this.charSrc
    },
    moodLabel() {
      return petMoodLabel(this.mood)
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
    if (this._feedbackTimer) clearTimeout(this._feedbackTimer)
    this._petTimer = 0
    this._bubbleTimer = 0
    this._hopTimer = 0
    this._blinkTimer = 0
    this._blinkOffTimer = 0
    this._feedbackTimer = 0
  },
  mounted() {
    this._petSeq = 0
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
        this.onPetted()   // ★ S2：主界面长按也记一次抚摸 + 即时反馈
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
    /**
     * ★ S2 主界面抚摸：立刻显示预置文案 + happy 形象（不等 LLM），
     * 再依次用 /api/pet/action 的结果（棉铃 +1 / 6 小时窗口说明）和
     * /api/pet/say?kind=pet 的 LLM 文案替换。接口都 fire-and-forget，失败静默。
     */
    onPetted() {
      const my = ++this._petSeq
      this.feedbackMood = 'happy'
      this.careFeedbackSub = '长按抚摸 · 6 小时一次'
      this.showCareFeedback(fallbackFor('pet'))
      apiPetAction({ kind: 'pet' })
        .then((res) => {
          if (my !== this._petSeq) return
          const data = res && res.data
          this.careFeedbackSub = petActionReason(data) || '长按抚摸 · 6 小时一次'
          this.showCareFeedback(petActionHint(data))
        })
        .catch(() => {})
      apiPetSay('pet')
        .then((res) => {
          if (my !== this._petSeq) return
          const t = feedbackText('pet', res && res.data && res.data.text)
          if (t) this.showCareFeedback(t)
        })
        .catch(() => {})
    },
    /** 浮层显示 2.2s（沿用今天页庆祝浮层时长），期间形象锁定 happy。 */
    showCareFeedback(text) {
      this.careFeedback = String(text || '')
      if (this._feedbackTimer) clearTimeout(this._feedbackTimer)
      this._feedbackTimer = setTimeout(() => {
        this.careFeedback = ''
        this.feedbackMood = ''
        this._feedbackTimer = 0
      }, 2200)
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

/* ★ 圆形当「窗口」：形象放大并略微上移（底边出一点圆 ⇒ 像探头看） */
.cc-pet__layer--char {
  transform: scale(1.18) translateY(-6%);
  transform-origin: center bottom;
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
  /* ★ 2026-12-13 review：原 right:68 + max-width:346px 撑到日期胶囊上 ⇒ 叠压。
     收紧上限到 240px，右缘对齐宠物左缘（right:66px），和日期之间留白。 */
  right: 58px;
  z-index: 2;
  transform: translateY(-50%);
  pointer-events: none;
}

.cc-pet__bubble-card {
  position: relative;
  display: flex;
  align-items: center;
  gap: var(--cc-s-2);
  /* ★ 2026-12-13：116px 太窄 ⇒ 文字频繁被截断。放宽到 44px 边距，
     文字多时可以占 2~3 行（见 .cc-pet__bubble-text 的 line-clamp）。 */
  /* ★ 2026-12-13 review（用户「对话窗口有个白色大背景」）：
     去掉原来的近白磨砂大卡 + 阴影 + 描边 —— 和日期胶囊叠在一起像多余白块。
     改成单层薄荷绿软底：小、贴合文案、和页面青绿主色一致。 */
  max-width: 240px;
  padding: var(--cc-s-1) var(--cc-s-2);
  border: 1px solid rgba(31, 122, 107, 0.28);
  border-radius: var(--cc-r-lg);
  background-color: rgba(232, 246, 242, 0.96);
  box-shadow: 0 2px 8px rgba(31, 122, 107, 0.10);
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
  /* 尾巴和气泡主体同色 ⇒ 无缝，不再是贴上去的白色菱形 */
  background-color: rgba(232, 246, 242, 0.96);
  border-top: 1px solid rgba(31, 122, 107, 0.28);
  border-right: 1px solid rgba(31, 122, 107, 0.28);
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
  /* ★ 2026-12-13 修复「只看到知道了，没有内容」（桌面实测 text 盒 [0,51]）：
     原 min-width:0 允许 flex 把它压没；且 -webkit-box + 逐字换行使它的
     min-content≈0，卡片空间一紧（上轮收紧 max-width）文字宽度直接归零。
     ⇒ 保底 120px（120+按钮55+间距+内距=199 ≤ 卡片上限 240，桌面/手机都放得下）
       + flex:1 优先分配剩余空间。 */
  flex: 1 1 auto;
  min-width: 120px;
  font-size: var(--cc-fs-note);
  font-weight: 600;
  color: var(--cc-text);
  line-height: var(--cc-lh-tight);
  /* ★ 2026-12-13 用户反馈「主界面的文字显示总是显示不全」：
     原来 nowrap + ellipsis ⇒ 只显示一行 + 省略号。现在允许换行（2~3 行），
     配合 BUBBLE_MAX_CHARS 40 与源头 ≤32 字 ⇒ 常规文案完整显示。
     -webkit-line-clamp 兜底：万一来了超长文本，最多 3 行后省略，不撑破屏幕。 */
  white-space: normal;
  overflow-wrap: anywhere;
  word-break: break-word;
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
  line-clamp: 3;
  overflow: hidden;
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

/* ── ★ S2 明示入口：长按抚摸（复用 u-note 字号/颜色，不新造视觉）── */
.cc-pet__tip {
  position: absolute;
  right: 0;
  bottom: -16px;
  white-space: nowrap;
  pointer-events: none;
}

/* ── ★ S2 抚摸反馈浮层：照搬今天页 page-today__celebrate 的形状/动画 ── */
.cc-pet__toast {
  position: fixed;
  left: 50%;
  top: 96px;
  transform: translateX(-50%);
  z-index: 900;
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: var(--cc-s-2);
  padding: var(--cc-s-2) var(--cc-s-3);
  border-radius: var(--cc-r-lg);
  border: 2px solid var(--cc-primary);
  box-shadow: 0 8px 20px rgba(31, 122, 107, 0.22);
  animation: cc-celebrate-in 260ms var(--cc-ease);
}

.cc-pet__toast-icon {
  font-size: 26px;
  line-height: 1;
}

.cc-pet__toast-body {
  display: flex;
  flex-direction: column;
}

.cc-pet__toast-text {
  font-size: var(--cc-fs-body);
  font-weight: 600;
  color: var(--cc-primary-deep);
}

.cc-pet__toast-sub {
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
}

@keyframes cc-celebrate-in {
  0% { transform: translateX(-50%) translateY(14px) scale(0.9); opacity: 0; }
  100% { transform: translateX(-50%) translateY(0) scale(1); opacity: 1; }
}

/* 尊重系统减弱动效：全部关掉，只保留换图（情绪仍可读） */
@media (prefers-reduced-motion: reduce) {
  .cc-pet__body,
  .cc-pet__bubble-card,
  .cc-pet__toast,
  .cc-pet__layer--bg,
  .cc-pet__layer--char {
    animation: none !important;
  }
}
</style>

/* ★ 磨砂玻璃：棉棉气泡（浮在草地/天空背景上） */
