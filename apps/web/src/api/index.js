/**
 * 后端接口封装：一处一函数，页面不直接拼 URL。
 *
 * ⚠️ 后端契约（docs/ARCHITECTURE.md 的端点表）：
 *   · 通用错误信封 `{ok:false, code, error}` → request.js 统一抛 ApiError。
 *   · `PUT /api/classes/{id}` 是**哨兵语义**：不传 = 保持，显式 null = 清空。
 *     本封装里 updateClass 只传要改的键，没传的键后端自动保持原值。
 */

import { buildUrl, get, post, put, del } from '../utils/request.js'
import { readSessionToken } from '../utils/storage.js'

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
// ★ 2026-12-11：草案可能要走 LLM（实测 152 上 Qwen3.5-4B 热 3.9–8.8s、冷启动更久），
//   默认 20s 会让**前端先超时**、后端还在算 → 用户看到失败但模型其实算出来了。
//   这里单独放宽到 60s；其余接口保持默认 20s 不动。
export const apiDraftIntent = (body, pinToken = '') =>
  post('/api/intent/draft', body, { timeout: 60000, pinToken })
/** §18 黄/红档确认执行：必须有 PIN 身份 + 幂等键。 */
export const apiAgentConfirm = (body, pinToken = '') =>
  post('/api/agent/confirm', body, { pinToken })
/**
 * 草案确认执行（P1 统一对话页）：action 只允许服务端 SUPPORTED_ACTIONS 里的 create_class。
 * · 不传 confirm（或 false）→ 服务端 400 E_NEEDS_CONFIRM，错误原文带 tier/preview（预览用）。
 * · confirm:true + idempotency_key → 真正执行，同 key 同内容 replay 不重复写。
 * ⚠️ 红档必须先预览再让用户点第二次；失败由调用方静默吞掉，不弹 toast。
 */
export const apiConfirmIntent = (body) => post('/api/intent/confirm', body)

/* ── 语音转写（P6-A U2）───────────────────────────────
   ⚠️ 故障静默：失败 / 未配置 / 401 一律 resolve(null)，由调用方无感处理。
   H5 同源自动带 Cookie；小程序无 Cookie，用 Bearer 会话票兜底。
   前端不放 ASR 地址/密钥，只传录音文件给自家后端。 */
export function apiTranscribeAudio(filePath) {
  return new Promise((resolve) => {
    if (!filePath) {
      resolve(null)
      return
    }
    const header = {}
    const token = readSessionToken()
    if (token) header.Authorization = 'Bearer ' + token

    // ★ §14A：H5 用 MediaRecorder 回退录音，产出 blob: URL；
    //   uni.uploadFile 在 H5 不吃 blob: 路径 ⇒ 改走 fetch + FormData（同源 Cookie）。
    //   原生（App/小程序）仍走下面的 uni.uploadFile，行为不变。
    if (String(filePath).indexOf('blob:') === 0) {
      if (typeof fetch !== 'function' || typeof FormData === 'undefined') {
        resolve(null)
        return
      }
      fetch(filePath).then((r) => r.blob()).then((blob) => {
        const form = new FormData()
        form.append('file', blob, 'audio.webm')
        return fetch(buildUrl('/api/intent/transcribe'), {
          method: 'POST',
          body: form,
          headers: header,
          credentials: 'same-origin',
        })
      }).then((r) => {
        if (!r.ok) throw new Error('transcribe status ' + r.status)
        return r.json()
      }).then((data) => {
        // degraded=true 或空文本：静默，不写入输入框（与原生分支同口径）
        if (!data || data.degraded) {
          resolve(null)
          return
        }
        const text = typeof data.text === 'string' ? data.text.trim() : ''
        resolve(text ? { text: text } : null)
      }).catch(() => resolve(null))
      return
    }

    uni.uploadFile({
      url: buildUrl('/api/intent/transcribe'),
      filePath: filePath,
      name: 'file',
      header: header,
      timeout: 12000,
      success: (res) => {
        const status = Number(res.statusCode || 0)
        if (status < 200 || status >= 300) {
          resolve(null)
          return
        }
        let data = res.data
        if (typeof data === 'string') {
          try {
            data = JSON.parse(data)
          } catch (err) {
            resolve(null)
            return
          }
        }
        // degraded=true 或空文本：静默，不写入输入框
        if (!data || typeof data !== 'object' || data.degraded) {
          resolve(null)
          return
        }
        const text = typeof data.text === 'string' ? data.text.trim() : ''
        resolve(text ? { text: text } : null)
      },
      fail: () => resolve(null),
    })
  })
}
export const apiUpdateClass = (classId, body) => put('/api/classes/' + classId, body)
export const apiArchiveClass = (classId) => del('/api/classes/' + classId)
/** 取消归档（恢复班级为 active，软删的反操作）。 */
export const apiRestoreClass = (classId) => post('/api/classes/' + classId + '/restore', {})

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

/* ── AI 宠物养成（P2）─────────────────────────────────
   ⚠️ 故障静默由调用方 catch 保证：三个接口失败都不弹错、不转圈、不打断对话。 */
/** 首屏一次拿全：阶段 / 棉铃 / 情绪 / 可喂 / 互动天数。 */
export const apiGetPetState = (query) => get('/api/pet/state', query || {})
/** 一次互动：pet / feed（也用于 open_chat / confirm / checkin 上报）。S4 起可带 pet_id 作用到宝宝。 */
export const apiPetAction = (body) => post('/api/pet/action', body)
/** ★ S4 生宝宝：主角 ≥ 棉花糖 + 30 铃；不满足后端 400 带错误码。 */
export const apiPetBirth = (body) => post('/api/pet/birth', body)
/** ★ 2026-12-12：棉棉随机招呼语（打招呼/轻提醒/引导点开对话，LLM 批量生成+服务端缓存）。
 *  ★ S2-3：传 kind 时走反馈语通道（pet/feed/evolve/weak/rebirth/daily），
 *  返回 {ok,data:{text,personality}}；不传仍是旧通道 {ok,text,stale,pool}。 */
export const apiPetSay = (kind) => get('/api/pet/say', kind ? { kind } : {}, { timeout: 10000 })
/** 互动流水（养成面板暂不展开，接口先接通）。 */
export const apiListPetEvents = (query) => get('/api/pet/events', query)

/* ── 棉铃商店（S3）────────────────────────────────────
   ⚠️ 商店只出不进：buy 只扣铃；错误信封 {ok:false,code,error} 由 request.js 抛
   ApiError，调用方 catch 后把 error 原文（如「还差 N 铃」）写进面板提示。 */
/** 本周上架商品（含 owned / equipped 标记）。 */
export const apiGetPetShop = () => get('/api/pet/shop')
/** 买一件：同件只能买一次；余额不足 400 E_NOT_ENOUGH_SHELLS。 */
export const apiPetShopBuy = (body) => post('/api/pet/shop/buy', body)
/** 穿上一件已拥有的装饰（同槽位替换）。 */
export const apiPetShopEquip = (body) => post('/api/pet/shop/equip', body)
/** 脱下：只删穿戴记录，owned 与铃不动。 */
export const apiPetShopUnequip = (body) => post('/api/pet/shop/unequip', body)
/** 已购清单。 */
export const apiListPetShopOwned = () => get('/api/pet/shop/owned')

/* ── AI 活动流（P2）──────────────────────────────────
   ⚠️ 故障静默由调用方 catch 保证：失败不弹错、不转圈、不渲染原始字段。 */
/** 本家庭最近的 AI 操作审计；8s 超时，超时即由调用方显示为空态。 */
export const apiListIntentAudit = (query) => get('/api/intent/audit', query, { timeout: 8000 })
