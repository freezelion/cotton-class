/**
 * 日历课条的「打卡状态」判定（2026-12-13）。
 *
 * 为什么：统计条写着「3 节没打卡」，但日历格子里看不出**是哪三节**没打卡
 *   （vision 复核：这是当前最硬的产品伤 —— 数字和格子对不上）。
 * ⇒ 每节课算一个状态，课条上用**形状 + 颜色双编码**标出来（不靠文字说明）：
 *   · all     全都打了
 *   · none    一个都没打
 *   · partial 打了一部分
 *   · future  还没到那天（未来课不该显示"没打卡"）
 *
 * 口径复用 utils/attendees.js 的 expectedStudents（时段级优先）与
 * session.attendees（实际打卡记录），和今天页/课次弹窗保持一致。
 */

/**
 * 一节课的打卡状态。
 * @returns {{state:'all'|'partial'|'none'|'future', attended:number, expected:number}}
 */
export function checkinState(session, todayText) {
  const empty = { state: 'future', attended: 0, expected: 0 }
  if (!session) return empty
  const expected = (session.expected_students || session.enrolled_students || [])
  const attendedIds = (session.attendees || [])
    .map((a) => a && a.member_id)
    .filter(Boolean)
  // 今天口径：只比较到今天；更早的课没人打卡算「没打卡」
  const planDate = String(session.plan_date || '')
  if (todayText && planDate && planDate > todayText) {
    return { state: 'future', attended: attendedIds.length, expected: expected.length }
  }
  const expectedIds = expected.map((m) => m && m.id).filter(Boolean)
  const attended = expectedIds.filter((id) => attendedIds.indexOf(id) >= 0).length
  const total = expectedIds.length
  if (!total) return { state: 'all', attended: 0, expected: 0 }
  if (attended >= total) return { state: 'all', attended, expected: total }
  if (attended > 0) return { state: 'partial', attended, expected: total }
  return { state: 'none', attended: 0, expected: total }
}

/** 状态 → 课条上的角标文案（2 字以内，格子窄）。 */
export function checkinBadge(state) {
  if (state === 'none') return '未'
  if (state === 'partial') return '半'
  return ''
}
