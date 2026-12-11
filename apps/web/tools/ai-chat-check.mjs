#!/usr/bin/env node
/**
 * 统一 AI 对话页专项门禁：390×844 与 320×640 两档宽度。
 *
 * 量四件事：
 *   · axe-core（wcag2a/aa + wcag21a/aa）违规必须为 0
 *   · 页面横向溢出必须为 0
 *   · 底部三模态按钮 + 发送按钮命中区 ≥44×44，且三模态同一行不换行
 *   · 所有可点宿主命中区 ≥24px；page errors = 无
 *
 * 用法：node tools/ai-chat-check.mjs
 */
import { createRequire } from 'node:module'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const require = createRequire(import.meta.url)
const HOME = process.env.HOME
const REPO = join(HOME, 'Documents/cotton-class')
const OUT = join(REPO, '..', 'cotton-class-taskbooks', 'a11y')
mkdirSync(OUT, { recursive: true })

function loadPlaywright() {
  for (const id of ['playwright', 'playwright-core']) {
    try { return require(id) } catch (e) { /* next */ }
  }
  const npxRoot = join(HOME, '.npm/_npx')
  if (existsSync(npxRoot)) {
    for (const dir of require('node:fs').readdirSync(npxRoot)) {
      for (const pkg of ['playwright', 'playwright-core']) {
        const q = join(npxRoot, dir, 'node_modules', pkg)
        if (existsSync(q)) return require(q)
      }
    }
  }
  throw new Error('未找到 Playwright')
}
const { chromium } = loadPlaywright()
const AXE = readFileSync(join(REPO, 'apps/web/node_modules/axe-core/axe.min.js'), 'utf8')
const CHROME = process.env.COTTON_CHROME || join(
  HOME, 'Library/Caches/ms-playwright/chromium-1248/chrome-mac-arm64',
  'Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing')
const BASE = process.env.COTTON_H5_BASE || 'http://localhost:8300/'

const VIEWPORTS = [[390, 844], [320, 640]]
const report = { viewports: [], errors: [] }
let failed = 0

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
for (const [w, h] of VIEWPORTS) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1, hasTouch: true })
  const p = await ctx.newPage()
  p.on('pageerror', (e) => report.errors.push({ w, msg: e.message.slice(0, 200) }))

  await p.goto(BASE + '#/pages/login/login', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1200)
  const ins = p.locator('input.uni-input-input')
  if (await ins.count()) {
    await ins.nth(0).fill('13800138008')
    await ins.nth(1).fill('demo-123456')
    await p.locator('uni-button, button').filter({ hasText: '登录' }).first().click()
    await p.waitForTimeout(2200)
  }
  await p.goto(BASE + '#/pages/ai-chat/ai-chat?from=classes', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1600)

  await p.evaluate(AXE)
  const axeRes = await p.evaluate(async () => {
    // @ts-ignore
    const r = await window.axe.run(document, {
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] },
    })
    return {
      violations: r.violations.map((v) => ({ id: v.id, impact: v.impact, count: v.nodes.length })),
    }
  })

  const m = await p.evaluate(() => {
    const box = (sel) => Array.from(document.querySelectorAll(sel)).map((el) => {
      const r = el.getBoundingClientRect()
      return { w: Math.round(r.width), h: Math.round(r.height), y: Math.round(r.top) }
    })
    const taps = []
    for (const el of document.querySelectorAll('*')) {
      const cs = getComputedStyle(el)
      if (cs.display === 'none' || cs.visibility === 'hidden') continue
      if (el.closest('.uni-tabbar__label, .uni-page-head-btn, .uni-tabbar__icon')) continue
      const r = el.getBoundingClientRect()
      const tag = el.tagName.toLowerCase()
      if ((tag === 'button' || tag === 'uni-button' || el.getAttribute('role') === 'button' || cs.cursor === 'pointer') && r.width > 0 && r.height > 0) {
        taps.push({ w: Math.round(r.width), h: Math.round(r.height) })
      }
    }
    return {
      overflow: document.documentElement.scrollWidth - window.innerWidth,
      tools: box('.page-ai-chat__tool'),
      send: box('.page-ai-chat__send'),
      small24: taps.filter((t) => t.h < 24 || t.w < 24).length,
      taps: taps.length,
    }
  })

  const toolsOk = m.tools.length === 3 && m.tools.every((t) => t.w >= 44 && t.h >= 44)
  const oneRow = m.tools.length === 3 && m.tools.every((t) => t.y === m.tools[0].y)
  const sendOk = m.send.length === 1 && m.send[0].w >= 44 && m.send[0].h >= 44
  const ok = axeRes.violations.length === 0 && m.overflow <= 1 && toolsOk && oneRow && sendOk && m.small24 === 0
  if (!ok) failed += 1

  console.log(
    `${w}×${h} axe违规=${axeRes.violations.length} 溢出=${m.overflow} <24px=${m.small24}/${m.taps} ` +
    `三模态=${JSON.stringify(m.tools)} 同一行=${oneRow} 发送=${JSON.stringify(m.send)} → ${ok ? 'PASS' : 'FAIL'}`)
  for (const v of axeRes.violations) console.log(`   ⚠️ [${v.impact}] ${v.id} (${v.count})`)
  report.viewports.push({ w, h, ok, axeRes, ...m, toolsOk, oneRow, sendOk })
  await ctx.close()
}
await browser.close()

console.log('\n════════ 汇总 ════════')
console.log('page errors:', report.errors.length ? report.errors : '无')
console.log(failed ? `❌ ${failed} 档宽度未通过` : '✅ 两档宽度全部通过')
writeFileSync(join(OUT, 'ai-chat-report.json'), JSON.stringify(report, null, 2))
process.exit(failed || report.errors.length ? 1 : 0)
