#!/usr/bin/env node
/**
 * 设计系统体检（Design System Audit）——不是 a11y 探针，是量「专业度」。
 *
 * 量五件事：
 *  A. 色彩纪律：全站出现的 hex 颜色总数 / 命中设计令牌的比例 / 游离色（不在令牌表里的野生色）
 *  B. 字阶纪律：所有 font-size 的分布，落在设计字阶（13/15/16/17/20/28/32/36px）上的比例
 *  C. 间距节奏：padding/margin/gap 的取值分布，多是「随手值」还是有级数
 *  D. 组件一致性：圆角取值数 / 阴影取值数 / 命中区 <24px 与 <44px 的计数
 *  E. 装饰层：渐变、点阵、插画、emoji 覆盖 —— 「素」还是「有层次」
 *
 * 用法：node tools/design-audit.mjs
 */
import { createRequire } from 'node:module'
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const require = createRequire(import.meta.url)
const HOME = process.env.HOME
function loadPlaywright() {
  for (const id of ['playwright', 'playwright-core']) { try { return require(id) } catch (e) {} }
  const npxRoot = join(HOME, '.npm/_npx')
  if (existsSync(npxRoot)) {
    for (const dir of readdirSync(npxRoot)) {
      for (const pkg of ['playwright', 'playwright-core']) {
        const q = join(npxRoot, dir, 'node_modules', pkg)
        if (existsSync(q)) return require(q)
      }
    }
  }
  throw new Error('未找到 Playwright')
}
const { chromium } = loadPlaywright()
const CHROME = process.env.COTTON_CHROME || join(
  HOME, 'Library/Caches/ms-playwright/chromium-1248/chrome-mac-arm64',
  'Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing')
const BASE = process.env.COTTON_H5_BASE || 'http://localhost:8300/'
const OUT = join(HOME, 'Documents/cotton-class-taskbooks/design-audit')
mkdirSync(OUT, { recursive: true })

// ── 设计令牌（真读 styles/tokens.css + utils/palette.js，不硬编码）─────
const REPO = join(HOME, 'Documents/cotton-class')
const TOKENS = { color: [], font: [], radius: [], space: [] }
{
  const tokensCss = readFileSync(join(REPO, 'apps/web/src/styles/tokens.css'), 'utf8')
  const varRe = /--cc-[a-z0-9-]+:\s*([^;]+);/g
  let m
  while ((m = varRe.exec(tokensCss))) {
    const hex = /#([0-9A-Fa-f]{6})/.exec(m[1])
    if (hex) TOKENS.color.push('#' + hex[1].toUpperCase())
    const num = /^([\d.]+)px/.exec(m[1].trim())
    if (num) {
      const v = Number(num[1])
      if (/fs-|font/.test(m[0])) TOKENS.font.push(v)
      else if (/radius|^--cc-r-/.test(m[0])) TOKENS.radius.push(v)
      else if (/^--cc-s-|tap-/.test(m[0])) TOKENS.space.push(v)
    }
  }
  // 班级色板（palette.js 是色板唯一真相）
  const pal = readFileSync(join(REPO, 'apps/web/src/utils/palette.js'), 'utf8')
  for (const h of pal.matchAll(/#([0-9A-Fa-f]{6})/g)) TOKENS.color.push('#' + h[1].toUpperCase())
  // tabBar 图标色
  TOKENS.color.push('#73654F')
  // ⚠️ 派生色豁免：softFill()/avatarColor() 是把 fill 压白得到的**运行时混合色**
  // （按班级序号变化，不是野生色）。这些是 palette.js 里 fill 的稀释版本。
  const derived = pal.matchAll(/fill:\s*'(#[0-9A-Fa-f]{6})'/g)
  for (const h of derived) {
    const r = parseInt(h[1].slice(1, 3), 16), g = parseInt(h[1].slice(3, 5), 16), b = parseInt(h[1].slice(5, 7), 16)
    // ⚠️ palette.js 的 mixWhite(hex, ratio)：out = value * ratio + 255 * (1 - ratio)
    //    ratio=0.15 ⇒ 保留 15% 原色 + 85% 白 ⇒ **压白**效果。
    const mix = [r, g, b].map((v) => Math.round(v * 0.15 + 255 * 0.85))
    TOKENS.color.push('#' + mix.map((v) => v.toString(16).padStart(2, '0')).join('').toUpperCase())
    // 成员 pastel 底（palette.js MEMBER_PASTEL 是写死的 8 色，已在上面整体读入）
  }
  // 去重
  TOKENS.color = [...new Set(TOKENS.color)]
  TOKENS.font = [...new Set(TOKENS.font)]
  TOKENS.radius = [...new Set(TOKENS.radius)]
  TOKENS.space = [...new Set(TOKENS.space)]
}
// ⚠️ uni-app 内置组件默认色（uni-picker / uni-button / 系统控件）——
//    不在我们的源码里（grep 零命中），是框架渲染的，不计入项目野生色。
const FRAMEWORK_COLORS = ['#000000', '#4C4C4C', '#F7F7F7']
for (const c of FRAMEWORK_COLORS) TOKENS.color.push(c)
const colorSet = new Set(TOKENS.color.map((c) => c.toUpperCase()))

const PAGES = [
  { name: 'today', url: '#/pages/today/today' },
  { name: 'calendar', url: '#/pages/calendar/calendar' },
  { name: 'classes', url: '#/pages/classes/classes' },
  { name: 'me', url: '#/pages/me/me' },
]

const b = await chromium.launch({ executablePath: CHROME, headless: true })
const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true })
const p = await ctx.newPage()

// 登录
await p.goto(BASE + '#/pages/login/login', { waitUntil: 'domcontentloaded' })
await p.waitForTimeout(1500)
const inputs = p.locator('input.uni-input-input')
await inputs.nth(0).fill('13800138008')
await inputs.nth(1).fill('demo-123456')
await p.locator('uni-button, button').filter({ hasText: '登录' }).first().click()
await p.waitForTimeout(2500)
if (p.url().includes('login')) { console.error('登录失败'); await b.close(); process.exit(1) }

const probe = () => {
  const out = { colors: {}, fonts: {}, radii: {}, spaces: {}, shadows: {}, taps: [], deco: {}, count: 0 }
  const all = Array.from(document.querySelectorAll('*'))
  const seenColor = new Set()
  for (const el of all) {
    const cs = getComputedStyle(el)
    const rect = el.getBoundingClientRect()
    if (cs.display === 'none' || cs.visibility === 'hidden') continue
    // 颜色
    for (const prop of ['color', 'backgroundColor', 'borderTopColor', 'borderBottomColor', 'borderLeftColor', 'borderRightColor']) {
      const v = cs[prop]
      const m = /^rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)$/.exec(v)
      if (!m) continue
      const a = m[4] === undefined ? 1 : parseFloat(m[4])
      if (a === 0) continue
      const hex = '#' + [1, 2, 3].map((i) => Number(m[i]).toString(16).padStart(2, '0')).join('').toUpperCase()
      const key = prop + '|' + hex
      if (!seenColor.has(key)) { seenColor.add(key); out.colors[hex] = (out.colors[hex] || 0) + 1 }
    }
    // 字号
    const fs = parseFloat(cs.fontSize)
    if (fs) out.fonts[fs] = (out.fonts[fs] || 0) + 1
    // 圆角
    const br = parseFloat(cs.borderTopLeftRadius)
    if (br) out.radii[br] = (out.radii[br] || 0) + 1
    // 阴影
    if (cs.boxShadow && cs.boxShadow !== 'none') out.shadows[cs.boxShadow] = (out.shadows[cs.boxShadow] || 0) + 1
    // 间距（取 padding/margin 的具体值）
    for (const prop of ['paddingTop', 'paddingLeft', 'marginTop', 'marginBottom', 'gap', 'rowGap']) {
      const v = parseFloat(cs[prop])
      if (v) out.spaces[v] = (out.spaces[v] || 0) + 1
    }
    // 命中区
    const tag = el.tagName.toLowerCase()
    const clickable = tag === 'button' || tag === 'uni-button' || el.getAttribute('role') === 'button' ||
      (el.onclick !== null) || cs.cursor === 'pointer'
    if (clickable && rect.width > 0 && rect.height > 0) {
      out.taps.push({ w: Math.round(rect.width), h: Math.round(rect.height), tag, cls: (el.className && el.className.baseVal !== undefined ? el.className.baseVal : String(el.className || '')).slice(0, 60) })
    }
    out.count++
  }
  // 装饰层
  out.deco.gradients = all.filter((el) => {
    const bi = getComputedStyle(el).backgroundImage
    return bi && bi.includes('gradient')
  }).length
  out.deco.bgImages = all.filter((el) => getComputedStyle(el).backgroundImage.includes('url(')).length
  out.deco.emoji = (document.body.innerText.match(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/gu) || []).length
  out.deco.svg = document.querySelectorAll('svg').length
  out.deco.img = document.querySelectorAll('img').length
  return out
}

const report = { pages: {}, summary: {} }
for (const pg of PAGES) {
  await p.goto(BASE + pg.url, { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1800)
  // 等内容渲染
  for (let i = 0; i < 20; i++) {
    const len = await p.evaluate(() => document.body.innerText.length)
    if (len > 80) break
    await p.waitForTimeout(300)
  }
  const data = await p.evaluate(probe)
  report.pages[pg.name] = data
  await p.screenshot({ path: join(OUT, `audit-${pg.name}.png`), fullPage: true })
  console.log(`\n=== ${pg.name} ===  元素 ${data.count}`)
  console.log('  颜色种类:', Object.keys(data.colors).length, '| 字号种类:', Object.keys(data.fonts).length,
    '| 圆角种类:', Object.keys(data.radii).length, '| 阴影种类:', Object.keys(data.shadows).length,
    '| 间距种类:', Object.keys(data.spaces).length)
  console.log('  装饰: 渐变', data.deco.gradients, '图', data.deco.bgImages, 'svg', data.deco.svg, 'img', data.deco.img, 'emoji', data.deco.emoji)
  const small = data.taps.filter((t) => t.h < 24 || t.w < 24)
  const small44 = data.taps.filter((t) => t.h < 44 || t.w < 44)
  console.log('  命中区: <24px =', small.length, '| <44px =', small44.length, '| 总可点', data.taps.length)
  if (small.length) {
    const detail = {}
    for (const t of small) {
      const key = (t.cls || t.tag || '?').slice(0, 40) + ' ' + t.w + 'x' + t.h
      detail[key] = (detail[key] || 0) + 1
    }
    console.log('    <24px 明细:', Object.entries(detail).map(([k, v]) => k + ' ×' + v).join(' | '))
  }
  const wild = Object.keys(data.colors).filter((c) => !colorSet.has(c))
  console.log('  游离色(不在令牌表):', wild.length, wild.slice(0, 12).join(' '))
  const offScale = Object.keys(data.fonts).map(Number).filter((f) => !TOKENS.font.includes(Math.round(f)))
  console.log('  非字阶字号:', offScale.length, offScale.join(' '))
}

// 汇总
const sum = { colors: new Set(), fonts: new Set(), radii: new Set(), spaces: new Set(), shadows: new Set(),
  taps: 0, small24: 0, small44: 0, decoGrad: 0, decoImg: 0, emoji: 0, elements: 0 }
for (const d of Object.values(report.pages)) {
  Object.keys(d.colors).forEach((c) => sum.colors.add(c))
  Object.keys(d.fonts).forEach((f) => sum.fonts.add(Number(f)))
  Object.keys(d.radii).forEach((r) => sum.radii.add(Number(r)))
  Object.keys(d.spaces).forEach((s) => sum.spaces.add(Number(s)))
  Object.keys(d.shadows).forEach((s) => sum.shadows.add(s))
  sum.taps += d.taps.length
  sum.small24 += d.taps.filter((t) => t.h < 24 || t.w < 24).length
  sum.small44 += d.taps.filter((t) => t.h < 44 || t.w < 44).length
  sum.decoGrad += d.deco.gradients; sum.decoImg += d.deco.bgImages; sum.emoji += d.deco.emoji
  sum.elements += d.count
}
const wildAll = [...sum.colors].filter((c) => !colorSet.has(c))
report.summary = {
  totalColors: sum.colors.size, wildColors: wildAll.length, wildList: wildAll,
  totalFonts: sum.fonts.size, offScaleFonts: [...sum.fonts].filter((f) => !TOKENS.font.includes(Math.round(f))).length,
  totalRadii: sum.radii.size, totalSpaces: sum.spaces.size, totalShadows: sum.shadows.size,
  taps: sum.taps, small24: sum.small24, small44: sum.small44,
  decoGrad: sum.decoGrad, decoImg: sum.decoImg, emoji: sum.emoji, elements: sum.elements,
}
console.log('\n════════ 全站汇总 ════════')
console.log(JSON.stringify(report.summary, null, 2))
writeFileSync(join(OUT, 'design-audit.json'), JSON.stringify(report, null, 2))
console.log('\n→', join(OUT, 'design-audit.json'))
await b.close()
