/**
 * 阶段图静态清单（117 v2 / S1）：只有清单命中的 (stage, mood) 才存在
 *   /static/cotton/pet_stage_<stage>_<mood>.webp
 *
 * 为什么是静态清单、不做运行时探测：uni-app H5 与小程序对 Image onerror / getFileInfo
 * 的行为不一致，探测失败会裂图。清单没命中就回落 MOOD_IMAGE（全站唯一形象真相），
 * 保证现在就能上线、素材到位前也不白屏。
 *
 * ★ 当前阶段素材未生成 ⇒ 8 个阶段 key 的可用情绪列表全为空 ⇒ 一律回落 mood 图。
 *   Hermes 素材生成完成后填进来即可，例如：
 *     cloud: ['happy', 'wink', 'sleep']   // 该阶段只有这几种情绪有图
 *     cloud: ['*']                         // 该阶段全情绪都有图
 */
export const PET_STAGE_ASSETS = {
  sprout: [],
  puff: [],
  ball: [],
  cloud: [],
  fluff: [],
  candy: [],
  royal: [],
  star1: [],
}

/** 清单命中判定：列表为空即无阶段图，回落 mood 图。 */
export function hasStageImage(stage, mood) {
  const list = PET_STAGE_ASSETS[String(stage || '')]
  if (!Array.isArray(list) || !list.length) return false
  const key = String(mood || '')
  return list.indexOf('*') >= 0 || list.indexOf(key) >= 0
}
