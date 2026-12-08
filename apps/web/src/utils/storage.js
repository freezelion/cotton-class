/**
 * 存储封装：统一走 uni.storage（H5 = localStorage）。
 *
 * 只存「会话类」数据：登录 token、个人视图票（含过期戳）、当前操作人。
 * 业务数据一律走接口现取，不落存储。
 */

import { STORAGE_KEYS, STORAGE_PREFIX } from './config.js'

export function setItem(key, value) {
  try {
    uni.setStorageSync(STORAGE_PREFIX + key, value)
  } catch (err) {
    console.warn('[storage] 写入失败', key, err)
  }
}

export function getItem(key, fallback = null) {
  try {
    const value = uni.getStorageSync(STORAGE_PREFIX + key)
    if (value === '' || value === undefined || value === null) return fallback
    return value
  } catch (err) {
    console.warn('[storage] 读取失败', key, err)
    return fallback
  }
}

export function removeItem(key) {
  try {
    uni.removeStorageSync(STORAGE_PREFIX + key)
  } catch (err) {
    console.warn('[storage] 删除失败', key, err)
  }
}

/* ── 会话相关快捷读写 ───────────────────────────────── */
export const saveSessionToken = (token) => setItem(STORAGE_KEYS.sessionToken, token)
export const readSessionToken = () => getItem(STORAGE_KEYS.sessionToken, '')
export const dropSessionToken = () => removeItem(STORAGE_KEYS.sessionToken)

export const savePinTicket = (token, expiresAt) => {
  setItem(STORAGE_KEYS.pinToken, token)
  setItem(STORAGE_KEYS.pinExpiresAt, expiresAt)
}
export const readPinTicket = () => ({
  token: getItem(STORAGE_KEYS.pinToken, ''),
  expiresAt: Number(getItem(STORAGE_KEYS.pinExpiresAt, 0)) || 0,
})
export const dropPinTicket = () => {
  removeItem(STORAGE_KEYS.pinToken)
  removeItem(STORAGE_KEYS.pinExpiresAt)
  removeItem(STORAGE_KEYS.currentMemberId)
}

export const saveCurrentMemberId = (id) => setItem(STORAGE_KEYS.currentMemberId, id)
export const readCurrentMemberId = () => getItem(STORAGE_KEYS.currentMemberId, '')
