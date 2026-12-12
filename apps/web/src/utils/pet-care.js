/**
 * 养成面板纯映射：阶段 / 情绪 → 文案与图片，以及「不可喂」的说明。
 *
 * 无 uni / 无 Vue / 无网络：可以直接用 node --test 跑（tools/pet-care.test.mjs）。
 * 图片复用 P0 已有的四张棉棉素材，零新素材；情绪到图片是多对一（饿与困都用 sleep）。
 * S1 起新增 stageImage（阶段图 + 回落）与 stageProgressText（进度条文案）。
 */
import { hasStageImage } from '../constants/pet-assets.js'

export const STAGE_LABEL = {
  sprout: '棉苗',
  puff: '棉朵',
  ball: '棉球',
  cloud: '棉云',
  fluff: '棉絮',
  candy: '棉花糖',
  royal: '棉绒王',
}

export const MOOD_LABEL = {
  smile: '开心',
  happy: '开心',
  wink: '眨眼',
  sleepy: '困了',
  sleep: '睡着了',
  hungry: '饿了',
  celebrate: '开心',
  cheer: '加油',
  sad: '委屈',
  surprise: '惊讶',
  curious: '疑惑',
  angry: '生气',
}

/**
 * ★ 2026-12-11 分层改造（用户原话「把形象和背景分开」）：
 *   · PET_BG   = 背景层（独立一张，慢速漂移）
 *   · MOOD_IMAGE = 形象层（千问 Image 2.1 生成、绿幕抠透明、统一落位）
 * 这里是**全站唯一**的 mood→形象 映射；pet-mascot.vue 与 ai-chat.vue 都从这里取，
 * 不再各自维护一份（旧 cotton_mascot_*.webp 是「角色+场景焊死」的合并图，已不用）。
 */
export const PET_BG = '/static/cotton/pet_bg.webp'
/** AI 界面 title 条专用宽幅背景（1024×256 / 4:1）—— 方图裁长条会放大到虚。 */
export const PET_BG_BANNER = '/static/cotton/pet_bg_banner.webp'
const CHAR_BASE = '/static/cotton/pet_char_'
export const MOOD_IMAGE = {
  smile: CHAR_BASE + 'happy.webp',
  happy: CHAR_BASE + 'happy.webp',
  wink: CHAR_BASE + 'wink.webp',
  sleep: CHAR_BASE + 'sleep_zzz.webp',
  sleepy: CHAR_BASE + 'sleep_zzz.webp',
  hungry: CHAR_BASE + 'sad.webp',          // 饿 = 蔫/委屈
  sad: CHAR_BASE + 'sad.webp',
  celebrate: CHAR_BASE + 'cheer_fist.webp',
  cheer: CHAR_BASE + 'cheer_fist.webp',
  surprise: CHAR_BASE + 'surprise.webp',
  curious: CHAR_BASE + 'curious.webp',
  angry: CHAR_BASE + 'angry.webp',
}

export function stageLabel(stage) {
  const key = String(stage || '')
  if (/^star\d+$/.test(key)) return '棉星 ' + key.slice(4) + ' 阶'
  return STAGE_LABEL[key] || STAGE_LABEL.sprout
}

export function moodLabel(mood) {
  return MOOD_LABEL[String(mood || '')] || MOOD_LABEL.smile
}

export function moodImage(mood) {
  return MOOD_IMAGE[String(mood || '')] || MOOD_IMAGE.smile
}

/**
 * 形象两级映射：阶段图优先，未命中静态清单 ⇒ 回落 MOOD_IMAGE（不裂图）。
 * 命名约定 pet_stage_<stage>_<mood>.webp；清单在 src/constants/pet-assets.js。
 */
export function stageImage(stage, mood) {
  const key = String(mood || '')
  if (hasStageImage(stage, key)) {
    return '/static/cotton/pet_stage_' + String(stage || '') + '_' + key + '.webp'
  }
  return moodImage(key)
}

/** 进度条文案（纯函数，便于单测）：棉云 ▓▓▓▓▓░░░░░ 12/18 天。 */
export function stageProgressText(progress) {
  const p = progress && typeof progress === 'object' ? progress : {}
  const name = p.stage_name || stageLabel(p.stage)
  const next = p.next_threshold
  if (next === null || next === undefined) return '已是最高阶 🌟'
  const days = Math.max(0, Number(p.days) || 0)
  const target = Math.max(days, Number(next) || 0)
  const pct = Math.max(0, Math.min(100, Number(p.percent) || 0))
  const filled = Math.max(0, Math.min(10, Math.round(pct * 10 / 100)))
  return name + ' ' + '▓'.repeat(filled) + '░'.repeat(10 - filled) +
    ' ' + days + '/' + target + ' 天'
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
