/**
 * 全局配置：应用名、API 基址、存储键前缀。
 *
 * · H5：默认同源（开发时由 vite proxy 把 /api、/ical 转发到后端），
 *   所以 API_BASE 为空串即可；Cookie（session_token）随同源请求自动带上。
 * · mp-weixin：没有 Cookie，必须用绝对地址 + Bearer。
 *   通过构建期环境变量 `VITE_API_BASE` 注入（本地 .env.local，已被 git 忽略）。
 */

export const APP_NAME = '棉花-辅导班管理'

/** API 基址：H5 留空走同源；小程序填绝对地址。 */
export const API_BASE = (import.meta.env && import.meta.env.VITE_API_BASE) || ''

/** 存储键统一前缀（换 key 前缀 = 换会话空间）。 */
export const STORAGE_PREFIX = 'cotton_class_'

/** 存储键清单（集中管理，避免各处硬编码字符串漂移）。 */
export const STORAGE_KEYS = {
  sessionToken: 'session_token',
  pinToken: 'pin_token',
  pinExpiresAt: 'pin_expires_at',
  currentMemberId: 'current_member_id',
}
