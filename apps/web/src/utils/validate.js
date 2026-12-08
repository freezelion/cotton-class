/**
 * 前端校验：**口径与后端一致**（后端 server/auth.py 的 PHONE_RE / MIN_PASSWORD_LENGTH）。
 *
 * ⚠️ 前端校验只为「少点几下」，真正的把关在后端；错误文案一律原样展示后端返回的 error。
 */

/** 手机号：1 开头、第二位 3-9、共 11 位（与后端 `^1[3-9]\d{9}$` 完全一致）。 */
export const PHONE_RE = /^1[3-9]\d{9}$/

/** 密码最短长度（与后端一致）。 */
export const MIN_PASSWORD_LENGTH = 6

/** PIN 位数上限（界面输入封顶；后端允许 4~8 位，默认生日 PIN 为 4 或 6 位）。 */
export const PIN_MAX_LENGTH = 6

/** PIN 最短长度（与后端 `^\d{4,8}$` 对齐）。 */
export const PIN_MIN_LENGTH = 4

export function isPhone(value) {
  return PHONE_RE.test(String(value == null ? '' : value).trim())
}

export function isPassword(value) {
  return String(value == null ? '' : value).length >= MIN_PASSWORD_LENGTH
}

export function isPinFormat(value) {
  const text = String(value == null ? '' : value)
  return new RegExp('^\\d{' + PIN_MIN_LENGTH + ',' + PIN_MAX_LENGTH + '}$').test(text)
}

/** 手机号脱敏（只给自家看，展示时用）。 */
export function maskPhone(value) {
  const text = String(value == null ? '' : value).trim()
  if (text.length < 7) return text
  return text.slice(0, 3) + '****' + text.slice(-4)
}
