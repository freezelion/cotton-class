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
import { apiListSuggestions, apiMarkSuggestionShown } from '../api/index.js'
import { nowMs } from './date.js'
import { readSessionToken } from './storage.js'
import {
  addDismissed, defaultPetState, normalizePetState, pickSuggestion,
} from './pet-logic.js'

/** 固定存储键（直接用 uni.storage，兼容微信小程序；不用 localStorage）。 */
export const PET_STORAGE_KEY = 'cotton_pet_v1'
/** 气泡无人操作自动收回：8s。收回不算「已展示」，只有点「知道了」才标记。 */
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
  badge: 0,         // 剩余条数（不含当前这条）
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

/** 自动收回：不调 shown、不写 dismissed，只清气泡（服务端频控不因此误计）。 */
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
  if (petState.active) return
  const pick = pickSuggestion(petState.items, petState.state, at)
  petState.badge = Math.max(0, remainingCount() - 1)
  if (!pick) {
    petState.bubble = ''
    return
  }
  petState.active = pick
  petState.bubble = pick.text
  petState.state.lastBubbleAt = at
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
export function loadPetBubble() {
  return ensureSuggestions().then(() => applyPetBubble(nowMs()))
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
 * P0 没有 S2 对话页（属 P1），所以 onPetOpen 只做「打招呼」反馈，不跳不存在的页面。
 */
export const petMixin = {
  computed: {
    petMood() { return petState.mood },
    petBubble() { return petState.bubble },
    petBadge() { return petState.badge },
  },
  methods: {
    onPetPageShow() { return loadPetBubble() },
    onPetOpen() { reactPet('greet') },
    onPetPetted() { reactPet('pet') },
    onPetDismiss() { dismissPetBubble() },
  },
}

export default petMixin
