/**
 * 养成面板纯映射：阶段 / 情绪 → 文案与图片，以及「不可喂」的说明。
 *
 * 无 uni / 无 Vue / 无网络：可以直接用 node --test 跑（tools/pet-care.test.mjs）。
 * 图片复用 P0 已有的四张棉棉素材，零新素材；情绪到图片是多对一（饿与困都用 sleep）。
 */

export const STAGE_LABEL = {
  sprout: '棉苗',
  puff: '棉朵',
  ball: '棉球',
}

export const MOOD_LABEL = {
  smile: '开心',
  happy: '开心',
  wink: '眨眼',
  sleepy: '困了',
  hungry: '饿了',
  celebrate: '开心',
}

const IMAGE_BASE = '/static/cotton/cotton_mascot_'
const MOOD_IMAGE = {
  smile: IMAGE_BASE + 'smile.webp',
  happy: IMAGE_BASE + 'smile.webp',
  wink: IMAGE_BASE + 'wink.webp',
  sleepy: IMAGE_BASE + 'sleep.webp',
  hungry: IMAGE_BASE + 'sleep.webp',       // 饿 = 蔫，复用 sleep
  celebrate: IMAGE_BASE + 'celebrate.webp',
}

export function stageLabel(stage) {
  return STAGE_LABEL[String(stage || '')] || STAGE_LABEL.sprout
}

export function moodLabel(mood) {
  return MOOD_LABEL[String(mood || '')] || MOOD_LABEL.smile
}

export function moodImage(mood) {
  return MOOD_IMAGE[String(mood || '')] || MOOD_IMAGE.smile
}

/**
 * 按钮置灰时的说明（任务书 §2.3：不许点了没反应）。
 * 后端 state 不暴露「今日已喂次数」，用 shells >= 5 区分两种原因：
 *   · 铃不够 → 还差 N 铃；
 *   · 铃够但 can_feed=false → 今日已喂满 2 次。
 * can_feed 为真或入参缺失时返回空串（有空串即不显示说明）。
 */
export function feedHint(data) {
  const state = data && typeof data === 'object' ? data : {}
  const shells = Math.max(0, Number(state.shells) || 0)
  if (state.can_feed === true) return ''
  if (shells < 5) return '还差 ' + (5 - shells) + ' 铃才能喂'
  return '今天已经喂过 2 次，明天再来'
}
