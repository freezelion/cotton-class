/**
 * 会话状态（轻量 store，用 reactive 单例代替 pinia，避免多引一个依赖）。
 *
 * 三层身份（对齐后端）：
 *   L1 账号层  登录 → 定家庭（token 存 storage）
 *   L2 成员层  成员档案（/api/me）
 *   L3 操作层  「我是谁」+ 本人 PIN → 个人视图票（5 分钟，可重复用）
 *
 * ⚠️ 票 5 分钟有效期内**重进不重输**：内存 + storage 过期戳双写。
 */

import { reactive } from 'vue'
import {
  apiLogin, apiLogout, apiMe, apiRegister, apiVerifyPin,
} from '../api/index.js'
import { request } from '../utils/request.js'
import { onSessionExpired } from '../utils/events.js'
import {
  dropPinTicket, dropSessionToken, readCurrentMemberId, readPinTicket, readSessionToken,
  saveCurrentMemberId, savePinTicket, saveSessionToken,
} from '../utils/storage.js'

export const auth = reactive({
  /** 是否已尝试恢复会话（避免首页闪一下"未登录"）。 */
  ready: false,
  logged: false,
  user: null,
  family: null,
  members: [],
  /** 当前操作人（"我是谁"选的成员 id）。 */
  currentMemberId: '',
  /** 个人视图票。 */
  pinToken: '',
  pinExpiresAt: 0,
})

/* ── 内部：清场 ──────────────────────────────────── */
function clearSession() {
  auth.logged = false
  auth.user = null
  auth.family = null
  auth.members = []
  auth.currentMemberId = ''
  auth.pinToken = ''
  auth.pinExpiresAt = 0
  dropSessionToken()
  dropPinTicket()
}

onSessionExpired(clearSession)

/* ── 恢复会话 ────────────────────────────────────── */
/** 启动时调用：读 token → 拉 /api/me → 恢复票据。 */
export async function restoreSession() {
  const token = readSessionToken()
  if (!token) {
    auth.ready = true
    return false
  }
  try {
    const data = await apiMe()
    applyMe(data)
    auth.logged = true
  } catch (err) {
    clearSession()
  }
  const ticket = readPinTicket()
  if (ticket.token && ticket.expiresAt > Date.now()) {
    auth.pinToken = ticket.token
    auth.pinExpiresAt = ticket.expiresAt
    auth.currentMemberId = readCurrentMemberId()
  } else {
    dropPinTicket()
    auth.pinToken = ''
    auth.pinExpiresAt = 0
  }
  auth.ready = true
  return auth.logged
}

function applyMe(data) {
  const payload = data || {}
  auth.user = payload.user || null
  auth.family = payload.family || null
  auth.members = Array.isArray(payload.members) ? payload.members : []
}

/* ── 账号动作 ────────────────────────────────────── */
/** 登录：成功后 token 落 storage。 */
export async function login(phone, password) {
  const data = await apiLogin({ phone: phone, password: password, device: 'web' })
  if (data && data.token) {
    saveSessionToken(data.token)
  }
  await refreshMe()
  auth.logged = true
  auth.ready = true
  return data
}

/** 注册（后端注册不返会话）→ 注册成功后自动登录。 */
export async function register(payload) {
  const created = await apiRegister(payload)
  await login(payload.phone, payload.password)
  return created
}

/** 重新拉家庭 + 成员。 */
export async function refreshMe() {
  const data = await apiMe()
  applyMe(data)
  auth.logged = true
  auth.ready = true
  return data
}

/** 退出登录（后端删会话 + 本地清场）。 */
export async function logout() {
  try {
    await apiLogout()
  } catch (err) {
    // 后端失败也要把本地清干净
  }
  clearSession()
  auth.ready = true
}

/* ── 操作人（我是谁）──────────────────────────────── */
/** 验 PIN → 拿个人视图票（5 分钟）。 */
export async function verifyPin(memberId, pin) {
  const data = await apiVerifyPin({ member_id: memberId, pin: pin })
  const ttl = Number(data && data.expires_in) || 300
  const expiresAt = Date.now() + ttl * 1000
  if (data && data.pin_token) {
    savePinTicket(data.pin_token, expiresAt)
  }
  saveCurrentMemberId(memberId)
  auth.pinToken = (data && data.pin_token) || ''
  auth.pinExpiresAt = expiresAt
  auth.currentMemberId = memberId
  return data
}

/* ── 演示会话（登录页「一键体验演示」）────────────────── */
/**
 * 走演示账号登录后，向后端要一张**免 PIN 的个人视图票**。
 * 后端只对演示家庭开放（其它家庭一律 404），所以访客不需要知道演示成员的生日 PIN。
 */
export async function enterDemoSession() {
  const data = await request('/api/demo/session', { method: 'POST', body: {} })
  const ttl = Number(data && data.expires_in) || 300
  const expiresAt = Date.now() + ttl * 1000
  if (data && data.pin_token) savePinTicket(data.pin_token, expiresAt)
  if (data && data.member_id) saveCurrentMemberId(data.member_id)
  auth.pinToken = (data && data.pin_token) || ''
  auth.pinExpiresAt = expiresAt
  auth.currentMemberId = (data && data.member_id) || ''
  return data
}

/** 票据是否仍然有效（内存 + storage 过期戳）。 */
export function hasValidPin() {
  if (!auth.pinToken) return false
  if (auth.pinExpiresAt <= Date.now()) {
    auth.pinToken = ''
    auth.pinExpiresAt = 0
    dropPinTicket()
    return false
  }
  return true
}

/** 主动作人（当前选中的成员）。 */
export function currentMember() {
  if (!auth.currentMemberId) return null
  return auth.members.find((item) => item.id === auth.currentMemberId) || null
}

/** 按 id 找成员。 */
export function memberById(memberId) {
  return auth.members.find((item) => item.id === memberId) || null
}

/**
 * 能不能改这个成员的 PIN（口径与后端 pins.may_set_pin 对齐）：
 *   · 没有票 → 操作人 = 家庭账号（管理员）→ 任何人可改；
 *   · 有票   → 持票人本人可改自己；持票人是「家长」成员 → 可改任何人；
 *              持票人是别的成员 → 只能改自己。
 */
export function canSetPin(memberId) {
  const holder = auth.currentMemberId
  if (!holder) return true
  if (holder === memberId) return true
  const holderMember = memberById(holder)
  return !!(holderMember && holderMember.is_owner)
}
