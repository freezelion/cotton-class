#!/usr/bin/env node
/**
 * 116/P2 养成面板 + P1 遗留修正的浏览器实测探针（不是门禁，是逐项取证）。
 *
 * A 组（§0.5.3）：清存储打开今天页 → 气泡与旧卡按 kind 互斥；四页切换只 GET 一次；
 *   点「知道了」/8s 收回后服务端仍按「渲染即消费」标 shown。
 * B 组（§2.3）：折叠头/抚摸/喂养命中区、长按 400ms 给铃、喂养 -5 铃与置灰说明、
 *   请求进行中防连点。所有 pet 接口都 mock，不碰 Demo 库。
 *
 * 用法：先让 http://localhost:8300/ 指向最新 dist/build/h5，再 node tools/pet-p2-probe.mjs
 */
import { createRequire } from 'node:module'
import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

const require = createRequire(import.meta.url)
const HOME = process.env.HOME
const BASE = process.env.COTTON_H5_BASE || 'http://localhost:8300/'
const TITLE = '这周还有三节课没有记呢'
const KIND = 'missed_streak'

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
const AXE = readFileSync(join(process.cwd(), 'node_modules/axe-core/axe.min.js'), 'utf8')

let failures = 0
function check(name, ok, detail) {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name} → ${detail}`)
  if (!ok) failures++
}

function stateOf(shells, canFeed) {
  return {
    stage: 'sprout', shells: shells, mood: 'smile', can_feed: canFeed,
    last_fed_at: null, last_pet_at: null, interact_days: 3,
  }
}

/** 登录 Demo + 清本地宠物存储；pet 接口全部 mock，建议接口按 kind 计数。 */
async function makePage(browser, options) {
  const ctx = await browser.newContext({
    viewport: { width: 390, height: 844 }, deviceScaleFactor: 1, ...(options || {}),
  })
  await ctx.addInitScript(() => {
    try { localStorage.removeItem('cotton_pet_v1') } catch (e) { /* 无痕模式忽略 */ }
  })
  const p = await ctx.newPage()
  const net = { suggestGet: 0, shown: 0, petAction: [], petState: 0 }
  p.on('request', (req) => {
    const url = req.url()
    if (/\/api\/suggestions(?:\?|$)/.test(url) && req.method() === 'GET') net.suggestGet++
    if (url.indexOf('/api/suggestions/shown') >= 0 && req.method() === 'POST') net.shown++
    if (url.indexOf('/api/pet/action') >= 0 && req.method() === 'POST') {
      try { net.petAction.push(JSON.parse(req.postData() || '{}')) } catch (e) { net.petAction.push({}) }
    }
    if (url.indexOf('/api/pet/state') >= 0 && req.method() === 'GET') net.petState++
  })

  await p.route(/\/api\/suggestions(?:\?|$)/, (route) => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({
      ok: true, items: [{ kind: KIND, title: TITLE, detail: '实测假数据', also: 0 }], limit: 3,
    }),
  }))
  await p.route('**/api/suggestions/shown', (route) => route.fulfill({
    status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true }),
  }))

  const mocked = { shells: 10, canFeed: true, delay: 0 }
  await p.route('**/api/pet/state', (route) => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({ ok: true, data: stateOf(mocked.shells, mocked.canFeed) }),
  }))
  await p.route('**/api/pet/action', async (route) => {
    const body = JSON.parse(route.request().postData() || '{}')
    if (mocked.delay) await new Promise((resolve) => setTimeout(resolve, mocked.delay))
    let gained = 0
    let message = ''
    if (body.kind === 'pet') { mocked.shells += 1; gained = 1; message = '棉棉 +1 铃' }
    if (body.kind === 'feed' && mocked.canFeed) {
      mocked.shells -= 5; gained = -5; message = '棉棉吃饱了，-5 铃'
      if (mocked.shells < 5) mocked.canFeed = false
    }
    await route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({ ok: true, data: Object.assign(stateOf(mocked.shells, mocked.canFeed),
        { gained: gained, message: message, stage_changed: false, replay: false }) }),
    })
  })

  await p.goto(BASE + '#/pages/login/login', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1200)
  const ins = p.locator('input.uni-input-input')
  if (await ins.count()) {
    await ins.nth(0).fill('13800138008')
    await ins.nth(1).fill('demo-123456')
    await p.locator('uni-button, button').filter({ hasText: '登录' }).first().click()
    await p.waitForTimeout(2400)
  }
  return { ctx, p, net, mocked }
}

async function gotoHash(p, name) {
  await p.evaluate((n) => { location.hash = '#/pages/' + n + '/' + n }, name)
  await p.waitForTimeout(700)
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true })

/* ── A 组：P1 遗留修正 ─────────────────────────────── */
{
  const { ctx, p, net } = await makePage(browser)
  await gotoHash(p, 'today')
  await p.locator('.cc-pet__bubble-text').waitFor({ timeout: 6000 })
  const bubbleText = await p.locator('.cc-pet__bubble-text').textContent()
  const cards = await p.locator('.page-today__suggestion').count()
  check('A1 今天页冒气泡', bubbleText.indexOf(TITLE) >= 0, `气泡=${bubbleText}`)
  check('A2 同一 kind 旧卡不同时显示（互斥）', cards === 0, `旧卡节点=${cards}`)
  check('A3 渲染即消费：气泡出现即标 shown', net.shown >= 1, `shownPOST=${net.shown}`)

  for (const name of ['calendar', 'classes', 'me', 'today', 'calendar', 'classes']) {
    await gotoHash(p, name)
  }
  check('A4 四页来回切只 GET 一次建议', net.suggestGet === 1,
    `GET /api/suggestions = ${net.suggestGet} 次`)

  // 点「知道了」：气泡收回 + 本地不再显示
  await gotoHash(p, 'today')
  await p.locator('.cc-pet__body').waitFor({ timeout: 5000 })
  if (await p.locator('.cc-pet__bubble-text').count()) await p.locator('.cc-pet__ok').click()
  await p.waitForTimeout(300)
  const stored = await p.evaluate(() => {
    try { return JSON.parse(localStorage.getItem('cotton_pet_v1') || '{}') } catch (e) { return {} }
  })
  check('A5 知道了：气泡收回 + 本地按 kind 不再显示',
    (await p.locator('.cc-pet__bubble-text').count()) === 0 &&
    (stored.dismissed || []).indexOf(KIND) >= 0,
    `dismissed=${JSON.stringify(stored.dismissed)} shownPOST=${net.shown}`)
  await ctx.close()
}

/* ── A 组续：8 秒自动收回，服务端仍标 shown ─────────── */
{
  const { ctx, p, net } = await makePage(browser)
  await gotoHash(p, 'calendar')
  await p.locator('.cc-pet__bubble-text').waitFor({ timeout: 6000 })
  await p.waitForTimeout(8500)
  const gone = (await p.locator('.cc-pet__bubble-text').count()) === 0
  check('A6 8s 收回气泡，服务端仍标 shown（渲染即消费）',
    gone && net.shown >= 1, `气泡节点=${gone ? 0 : '仍在'} shownPOST=${net.shown}`)
  await ctx.close()
}

/* ── B 组：养成面板 ─────────────────────────────────── */
{
  const { ctx, p, net, mocked } = await makePage(browser)
  await p.goto(BASE + '#/pages/ai-chat/ai-chat', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1200)
  await p.locator('.page-ai-chat__care-head').click()
  await p.locator('.page-ai-chat__care-feed').waitFor({ timeout: 4000 })
  const rects = {}
  for (const sel of ['care-head', 'care-tap', 'care-feed']) {
    rects[sel] = await p.locator('.page-ai-chat__' + sel).evaluate((el) => {
      const r = el.getBoundingClientRect()
      return { w: Math.round(r.width), h: Math.round(r.height) }
    })
  }
  check('B1 折叠头/抚摸/喂养命中区 ≥44×44',
    Object.values(rects).every((r) => r.w >= 44 && r.h >= 44), JSON.stringify(rects))

  // 展开态也过一遍 axe（ai-chat-check 只覆盖默认收起态）
  await p.evaluate(AXE)
  const axeRes = await p.evaluate(async () => {
    const r = await window.axe.run(document, {
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] },
    })
    return r.violations.map((v) => v.id + '(' + v.nodes.length + ')')
  })
  check('B1b 展开态 axe 违规为 0', axeRes.length === 0, JSON.stringify(axeRes))

  // 长按 450ms → pet 给铃 + wink + 数字变化
  const box = await p.locator('.page-ai-chat__care-tap').boundingBox()
  await p.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await p.mouse.down()
  await p.waitForTimeout(450)
  let winkSeen = false
  try {
    await p.waitForFunction(() => {
      const el = document.querySelector('.page-ai-chat__care-img')
      return !!el && el.outerHTML.indexOf('wink.webp') >= 0
    }, { timeout: 1200 })
    winkSeen = true
  } catch (e) { /* 下面按失败报实测值 */ }
  await p.mouse.up()
  await p.waitForTimeout(250)
  const afterPet = await p.locator('.page-ai-chat__care-count').textContent()
  check('B2 长按 400ms 抚摸：一次 pet 请求 + 表情 wink + 铃数变化',
    net.petAction.filter((b) => b.kind === 'pet').length === 1 && winkSeen &&
    afterPet.indexOf('11') >= 0,
    `pet请求=${net.petAction.filter((b) => b.kind === 'pet').length} wink=${winkSeen} 铃=${afterPet}`)

  // 喂养 → -5 铃 + celebrate + 文案
  await p.locator('.page-ai-chat__care-feed').click()
  await p.waitForTimeout(250)
  const afterFeed = await p.locator('.page-ai-chat__care-count').textContent()
  const hint = await p.locator('.page-ai-chat__care-hint').textContent()
  let celebrateSeen = false
  try {
    await p.waitForFunction(() => {
      const el = document.querySelector('.page-ai-chat__care-img')
      return !!el && el.outerHTML.indexOf('celebrate.webp') >= 0
    }, { timeout: 1200 })
    celebrateSeen = true
  } catch (e) { /* 下面按失败报实测值 */ }
  check('B3 喂养：-5 铃 + celebrate + 「吃饱了」文案',
    net.petAction.some((b) => b.kind === 'feed') && afterFeed.indexOf('6') >= 0 &&
    hint.indexOf('吃饱了') >= 0 && celebrateSeen,
    `feed请求=${net.petAction.some((b) => b.kind === 'feed')} 铃=${afterFeed} 文案=${hint} celebrate=${celebrateSeen}`)

  // 不可喂：置灰 + 文字说明，点了不静默
  mocked.shells = 2
  mocked.canFeed = false
  mocked.delay = 0
  await p.reload({ waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1200)
  await p.locator('.page-ai-chat__care-head').click()
  await p.locator('.page-ai-chat__care-feed').waitFor({ timeout: 4000 })
  const off = await p.locator('.page-ai-chat__care-feed').evaluate(
    (el) => el.className.indexOf('page-ai-chat__care-feed--off') >= 0)
  const noText = await p.locator('.page-ai-chat__care-no').textContent()
  // aria-disabled 只表达视觉置灰，DOM 上仍可点（我们的处理器会给出理由）
  await p.locator('.page-ai-chat__care-feed').click({ force: true })
  await p.waitForTimeout(150)
  const hintAfterClick = await p.locator('.page-ai-chat__care-hint').textContent()
  check('B4 不可喂置灰 + 说明文字 + 点击给出理由',
    off && noText.indexOf('还差 3 铃') >= 0 && hintAfterClick.indexOf('还差 3 铃') >= 0,
    `置灰=${off} 说明=${noText} 点击后提示=${hintAfterClick}`)

  // 请求进行中防连点（失败也恢复）：mock 500ms 延迟，连点两次只发一次
  mocked.shells = 20
  mocked.canFeed = true
  mocked.delay = 500
  await p.reload({ waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1200)
  await p.locator('.page-ai-chat__care-head').click()
  await p.locator('.page-ai-chat__care-feed').waitFor({ timeout: 4000 })
  const before = net.petAction.filter((b) => b.kind === 'feed').length
  // 同步派发两次 click：Playwright 的 click() 会等 aria-disabled 解除，反而把连点变成顺序点击
  await p.locator('.page-ai-chat__care-feed').evaluate((el) => {
    el.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    el.dispatchEvent(new MouseEvent('click', { bubbles: true }))
  })
  await p.waitForTimeout(1000)
  const after = net.petAction.filter((b) => b.kind === 'feed').length
  const stillEnabled = await p.locator('.page-ai-chat__care-feed').evaluate(
    (el) => el.className.indexOf('--off') < 0)
  check('B5 请求进行中防连点，完成后按钮恢复可点',
    after - before === 1 && stillEnabled, `feed请求增量=${after - before} 恢复=${stillEnabled}`)
  await ctx.close()
}

await browser.close()
console.log(`\nP2 探针：${failures === 0 ? '全部通过' : failures + ' 项失败'}`)
process.exit(failures > 0 ? 1 : 0)
