/**
 * 请求层：统一封装 `request(path, {method, body})`。
 *
 * 口径：
 *   · **Cookie**：H5 同源自动带（session_token）；后端优先读 Cookie。
 *   · **Bearer**：会话 token 同时放进 `Authorization`，供小程序 / 跨域场景兜底。
 *   · **X-Pin-Token**：**不全局附带**！带票 = 「操作人 = 持票人」，
 *     会把家庭管理员降级成普通成员。改自己 PIN 的那一次调用才显式传。
 *   · 错误信封：`{ok:false, code, error}` → 抛出 ApiError(message = 后端原文)。
 *   · 401（E_UNAUTHORIZED / E_NO_FAMILY）→ 清会话 + 跳登录。
 *   · 423 → 提示锁定（后端原文）；429 → 提示限流（后端原文）。
 */

import { API_BASE } from './config.js'
import { readSessionToken } from './storage.js'
import { toast } from './notify.js'
import { emitSessionExpired } from './events.js'

export class ApiError extends Error {
  constructor(statusCode, code, message, handled) {
    super(message || '请求失败，请稍后重试')
    this.name = 'ApiError'
    this.statusCode = Number(statusCode || 0)
    this.code = code || ''
    /** true = 请求层已经弹过提示，页面不要再重复弹。 */
    this.handled = !!handled
  }
}

/** 拼 URL（含 query）。 */
export function buildUrl(path, query) {
  let url = String(API_BASE || '') + String(path || '')
  if (!query) return url
  const parts = []
  Object.keys(query).forEach((key) => {
    const value = query[key]
    if (value === undefined || value === null || value === '') return
    parts.push(encodeURIComponent(key) + '=' + encodeURIComponent(String(value)))
  })
  if (!parts.length) return url
  return url + (url.indexOf('?') >= 0 ? '&' : '?') + parts.join('&')
}

function readMessage(data, status) {
  if (!data || typeof data !== 'object') return '请求失败（' + status + '）'
  if (typeof data.error === 'string' && data.error) return data.error
  if (typeof data.message === 'string' && data.message) return data.message
  if (typeof data.detail === 'string' && data.detail) return data.detail
  if (Array.isArray(data.detail) && data.detail.length) {
    const first = data.detail[0] || {}
    if (typeof first.msg === 'string' && first.msg) return first.msg
  }
  return '请求失败（' + status + '）'
}

function readCode(data, status) {
  if (data && typeof data === 'object' && typeof data.code === 'string' && data.code) {
    return data.code
  }
  return 'E_HTTP_' + status
}

/**
 * 发请求。
 * @param {string} path  例如 '/api/classes'
 * @param {object} options {method, body, query, header, pinToken}
 * @returns {Promise<object>} 后端 JSON（成功时）
 */
export function request(path, options = {}) {
  const method = String(options.method || 'GET').toUpperCase()
  const header = Object.assign({ 'Content-Type': 'application/json' }, options.header || {})
  const sessionToken = readSessionToken()
  if (sessionToken && !header.Authorization) {
    header.Authorization = 'Bearer ' + sessionToken
  }
  if (options.pinToken) {
    header['X-Pin-Token'] = options.pinToken
  }
  return new Promise((resolve, reject) => {
    uni.request({
      url: buildUrl(path, options.query),
      method: method,
      data: options.body,
      header: header,
      timeout: options.timeout || 20000,
      success: (res) => {
        const status = Number(res.statusCode || 0)
        const data = res.data
        if (status >= 200 && status < 300) {
          resolve(data || {})
          return
        }
        const code = readCode(data, status)
        const message = readMessage(data, status)
        const error = new ApiError(status, code, message)
        if (status === 401 && (code === 'E_UNAUTHORIZED' || code === 'E_NO_FAMILY')) {
          error.handled = true
          toast('登录态已过期，请重新登录')
          emitSessionExpired()
        } else if (status === 423) {
          error.handled = true
          toast(message)
        } else if (status === 429) {
          error.handled = true
          toast(message)
        }
        reject(error)
      },
      fail: () => {
        reject(new ApiError(0, 'E_NETWORK', '网络不通，请检查网络后重试'))
      },
    })
  })
}

/** GET 快捷方式。 */
export function get(path, query, options = {}) {
  return request(path, Object.assign({}, options, { method: 'GET', query: query }))
}

/** POST 快捷方式。 */
export function post(path, body, options = {}) {
  return request(path, Object.assign({}, options, { method: 'POST', body: body }))
}

/** PUT 快捷方式。 */
export function put(path, body, options = {}) {
  return request(path, Object.assign({}, options, { method: 'PUT', body: body }))
}

/** DELETE 快捷方式。 */
export function del(path, options = {}) {
  return request(path, Object.assign({}, options, { method: 'DELETE' }))
}
