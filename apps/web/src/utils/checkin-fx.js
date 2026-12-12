/**
 * 打卡鼓励语（用户反馈 #5，2026-12-12：「打卡应该是一个仪式性的操作…
 * 打卡以后也没有任何鼓励反馈，比如增加棉铃？绵绵有所反馈？撒彩带？或者多种随机特效动画？」）
 *
 * 口径：
 *   · **本地随机**，不等模型 ⇒ 点下去立刻有反馈（仪式感不能等 3 秒）
 *   · 不提具体课程/时长（那些是事实，不能编）
 *   · 短、口语、像小伙伴说话
 */
export const CHECKIN_WORDS = [
  '小棉真棒！',
  '又前进一格！',
  '打卡成功，厉害啦',
  '棉棉给你鼓掌',
  '今天也很努力呢',
  '这一格亮起来啦',
  '哇，记上了！',
  '一步一步来，加油',
  '完成！棉棉看见了',
  '今天的第一枚小印章',
  '收下这颗小星星',
  '又长大一点点',
]

/**
 * 打卡特效类型（多种随机特效）。
 * · bell   棉铃 +1（默认）
 * · star   小星星
 * · heart  小心心
 */
export const CHECKIN_FX = ['bell', 'star', 'heart']

/** 图示（emoji 只是辅助，真正的语义靠颜色/形状，不靠它）。 */
export const CHECKIN_FX_ICON = {
  bell: '🔔',
  star: '⭐',
  heart: '💛',
}

/** 随机取一个特效类型。 */
export function randomCheckinFx(rand) {
  const r = typeof rand === 'function' ? rand : Math.random
  return CHECKIN_FX[Math.floor(r() * CHECKIN_FX.length)]
}
