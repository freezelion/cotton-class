#!/usr/bin/env node
/**
 * 可访问性 + 多视口回归（axe-core）。
 *
 * 覆盖三件事：
 *  A. axe-core 扫描：WCAG 2.1 A/AA 规则（颜色对比、ARIA、标签、表单）
 *  B. 多视口：390 / 768 / 1440 三个宽度，量横向溢出与命中区
 *  C. 触控目标：<24px 硬伤 vs <44px 建议
 *
 * 用法：node tools/a11y-check.mjs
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
  for (const id of ['playwright', 'playwright-core']) { try { return require(id) } catch (e) {} }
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

const PAGES = [
  ['login', '#/pages/login/login'],
  ['register', '#/pages/register/register'],
  ['whoami', '#/pages/whoami/whoami'],
  ['today', '#/pages/today/today'],
  ['calendar', '#/pages/calendar/calendar'],
  ['classes', '#/pages/classes/classes'],
  ['me', '#/pages/me/me'],
]
const VIEWPORTS = [[390, 844, '手机'], [768, 1024, '平板'], [1440, 900, '桌面']]

const report = { axe: [], viewports: [], errors: [] }
let violations = 0

const browser = await chromium.launch({ executablePath: CHROME, headless: true })

for (const [w, h, vlabel] of VIEWPORTS) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1, hasTouch: w < 900 })
  const p = await ctx.newPage()
  p.on('pageerror', (e) => report.errors.push({ page: 'boot', msg: e.message.slice(0, 200) }))

  await p.goto(BASE + '#/pages/login/login', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1500)
  const ins = p.locator('input.uni-input-input')
  if (await ins.count()) {
    await ins.nth(0).fill('13800138008')
    await ins.nth(1).fill('demo-123456')
    await p.locator('uni-button, button').filter({ hasText: '登录' }).first().click()
    await p.waitForTimeout(2800)
  }

  for (const [name, route] of PAGES) {
    await p.goto(BASE + route, { waitUntil: 'domcontentloaded' })
    await p.waitForTimeout(2200)
    for (let i = 0; i < 12; i++) {
      const len = await p.evaluate(() => document.body.innerText.length)
      if (len > 60) break
      await p.waitForTimeout(300)
    }
    // 注入 axe 并扫描
    await p.evaluate(AXE)
    const res = await p.evaluate(async () => {
      // @ts-ignore
      const r = await window.axe.run(document, {
        runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] },
      })
      return {
        violations: r.violations.map((v) => ({
          id: v.id, impact: v.impact, help: v.help,
          nodes: v.nodes.slice(0, 3).map((n) => ({
            target: String(n.target).slice(0, 120),
            summary: (n.failureSummary || '').split('\n').slice(0, 2).join(' ').slice(0, 160),
          })),
          count: v.nodes.length,
        })),
        passes: r.passes.length,
      }
    })
    report.axe.push({ viewport: vlabel, page: name, ...res })
    violations += res.violations.length

    // 多视口量测
    const m = await p.evaluate(() => {
      const iw = window.innerWidth
      const taps = []
      for (const el of document.querySelectorAll('*')) {
        const cs = getComputedStyle(el)
        if (cs.display === 'none' || cs.visibility === 'hidden') continue
        const r = el.getBoundingClientRect()
        const tag = el.tagName.toLowerCase()
        // ⚠️ 只统计**真正的可点宿主**：框架内部的子元素（tabBar 文字标签、
        //    导航栏返回按钮的 svg path）不算 —— 它们的点击区在父级上。
        const isFrameworkInner = el.closest('.uni-tabbar__label, .uni-page-head-btn, .uni-tabbar__icon')
        const clickable = !isFrameworkInner && (tag === 'button' || tag === 'uni-button' ||
          el.getAttribute('role') === 'button' || cs.cursor === 'pointer')
        if (clickable && r.width > 0 && r.height > 0) {
          const cls = String(el.className || '').slice(0, 60)
          const chain = (() => { let n = el, c = []; for (let k = 0; k < 3 && n; k++) { c.push(n.tagName + (n.className ? '.' + String(n.className).split(' ')[0] : '')); n = n.parentElement } return c.join('<') })()
          taps.push({ w: Math.round(r.width), h: Math.round(r.height), cls, chain })
        }
      }
      return {
        iw,
        overflow: document.documentElement.scrollWidth - iw,
        small24: taps.filter((t) => t.h < 24 || t.w < 24).length,
        small24Detail: taps.filter((t) => t.h < 24 || t.w < 24).slice(0, 6).map((t) => t.chain + ' ' + t.w + 'x' + t.h),
        small44: taps.filter((t) => t.h < 44 || t.w < 44).length,
        taps: taps.length,
      }
    })
    report.viewports.push({ viewport: vlabel, page: name, ...m })
    console.log(
      `${vlabel.padEnd(4)} ${name.padEnd(9)} axe违规=${res.violations.length} 溢出=${m.overflow} <24px=${m.small24} <44px=${m.small44}/${m.taps}`)
    for (const v of res.violations) {
      console.log(`     ⚠️ [${v.impact}] ${v.id}: ${v.help} (${v.count} 处)`)
      for (const n of v.nodes) console.log(`        ${n.target}`)
    }
  }
  await ctx.close()
}

await browser.close()

// 汇总
const byPage = {}
for (const r of report.axe) {
  if (r.violations.length) {
    byPage[r.viewport + '/' + r.page] = r.violations.map((v) => `${v.id}(${v.count})`)
  }
}
const overflows = report.viewports.filter((v) => v.overflow > 1)
const small24 = report.viewports.filter((v) => v.small24 > 0)

console.log('\n════════ 汇总 ════════')
console.log('axe 违规页:', Object.keys(byPage).length ? JSON.stringify(byPage, null, 1) : '无')
console.log('横向溢出页:', overflows.length ? overflows.map((o) => `${o.viewport}/${o.page}=${o.overflow}`).join(' ') : '无')
console.log('<24px 命中区页:', small24.length ? small24.map((o) => `${o.viewport}/${o.page}=${o.small24}`).join(' ') : '无')
console.log('page errors:', report.errors.length ? report.errors.slice(0, 5) : '无')

writeFileSync(join(OUT, 'a11y-report.json'), JSON.stringify(report, null, 2))
console.log('\n→', join(OUT, 'a11y-report.json'))
process.exit(violations > 0 || overflows.length > 0 ? 1 : 0)
