/**
 * 平台相关能力（**只在 H5 分支里出现 window / document**）：
 *   · absoluteUrl：拼绝对地址（订阅链接要给系统日历 App 用）
 *   · downloadJson：H5 直接下载 JSON 导出文件
 *   · openExternal：H5 打开 webcal: 链接
 *
 * 公共业务代码只调用这几个函数，不直接碰 window / document。
 */

import { API_BASE } from './config.js'

/** 相对路径 → 绝对地址。 */
export function absoluteUrl(path) {
  let base = API_BASE || ''
  // #ifdef H5
  if (typeof location !== 'undefined' && location.origin) {
    base = location.origin
  }
  // #endif
  return base + String(path || '')
}

/**
 * 下载 JSON 文件。
 * @returns {boolean} 是否已触发下载（H5 之外返回 false，调用方改走「复制文本」）
 */
export function downloadJson(filename, text) {
  // #ifdef H5
  try {
    const blob = new Blob([text], { type: 'application/json;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    setTimeout(() => URL.revokeObjectURL(url), 2000)
    return true
  } catch (err) {
    console.warn('[platform] 下载失败', err)
    return false
  }
  // #endif
  // #ifndef H5
  return false
  // #endif
}

/** 打开外部链接（webcal: 等）。 */
export function openExternal(url) {
  // #ifdef H5
  try {
    window.location.href = String(url || '')
    return true
  } catch (err) {
    return false
  }
  // #endif
  // #ifndef H5
  return false
  // #endif
}
