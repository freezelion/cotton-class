/**
 * 界面偏好（P4-A / U2）：读缓存 → 拉后端 → 应用，只消费**已有**视图。
 *
 * 硬约束（任务书 §0 / §U2）：
 *   1. 组件目录是死的：前端白名单只留代码里真有的视图。
 *      `calendar_view='agenda'` 后端白名单里有，但本项目没有列表视图 ⇒ 按未知值
 *      回落默认 `month`，绝不白屏、不新建切换控件。
 *   2. 故障不可见：`loadPrefs` 读失败保留缓存 / DEFAULTS；`savePrefs` 写失败
 *      回滚本地乐观值，**都不抛**，页面功能照常。
 *   3. 作用域只有用户级（member_id）+ 设备级兜底（device_id），没有家庭级。
 *      身份从 storage 读（谁坐这台前就按谁是「我是谁」），不写进偏好键。
 *   4. 字号 / 命中区 / 对比度不在这里动 —— 那是硬底线，不是偏好维度。
 *
 * 用法：页面 `onShow` 里 `await loadPrefs()`，模板/计算属性用 `prefsFor(key)`；
 *       「我的」页用 `PREF_OPTIONS` 渲染 chip，点击调 `savePrefs({[key]: value})`。
 */

import { reactive } from 'vue'
import { get, post } from './request.js'
import {
  getItem, setItem, readCurrentMemberId, readSessionToken,
} from './storage.js'

const PREFS_KEY = 'ui_prefs'      // 本地缓存键（storage.js 统一加前缀）
const DEVICE_KEY = 'ui_device_id' // 共用设备兜底键

/** 与 server/ui_prefs.py 的 DEFAULTS 保持一致。 */
export const DEFAULTS = {
  calendar_view: 'month',
  home_focus: 'today',
  today_card_density: 'comfortable',
  class_detail_layout: 'card',
  detail_level: 'normal',
  tone: 'plain',
}

/**
 * 前端可见白名单：只列**已有视图/已有间距档**。
 * agenda（列表视图）本项目没有对应组件 ⇒ 不列，读到也回落 month。
 */
const ALLOWED = {
  calendar_view: ['month', 'week'],
  home_focus: ['reminders', 'rewards', 'today'],
  today_card_density: ['comfortable', 'compact'],
  class_detail_layout: ['card', 'list'],
  detail_level: ['concise', 'normal', 'verbose'],
  tone: ['plain', 'warm'],
}

/** 「我的」页的可选项：只展示真正生效的 3 项，不做 AI 专属面板。 */
export const PREF_OPTIONS = {
  calendar_view: [
    { value: 'month', label: '月' },
    { value: 'week', label: '周' },
  ],
  detail_level: [
    { value: 'concise', label: '简洁' },
    { value: 'normal', label: '标准' },
    { value: 'verbose', label: '详细' },
  ],
  today_card_density: [
    { value: 'comfortable', label: '舒适' },
    { value: 'compact', label: '紧凑' },
  ],
}

export const PREF_LABELS = {
  calendar_view: '日历默认视图',
  detail_level: '文案详略',
  today_card_density: '今天卡片密度',
}

/** 未知键 / 未知值一律回落默认；返回值总是含全部键。 */
function normalizePrefs(raw) {
  const result = {}
  Object.keys(DEFAULTS).forEach((key) => {
    const value = raw && typeof raw === 'object' ? raw[key] : undefined
    result[key] = (ALLOWED[key] && ALLOWED[key].indexOf(value) >= 0)
      ? value
      : DEFAULTS[key]
  })
  return result
}

function readCache() {
  try {
    return getItem(PREFS_KEY)
  } catch (err) {
    return null
  }
}

function writeCache(prefs) {
  try {
    setItem(PREFS_KEY, prefs)
  } catch (err) {
    // 缓存写不进去不影响功能：内存态仍有效
  }
}

/** 模块级单例：缓存同步读出，`data()` 阶段就能用上次的偏好，不闪默认。 */
export const prefsState = reactive({
  prefs: normalizePrefs(readCache()),
  source: 'default',
  memberId: '',
  deviceId: '',
})

function ensureIdentity() {
  prefsState.memberId = prefsState.memberId || readCurrentMemberId() || ''
  let device = ''
  try {
    device = getItem(DEVICE_KEY, '')
  } catch (err) {
    device = ''
  }
  if (!device) {
    device = 'web-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 8)
    try {
      setItem(DEVICE_KEY, device)
    } catch (err) {
      // 设备号存不下来就用本次生成的，读取兜底照常
    }
  }
  prefsState.deviceId = device
}

/** 取单个偏好；读的是 reactive 状态，可在 computed / 模板里被追踪。 */
export function prefsFor(key) {
  const value = prefsState.prefs[key]
  return (ALLOWED[key] && ALLOWED[key].indexOf(value) >= 0)
    ? value
    : DEFAULTS[key]
}

/** 应用一次偏好：归一化 → 写内存 → 写缓存。 */
export function applyPrefs(raw) {
  prefsState.prefs = normalizePrefs(raw)
  writeCache(prefsState.prefs)
  return prefsState.prefs
}

/** 读缓存 + 拉后端 + 应用；任何失败都吞掉，返回当前生效 prefs。 */
export async function loadPrefs() {
  const cached = readCache()
  if (cached) applyPrefs(cached)
  ensureIdentity()
  if (!readSessionToken()) return prefsState.prefs
  try {
    const data = await get('/api/ui/prefs', {
      member_id: prefsState.memberId,
      device_id: prefsState.deviceId,
    })
    if (data && data.ok && data.prefs) {
      if (data.member_id) prefsState.memberId = String(data.member_id)
      prefsState.source = data.source || 'default'
      applyPrefs(data.prefs)
    }
  } catch (err) {
    // 故障不可见：保留缓存 / DEFAULTS，页面照常渲染
  }
  return prefsState.prefs
}

/** 即时生效 + 保存；失败回滚乐观值，不抛。 */
export async function savePrefs(patch) {
  const clean = patch && typeof patch === 'object' ? patch : {}
  const before = Object.assign({}, prefsState.prefs)
  applyPrefs(Object.assign({}, before, clean))
  ensureIdentity()
  if (!readSessionToken()) return { ok: false, prefs: prefsState.prefs }
  try {
    const body = Object.assign({}, clean, {
      member_id: prefsState.memberId,
      device_id: prefsState.deviceId,
    })
    const data = await post('/api/ui/prefs', body)
    if (data && data.ok && data.prefs) {
      applyPrefs(data.prefs)
      return { ok: true, prefs: prefsState.prefs }
    }
    applyPrefs(before)
    return { ok: false, prefs: prefsState.prefs }
  } catch (err) {
    applyPrefs(before)
    return { ok: false, prefs: prefsState.prefs }
  }
}

export default { loadPrefs, savePrefs, applyPrefs, prefsFor }
