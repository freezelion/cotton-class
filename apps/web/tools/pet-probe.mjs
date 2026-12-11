#!/usr/bin/env node
/**
 * 棉棉 P0 浏览器实测探针（不是门禁，是 §3 逐项取证）。
 *
 * 用假建议（40 字标题）拦截 /api/suggestions，实测：命中区、截断、reduced-motion、
 * 键盘可达、DOM 语义、长按、8s 收回、四页切换只请求一次、渲染即消费（按 kind 标 shown）。
 *
 * 用法：先让 http://localhost:8300/ 指向最新 dist/build/h5，再 node tools/pet-probe.mjs
 */
import { createRequire } from 'node:module'
import { existsSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

const require = createRequire(import.meta.url)
const HOME = process.env.HOME
const BASE = process.env.COTTON_H5_BASE || 'http://localhost:8300/'
const LONG_TITLE = '这周还有三节课没有记而且篮球课连着六次都没有人打卡赶紧去补上吧'

function loadPlaywright() {
  for (const id of ['playwright', 'playwright-core']) {
    try { return require(id) } catch (e) { /* 继续找 */ }
  }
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

let failures = 0
function check(name, ok, detail) {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name} → ${detail}`)
  if (!ok) failures++
}

/** 统一装好：登录 demo + 拦截建议 + 计数请求 + 清空本地宠物存储。 */
async function makePage(browser, options) {
  const ctx = await browser.newContext({
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 1,
    ...(options || {}),
  })
  await ctx.addInitScript(() => {
    try { localStorage.removeItem('cotton_pet_v1') } catch (e) { /* 无痕模式忽略 */ }
  })
  const p = await ctx.newPage()
  const net = { get: 0, shown: 0 }
  p.on('request', (req) => {
    const url = req.url()
    if (url.indexOf('/api/suggestions') >= 0 && req.method() === 'GET') net.get++
    if (url.indexOf('/api/suggestions/shown') >= 0 && req.method() === 'POST') net.shown++
  })
  // 正则而非 glob：URL 带 ?limit=3，glob 命不中
  await p.route(/\/api\/suggestions(?:\?|$)/, (route) => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      ok: true,
      items: [{ kind: 'missed_streak', title: LONG_TITLE, detail: '实测假数据', also: 0 }],
      limit: 3,
    }),
  }))
  await p.goto(BASE + '#/pages/login/login', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1200)
  const ins = p.locator('input.uni-input-input')
  if (await ins.count()) {
    await ins.nth(0).fill('13800138008')
    await ins.nth(1).fill('demo-123456')
    await p.locator('uni-button, button').filter({ hasText: '登录' }).first().click()
    await p.waitForTimeout(2500)
  }
  return { ctx, p, net }
}

async function gotoHash(p, name) {
  await p.evaluate((n) => { location.hash = '#/pages/' + n + '/' + n }, name)
  await p.waitForTimeout(700)
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true })

/* ── 主场景：正常动效 ─────────────────────────────── */
{
  const { ctx, p, net } = await makePage(browser, { reducedMotion: 'no-preference' })
  await gotoHash(p, 'today')
  await p.locator('.cc-pet__body').waitFor({ timeout: 6000 })

  // ① 命中区
  const rect = await p.locator('.cc-pet__body').evaluate((el) => {
    const r = el.getBoundingClientRect()
    return { w: Math.round(r.width), h: Math.round(r.height) }
  })
  check('① 棉棉命中区 ≥44×44', rect.w >= 44 && rect.h >= 44, `${rect.w}×${rect.h}px`)

  // ② 40 字超长文案：组件截到 20 字，单行不换行
  await p.locator('.cc-pet__bubble-text').waitFor({ timeout: 5000 })
  const bubble = await p.locator('.cc-pet__bubble-text').evaluate((el) => ({
    chars: Array.from(el.textContent).length,
    text: el.textContent,
    whiteSpace: getComputedStyle(el).whiteSpace,
    pageOverflow: document.documentElement.scrollWidth - window.innerWidth,
  }))
  check('② 40 字截断到 ≤20 字且单行不溢出',
    bubble.chars <= 20 && bubble.whiteSpace === 'nowrap' && bubble.pageOverflow <= 1,
    `${bubble.chars}字「${bubble.text}」whiteSpace=${bubble.whiteSpace} 溢出=${bubble.pageOverflow}`)

  // ③ reduced-motion（下面单独上下文量），这里先记常规态确有呼吸动画
  const anim = await p.locator('.cc-pet__body').evaluate((el) => getComputedStyle(el).animationName)
  check('③a 常规态有呼吸动画', anim.indexOf('cc-pet-breath') === 0, `animationName=${anim}`)

  // ④ 键盘可达：Tab 能聚焦棉棉与「知道了」
  const focus = new Set()
  for (let i = 0; i < 60; i++) {
    await p.keyboard.press('Tab')
    const cls = await p.evaluate(() => String(document.activeElement && document.activeElement.className || ''))
    if (cls) focus.add(cls)
    if (focus.has('cc-pet__body') && Array.from(focus).some((c) => c.indexOf('cc-pet__ok') >= 0)) break
  }
  const canTabMascot = Array.from(focus).some((c) => c.indexOf('cc-pet__body') >= 0)
  const canTabOk = Array.from(focus).some((c) => c.indexOf('cc-pet__ok') >= 0)
  check('④ 键盘 Tab 可达棉棉 + 知道了', canTabMascot && canTabOk,
    `mascot=${canTabMascot} ok=${canTabOk}`)

  // ⑤ role=img + aria-label 含情绪
  const dom = await p.locator('.cc-pet__img-wrap').evaluate((el) => el.outerHTML.slice(0, 260))
  check('⑤ role=img + aria-label 含情绪',
    dom.indexOf('role="img"') >= 0 && dom.indexOf('棉棉 开心') >= 0, dom)

  // 长按 400ms → 换 wink 图（pet 反馈）
  const box = await p.locator('.cc-pet__body').boundingBox()
  await p.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await p.mouse.down()
  // uni-app 的 <image> 在 H5 渲染成背景图而非 src 属性，读 outerHTML；轮询避免渲染抖动
  let winkSeen = false
  try {
    await p.waitForFunction(() => {
      const el = document.querySelector('.cc-pet__img')
      return !!el && el.outerHTML.indexOf('cotton_mascot_wink.webp') >= 0
    }, { timeout: 1200 })
    winkSeen = true
  } catch (err) { /* 下面按失败报实测值 */ }
  const srcHold = await p.locator('.cc-pet__img').evaluate((el) => el.outerHTML.slice(0, 400))
  await p.mouse.up()
  check('长按 400ms 抚摸换表情', winkSeen, `src片段=${srcHold.slice(0, 160)}`)
  await p.waitForTimeout(650)

  // 点「知道了」→ 气泡收回 + shown 标记 + 写入 dismissed
  await p.locator('.cc-pet__ok').click()
  await p.waitForTimeout(300)
  const stored = await p.evaluate(() => {
    try { return JSON.parse(localStorage.getItem('cotton_pet_v1') || '{}') } catch (e) { return {} }
  })
  const bubbleGone = await p.locator('.cc-pet__bubble-text').count()
  check('点知道了：收回 + 记 dismissed + 标记 shown',
    bubbleGone === 0 && (stored.dismissed || []).indexOf('missed_streak') >= 0 && net.shown >= 1,
    `bubble节点=${bubbleGone} dismissed=${JSON.stringify(stored.dismissed)} shownPOST=${net.shown}`)

  // 四个 tab 来回切：同一建议不重复请求
  for (const name of ['calendar', 'classes', 'me', 'today', 'calendar', 'classes']) {
    await gotoHash(p, name)
  }
  check('四页来回切只 GET 一次建议', net.get === 1, `GET /api/suggestions = ${net.get} 次`)
  await ctx.close()
}

/* ── 单独场景：reduced-motion 关呼吸 ─────────────── */
{
  const { ctx, p } = await makePage(browser, { reducedMotion: 'reduce' })
  await gotoHash(p, 'today')
  await p.locator('.cc-pet__body').waitFor({ timeout: 6000 })
  const anim = await p.locator('.cc-pet__body').evaluate((el) => ({
    name: getComputedStyle(el).animationName,
    transform: getComputedStyle(el).transform,
  }))
  check('③ reduced-motion 下无呼吸动画', anim.name === 'none' && (anim.transform === 'none' || !anim.transform),
    `animationName=${anim.name} transform=${anim.transform}`)
  await ctx.close()
}

/* ── 单独场景：8s 无人操作自动收回；渲染即消费 ⇒ 服务端仍标 shown ──
   §0.5.2 定案：气泡与今天页旧卡谁先渲染谁消费，服务端频控语义不改。
   刻意落在日历页，避免今天页旧卡参与计数。 */
{
  const { ctx, p, net } = await makePage(browser, { reducedMotion: 'no-preference' })
  await gotoHash(p, 'calendar')
  await p.locator('.cc-pet__bubble-text').waitFor({ timeout: 6000 })
  await p.waitForTimeout(8500)
  const gone = await p.locator('.cc-pet__bubble-text').count()
  check('8s 收回气泡，渲染即消费仍标 shown', gone === 0 && net.shown >= 1,
    `bubble节点=${gone} shownPOST=${net.shown}`)
  await ctx.close()
}

await browser.close()
console.log(`\n棉棉探针：${failures === 0 ? '全部通过' : failures + ' 项失败'}`)
process.exit(failures > 0 ? 1 : 0)
