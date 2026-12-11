<template>
  <view class="u-page page-ai-chat">
    <!-- ── 头部：棉棉 + AI 助手 + 退出 ─────────────────────── -->
    <view class="u-hero page-ai-chat__hero">
      <view class="u-hero__text">
        <text class="u-hero__title">AI 助手</text>
        <text class="u-hero__sub">棉棉帮你把一句话变成草案</text>
        <text v-if="context" class="page-ai-chat__context">{{ context }}</text>
      </view>
      <view
        class="page-ai-chat__close"
        role="button"
        tabindex="0"
        aria-label="× 退出对话页"
        @click="onClose"
        @keydown="onCloseKey"
      >×</view>
    </view>

    <!-- ── 对话流：只在内存里，关掉页面就没了（§11 不做历史存储） ── -->
    <scroll-view
      scroll-y
      class="page-ai-chat__stream"
      :scroll-top="scrollTop"
      role="log"
      aria-label="对话记录"
    >
      <view
        v-for="msg in messages"
        :key="msg.id"
        class="page-ai-chat__row"
        :class="rowClass(msg)"
      >
        <view v-if="msg.role === 'ai'" class="page-ai-chat__avatar" aria-hidden="true">
          <image
            class="page-ai-chat__avatar-img"
            src="/static/cotton/cotton_mascot_smile.webp"
            mode="aspectFit"
            alt=""
          />
        </view>

        <view class="page-ai-chat__bubble" :class="'page-ai-chat__bubble--' + msg.kind">
          <!-- 我的文字 / 棉棉的一句话 -->
          <text v-if="msg.kind === 'text' || msg.kind === 'ai'" class="page-ai-chat__text">{{ msg.text }}</text>

          <!-- 我的照片缩略图 -->
          <view v-else-if="msg.kind === 'photo'" class="page-ai-chat__photo">
            <image class="page-ai-chat__photo-img" :src="msg.path" mode="aspectFill" alt="我发来的课表照片" />
            <text class="page-ai-chat__photo-label">{{ msg.text }}</text>
          </view>

          <!-- 没听清 / 草案退化：统一口径，不露技术错误 -->
          <view v-else-if="msg.kind === 'degraded'" class="page-ai-chat__degraded" role="status">
            <text class="page-ai-chat__text">{{ msg.text }}</text>
          </view>

          <view v-else-if="msg.kind === 'risk'" class="page-ai-chat__risk" role="status">
            <text class="page-ai-chat__text">{{ msg.text }}</text>
          </view>

          <!-- 草案卡：AI 只复述，绝不写库；只有「就这样」走 confirm -->
          <view v-else-if="msg.kind === 'draft'" class="page-ai-chat__draft">
            <text class="page-ai-chat__text">{{ msg.text }}</text>
            <view class="page-ai-chat__draft-card">
              <view class="page-ai-chat__draft-head">
                <text class="page-ai-chat__draft-pill">草案</text>
                <text class="page-ai-chat__draft-note">确认前不会保存</text>
              </view>
              <text class="page-ai-chat__draft-summary">{{ msg.card.summary }}</text>
              <view v-if="isRedCard(msg.card)" class="page-ai-chat__draft-risk" role="status">
                这一步不可撤销，请确认
              </view>
              <view class="page-ai-chat__draft-actions">
                <view
                  class="page-ai-chat__draft-btn page-ai-chat__draft-btn--ghost"
                  role="button"
                  tabindex="0"
                  :aria-label="'改一下：' + msg.card.summary"
                  @click="onEdit(msg.card)"
                  @keydown="onDraftKey(onEdit, msg.card, $event)"
                >改一下</view>
                <view
                  v-if="!msg.card.done"
                  class="page-ai-chat__draft-btn page-ai-chat__draft-btn--main"
                  :class="{ 'page-ai-chat__draft-btn--danger': isRedCard(msg.card) }"
                  role="button"
                  tabindex="0"
                  :aria-label="isRedCard(msg.card) ? '就这样，不可撤销，请再确认一次' : '就这样，保存这份草案'"
                  @click="onConfirm(msg.card)"
                  @keydown="onDraftKey(onConfirm, msg.card, $event)"
                >{{ msg.card.busy ? '确认中…' : '就这样' }}</view>
                <text v-else class="page-ai-chat__done">已安排</text>
              </view>
            </view>
          </view>
        </view>
      </view>
    </scroll-view>

    <!-- ── 常驻底部：说话 / 拍照 / 打字 ─────────────────────── -->
    <view class="page-ai-chat__composer">
      <view class="page-ai-chat__tools">
        <view
          class="page-ai-chat__tool"
          role="button"
          tabindex="0"
          :aria-label="recording ? ('⏹ 停止 ' + recordTimeText + '，点停止') : '🎙 说话，录音最多 15 秒'"
          @click="onVoice"
          @keydown="onToolKey(onVoice, $event)"
        >{{ recording ? '⏹ 停止 ' + recordTimeText : '🎙 说话' }}</view>
        <view
          class="page-ai-chat__tool"
          role="button"
          tabindex="0"
          aria-label="📷 拍照，或从相册选一张课表"
          @click="onPhoto"
          @keydown="onToolKey(onPhoto, $event)"
        >📷 拍照</view>
        <view
          class="page-ai-chat__tool"
          role="button"
          tabindex="0"
          aria-label="⌨️ 打字输入"
          @click="focusInput"
          @keydown="onToolKey(focusInput, $event)"
        >⌨️ 打字</view>
      </view>

      <view class="page-ai-chat__entry">
        <input
          class="page-ai-chat__input"
          type="text"
          :value="inputText"
          :focus="inputFocus"
          placeholder="说一句要建的课，例如：钢琴课每周六上午十点"
          placeholder-class="page-ai-chat__placeholder"
          aria-label="输入要建的课"
          @input="onInput"
          @confirm="sendText"
        />
        <view
          class="page-ai-chat__send"
          role="button"
          tabindex="0"
          aria-label="发送这句话，生成草案"
          @click="sendText"
          @keydown="onToolKey(sendText, $event)"
        >{{ drafting ? '…' : '发送' }}</view>
      </view>

      <text class="page-ai-chat__status" aria-live="polite">{{ statusText }}</text>
    </view>
  </view>
</template>

<script>
import {
  apiConfirmIntent, apiDraftIntent, apiTranscribeAudio,
} from '../../api/index.js'
import {
  CREATE_ACTION, draftSummary, ensureIdempotencyKey, isDegradedDraft,
  needsSecondConfirm, parseTierFromError, restoreInputOnFailure, tierOfAction,
} from '../../utils/ai-chat-logic.js'
import { chooseCompressedImageBase64 } from '../../utils/image.js'
import { isRecording, startRecording, stopRecording } from '../../utils/recorder.js'

export default {
  name: 'AiChat',
  data() {
    return {
      messages: [],        // 纯内存：不落库、不持久化
      inputText: '',
      inputFocus: false,
      drafting: false,
      recording: false,
      recordSeconds: 0,
      recordTimer: null,
      transcribing: false,
      context: '',
      scrollTop: 0,
      seq: 0,
    }
  },
  computed: {
    recordTimeText() {
      const seconds = Math.max(0, Number(this.recordSeconds) || 0)
      return Math.floor(seconds / 60) + ':' + ('0' + (seconds % 60)).slice(-2)
    },
    statusText() {
      if (this.recording) return '正在录音，说完点停止（最多 15 秒）'
      if (this.transcribing) return '正在听…'
      if (this.drafting) return '正在想…'
      return ''
    },
  },
  onLoad(options) {
    const from = (options && options.from) || ''
    if (from === 'classes') {
      this.context = '来自班级页 · 说一句或拍张课表'
      this.pushMessage('ai', 'ai', { text: '想建什么课？说一句，或者拍张课表给我。' })
    }
  },
  onUnload() {
    if (isRecording()) stopRecording()
    this.clearRecordTimer()
    this.recording = false
  },
  methods: {
    /* ── 消息流 ─────────────────────────────── */
    pushMessage(role, kind, extra) {
      this.seq += 1
      const msg = Object.assign({ id: this.seq, role: role, kind: kind }, extra || {})
      this.messages.push(msg)
      this.$nextTick(() => { this.scrollTop = 999999 })
      return msg
    },
    isRedCard(card) {
      return !!(card && (card.tier === 'red' || card.warned))
    },
    rowClass(msg) {
      return msg.role === 'me' ? 'page-ai-chat__row--me' : 'page-ai-chat__row--ai'
    },
    onInput(event) {
      this.inputText = event && event.detail ? String(event.detail.value || '') : ''
    },
    focusInput() {
      this.inputFocus = false
      this.$nextTick(() => { this.inputFocus = true })
    },
    onToolKey(action, event) {
      const key = event && event.key
      if (key === 'Enter' || key === ' ' || key === 'Spacebar') {
        if (event && event.preventDefault) event.preventDefault()
        action()
      }
    },
    onDraftKey(action, card, event) {
      const key = event && event.key
      if (key === 'Enter' || key === ' ' || key === 'Spacebar') {
        if (event && event.preventDefault) event.preventDefault()
        action(card)
      }
    },
    onCloseKey(event) {
      const key = event && event.key
      if (key === 'Enter' || key === ' ' || key === 'Spacebar') {
        if (event && event.preventDefault) event.preventDefault()
        this.onClose()
      }
    },
    onClose() {
      uni.navigateBack({
        fail: () => uni.switchTab({ url: '/pages/today/today' }),
      })
    },

    /* ── 打字 ───────────────────────────────── */
    sendText() {
      if (this.drafting || this.recording || this.transcribing) return
      const text = String(this.inputText || '').trim()
      if (!text) return
      this.inputText = ''
      this.pushMessage('me', 'text', { text: text })
      this.requestDraft({ text: text }, text)
    },

    /* ── 拍照 → 压缩 → base64 → 草案 ─────────── */
    async onPhoto() {
      if (this.drafting) return
      const picked = await chooseCompressedImageBase64()
      if (!picked || !picked.base64) return   // 取消/失败静默，打字照常
      this.pushMessage('me', 'photo', { path: picked.path, text: '一张课表照片' })
      this.requestDraft({ image_base64: picked.base64 }, '')
    },

    /* ── 说话 → 转写回填输入框（不自动发） ────── */
    onVoice() {
      if (this.recording) {
        stopRecording()
        return
      }
      if (this.transcribing || this.drafting) return
      this.recordSeconds = 0
      this.clearRecordTimer()
      const startedAt = Date.now()
      this.recording = true
      this.recordTimer = setInterval(() => {
        this.recordSeconds = Math.floor((Date.now() - startedAt) / 1000)
      }, 250)
      startRecording({
        maxSeconds: 15,
        onStop: (filePath) => {
          this.clearRecordTimer()
          this.recording = false
          this.recordSeconds = 0
          this.uploadTranscription(filePath)
        },
        onError: () => {
          // H5 录音权限被拒：静默收起，输入框保持原样
          this.clearRecordTimer()
          this.recording = false
          this.recordSeconds = 0
        },
      })
    },
    clearRecordTimer() {
      if (this.recordTimer) {
        clearInterval(this.recordTimer)
        this.recordTimer = null
      }
    },
    async uploadTranscription(filePath) {
      if (!filePath) return
      this.transcribing = true
      try {
        const result = await apiTranscribeAudio(filePath)
        if (result && result.text) {
          this.inputText = result.text   // 静默回填，用户可改，不自动生成草案
        } else {
          this.pushMessage('ai', 'degraded', { text: '我没听清，再说一次？' })
        }
      } catch (err) {
        this.pushMessage('ai', 'degraded', { text: '我没听清，再说一次？' })
      } finally {
        // 无论成败都恢复可点（只在成功分支恢复 = 失败后永久灰）
        this.transcribing = false
      }
    },

    /* ── 草案：AI 只读不写 ───────────────────── */
    async requestDraft(body, originalText) {
      this.drafting = true
      try {
        const data = await apiDraftIntent(body)
        const draft = data && data.draft
        if (isDegradedDraft(draft)) {
          this.pushMessage('ai', 'degraded', { text: '我没听清，再说一次？' })
          this.inputText = restoreInputOnFailure(this.inputText, originalText)
          return
        }
        const card = {
          draft: draft,
          summary: draftSummary(draft),
          idempotencyKey: '',
          tier: tierOfAction(CREATE_ACTION, (draft.slots || []).length),
          warned: false,
          busy: false,
          done: false,
        }
        // 每次执行一个稳定的 key：这张卡重试沿用同一个，绝不每次点击换 key
        ensureIdempotencyKey(card)
        this.pushMessage('ai', 'draft', { text: '好，我排成这样：', card: card })
      } catch (err) {
        // 故障不可见：不出 5xx、不弹 toast、输入框内容不丢
        this.pushMessage('ai', 'degraded', { text: '我没听清，再说一次？' })
        this.inputText = restoreInputOnFailure(this.inputText, originalText)
      } finally {
        this.drafting = false
      }
    },

    /** 「改一下」：把草案复述放回输入框，撤掉这张卡，让用户自己改完再发。 */
    onEdit(card) {
      if (!card || card.busy || card.done) return
      this.inputText = card.summary
      this.messages = this.messages.filter((msg) => !msg.card || msg.card !== card)
      this.focusInput()
    },

    /**
     * 「就这样」：只有这里会带 confirm:true。
     * 红档第一次点只取服务端预览 tier/preview 并在卡上出风险行，第二次点才真执行。
     */
    async onConfirm(card) {
      if (!card || card.busy || card.done) return
      card.busy = true
      try {
        const affected = Math.max(1, (card.draft.slots || []).length)
        const localTier = tierOfAction(CREATE_ACTION, affected)
        if (needsSecondConfirm(localTier, card.warned)) {
          try {
            // 预览请求按服务端契约必然 400 E_NEEDS_CONFIRM；错误原文带权威 tier
            await apiConfirmIntent({
              action: CREATE_ACTION,
              draft: card.draft,
              confirm: false,
              idempotency_key: card.idempotencyKey,
            })
          } catch (err) {
            card.tier = parseTierFromError(err) || localTier
          }
          card.warned = true
          this.pushMessage('ai', 'risk', { text: '这一步不可撤销，请再确认一次' })
          return
        }
        await apiConfirmIntent({
          action: CREATE_ACTION,
          draft: card.draft,
          confirm: true,
          idempotency_key: card.idempotencyKey,
        })
        card.done = true
        this.pushMessage('ai', 'ai', { text: '安排好了，去班级页就能看到。' })
      } catch (err) {
        // 静默失败：卡还在、key 不变，用户可以再点一次重试
      } finally {
        card.busy = false
      }
    },
  },
}
</script>

<style scoped>
.page-ai-chat__hero {
  position: relative;
}

/* 退出：view + 44px 命中区（不用 <text> 做可点元素） */
.page-ai-chat__close {
  display: flex;
  flex: 0 0 var(--cc-tap-md);
  align-items: center;
  justify-content: center;
  width: var(--cc-tap-md);
  height: var(--cc-tap-md);
  border-radius: 50%;
  background-color: var(--cc-primary-soft);
  color: var(--cc-primary-deep);
  font-size: var(--cc-fs-lead);
  font-weight: 700;
}

.page-ai-chat__context {
  display: block;
  margin-top: var(--cc-s-1);
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
}

/* 对话流：不画外框，靠留白和气泡层次，避免 SaaS 卡片堆砌 */
.page-ai-chat__stream {
  width: 100%;
  box-sizing: border-box;
  padding: var(--cc-s-3) var(--cc-s-3) var(--cc-s-2);
}

.page-ai-chat__row {
  display: flex;
  align-items: flex-start;
  gap: var(--cc-s-2);
  margin-bottom: var(--cc-s-3);
}

.page-ai-chat__row--me {
  justify-content: flex-end;
}

.page-ai-chat__avatar {
  display: flex;
  flex: 0 0 40px;
  width: 40px;
  height: 40px;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background-color: var(--cc-sky-1);
  overflow: hidden;
}

.page-ai-chat__avatar-img {
  width: 100%;
  height: 100%;
}

.page-ai-chat__bubble {
  max-width: calc(100% - 56px);
  min-width: 0;
  padding: var(--cc-s-2) var(--cc-s-3);
  border-radius: var(--cc-r-md);
  background-color: var(--cc-surface);
  border: 1px solid var(--cc-line);
  box-shadow: var(--cc-shadow-card);
}

.page-ai-chat__bubble--text {
  background-color: var(--cc-primary-soft);
  border-color: var(--cc-primary-line);
  border-bottom-right-radius: var(--cc-r-sm);
}

.page-ai-chat__bubble--ai,
.page-ai-chat__bubble--draft,
.page-ai-chat__bubble--degraded,
.page-ai-chat__bubble--risk {
  border-top-left-radius: var(--cc-r-sm);
}

.page-ai-chat__bubble--photo {
  padding: var(--cc-s-2);
}

.page-ai-chat__text {
  display: block;
  font-size: var(--cc-fs-body);
  line-height: var(--cc-lh-base);
  color: var(--cc-text);
  word-break: break-word;
}

.page-ai-chat__bubble--text .page-ai-chat__text {
  color: var(--cc-primary-deep);
  font-weight: 600;
}

.page-ai-chat__photo {
  display: block;
  width: 100%;
}

.page-ai-chat__photo-img {
  display: block;
  width: 100%;
  max-width: 180px;
  height: 110px;
  border-radius: var(--cc-r-sm);
}

.page-ai-chat__photo-label {
  display: block;
  margin-top: var(--cc-s-1);
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
}

.page-ai-chat__degraded .page-ai-chat__text {
  color: var(--cc-text-2);
  font-size: var(--cc-fs-sub);
}

.page-ai-chat__risk .page-ai-chat__text {
  color: var(--cc-danger-ink);
  font-weight: 700;
}

/* ── 草案卡：本页唯一的“重音” ─────────────────── */
.page-ai-chat__draft-card {
  margin-top: var(--cc-s-2);
  padding: var(--cc-s-3);
  border: 1px solid var(--cc-line-border);
  border-radius: var(--cc-r-md);
  background-color: var(--cc-surface);
}

.page-ai-chat__draft-head {
  display: flex;
  align-items: center;
  gap: var(--cc-s-2);
  margin-bottom: var(--cc-s-2);
}

.page-ai-chat__draft-pill {
  padding: 2px var(--cc-s-2);
  border-radius: var(--cc-r-pill);
  background-color: var(--cc-accent-soft);
  color: var(--cc-accent-deep);
  font-size: var(--cc-fs-badge);
  font-weight: 700;
}

.page-ai-chat__draft-note {
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
}

.page-ai-chat__draft-summary {
  display: block;
  font-size: var(--cc-fs-lead);
  font-weight: 700;
  line-height: var(--cc-lh-tight);
  color: var(--cc-text);
  word-break: break-word;
}

.page-ai-chat__draft-risk {
  display: block;
  margin-top: var(--cc-s-2);
  padding: var(--cc-s-2);
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-danger-soft);
  color: var(--cc-danger-ink);
  font-size: var(--cc-fs-note);
  font-weight: 700;
}

.page-ai-chat__draft-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--cc-s-2);
  margin-top: var(--cc-s-3);
}

.page-ai-chat__draft-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 76px;
  min-height: var(--cc-tap-md);
  padding: 0 var(--cc-s-3);
  border-radius: var(--cc-r-sm);
  font-size: var(--cc-fs-body);
  font-weight: 700;
}

.page-ai-chat__draft-btn--ghost {
  border: 1px solid var(--cc-line-border);
  color: var(--cc-text-2);
}

/* 主操作一眼可辨：实心主色；红档换成危险色 */
.page-ai-chat__draft-btn--main {
  background-color: var(--cc-primary);
  color: var(--cc-surface);
}

.page-ai-chat__draft-btn--danger {
  background-color: var(--cc-danger);
}

.page-ai-chat__done {
  align-self: center;
  font-size: var(--cc-fs-note);
  font-weight: 700;
  color: var(--cc-primary-deep);
}

/* ── 底部三模态 ───────────────────────────────── */
.page-ai-chat__composer {
  position: sticky;
  bottom: 0;
  width: 100%;
  box-sizing: border-box;
  padding: var(--cc-s-2) var(--cc-s-3) calc(var(--cc-s-2) + env(safe-area-inset-bottom));
  border-top: 1px solid var(--cc-line);
  background-color: var(--cc-bg);
}

.page-ai-chat__tools {
  display: flex;
  align-items: center;
  gap: var(--cc-s-2);
  margin-bottom: var(--cc-s-2);
}

.page-ai-chat__tool {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  min-width: var(--cc-tap-md);
  min-height: var(--cc-tap-md);
  height: var(--cc-tap-md);
  padding: 0 var(--cc-s-2);
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-surface);
  border: 1px solid var(--cc-line-border);
  color: var(--cc-primary-deep);
  font-size: var(--cc-fs-note);
  font-weight: 600;
  white-space: nowrap;
}

.page-ai-chat__entry {
  display: flex;
  align-items: center;
  gap: var(--cc-s-2);
  width: 100%;
}

.page-ai-chat__input {
  flex: 1 1 auto;
  min-width: 0;
  height: var(--cc-tap-md);
  padding: 0 var(--cc-s-3);
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-surface);
  color: var(--cc-text);
  font-size: var(--cc-fs-body);
}

.page-ai-chat__placeholder {
  color: var(--cc-text-2);
}

.page-ai-chat__send {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  min-width: var(--cc-tap-md);
  min-height: var(--cc-tap-md);
  padding: 0 var(--cc-s-3);
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-primary);
  color: var(--cc-surface);
  font-size: var(--cc-fs-body);
  font-weight: 700;
  white-space: nowrap;
}

.page-ai-chat__status {
  display: block;
  min-height: var(--cc-s-4);
  margin-top: var(--cc-s-1);
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
}
</style>
