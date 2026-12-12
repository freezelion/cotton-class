/**
 * 棉棉气泡的纯逻辑：无 uni / 无 Vue / 无网络 / 无 window。
 *
 * 🚨 为什么单独拆出来：
 *   · 本地存储容错、10 分钟节流、400ms 长按判定都是「写错就天天骚扰用户」的规则，
 *     必须能用 node --test 直接跑红/绿（tools/pet-logic.test.mjs）。
 *   · H5 与微信小程序共用同一份判据，杜绝两处实现漂移。
 *   · 时间一律由调用方传入（now / startAt / endAt），本文件不读时钟、不写死日期。
 */

/** 「已关」列表上限：超了丢最旧，防止 localStorage 无限增长。 */
export const DISMISSED_LIMIT = 50
/** 两次气泡出现的最小间隔：10 分钟（前端节流，服务端频控不重复造）。 */
export const BUBBLE_INTERVAL_MS = 10 * 60 * 1000
/** 气泡文案上限（按 Unicode 码点计，省略号占一位）。 */
export const BUBBLE_MAX_CHARS = 20
/** 长按触发「抚摸」的阈值（毫秒）。 */
export const PET_PRESS_MS = 400
/** 默认「仅重要」——与 116 设计 Q5 拍板一致；后端默认也只启用这两类。 */
export const IMPORTANT_KINDS = ['sessions_low', 'missed_streak']

/* ── S2 智能化反馈：文案兜底 / 后台替换的纯判据 ─────────────────
   无 uni / 无 Vue / 无网络：node --test 直接跑。
   ★ 界面不许等 LLM：先显示预置文案，/api/pet/say 回来后再替换。 */
export const SAY_FALLBACK = {
  pet: '棉棉好舒服',
  feed: '棉棉吃饱了',
  evolve: '棉棉长大啦',
  weak: '棉棉有点没力气了',
  rebirth: '棉棉又回来啦',
  daily: '今天也要加油呀',
}

/** 预置文案（kind 不认时回落 pet，绝不空串）。 */
export function fallbackFor(kind) {
  return SAY_FALLBACK[String(kind || '')] || SAY_FALLBACK.pet
}

/** 服务端文案优先；没回来/空串 ⇒ 预置，界面不等、绝不空白。 */
export function feedbackText(kind, serverText) {
  const t = String(serverText == null ? '' : serverText).trim()
  return t || fallbackFor(kind)
}

/** LLM 回来后替换：非空才覆盖当前预置文案，脏输入保留原样。 */
export function mergeFeedback(kind, current, serverText) {
  const t = String(serverText == null ? '' : serverText).trim()
  return t || String(current || '').trim() || fallbackFor(kind)
}

/** 抚摸结果：给铃显示 +1；6 小时窗口回放显示「歇会儿」+ 原因（不许点了没反应）。 */
export function petActionHint(data) {
  const d = data && typeof data === 'object' ? data : {}
  const gained = Number(d.gained) || 0
  if (gained > 0) return '棉铃 +1'
  if (d.replay === true) return '棉棉刚摸过，歇会儿'
  return String(d.message || '').trim() || fallbackFor('pet')
}

/** 抚摸浮层的小字：说明为什么这次给/不给铃。 */
export function petActionReason(data) {
  const d = data && typeof data === 'object' ? data : {}
  if (d.replay === true) return '6 小时内再摸不再给铃'
  if (Number(d.gained) > 0) return '棉铃 +1 已到账'
  return ''
}

/** 由前后状态推断该用哪类反馈语（进阶 / 虚弱 / 重生）；没有则返回空串。 */
export function feedbackKindFor(prev, next) {
  const p = prev && typeof prev === 'object' ? prev : {}
  const n = next && typeof next === 'object' ? next : {}
  if (p.generation && n.generation && Number(n.generation) > Number(p.generation)) return 'rebirth'
  if (p.stage && n.stage && p.stage !== n.stage) return 'evolve'
  if (n.mood === 'hungry' && p.mood !== 'hungry') return 'weak'
  return ''
}

export function defaultPetState() {
  return { dismissed: [], lastBubbleAt: 0, mode: 'important' }
}

/**
 * 存储容错：任何损坏 / 被别的东西写坏的值都回落默认值，绝不抛、绝不把 NaN 写回。
 * dismissed 去重且只留字符串；lastBubbleAt 必须是正有限数；mode 必须在白名单内。
 */
export function normalizePetState(raw) {
  const base = defaultPetState()
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return base

  const dismissed = Array.isArray(raw.dismissed)
    ? raw.dismissed.filter((x) => typeof x === 'string' && x)
    : []
  const unique = []
  for (const id of dismissed) {
    if (unique.indexOf(id) < 0) unique.push(id)
  }

  const last = Number(raw.lastBubbleAt)
  const mode = raw.mode === 'all' || raw.mode === 'off' || raw.mode === 'important'
    ? raw.mode
    : base.mode

  return {
    dismissed: unique.slice(-DISMISSED_LIMIT),
    lastBubbleAt: Number.isFinite(last) && last > 0 ? last : 0,
    mode,
  }
}

/** 追加一个「已关」id：去重 + 上限 50（丢最旧）。 */
export function addDismissed(dismissed, id) {
  const list = Array.isArray(dismissed)
    ? dismissed.filter((x) => typeof x === 'string' && x)
    : []
  const key = String(id == null ? '' : id).trim()
  if (!key) return list.slice(-DISMISSED_LIMIT)
  const next = list.filter((x) => x !== key)
  next.push(key)
  return next.slice(-DISMISSED_LIMIT)
}

/** 距上次气泡 ≥10 分钟才允许再冒；没有历史记录时直接允许。 */
export function bubbleReady(lastBubbleAt, now) {
  const last = Number(lastBubbleAt)
  if (!Number.isFinite(last) || last <= 0) return true
  if (!Number.isFinite(Number(now))) return true
  return Number(now) - last >= BUBBLE_INTERVAL_MS
}

/**
 * 气泡文案：折叠空白 → 按码点截断到 20 字（第 20 位是省略号）→ 绝不换行溢出。
 * 输入为空返回空串，调用方据此不渲染气泡。
 */
export function bubbleText(text, max) {
  const limit = Math.max(2, Number(max) || BUBBLE_MAX_CHARS)
  const clean = String(text == null ? '' : text).replace(/\s+/g, ' ').trim()
  const chars = Array.from(clean)
  if (!chars.length) return ''
  if (chars.length <= limit) return clean
  return chars.slice(0, limit - 1).join('') + '…'
}

/** 长按判定：<400ms 视为点击(open)，≥400ms 视为抚摸(pet)。 */
export function resolvePress(startAt, endAt, threshold) {
  const start = Number(startAt)
  const end = Number(endAt)
  if (!Number.isFinite(start) || !Number.isFinite(end)) return ''
  const ms = Number(threshold) || PET_PRESS_MS
  return end - start >= ms ? 'pet' : 'open'
}

/**
 * 从建议列表里挑一条可展示的：跳过「已关」/ 非重要 / 空文案，且必须过 10 分钟节流。
 * 返回 `{kind, text, also}`；没有可展示的返回 null。
 */
export function pickSuggestion(items, state, now) {
  if (!bubbleReady(state && state.lastBubbleAt, now)) return null
  const mode = state && state.mode ? state.mode : 'important'
  if (mode === 'off') return null
  const dismissed = new Set((state && state.dismissed) || [])

  for (const item of Array.isArray(items) ? items : []) {
    if (!item || typeof item !== 'object') continue
    // 服务端真实条目没有 id，稳定键是 kind（shown/respond 接口也按 kind 记）。
    const kind = String(item.kind || item.id || '').trim()
    if (!kind || dismissed.has(kind)) continue
    if (mode === 'important' && IMPORTANT_KINDS.indexOf(kind) < 0) continue
    const text = bubbleText(item.title)
    if (!text) continue
    return { kind: kind, text: text, also: Number(item.also) || 0 }
  }
  return null
}

/**
 * 今天页旧建议卡的可渲染集合（§0.5.2 互斥判据）。
 *
 * 气泡与旧卡同一时刻只能显示一处，稳定键是 **kind**（服务端条目没有 id）：
 *   · activeKind = 当前气泡正在显示的 kind → 旧卡跳过这条；
 *   · dismissed = 已经「渲染即消费」的 kind（气泡渲染时也会写进去）→ 旧卡不再显示，
 *     避免气泡 8 秒收回后同一条又在今天页冒出来（只出现一次、不重复）。
 * 纯函数：不改入参，脏输入回落空数组。
 */
export function suggestionCardsForPage(items, activeKind, dismissed) {
  const handled = new Set(Array.isArray(dismissed) ? dismissed : [])
  const active = String(activeKind || '')
  return (Array.isArray(items) ? items : [])
    .filter((item) => item && typeof item === 'object' && item.kind)
    .filter((item) => {
      const kind = String(item.kind)
      return kind !== active && !handled.has(kind)
    })
}

/* ── S3 棉铃商店：素材回落 / 按钮状态 / 叠图分层（纯函数，node --test 可跑）──
   ⚠️ 「图不存在就不叠，绝不裂图」：只有清单命中的装饰件才给素材路径。 */

/** 装饰素材根路径（pet_item_<name>.webp，清单见 constants/pet-assets.js）。 */
const PET_ITEM_BASE = '/static/cotton/pet_item_'

/**
 * 商品 → 叠图素材路径；没有可靠素材就回空串（调用方不渲染 <image>）。
 *   1. 后端给了 image（DB 商品）→ 原样用；
 *   2. 种子商品 id 去 `seed_` 前缀后命中 slots 清单 → 清单路径；
 *   3. 都没有 → ''（不叠图）。
 */
export function shopItemImage(item, slots) {
  const map = slots && typeof slots === 'object' ? slots : {}
  if (!item || typeof item !== 'object') return ''
  const image = String(item.image || '').trim()
  if (image) return image
  const name = String(item.id || '').replace(/^seed_/, '')
  return name && Object.prototype.hasOwnProperty.call(map, name)
    ? PET_ITEM_BASE + name + '.webp'
    : ''
}

/**
 * 商品按钮状态：{ label, disabled, note }。
 *   · 未拥有 + 余额不足 → 置灰 +「还差 N 铃」（不许点了没反应）；
 *   · 未拥有 + 余额够 →「买」；已拥有 →「穿上」/「脱下」（穿着中）。
 */
export function shopButton(item, shells) {
  if (!item || typeof item !== 'object') {
    return { label: '买', disabled: true, note: '' }
  }
  const price = Math.max(0, Number(item.price) || 0)
  const owned = !!item.owned
  if (owned) {
    return item.equipped
      ? { label: '脱下', disabled: false, note: '' }
      : { label: '穿上', disabled: false, note: '' }
  }
  const have = Math.max(0, Number(shells) || 0)
  if (price > have) {
    return { label: '买', disabled: true, note: '还差 ' + (price - have) + ' 铃' }
  }
  return { label: '买', disabled: false, note: '' }
}

/**
 * 穿戴中的装饰分层：只取 equipped 非空的件，**bg 槽排最底**（背景垫底、
 * 配件在上），返回 [{ id, slot }]；脏输入回落空数组。
 */
export function equippedLayers(items) {
  const worn = (Array.isArray(items) ? items : [])
    .filter((item) => item && typeof item === 'object' && item.equipped)
    .map((item) => ({ id: String(item.id || ''), slot: String(item.equipped || '') }))
    .filter((layer) => layer.id && layer.slot)
  return worn.sort((a, b) => (a.slot === 'bg' ? -1 : 0) - (b.slot === 'bg' ? -1 : 0))
}
