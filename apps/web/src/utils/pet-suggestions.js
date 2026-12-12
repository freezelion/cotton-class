/**
 * 棉棉主动气泡：全会话单例数据源（任务书 §2.3 方案甲）。
 *
 * 🚨 为什么集中在这里：
 *   四个 tab 页来回切若各自 fetch，会打出 4 次 /api/suggestions 还可能各显示不同条目。
 *   本模块用「模块级 reactive 单例 + 一次性 flag + 在途 promise」保证：
 *     · 同一次会话只 GET 一次（无论多少页、切多少次）；
 *     · 所有页面读的是同一份 bubble / mood / badge，永远一致。
 *
 * 故障不可见：任何请求 / 存储失败都静默吞掉，不弹错、不转圈、不挡主链路。
 * 组件只收 props，不发网络；本模块是唯一允许碰 /api/suggestions 的前端位置。
 */

import { reactive } from 'vue'
import { apiListSuggestions, apiMarkSuggestionShown, apiPetSay } from '../api/index.js'
import { nowMs } from './date.js'
import { readSessionToken } from './storage.js'
import {
  addDismissed, defaultPetState, normalizePetState, pickSuggestion,
} from './pet-logic.js'

/** 固定存储键（直接用 uni.storage，兼容微信小程序；不用 localStorage）。 */
export const PET_STORAGE_KEY = 'cotton_pet_v1'
/** 气泡无人操作自动收回：8s。§0.5.2：渲染即消费——冒出来那一刻就按 kind 标 shown。 */
export const BUBBLE_AUTO_HIDE_MS = 8000
const GREET_MS = 600
const PET_MS = 500

function readPetState() {
  try {
    const raw = uni.getStorageSync(PET_STORAGE_KEY)
    if (raw === '' || raw === undefined || raw === null) return defaultPetState()
    const parsed = typeof raw === 'string' ? JSON.parse(raw) : raw
    return normalizePetState(parsed)
  } catch (err) {
    // 损坏 / 被别的东西写坏 → 默认值，页面绝不崩
    return defaultPetState()
  }
}

function writePetState() {
  try {
    uni.setStorageSync(PET_STORAGE_KEY, JSON.stringify(normalizePetState(petState.state)))
  } catch (err) {
    // 写不进去只影响下次启动，本会话内存态照常
  }
}

export const petState = reactive({
  items: [],
  fetched: false,   // 会话内只拉一次（四个页面共用）
  active: null,     // 当前展示的建议 {kind,text,also}
  bubble: '',       // 喂给组件 props.bubble；空 = 不显示
  sayText: '',      // ★ LLM 招呼语缓存（一条一次用；切页重新拉）
  badge: 0,         // 剩余条数（不含当前这条）
  /** §0.5.2：四个 tab 页都冒泡；与今天页旧卡按 kind 互斥，不再整页关气泡。 */
  bubbleEnabled: true,
  mood: 'smile',
  sessionKey: '',       // 会话 token 指纹：换账号立刻清空上一家庭的展示态
  state: readPetState(), // {dismissed,lastBubbleAt,mode}
})

let fetchPromise = null
let hideTimer = 0
let moodTimer = 0

/** 服务端真实返回是 `{ok,items,limit}`；item 的稳定键是 kind（不是 id）。 */
function normalizeItems(raw) {
  return (Array.isArray(raw) ? raw : []).filter((item) => item && typeof item === 'object')
    // 保留 action / action_json：今天页原有建议卡复用同一份数据，不再自己发第二次请求
    .map((item) => Object.assign({}, item, {
      kind: String(item.kind || ''),
      title: String(item.title || ''),
      also: Number(item.also) || 0,
    }))
    .filter((item) => !!item.kind)
}

/** 今天页原有建议卡复用这份列表（同一会话只读一次服务端）。 */
export function getSuggestionItems() {
  return petState.items
}

function remainingCount() {
  const dismissed = new Set(petState.state.dismissed || [])
  return petState.items.filter((item) => !dismissed.has(item.kind)).length
}

/** 自动收回：只清气泡；shown / dismissed 已在渲染那一刻记过，收不收回都不重复消费。 */
export function hidePetBubble() {
  if (hideTimer) {
    clearTimeout(hideTimer)
    hideTimer = 0
  }
  petState.active = null
  petState.bubble = ''
}

/** 每次切页都调一次；当前气泡还没收回时不重排、不重置 8s 计时。 */
export function applyPetBubble(now) {
  const at = typeof now === 'number' ? now : nowMs()
  if (petState.bubbleEnabled === false) {
    petState.bubble = ''
    return
  }
  if (petState.active) return
  const pick = pickSuggestion(petState.items, petState.state, at)
  petState.badge = Math.max(0, remainingCount() - 1)
  // ★ 没有建议可冒时，用 LLM 招呼语兜底（同样 8s 自动收回、同样吃冷却）。
  if (!pick && petState.sayText &&
      at - (Number(petState.state.lastBubbleAt) || 0) >= SAY_GAP_MS) {
    const saying = petState.sayText
    petState.sayText = ''
    petState.active = { kind: 'say', text: saying }
    petState.bubble = saying
    petState.state.lastBubbleAt = at
    writePetState()
    if (hideTimer) clearTimeout(hideTimer)
    hideTimer = setTimeout(hidePetBubble, BUBBLE_AUTO_HIDE_MS)
    return
  }
  if (!pick) {
    petState.bubble = ''
    return
  }
  petState.active = pick
  petState.bubble = pick.text
  petState.state.lastBubbleAt = at
  // 「谁渲染谁消费」：既有 P3 语义是渲染即标 shown（服务端频控不许改）。
  // 旧卡渲染时会标 shown，现在气泡先渲染 → 由气泡来标；同一条只消费一次。
  apiMarkSuggestionShown({ kind: pick.kind }).catch(() => {})
  // 本地同步标记：今天页旧卡按 kind 跳过这条，气泡 8s 收回后也不会二次冒出来。
  markSuggestionHandled(pick.kind)
  writePetState()
  if (hideTimer) clearTimeout(hideTimer)
  hideTimer = setTimeout(hidePetBubble, BUBBLE_AUTO_HIDE_MS)
}

/** GET /api/suggestions：模块级 flag 保证一次会话只请求一次。 */
export function ensureSuggestions() {
  const key = readSessionToken() || ''
  // 换账号/换家庭：服务端数据按 family_id 隔离，前端也不能把上一家庭的气泡带过去
  if (petState.sessionKey && petState.sessionKey !== key) {
    hidePetBubble()
    petState.items = []
    petState.sayText = ''
    petState.badge = 0
    petState.fetched = false
    petState.mood = 'smile'
    petState.state.lastBubbleAt = 0
    writePetState()
    fetchPromise = null
  }
  petState.sessionKey = key
  if (fetchPromise) return fetchPromise
  if (petState.fetched) return Promise.resolve()
  petState.fetched = true
  if (!key) return Promise.resolve()

  fetchPromise = apiListSuggestions({ limit: 3 })
    .then((res) => {
      petState.items = normalizeItems(res && res.items)
      applyPetBubble(nowMs())
    })
    .catch(() => {
      // AI 故障不可见：拉取失败/超时 → 无气泡，主链路零感知
      petState.items = []
      petState.bubble = ''
    })
  return fetchPromise
}

/** 页面 onShow 钩子：先保证数据只取一次，再按节流规则决定是否冒气泡。 */
/** 两条招呼之间的最短间隔：切 tab 很频繁，别变成轰炸。 */
export const SAY_GAP_MS = 45000

/**
 * ★ 2026-12-12（用户原话「主界面的圆形形象，应该有随机的打招呼或者提醒
 * 或者提醒点我进入对话等使用说明提示，通过LLM输出」）：
 * 拉一条棉棉的招呼语。服务端**不阻塞**：池子有货立刻返回，缺货后台补。
 */
export function loadPetSaying() {
  if (!readSessionToken()) return Promise.resolve()
  return apiPetSay()
    .then((res) => {
      const t = String((res && res.text) || '').trim()
      if (t) petState.sayText = t
    })
    .catch(() => {
      // 招呼语失败：静默，主链路零感知
    })
}

export function loadPetBubble() {
  // 建议气泡优先；建议没有时由招呼语兜底（applyPetBubble 内部按序取）
  return ensureSuggestions()
    .then(() => loadPetSaying())
    .then(() => applyPetBubble(nowMs()))
}

/**
 * 本页是否冒泡的开关（保留给设置面板的「主动提醒 开/关」）。
 * §0.5.2 后四个 tab 页默认全开；关掉时立刻收回气泡，但不动 items。
 */
export function setPetBubbleEnabled(enabled) {
  petState.bubbleEnabled = !!enabled
  if (!petState.bubbleEnabled) hidePetBubble()
}

/** 待确认条数：按 kind 去重计数（服务端条目没有 id，★唯一稳定键是 kind）。 */
export function pendingSuggestionCount() {
  const dismissed = new Set(petState.state.dismissed || [])
  return petState.items.filter((item) => item && item.kind && !dismissed.has(item.kind)).length
}

/** 今天页旧建议卡被「知道了/去看」后，总览条的待确认数同步减一（按 kind）。 */
export function markSuggestionHandled(kind) {
  const key = String(kind || '')
  if (!key) return
  petState.state.dismissed = addDismissed(petState.state.dismissed, key)
  writePetState()
}

/** 点「知道了」：用现成 api 函数标记已展示 + 本会话不再显示这条。 */
export function dismissPetBubble() {
  const item = petState.active
  if (item) {
    apiMarkSuggestionShown({ kind: item.kind }).catch(() => {})
    petState.state.dismissed = addDismissed(petState.state.dismissed, item.kind)
    writePetState()
  }
  hidePetBubble()
}

/** 点棉棉 / 长按抚摸的情绪反馈（A3 greet / A6 pet 的 P0 降级：换图 + 轻跳）。 */
export function reactPet(kind) {
  petState.mood = 'wink'
  if (moodTimer) clearTimeout(moodTimer)
  moodTimer = setTimeout(() => {
    petState.mood = 'smile'
    moodTimer = 0
  }, kind === 'pet' ? PET_MS : GREET_MS)
}

/**
 * 极简 mixin：四个 tab 页只需要在 hero 里换一个标签，并把本 mixin 挂上。
 * P1 起 onPetOpen 在「打招呼」反馈之外还会 navigateTo 统一 AI 对话页。
 */
export const petMixin = {
  computed: {
    petMood() { return petState.mood },
    petBubble() { return petState.bubble },
    petBadge() { return petState.badge },
  },
  methods: {
    onPetPageShow() { return loadPetBubble() },
    /** P1：棉棉短按 → 统一 AI 对话页；跳转失败静默（不用 <text>，不改组件）。 */
    onPetOpen() {
      reactPet('greet')
      try {
        uni.navigateTo({ url: '/pages/ai-chat/ai-chat' })
      } catch (err) {
        // 静默：对话页打不开也不影响本页
      }
    },
    onPetPetted() { reactPet('pet') },
    onPetDismiss() { dismissPetBubble() },
  },
}

export default petMixin
