/**
 * 班级封面匹配（§114）：按班级名关键词自动选插画头图。
 *
 * · 命中 → 返回 static 下封面图绝对路径（H5 与 mp-weixin 兼容写法）；
 * · 未命中 → 返回 null，调用方回落马卡龙色块（现状视觉，不新增依赖）。
 * · 顺序即优先级：先具体（篮球/游泳…）后泛化（球/画…）。
 */

const COVER_RULES = [
  { file: '/static/cotton/cover_basketball.webp', keywords: ['篮球', '球'] },
  { file: '/static/cotton/cover_english.webp', keywords: ['英语', '英文', '阅读', '绘本'] },
  { file: '/static/cotton/cover_art.webp', keywords: ['美术', '画', '手工', '创意'] },
  { file: '/static/cotton/cover_swim.webp', keywords: ['游泳', '泳'] },
]

/** 班级名 → 封面图路径；未命中返回 null。 */
export function matchCover(className) {
  const name = String(className || '')
  for (const rule of COVER_RULES) {
    for (const keyword of rule.keywords) {
      if (name.indexOf(keyword) >= 0) return rule.file
    }
  }
  return null
}
