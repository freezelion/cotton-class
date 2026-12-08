/**
 * 班级调色板：family 内按班级序号取色，8 色一轮。
 *
 * ⚠️ 序号口径 = 该班级在本家庭班级列表里的位置（`GET /api/classes` 的返回顺序）。
 * 颜色只用于**同一家庭内部**区分班级，不承载语义（红/蓝另有专用语义色）。
 */

/** 8 色调色板（与 uni.scss 里的 $cc-palette-1..8 保持一致）。 */
export const CLASS_PALETTE = [
  '#2E7D6F',
  '#3B6FB6',
  '#8E5AB5',
  '#C25E3A',
  '#3E8F5E',
  '#B03A6B',
  '#7A6A2F',
  '#4A6C8F',
]

/** 序号 → 颜色。 */
export function classColor(index) {
  const value = Number(index)
  const safe = Number.isFinite(value) && value >= 0 ? Math.floor(value) : 0
  return CLASS_PALETTE[safe % CLASS_PALETTE.length]
}

/** 颜色 → 半透明底色（日历格子、头像底）。 */
export function colorWithAlpha(hex, alpha) {
  const text = String(hex || '').replace('#', '')
  if (text.length !== 6) return 'rgba(46, 125, 111, 0.12)'
  const r = parseInt(text.slice(0, 2), 16)
  const g = parseInt(text.slice(2, 4), 16)
  const b = parseInt(text.slice(4, 6), 16)
  return 'rgba(' + r + ',' + g + ',' + b + ',' + (alpha == null ? 0.12 : alpha) + ')'
}

/** 名字 → 头像底色（同家庭内按成员序号稳定取色）。 */
export function avatarColor(index) {
  return classColor(index)
}
