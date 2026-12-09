/**
 * 动物头像 emoji：全仓唯一一处定义（注册选择器 / 各页头像展示统一引用）。
 * 顺序固定，便于按序号稳定取用；默认随机也只从这一份数组里取。
 */
export const ANIMAL_AVATARS = [
  '🐰', '🐼', '🦊', '🐨', '🦄', '🐸',
  '🐱', '🐶', '🐻', '🐧', '🦁', '🐷',
]

/** 随机一只（注册第 2 步每个成员的默认头像）。 */
export function randomAnimal() {
  return ANIMAL_AVATARS[Math.floor(Math.random() * ANIMAL_AVATARS.length)]
}
