/**
 * expectedStudents —— 「这节课应该谁来」的唯一口径。
 *
 * 🚨 2026-12-11 用户反馈 #2（英语口语「不同时段要设置不同人，现在两个都选了」）：
 *   班级可以按【时段】单独指定应到人（slots[].default_attendee_ids），
 *   后端解析课次时已经算进 session.default_attendee_ids，
 *   但前端打卡界面一直用班级级 session.enrolled_students（= 全班），
 *   于是「时段1 只有哥哥」这件事**存了但从没用上**，界面永远两个都显示。
 *
 * 口径：
 *   1. 时段级 default_attendee_ids 非空 → 只显示这些人；
 *   2. 为空（没单独指定）→ 退回班级级 enrolled_students（= 全班）；
 *   3. 已经打过卡的人（session.attendees）即使不在应到名单里也要显示
 *      —— 否则「已打卡 N 人次」和可见的 chips 对不上，等于把记录藏起来。
 *
 * 放在 utils/ 里是因为今天页与课次弹窗两处要用同一份逻辑（避免两处漂移）。
 */
export function expectedStudents(session) {
  if (!session) return []
  const enrolled = session.enrolled_students || []
  const expected = Array.isArray(session.default_attendee_ids)
    ? session.default_attendee_ids
    : []
  const attended = (session.attendees || []).map((entry) => entry.member_id)

  const pick = (ids) => {
    const out = []
    for (const id of ids) {
      const hit = enrolled.find((m) => m.id === id)
      if (hit && !out.some((m) => m.id === id)) out.push(hit)
    }
    return out
  }

  if (!expected.length) return enrolled.slice()

  const out = pick(expected)
  for (const id of attended) {
    if (!out.some((m) => m.id === id)) {
      const hit = enrolled.find((m) => m.id === id)
      if (hit) out.push(hit)
    }
  }
  return out
}
