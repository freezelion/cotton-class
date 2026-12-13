/**
 * 阶段图静态清单（自动生成，勿手改）—— 与前端 `stageImage(stage, mood)` 对齐。
 * 生成脚本：~/.hermes/cache/scratch/pet_assets_install.py
 *
 * 只有清单命中的 (stage, mood) 才存在 /static/cotton/pet_stage_<stage>_<mood>.webp；
 * 清单没命中就回落 mood 图 —— **绝不裂图**。
 */
export const PET_STAGE_ASSETS = {
  sprout: ["smile", "happy", "wink", "sleepy", "sleep", "hungry", "celebrate", "cheer", "sad", "surprise", "curious", "angry"],
  puff: ["smile", "happy", "wink", "sleepy", "sleep", "hungry", "celebrate", "cheer", "sad", "surprise", "curious", "angry"],
  ball: ["smile", "happy", "wink", "sleepy", "sleep", "hungry", "celebrate", "cheer", "sad", "surprise", "curious", "angry"],
  cloud: ["smile", "happy", "wink", "sleepy", "sleep", "hungry", "celebrate", "cheer", "sad", "surprise", "curious", "angry"],
  fluff: ["smile", "happy", "wink", "sleepy", "sleep", "hungry", "celebrate", "cheer", "sad", "surprise", "curious", "angry"],
  candy: ["smile", "happy", "wink", "sleepy", "sleep", "hungry", "celebrate", "cheer", "sad", "surprise", "curious", "angry"],
  royal: ["smile", "happy", "wink", "sleepy", "sleep", "hungry", "celebrate", "cheer", "sad", "surprise", "curious", "angry"],
  star1: ["smile", "happy", "wink", "sleepy", "sleep", "hungry", "celebrate", "cheer", "sad", "surprise", "curious", "angry"],
}

/** 已装机的装饰件（name → 槽位）：用于商店 UI 决定叠在哪。 */
export const PET_ITEM_SLOTS = {
  backpack: 'hand',
  balloons: 'bg',
  bow_pink: 'scarf',
  christmas_hat: 'hat',
  christmas_snowy_bg: 'bg',
  confetti: 'bg',
  fireworks: 'bg',
  flower_pink: 'hat',
  ginkgo_leaves: 'bg',
  glasses_star: 'hat',
  hand_balloon: 'hand',
  hand_bell: 'hand',
  hat_crown: 'hat',
  hat_party: 'hat',
  hat_santa: 'hat',
  hat_winter: 'hat',
  lantern_red: 'bg',
  newyear_firecracker_bg: 'bg',
  newyear_fu: 'hat',
  petals_plum: 'bg',
  scarf_red: 'scarf',
  scarf_striped: 'scarf',
  snowflakes: 'bg',
  snow_ground: 'bg',
  spring_lantern: 'hat',
  spring_window_bg: 'bg',
  stars_sparkle: 'bg',
  string_lights: 'bg',
}

/**
 * 阶段图清单命中判定（pet-care.stageImage 用）：
 * 只有清单里的 (stage, mood) 才有 pet_stage_<stage>_<mood>.webp 素材。
 * ★ 2026-12-12：清单换成自动生成版时把这个导出弄丢了，node --test 整体挂；
 *   这里按清单补回（语义与旧版一致：脏输入一律 false → 回落 mood 图）。
 */
export function hasStageImage(stage, mood) {
  const list = PET_STAGE_ASSETS[String(stage || '')]
  return Array.isArray(list) && list.indexOf(String(mood || '')) >= 0
}
