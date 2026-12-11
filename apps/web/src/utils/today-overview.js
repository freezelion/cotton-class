/**
 * 四个 tab 页共用的「今日总览」数据源。
 *
 * 设计约束（任务书 §2.6）：
 *   · 课次数 / 未打卡数只认 apiListSessions({from:今天,to:今天}) 的返回，
 *     判定口径直接复用 ai-chat-logic.js 的 isPendingSession（与今天页 remainingCount 同源）；
 *   · 今天页已经有 this.sessions，直接喂进来，不再多打一次 GET；
 *   · 取不到数据 → sessions=null → 总览条显示「—」，绝不猜数字。
 */

import { reactive } from 'vue'
import { apiListSessions } from '../api/index.js'
import { todayText } from './date.js'
import { isPendingSession } from './ai-chat-logic.js'

export const todayOverview = reactive({
  sessions: null,
  loading: false,
})

/** provided = 今天页已有的 sessions（复用，不多请求）；否则自己拉一次今天。 */
export async function refreshTodayOverview(provided) {
  if (Array.isArray(provided)) {
    todayOverview.sessions = provided
    return
  }
  todayOverview.loading = true
  try {
    const res = await apiListSessions({ from: todayText(), to: todayText() })
    todayOverview.sessions = (res && res.sessions) || []
  } catch (err) {
    // 故障不可见：接口失败 → 总览条显示「—」，不弹错、不打断页面
    todayOverview.sessions = null
  } finally {
    todayOverview.loading = false
  }
}

/** 第一个未打卡课次（总览条「未打卡」那一项点进来时定位用）。 */
export function firstPendingSession(list) {
  const sessions = Array.isArray(list) ? list : todayOverview.sessions
  if (!Array.isArray(sessions)) return null
  return sessions.find(isPendingSession) || null
}
