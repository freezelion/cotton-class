/**
 * 阶段图静态清单（自动生成，勿手改）—— 与前端 `stageImage(stage, mood)` 对齐。
 * 生成脚本：~/.hermes/cache/scratch/pet_assets_install.py
 *
 * 只有清单命中的 (stage, mood) 才存在 /static/cotton/pet_stage_<stage>_<mood>.webp；
 * 清单没命中就回落 mood 图 —— **绝不裂图**。
 */
export const PET_STAGE_ASSETS = {
  sprout: ["happy", "sad", "sleep", "cheer"],
  puff: ["happy", "sad", "sleep", "cheer"],
  ball: ["happy", "sad", "sleep", "cheer"],
  cloud: ["happy", "sad", "sleep", "cheer"],
  fluff: ["happy", "sad", "sleep", "cheer"],
  candy: ["happy", "sad", "sleep", "cheer"],
  royal: ["happy", "sad", "sleep", "cheer"],
  star1: ["happy", "sad", "sleep", "cheer"],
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
