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
import { apiListSuggestions, apiMarkSuggestionShown, apiPetSay, apiGetPetState } from '../api/index.js'
import { nowMs, todayText } from './date.js'
import { readSessionToken } from './storage.js'
import {
  addDismissed, defaultPetState, feedbackText, normalizePetState, pickSuggestion,
} from './pet-logic.js'

/** 固定存储键（直接用 uni.storage，兼容微信小程序；不用 localStorage）。 */
export const PET_STORAGE_KEY = 'cotton_pet_v1'
/** 每天只播报一次 daily：存的是本地日期串（YYYY-MM-DD），跨天自动失效。 */
export const DAILY_SAY_KEY = 'cotton_pet_daily_say'
/** 气泡无人操作自动收回：8s。§0.5.2：渲染即消费——冒出来那一刻就按 kind 标 shown。 */
export const BUBBLE_AUTO_HIDE_MS = 8000
/** ★ 2026-12-13 多时机说话：气泡收回后，隔这么久在页面内自动再说一句。 */
export const REPEAT_SAY_MS = 150000  // 2.5 分钟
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
  dailyFirst: false,// ★ 每天首条 daily 播报基于真实数据，优先显示
  badge: 0,         // 剩余条数（不含当前这条）
  /** §0.5.2：四个 tab 页都冒泡；与今天页旧卡按 kind 互斥，不再整页关气泡。 */
  bubbleEnabled: true,
  mood: 'smile',
  stage: '',           // ★ 2026-12-13：成长阶段（主界面圆形棉棉按阶段形象显示）
  sessionKey: '',       // 会话 token 指纹：换账号立刻清空上一家庭的展示态
  state: readPetState(), // {dismissed,lastBubbleAt,mode}
})

let fetchPromise = null
let hideTimer = 0
let moodTimer = 0
let repeatTimer = 0       // ★ 气泡收回后的定时再冒
let pageVisible = false   // ★ 只在页面前台时定时再冒（省电/不打扰）

/** 取消定时再冒（切到后台、手动点击时）。 */
function clearRepeatTimer() {
  if (repeatTimer) {
    clearTimeout(repeatTimer)
    repeatTimer = 0
  }
}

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

/** ★ 定时再冒的前台守卫：到点重新拉一句招呼语并冒出（有 token + 页面前台才冒）。 */
function scheduleRepeatSay() {
  clearRepeatTimer()
  if (!pageVisible || !readSessionToken()) return
  repeatTimer = setTimeout(() => {
    repeatTimer = 0
    if (!pageVisible || petState.active || !readSessionToken()) return
    // 复用同一条 sayText 通道；force=true 跳过 45s 冷却（定时本来就该说）
    loadPetSaying({ force: true }).then(() => {
      if (pageVisible && !petState.active) applyPetBubble(nowMs(), true)
    })
  }, REPEAT_SAY_MS)
}

/** 自动收回：只清气泡；shown / dismissed 已在渲染那一刻记过，收不收回都不重复消费。 */
export function hidePetBubble() {
  if (hideTimer) {
    clearTimeout(hideTimer)
    hideTimer = 0
  }
  petState.active = null
  petState.bubble = ''
  // ★ 2026-12-13 多时机说话：收回后挂定时，隔 2.5 分钟再说一句（前台才生效）
  scheduleRepeatSay()
}

/** 每次切页都调一次；当前气泡还没收回时不重排、不重置 8s 计时。 */
export function applyPetBubble(now, force) {
  const at = typeof now === 'number' ? now : nowMs()
  if (petState.bubbleEnabled === false) {
    petState.bubble = ''
    return
  }
  // ★ force=手动点/定时再冒：先取消待触发的定时，避免刚说完又排一个
  if (force) clearRepeatTimer()
  // 手动触发时若已有气泡在显示：不打断，避免一句话被另一句盖掉
  if (force && petState.active) return
  // ★ S2：每天首次进主界面的 daily 播报基于真实数据，优先于建议卡冒出来。
  //   走的还是同一条招呼语通道（sayText → bubble），不新建第二个气泡。
  if (petState.dailyFirst && petState.sayText) {
    const saying = petState.sayText
    petState.dailyFirst = false
    petState.sayText = ''
    petState.active = { kind: 'say', text: saying }
    petState.bubble = saying
    petState.state.lastBubbleAt = at
    writePetState()
    if (hideTimer) clearTimeout(hideTimer)
    hideTimer = setTimeout(hidePetBubble, BUBBLE_AUTO_HIDE_MS)
    return
  }
  if (petState.active) return
  const pick = pickSuggestion(petState.items, petState.state, at)
  petState.badge = Math.max(0, remainingCount() - 1)
  // ★ 没有建议可冒时，用 LLM 招呼语兜底（同样 8s 自动收回、同样吃冷却）。
  //   force（手动点/定时再冒）跳过 45s 冷却 —— 用户主动要听就不该被节流挡住。
  if (!pick && petState.sayText &&
      (force || at - (Number(petState.state.lastBubbleAt) || 0) >= SAY_GAP_MS)) {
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

/**
 * ★ 2026-12-13 多时机说话：用户主动点绵棉 → 立刻说一句（跳过 45s 冷却）。
 * 复用同一条 sayText 通道 + 同一个气泡；失败静默。
 */
export function sayNow() {
  clearRepeatTimer()
  if (!readSessionToken() || petState.bubbleEnabled === false) return Promise.resolve()
  return loadPetSaying({ force: true }).then(() => {
    // 手动点：即使有建议气泡在显示也换成招呼语（用户此刻要的是「棉棉说话」）
    if (!petState.sayText) return
    const saying = petState.sayText
    petState.sayText = ''
    petState.active = { kind: 'say', text: saying }
    petState.bubble = saying
    petState.state.lastBubbleAt = nowMs()
    writePetState()
    if (hideTimer) clearTimeout(hideTimer)
    hideTimer = setTimeout(hidePetBubble, BUBBLE_AUTO_HIDE_MS)
  })
}

/** GET /api/suggestions：模块级 flag 保证一次会话只请求一次。 */
export function ensureSuggestions() {
  const key = readSessionToken() || ''
  // 换账号/换家庭：服务端数据按 family_id 隔离，前端也不能把上一家庭的气泡带过去
  if (petState.sessionKey && petState.sessionKey !== key) {
    hidePetBubble()
    petState.items = []
    petState.sayText = ''
    petState.dailyFirst = false
    petState.badge = 0
    petState.fetched = false
    petState.mood = 'smile'
    petState.stage = ''
    petState.state.lastBubbleAt = 0
    writePetState()
    fetchPromise = null
  }
  petState.sessionKey = key
  if (fetchPromise) return fetchPromise
  if (petState.fetched) return Promise.resolve()
  petState.fetched = true
  if (!key) return Promise.resolve()

  fetchPromise = Promise.all([
    apiListSuggestions({ limit: 3 }),
    // ★ 2026-12-13：拉 pet/state 取**阶段 + 情绪** —— 主界面圆形棉棉要用阶段形象
    //   （之前永远用通用 pet_char_*，⇒「成长」只在 AI 页看得见）。
    apiGetPetState().catch(() => null),
  ])
    .then(([res, st]) => {
      petState.items = normalizeItems(res && res.items)
      const d = st && st.data ? st.data : null
      if (d) {
        petState.stage = String(d.stage || '')
        if (d.mood) petState.mood = String(d.mood)
      }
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
function isFirstToday() {
  const day = todayText()
  try {
    return uni.getStorageSync(DAILY_SAY_KEY) !== day
  } catch (err) {
    return true
  }
}

function markDailyShown() {
  try {
    uni.setStorageSync(DAILY_SAY_KEY, todayText())
  } catch (err) {
    // 写不进去：最多多播报一次，不影响主链路
  }
}

/** 兼容两条通道：旧招呼语 {text} / 新反馈语 {data:{text}}。 */
export function readSayText(res) {
  return String(((res && res.data && res.data.text) || (res && res.text) || '')).trim()
}

export function loadPetSaying(opts) {
  if (!readSessionToken()) return Promise.resolve()
  const force = !!(opts && opts.force)
  const first = isFirstToday()
  // 每天首次进主界面：daily 播报（事实由后端查真实数据，文案可来自 LLM）；
  // 其余时候仍走原来的随机招呼语。**同一个 sayText 通道**，不新建第二个。
  // force（手动点/定时再冒）：拉随机招呼语，不写 daily key、不抢占 daily 播报。
  return apiPetSay(force ? undefined : (first ? 'daily' : undefined))
    .then((res) => {
      const t = readSayText(res)
      if (t) {
        petState.sayText = t
        if (first && !force) petState.dailyFirst = true
      }
      if (first && !force) markDailyShown()
    })
    .catch(() => {
      // 招呼语失败：静默，主链路零感知
      if (first && !force) markDailyShown()
    })
}

/**
 * S2 即时反馈通道：先给预置文案，/api/pet/say 回来后替换（界面绝不等待）。
 * 同一 sink 连点多次时，只有最后一次请求的结果能覆盖（防旧文案倒灌）。
 * apply(text, kind) 由调用方决定写到 careHint / 庆祝浮层 / 组件浮层。
 */
export function createFeedbackSink(apply) {
  let seq = 0
  return {
    fire(kind, immediateText) {
      const my = ++seq
      const k = String(kind || '')
      if (typeof apply === 'function') apply(feedbackText(k, immediateText), k)
      apiPetSay(k)
        .then((res) => {
          if (my !== seq) return
          const t = feedbackText(k, readSayText(res))
          if (typeof apply === 'function') apply(t, k)
        })
        .catch(() => {
          // LLM 不可达：保留已显示的预置文案，绝不空白
        })
    },
  }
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
  // ★ S2：抚摸换成 happy 形象（MOOD_IMAGE.happy），打招呼仍是 wink
  petState.mood = kind === 'pet' ? 'happy' : 'wink'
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
  onHide() {
    // 页面切后台：停掉定时再冒（mixin 生命周期由 uni-app 合并到页面）
    pageVisible = false
    clearRepeatTimer()
  },
  onUnload() {
    pageVisible = false
    clearRepeatTimer()
  },
  computed: {
    petMood() { return petState.mood },
    // ★ 2026-12-13：阶段透传给 mascot ⇒ 主界面圆形棉棉按成长阶段显示形象
    petStage() { return petState.stage },
    petBubble() { return petState.bubble },
    petBadge() { return petState.badge },
  },
  methods: {
    onPetPageShow() {
      pageVisible = true
      // ★ 每次进页面都尝试说话（多时机组合之一）；daily 只首播由模块内去重。
      //   ensureSuggestions 单例保证建议只拉一次，sayText 每次重拉。
      return loadPetBubble()
    },
    onPetPageHide() {
      // 切到后台：停掉定时再冒，省电也不打扰
      pageVisible = false
      clearRepeatTimer()
    },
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
