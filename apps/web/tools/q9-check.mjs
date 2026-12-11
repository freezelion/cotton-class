#!/usr/bin/env node
/**
 * Q9 三条操作逻辑浏览器探针：
 *   Q9-1 今天页卡片两层（标题层可点、细节层默认收起）
 *   Q9-2 卡片无独立保存按钮，点卡片 / 点总览「未打卡」都进共用 session-dialog
 *   Q9-3 四个 tab 都有总览条；班级页旧意图入口改跳对话页
 * 用法：node tools/q9-check.mjs
 */
import { createRequire } from 'node:module'
import { join } from 'node:path'
import { existsSync, readdirSync } from 'node:fs'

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
const b = await chromium.launch({ executablePath: CHROME, headless: true })
const p = await b.newPage({ viewport: { width: 390, height: 844 } })
const errors = []
p.on('pageerror', (e) => errors.push(e.message))
const go = async (route) => { await p.goto(BASE + '#/pages/' + route, { waitUntil: 'domcontentloaded' }); await p.waitForTimeout(1400) }

await p.goto(BASE + '#/pages/login/login', { waitUntil: 'domcontentloaded' })
await p.waitForTimeout(1000)
const ins = p.locator('input.uni-input-input')
await ins.nth(0).fill('13800138008'); await ins.nth(1).fill('demo-123456')
await p.locator('uni-button, button').filter({ hasText: '登录' }).first().click()
await p.waitForTimeout(2200)

const checks = []
const C = (name, ok, detail) => { checks.push(ok); console.log((ok ? '✓ ' : '✗ ') + name + (detail ? '：' + detail : '')) }

/** 演示家庭今天没有课次 → 用网络层注入一张假课次，纯前端验证，不写数据库。 */
const d = new Date()
const TODAY = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0')
let injected = false
const injectSession = async (route) => {
  injected = true
  await route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      ok: true,
      sessions: [{
        id: 'q9-probe-session', class_id: 4, class_name: 'E2E测试班',
        plan_date: TODAY, plan_time: '18:00', duration_min: 60,
        source: 'manual', attendees: [], attended_count: 0,
        enrolled_students: [{ id: 'q9-probe-member', name: '小棉' }],
        default_attendee_ids: ['q9-probe-member'],
      }],
      count: 1, from: TODAY, to: TODAY,
    }),
  })
}
await p.route('**/api/sessions*', injectSession)

await go('today/today')
const cardCount = await p.locator('.page-today__card').count()
C('Q9-1 假课次已渲染成卡片', injected && cardCount === 1, '卡片 ' + cardCount + ' 个')
const saveCount = await p.locator('.page-today__save').count()
const detailCount = await p.locator('.page-today__card-detail').count()
C('Q9-2 今天页卡片无独立保存按钮', saveCount === 0, '保存按钮 ' + saveCount + ' 个')
C('Q9-1 细节层默认收起', detailCount === 0, '展开层 ' + detailCount + ' 个')

if (cardCount) {
  await p.locator('.page-today__card-head').first().click()
  await p.waitForTimeout(500)
  const dialog = await p.locator('.cc-session').count()
  const expanded = await p.locator('.page-today__card-detail').count()
  // ★ 2026-12-11 Hermes 复核后改：一次点击 = 一个动作。
  //   点标题层**只**打开共用的 session-dialog；细节层已删除（与弹窗内容完全重复）。
  C('Q9-1 点标题层不再顺带展开重复的细节层', expanded === 0, '展开层 ' + expanded + ' 个')
  C('Q9-2 点卡片打开共用 session-dialog', dialog === 1, '弹窗 ' + dialog + ' 个')
  // 弹窗里必须真的有打卡区（打卡入口唯一在课次详情里）
  const chipLabel = await p.locator('.cc-session__hint').first().innerText().catch(() => '')
  C('Q9-2 打卡在共用弹窗里', chipLabel.includes('已打卡'), chipLabel)
  await p.locator('.cc-session uni-button, .cc-session button').filter({ hasText: '关闭' }).first().click()
  await p.waitForTimeout(300)
  // Q9-3 点「未打卡」→ 回今天页并弹第一个未打卡课次
  await p.locator('.cc-overview__item--alert').click()
  await p.waitForTimeout(900)
  const dialog2 = await p.locator('.cc-session').count()
  C('Q9-3 点未打卡定位到课次详情', dialog2 === 1, '弹窗 ' + dialog2 + ' 个')
}

await p.unroute('**/api/sessions*', injectSession)

for (const [name, route] of [['今天', 'today/today'], ['日历', 'calendar/calendar'], ['班级', 'classes/classes'], ['我的', 'me/me']]) {
  await go(route)
  const bar = await p.locator('.cc-overview').count()
  const barText = bar ? await p.locator('.cc-overview').innerText() : ''
  C('Q9-3 ' + name + '页有总览条', bar === 1 && /节课/.test(barText) && /没打卡/.test(barText) && /待确认/.test(barText), barText.replace(/\s+/g, ' '))
}

await go('classes/classes')
await p.locator('.page-classes__intent').click()
await p.waitForTimeout(600)
const hash = await p.evaluate(() => location.hash)
C('班级页旧意图入口改跳对话页', hash.indexOf('ai-chat') >= 0 && hash.indexOf('from=classes') >= 0, hash)

C('page errors 无', errors.length === 0, errors.join(' | '))
await b.close()
const failed = checks.filter((x) => !x).length
console.log(failed ? `\n❌ ${failed} 项未通过` : '\n✅ Q9 三条全部通过')
process.exit(failed ? 1 : 0)
