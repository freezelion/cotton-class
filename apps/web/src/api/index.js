/**
 * 后端接口封装：一处一函数，页面不直接拼 URL。
 *
 * ⚠️ 后端契约（docs/ARCHITECTURE.md 的端点表）：
 *   · 通用错误信封 `{ok:false, code, error}` → request.js 统一抛 ApiError。
 *   · `PUT /api/classes/{id}` 是**哨兵语义**：不传 = 保持，显式 null = 清空。
 *     本封装里 updateClass 只传要改的键，没传的键后端自动保持原值。
 */

import { get, post, put, del } from '../utils/request.js'

/* ── 账号 ─────────────────────────────────────────── */
export const apiRegister = (body) => post('/api/register', body)
export const apiLogin = (body) => post('/api/login', body)
export const apiLogout = () => post('/api/logout', {})
export const apiMe = () => get('/api/me')

/* ── PIN ──────────────────────────────────────────── */
export const apiVerifyPin = (body) => post('/api/pin/verify', body)
export const apiSetPin = (memberId, body, pinToken) =>
  put('/api/pins/' + encodeURIComponent(memberId) + '/set', body, { pinToken: pinToken })
export const apiPinStatus = (memberId) => get('/api/pins/' + encodeURIComponent(memberId) + '/status')

/* ── 班级 ─────────────────────────────────────────── */
export const apiListClasses = (query) => get('/api/classes', query)
export const apiGetClass = (classId) => get('/api/classes/' + classId)
export const apiCreateClass = (body) => post('/api/classes', body)
/** 意图草案：只读，后端不写库；唯一写路径仍是 apiCreateClass（用户点「完成，建课」）。 */
export const apiDraftIntent = (body) => post('/api/intent/draft', body)
export const apiUpdateClass = (classId, body) => put('/api/classes/' + classId, body)
export const apiArchiveClass = (classId) => del('/api/classes/' + classId)

/* ── 课次 / 打卡 ──────────────────────────────────── */
export const apiListSessions = (query) => get('/api/sessions', query)
export const apiCreateSession = (body) => post('/api/sessions', body)
export const apiUpdateSession = (sessionId, body) => put('/api/sessions/' + sessionId, body)
export const apiDeleteSession = (sessionId) => del('/api/sessions/' + sessionId)
export const apiAddAttendee = (sessionId, memberId, body) =>
  post('/api/sessions/' + sessionId + '/attendees/' + encodeURIComponent(memberId), body || {})
export const apiRemoveAttendee = (sessionId, memberId) =>
  del('/api/sessions/' + sessionId + '/attendees/' + encodeURIComponent(memberId))
export const apiSetAttendees = (sessionId, memberIds) =>
  put('/api/sessions/' + sessionId + '/attendees', { member_ids: memberIds })
export const apiDefaultAttendees = (sessionId) => get('/api/sessions/' + sessionId + '/attendees/default')

/* ── 缴费 ─────────────────────────────────────────── */
export const apiListClassPayments = (classId) => get('/api/classes/' + classId + '/payments')
export const apiAddClassPayment = (classId, body) => post('/api/classes/' + classId + '/payments', body)
export const apiListPayments = (query) => get('/api/payments', query)

/* ── 设置 ─────────────────────────────────────────── */
export const apiGetSettings = () => get('/api/settings')
export const apiSetSettings = (body) => post('/api/settings', body)

/* ── 订阅日历 ─────────────────────────────────────── */
export const apiListSubscriptions = () => get('/api/ical/subscriptions')
export const apiCreateSubscription = (body) => post('/api/ical/subscriptions', body || {})
export const apiRevokeSubscription = (token) => del('/api/ical/subscriptions/' + encodeURIComponent(token))

/* ── 成员余额 ─────────────────────────────────────── */
export const apiMemberBalance = (memberId) => get('/api/members/' + encodeURIComponent(memberId) + '/balance')

/* ── AI 建议（P3）────────────────────────────────────
   ⚠️ 故障静默由调用方 catch 保证：这三个接口失败都不弹错、不打断页面。 */
/** 只读建议列表；8s 超时，超时即不渲染建议区。 */
export const apiListSuggestions = (query) => get('/api/suggestions', query, { timeout: 8000 })
/** 真正渲染出来才计频控（fire-and-forget）。 */
export const apiMarkSuggestionShown = (body) => post('/api/suggestions/shown', body)
/** 用户反应：adopted / dismissed。 */
export const apiRespondSuggestion = (body) => post('/api/suggestions/respond', body)

/* ── AI 活动流（P2）──────────────────────────────────
   ⚠️ 故障静默由调用方 catch 保证：失败不弹错、不转圈、不渲染原始字段。 */
/** 本家庭最近的 AI 操作审计；8s 超时，超时即由调用方显示为空态。 */
export const apiListIntentAudit = (query) => get('/api/intent/audit', query, { timeout: 8000 })
