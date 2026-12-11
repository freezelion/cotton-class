/**
 * 统一 AI 对话页纯逻辑（无 uni / 无网络 / 无 DOM，node --test 可直接跑）。
 *
 * 集中放三件容易漂移的判定：
 *   1. 红档二次确认：与 server/agent_guard.py 的 tier_of 同口径（前端只做**提示**，
 *      真正的 tier 以 /api/intent/confirm 预览回显为准）；
 *   2. 幂等键稳定：同一张草案卡重试必须复用同一个 key；
 *   3. 失败不丢输入：失败时输入框内容原样保留。
 *
 * ⚠️ action 名不自己编：服务端 SUPPORTED_ACTIONS 只支持 create_class，
 *    本模块只暴露这一个执行动作；其余名字一律按红档 fail-closed 处理。
 */

import { WEEKDAY_SHORT } from './date.js'

/** 服务端唯一已实现的执行动作（server/intent_routes.py:39 SUPPORTED_ACTIONS）。 */
export const CREATE_ACTION = 'create_class'

/** 绿档/黄档动作名（只用于识别“非 red”，绝不作为本页可发送的 action）。 */
const TIER_YELLOW_NAMES = new Set([
  'draft_class', 'draft', 'create_class', 'create_session', 'add_session',
  'update_class', 'edit_class', '补录课次', '创课', '改课',
])
const TIER_GREEN_NAMES = new Set([
  'mark_attendance', 'record_attendance', 'attendance', '标记出勤',
])

/** 与 agent_guard.tier_of 同口径；未知动作 fail-closed 为红。 */
export function tierOfAction(action, affected = 1) {
  const name = String(action || '').trim().toLowerCase()
  const count = Number.isFinite(Number(affected)) ? Number(affected) : 1
  let tier
  if (TIER_GREEN_NAMES.has(name)) tier = 'green'
  else if (TIER_YELLOW_NAMES.has(name)) tier = 'yellow'
  else tier = 'red'
  if (count >= 5) return 'red'
  if (count >= 3 && tier === 'green') return 'yellow'
  return tier
}

/** 红档且还没警告过 → 需要用户再点一次才真执行。 */
export function needsSecondConfirm(tier, warned) {
  return tier === 'red' && !warned
}

/**
 * 同一张卡复用同一个 key；卡上没有才生成（Date.now() + 随机串）。
 * now / random 可注入，便于纯函数测试；生产调用不传，走真实时间 + Math.random。
 */
export function ensureIdempotencyKey(card, now, random) {
  if (!card || typeof card !== 'object') return ''
  if (typeof card.idempotencyKey === 'string' && card.idempotencyKey) return card.idempotencyKey
  const at = Number.isFinite(Number(now)) ? Number(now) : Date.now()
  const salt = typeof random === 'string' && random
    ? random
    : Math.random().toString(36).slice(2, 10)
  card.idempotencyKey = String(at) + '-' + salt
  return card.idempotencyKey
}

/** 草案是否退化（服务端 degraded_draft：source=degraded / degraded=true / 空对象）。 */
export function isDegradedDraft(draft) {
  if (!draft || typeof draft !== 'object') return true
  // ★ §15 LLM 优先：action=reply 是**合法的模型回答**（不是故障）⇒ 不算 degraded
  if (String(draft.action || '') === 'reply') return false
  if (draft.degraded === true) return true
  if (String(draft.source || '') === 'degraded') return true
  return !String(draft.name || '').trim() && !(Array.isArray(draft.slots) && draft.slots.length)
}

/**
 * ★ §15：模型回话（action=reply）⇒ 前端直接显示它的话，**不出草案卡**。
 * 返回要显示的文本；不是回话则返回空串。
 */
export function replyText(draft) {
  if (!draft || typeof draft !== 'object') return ''
  if (String(draft.action || '') !== 'reply') return ''
  return String(draft.reply || '').trim()
}

/**
 * 失败回填：用户没再输入 → 回填原文；已经补过字 → 保留新内容。
 * 这样转写/草稿失败时输入框永远不空。
 */
export function restoreInputOnFailure(current, original) {
  const cur = typeof current === 'string' ? current : ''
  return cur.trim() ? cur : (typeof original === 'string' ? original : '')
}

/** 与今天页 remainingCount 完全同一口径：任一有值即算已打卡。 */
export function isPendingSession(session) {
  if (!session || typeof session !== 'object') return false
  const attended = Number(session.attended_count) > 0
  return !attended && !(Array.isArray(session.attendees) && session.attendees.length > 0)
}

/** 总览条：取不到今日课次就显示破折号，不猜；建议条数按 kind 去重由调用方给。 */
export function overviewCounts(sessions, suggestions) {
  const list = Array.isArray(sessions) ? sessions : null
  const confirmationCount = Array.isArray(suggestions)
    ? suggestions.length
    : (Number.isFinite(Number(suggestions)) ? Math.max(0, Number(suggestions)) : 0)
  if (!list) return { total: '—', pending: '—', confirmations: confirmationCount }
  return {
    total: list.length,
    pending: list.filter(isPendingSession).length,
    confirmations: confirmationCount,
  }
}

/** 预览请求必然被服务端以 E_NEEDS_CONFIRM 拒绝；从错误原文里读权威 tier。 */
export function parseTierFromError(err) {
  if (!err || err.code !== 'E_NEEDS_CONFIRM') return ''
  const matched = /tier\s*=\s*(green|yellow|red)\b/i.exec(String(err.message || ''))
  return matched ? matched[1].toLowerCase() : ''
}

/** AI 复述句：带名字/时间/时长/节数等可核对数字；degraded 不编造。 */
export function draftSummary(draft) {
  if (isDegradedDraft(draft)) return '我没看懂，能再说清楚一点吗'
  const name = String(draft.name || '这门课').trim()
  const slots = Array.isArray(draft.slots) ? draft.slots : []
  const first = slots[0] || {}
  const days = Array.isArray(first.days) && first.days.length
    ? first.days.map((d) => '周' + (WEEKDAY_SHORT[Number(d)] || '?')).join('、')
    : ''
  const time = String(first.time || '').slice(0, 5)
  const duration = Number(first.duration || 0)
  const total = Number(draft.total_sessions || 0)
  const people = Array.isArray(draft.enrolledIds) ? draft.enrolledIds.length : 0
  const parts = [name]
  if (days) parts.push(days)
  if (time) parts.push(time)
  if (duration > 0) parts.push(duration + ' 分钟')
  if (total > 0) parts.push(total + ' 节')
  if (people > 0) parts.push(people + ' 人')
  return parts.join(' · ')
}

/**
 * ★ 2026-12-11 抽成纯函数（用户规矩：改完补 test case）。
 * 背景：规则层/模型层给的草案常常没有成员，后端 confirm 必然返回 E_NO_MEMBER；
 * 原来的 catch 是静默的 ⇒ 用户点「就这样」**界面毫无反应**（典型"点了没反应"bug）。
 * ⇒ 判据与文案放这里，组件只负责显示。
 */

/** 草案是否缺成员（缺了就一定存不进去）。 */
export function needsMember(card) {
  const draft = card && card.draft ? card.draft : {}
  const ids = Array.isArray(draft.enrolledIds) ? draft.enrolledIds : []
  return ids.filter((x) => String(x || '').trim()).length === 0
}

/** 缺成员时对用户说的话：必须给出**可执行的下一步**（带上孩子名字重说）。 */
export const MEMBER_HINT = '还没选孩子 —— 在下面重新说一句、带上孩子名字，例如「小棉的钢琴课每周六上午十点」'

/**
 * 点「改一下」回填输入框的可再说句子。
 * 不能用 draftSummary 的「· 」分隔串（那是给人看的，规则层再解析会丢信息），
 * 这里拼成**自然语言顺序**：谁 + 课名 + 星期 + 时间 + 时长。
 */
export function editFillText(card) {
  const draft = card && card.draft ? card.draft : {}
  const slot = (Array.isArray(draft.slots) && draft.slots[0]) ? draft.slots[0] : {}
  const days = Array.isArray(slot.days) && slot.days.length
    ? '每周' + slot.days.map((d) => (WEEKDAY_SHORT[Number(d)] || '')).join('、')
    : ''
  const time = String(slot.time || '').slice(0, 5)
  const dur = Number(slot.duration || 0)
  const people = Array.isArray(draft.enrolledIds) ? draft.enrolledIds.filter(Boolean).length : 0
  const parts = [String(draft.name || '').trim()]
  if (people > 0) parts.push(people + ' 人上')
  if (days) parts.push(days)
  if (time) parts.push(time)
  if (dur > 0) parts.push(dur + ' 分钟')
  return parts.filter(Boolean).join(' ')
}

/**
 * ★ 2026-12-11 成员 chip 直选（省掉"重新说一句、带上孩子名字"那一步）。
 *   草案卡上直接点家庭成员来选上课对象；判据是纯函数（可单测）。
 */

/** 可选的成员（排除家长：家长不是上课对象）。 */
export function selectableMembers(members) {
  const list = Array.isArray(members) ? members : []
  return list.filter((m) => m && String(m.id || '').trim() && String(m.role || '') !== 'parent')
}

/** chip 的选中状态：已在 enrolledIds 里就是选中。 */
export function memberSelected(card, memberId) {
  const draft = card && card.draft ? card.draft : {}
  const ids = Array.isArray(draft.enrolledIds) ? draft.enrolledIds : []
  const id = String(memberId || '').trim()
  return !!id && ids.indexOf(id) >= 0
}

/** 点 chip：切入选中集合（返回新的 enrolledIds 数组，不改原对象）。 */
export function toggleMember(enrolledIds, memberId) {
  const ids = Array.isArray(enrolledIds) ? enrolledIds.filter((x) => String(x || '').trim()) : []
  const id = String(memberId || '').trim()
  if (!id) return ids
  const at = ids.indexOf(id)
  if (at >= 0) return ids.filter((x) => x !== id)
  return ids.concat([id])
}

/** chip 文案：已选 N 人 / 选谁上这门课（按选中数给不同提示）。 */
export function memberHintText(selectedCount) {
  const n = Number(selectedCount || 0)
  if (n <= 0) return '选谁上这门课'
  return '已选 ' + n + ' 人'
}

/**
 * ★ 2026-12-11 AI 界面「棉棉在 title 条上左右活动」（用户原话，两轮）：
 *   ①「整个 Title 界面都是他的空间，它可以偶尔飘来飘去/走来走去移动。不用一直在固定区域，
 *      也不要一直一个动画。」
 *   ②「AI界面的顶部title的背景就应该是背景图，它在那一条左右运动-跑跳走，或者飘来飘去
 *      （不用上下）」「现在是带着背景移动，很不合理」
 * ⇒ 修正后的口径：
 *   · **title 条本身铺满背景图（静止）** —— 背景不跟着角色跑
 *   · **角色单独在条上左右移动**（x 变，y 固定）—— 不做上下漫游
 *   · 动作轮换（跑 / 跳 / 走 / 飘）⇒ 不是一直一个动画
 *   · 间隔随机 ⇒ 有"偶尔"的感觉
 * 纯函数：便于单测，也便于以后换成服务端下发。
 */

/** 角色在 title 条上的落点：**只给 x（横向）**，纵向固定（不上下移动）。 */
export function roamSpot(rand) {
  const r = typeof rand === 'function' ? rand : Math.random
  // 左右各留 4% 边距（角色 60px 宽，贴边会被裁）
  const x = 4 + r() * 82
  return { x: Math.round(x) }
}

/** 轮换动作（不重复上一个）：跑 / 跳 / 走 / 飘。 */
export function roamAction(prev) {
  const pool = ['run', 'jump', 'walk', 'float']
  const rest = pool.filter((a) => a !== prev)
  const i = Math.floor(Math.random() * rest.length)
  return rest[i]
}

/**
 * 行程时长（毫秒）：**按距离给** —— 走得远就久一点，看起来是"走过去的"。
 * 定值过渡 + 前猛后缓的 ease 曲线是"瞬移感"的根源（近距离像闪现、远距离像滑）。
 */
export function travelMs(prevX, nextX) {
  const d = Math.abs((nextX || 0) - (prevX || 0))
  return Math.round(Math.min(2600, Math.max(900, 760 + d * 34)))
}

/** 途中演什么：**远 = 跑，近 = 走**（动作要匹配移动，不然像贴图滑过去）。 */
export function moveAction(prevX, nextX) {
  return Math.abs((nextX || 0) - (prevX || 0)) >= 22 ? 'run' : 'walk'
}

/** 到位后演什么：飘 / 发呆 / 跳（站着歇会儿，不重复上一个）。 */
export function restAction(prev) {
  const pool = ['float', 'idle', 'jump']
  const rest = pool.filter((a) => a !== prev)
  return rest[Math.floor(Math.random() * rest.length)]
}

/** 朝向：向左走就把形象水平翻过来（否则像横着滑）。 */
export function facingOf(prevX, nextX) {
  return (nextX || 0) < (prevX || 0) ? 'left' : 'right'
}

/**
 * §14B：图片先 OCR 后要给用户的可见说明（**单一真相**，组件不做字符串拼接）。
 * · create_class：只念原文，后面再跟草案卡
 * · read_text：念原文 + 明确说"没建课"，把文字留在输入框供用户改
 * · unreadable：照片上没读到文字
 */
export function ocrNotice(draft) {
  if (!draft || typeof draft !== 'object') return ''
  const intent = String(draft.intent || '')
  const text = String(draft.ocrText || '').trim()
  if (intent === 'unreadable') return '照片上没读到可辨认的文字，我没有建课。'
  if (!text) return ''
  const head = '我先读一下照片上的文字：\n' + text
  if (intent === 'read_text') {
    const why = String(draft.reason || '').trim() || '这看起来不是课表'
    return head + '\n' + why + '，我没有建课。'
  }
  return head
}

/**
 * ★ 2026-12-12：打字没解析出课程时，**不能说「我没听清」**（那是 ASR 的说法，
 * 用户会以为是自己没说完）。这里按输入通道给不同的说法。
 */
export function degradedReply(channel) {
  if (channel === 'voice') return '我没听清，再说一次？'
  return '我没在这句话里找到课程信息。可以说：钢琴课每周六上午十点，90分钟。'
}

/** 下一次动作的间隔：3.2–9 秒（随机 ⇒ "偶尔"的感觉）。 */
export function roamDelay(rand) {
  const r = typeof rand === 'function' ? rand : Math.random
  return Math.round(3200 + r() * 5800)
}
