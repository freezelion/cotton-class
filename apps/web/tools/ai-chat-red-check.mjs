#!/usr/bin/env node
/**
 * 红档二次确认探针（全程网络层 mock，绝不写库）：
 *   注入一个 5 slots 的草案 → agent_guard.tier_of('create_class',5)=red，
 *   第一次「就这样」只发 preview（无 confirm）并出风险行，
 *   第二次才发 confirm:true，且两次幂等键必须相同。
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
const confirmCalls = []
const RED_DRAFT = {
  ok: true,
  draft: {
    name: '红档测试课', source: 'rule', confidence: 0.9, mode: 'sessions',
    total_sessions: 10, enrolledIds: [],
    slots: [0, 1, 2, 3, 4].map((day) => ({
      days: [day], time: '10:00', duration: 90, defaultAttendeeIds: [],
    })),
  },
}
await p.route('**/api/intent/draft', (route) => route.fulfill({
  status: 200, contentType: 'application/json', body: JSON.stringify(RED_DRAFT),
}))
await p.route('**/api/intent/confirm', async (route) => {
  let body = {}
  try { body = route.request().postDataJSON() || {} } catch (e) { body = {} }
  confirmCalls.push(body)
  if (body.confirm !== true) {
    await route.fulfill({
      status: 400, contentType: 'application/json',
      body: JSON.stringify({ ok: false, code: 'E_NEEDS_CONFIRM', error: '需用户明确确认：tier=red；preview={}' }),
    })
    return
  }
  await route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({ ok: true, action: 'create_class', tier: 'red', replay: false, result: {} }),
  })
})

await p.goto(BASE + '#/pages/login/login', { waitUntil: 'domcontentloaded' })
await p.waitForTimeout(1000)
const ins = p.locator('input.uni-input-input')
await ins.nth(0).fill('13800138008'); await ins.nth(1).fill('demo-123456')
await p.locator('uni-button, button').filter({ hasText: '登录' }).first().click()
await p.waitForTimeout(2200)

await p.goto(BASE + '#/pages/ai-chat/ai-chat', { waitUntil: 'domcontentloaded' })
await p.waitForTimeout(1200)
await p.locator('input.uni-input-input').last().fill('红档测试课 每周一到周五 10:00')
await p.locator('.page-ai-chat__send').click()
await p.waitForTimeout(900)

const checks = []
const C = (name, ok, detail) => { checks.push(ok); console.log((ok ? '✓ ' : '✗ ') + name + (detail ? '：' + detail : '')) }
const text0 = await p.evaluate(() => document.body.innerText)
C('5 slots 草案渲染出风险行', text0.includes('这一步不可撤销，请确认'), text0.includes('红档测试课') ? '复述句含课名' : '课名缺失')
C('主操作是危险色', await p.locator('.page-ai-chat__draft-btn--danger').count() === 1)

await p.locator('.page-ai-chat__draft-btn--main').click()
await p.waitForTimeout(700)
const text1 = await p.evaluate(() => document.body.innerText)
C('第一次点只取预览不发 confirm:true', confirmCalls.length === 1 && confirmCalls[0].confirm !== true, JSON.stringify(confirmCalls.map((c) => c.confirm)))
C('卡上提示再确认一次', text1.includes('请再确认一次'))
C('第一次点后草案卡还在', await p.locator('.page-ai-chat__draft-card').count() === 1)

await p.locator('.page-ai-chat__draft-btn--main').click()
await p.waitForTimeout(700)
const key1 = confirmCalls[0] && confirmCalls[0].idempotency_key
const key2 = confirmCalls[1] && confirmCalls[1].idempotency_key
C('第二次点才发 confirm:true', confirmCalls.length === 2 && confirmCalls[1].confirm === true, JSON.stringify(confirmCalls.map((c) => c.confirm)))
C('两次幂等键相同', !!key1 && key1 === key2, String(key1) + ' / ' + String(key2))
C('执行后卡片标记已安排', (await p.evaluate(() => document.body.innerText)).includes('已安排'))
C('action 只用 create_class', confirmCalls.every((c) => c.action === 'create_class'))
C('page errors 无', errors.length === 0, errors.join(' | '))

await b.close()
const failed = checks.filter((x) => !x).length
console.log(failed ? `\n❌ ${failed} 项未通过` : '\n✅ 红档二次确认全部通过（网络层 mock，未写库）')
process.exit(failed ? 1 : 0)
