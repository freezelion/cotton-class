#!/usr/bin/env node
/**
 * 对比度合规扫描：只枚举**真实存在的**「文字 × 底」配对（不做笛卡尔积），
 * 报告 WCAG 2.2 SC 1.4.3 不达标的组合（正文 <4.5:1）。
 *
 * 配对表来自实际设计用法：
 *   · 正文/脚注 → 页面底、卡片面、浅色块底
 *   · 实心主按钮 → 主色渐变底（白字）
 *   · 软底按钮（primary-soft 底）→ primary-deep 字
 *   · 徽标 → 各自的浅底
 *   · 班级色板 → ink 字压 softFill 淡底
 *   · 弹层粉头 → sky-ink 字
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const HOME = process.env.HOME
const REPO = join(HOME, 'Documents/cotton-class')

function lum(hex) {
  const h = hex.replace('#', '')
  const c = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255)
    .map((x) => (x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4)))
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
}
function ratio(a, b) {
  const l1 = lum(a); const l2 = lum(b)
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)
}

const tokensCss = readFileSync(join(REPO, 'apps/web/src/styles/tokens.css'), 'utf8')
const V = {}
for (const m of tokensCss.matchAll(/(--cc-[a-z0-9-]+):\s*([^;]+);/g)) {
  const hex = /#([0-9A-Fa-f]{6})/.exec(m[2])
  if (hex) V[m[1]] = '#' + hex[1].toUpperCase()
}

// ── 真实配对表 ───────────────────────────────────────
const PAIRS = [
  // [说明, 前景, 后景]
  ['正文 text / 页面底', V['--cc-text'], V['--cc-bg']],
  ['正文 text / 卡片面', V['--cc-text'], V['--cc-surface']],
  ['次文字 text-2 / 页面底', V['--cc-text-2'], V['--cc-bg']],
  ['次文字 text-2 / 卡片面', V['--cc-text-2'], V['--cc-surface']],
  ['脚注 text-3 / 页面底', V['--cc-text-3'], V['--cc-bg']],
  ['脚注 text-3 / 卡片面', V['--cc-text-3'], V['--cc-surface']],
  ['脚注 text-3 / 中性块底', V['--cc-text-3'], V['--cc-neutral']],
  ['脚注 text-3 / 天空粉底', V['--cc-text-3'], V['--cc-sky-1']],
  ['实心主按钮 白字 / 主色底', V['--cc-surface'], V['--cc-primary']],
  ['实心主按钮 白字 / 主色深底', V['--cc-surface'], V['--cc-primary-deep']],
  ['软底按钮 primary-deep / 浅底', V['--cc-primary-deep'], V['--cc-primary-soft']],
  ['ghost 按钮 text-2 / 卡片面', V['--cc-text-2'], V['--cc-surface']],
  ['危险浅底按钮 danger / 浅底', V['--cc-danger'], V['--cc-danger-soft']],
  ['危险文字 danger / 卡片面', V['--cc-danger'], V['--cc-surface']],
  ['危险字 danger-ink / 浅底', V['--cc-danger-ink'], V['--cc-danger-soft']],
  ['提醒 warn-ink / 浅底', V['--cc-warn-ink'], V['--cc-warn-soft']],
  ['共享徽标 accent / 浅底', V['--cc-accent'], V['--cc-accent-soft']],
  ['共享徽标 accent-deep / 浅底', V['--cc-accent-deep'], V['--cc-accent-soft']],
  ['天空深字 sky-ink / 粉底', V['--cc-sky-ink'], V['--cc-sky-1']],
  ['chip 选中 sky-ink / 粉底', V['--cc-sky-ink'], V['--cc-sky-1']],
  ['chip 未选 text-2 / 中性底', V['--cc-text-2'], V['--cc-neutral']],
  ['tabBar 未选 text-2 / 白底', V['--cc-text-2'], V['--cc-surface']],
  ['tabBar 选中 主色 / 白底', V['--cc-primary'], V['--cc-surface']],
  ['主色徽标 primary-deep / 浅底', V['--cc-primary-deep'], V['--cc-primary-soft']],
  ['弱徽标 text-2 / 中性底', V['--cc-text-2'], V['--cc-neutral']],
  ['行内动作 accent / 卡片面', V['--cc-accent'], V['--cc-surface']],
  ['行内危险动作 danger / 卡片面', V['--cc-danger'], V['--cc-surface']],
]

let fails = 0
console.log('=== 真实配对的对比度（AA 正文 4.5:1）===')
for (const [name, fg, bg] of PAIRS) {
  const r = ratio(fg, bg)
  const ok = r >= 4.5
  if (!ok) fails++
  console.log(` ${ok ? '✓' : '✗'} ${name.padEnd(30)} ${fg} on ${bg} = ${r.toFixed(2)}`)
}

// 班级色板：ink 字压 softFill(15% 淡底)
const pal = readFileSync(join(REPO, 'apps/web/src/utils/palette.js'), 'utf8')
const pairs = [...pal.matchAll(/fill:\s*'(#[0-9A-Fa-f]{6})',\s*ink:\s*'(#[0-9A-Fa-f]{6})'/g)]
console.log('\n=== 班级色板：ink 字压 softFill 淡底 ===')
for (const m of pairs) {
  const fill = m[1].toUpperCase(); const ink = m[2].toUpperCase()
  const mix = [0, 2, 4].map((i) => Math.round(parseInt(fill.slice(1 + i, 3 + i), 16) * 0.15 + 255 * 0.85))
  const soft = '#' + mix.map((v) => v.toString(16).padStart(2, '0')).join('').toUpperCase()
  const r = ratio(ink, soft)
  if (r < 4.5) { fails++; console.log(`  ✗ ${fill} ink ${ink} on ${soft} = ${r.toFixed(2)}`) }
  else console.log(`  ✓ ${fill} ink ${ink} on ${soft} = ${r.toFixed(2)}`)
}

console.log(`\n总计不达标: ${fails}`)
process.exit(fails > 0 ? 1 : 0)
