/**
 * 班级调色板：family 内按班级序号取色，8 色一轮（马卡龙双值）。
 *
 * ⚠️ 序号口径 = 该班级在本家庭班级列表里的位置（`GET /api/classes` 的返回顺序）。
 * 颜色只用于**同一家庭内部**区分班级，不承载语义（红/蓝另有专用语义色）。
 *
 * 每色是一对 `{fill, ink}`：
 *   · `fill` —— 浅色马卡龙，做**色块底**（日历格、班级色点、卡片色带）；
 *   · `ink`  —— 同色系深色，做**同色系文字**（在 fill 淡底上 ≥4.5:1）。
 *
 * ⚠️ 文字**不能**直接压在原始 fill 上（实测 2.28~3.74:1，不达 AA），
 *    所以日历格用 `softFill()`（fill 淡出 15% 的不透明底）+ ink 字。
 */

/** 8 组马卡龙双值色板（与 uni.scss 里的 $cc-palette-1..8 保持一致）。 */
export const CLASS_PALETTE = [
  { fill: '#F2789F', ink: '#A93B63' },   // 草莓
  { fill: '#F6BD16', ink: '#8A6400' },   // 芒果
  { fill: '#8B9DF0', ink: '#3D4E9E' },   // 蓝莓
  { fill: '#61C3A5', ink: '#22795C' },   // 奇异果
  { fill: '#B98FD8', ink: '#6C4090' },   // 香竹
  { fill: '#F6903D', ink: '#9A4E10' },   // 橙子
  { fill: '#5FD0C8', ink: '#1E7B74' },   // 薄荷
  { fill: '#EED87A', ink: '#7D6A12' },   // 柠檬
]

/** 默认班级色（未指定序号时用第一色）——组件 prop 默认值从这里取，避免写死 hex。 */
export const DEFAULT_CLASS_COLOR = CLASS_PALETTE[0].fill

/** 成员头像 pastel 底色（8 色，与班级色同源、更淡；emoji 落在上面对比度 >12:1）。 */
export const MEMBER_PASTEL = [
  '#FCE4EC',   // 草莓
  '#FDF2D0',   // 芒果
  '#E8EBFC',   // 蓝莓
  '#DFF3ED',   // 奇异果
  '#F1E9F7',   // 香竹
  '#FDE9D8',   // 橙子
  '#DFF6F4',   // 薄荷
  '#FCF7E4',   // 柠檬
]

/** 淡底比例：fill 压白 15% → ink 字在其上 ≥4.63:1（AA）。 */
const SOFT_RATIO = 0.15

/**
 * ★ 2026-12-13 液态玻璃改造：日历课条用**半透明彩色底**（玻璃感）。
 * 原来是「淡底 + 彩色细描边」⇒ 看起来像贴纸标签，不是玻璃。
 * 半透明彩色底上 ink 字（深色）对比度不受影响（背景越淡字越清楚）。
 * 返回 rgba()：调用方直接当 backgroundColor 用。
 */
export function glassFill(index, alpha) {
  const pair = classColor(index)
  const a = Math.max(0, Math.min(1, Number(alpha) === Number(alpha) ? Number(alpha) : 0.55))
  const hex = String(pair.fill || '').replace('#', '')
  if (hex.length !== 6) return 'rgba(253, 248, 240, 0.55)'
  const r = parseInt(hex.slice(0, 2), 16)
  const g = parseInt(hex.slice(2, 4), 16)
  const b = parseInt(hex.slice(4, 6), 16)
  return 'rgba(%d, %d, %d, %s)' % (r, g, b, a)
}

/** #RRGGBB 与白色按比例混合（淡出不透明色）。 */
function mixWhite(hex, ratio) {
  const text = String(hex || '').replace('#', '')
  if (text.length !== 6) return '#FDF8F0'
  const out = []
  for (let i = 0; i < 6; i += 2) {
    const value = parseInt(text.slice(i, i + 2), 16)
    out.push(Math.round(value * ratio + 255 * (1 - ratio)))
  }
  return '#' + out.map((value) => value.toString(16).padStart(2, '0')).join('').toUpperCase()
}

/** 序号 → 颜色对 `{fill, ink}`。 */
export function classColor(index) {
  const value = Number(index)
  const safe = Number.isFinite(value) && value >= 0 ? Math.floor(value) : 0
  return CLASS_PALETTE[safe % CLASS_PALETTE.length]
}

/** 序号 → 日历格淡底（fill 淡出 15%，不透明；ink 字压在上面 ≥4.5:1）。 */
export function softFill(index) {
  return mixWhite(classColor(index).fill, SOFT_RATIO)
}

/** 序号 → 成员头像 pastel 底色。 */
export function avatarColor(index) {
  const value = Number(index)
  const safe = Number.isFinite(value) && value >= 0 ? Math.floor(value) : 0
  return MEMBER_PASTEL[safe % MEMBER_PASTEL.length]
}
