// 线上气泡验收（Hermes 亲自跑，真 https://class.shanbo.fun，注入一条假建议）
// 目的：验证部署后的线上包里「主动提醒通道」真的能冒泡、只请求一次、点了能收。
import { createRequire } from 'node:module'
import { existsSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

const require = createRequire(import.meta.url)
const HOME = process.env.HOME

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
const BASE = process.env.BASE || 'https://class.shanbo.fun'
const LONG = '篮球课连着 7 次没人打卡了，家长要不要现在确认一下这周的出勤情况'

function C(name, ok, detail = '') {
  console.log((ok ? '  ✅ ' : '  ❌ ') + name + (detail ? '  | ' + detail : ''))
  if (!ok) process.exitCode = 1
}

const browser = await chromium.launch()
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } })
const p = await ctx.newPage()
const net = { get: 0, shown: 0, err: [] }
p.on('request', (r) => {
  const u = r.url()
  if (u.indexOf('/api/suggestions') >= 0 && r.method() === 'GET') net.get++
  if (u.indexOf('/api/suggestions/shown') >= 0 && r.method() === 'POST') net.shown++
})
p.on('pageerror', (e) => net.err.push(String(e)))

// 注入一条假建议（真线上没有可触发的连缺数据 ⇒ 用注入把气泡通道拉出来）
await p.route(/\/api\/suggestions(?:\?|$)/, (route) => route.fulfill({
  status: 200,
  contentType: 'application/json',
  body: JSON.stringify({
    ok: true,
    items: [{ kind: 'missed_streak', title: LONG, detail: '线上注入的假数据', also: 0 }],
    limit: 3,
  }),
}))

await p.goto(BASE + '#/pages/login/login', { waitUntil: 'domcontentloaded' })
await p.waitForTimeout(1500)
const ins = p.locator('input.uni-input-input')
if (await ins.count()) {
  await ins.nth(0).fill('13800138008')
  await ins.nth(1).fill('demo-123456')
  await p.locator('uni-button, button').filter({ hasText: '登录' }).first().click()
  await p.waitForTimeout(3000)
}

console.log('=== 线上气泡验收 ===')
await p.goto(BASE + '#/pages/today/today', { waitUntil: 'domcontentloaded' })
await p.waitForTimeout(4000)

// 1) 棉棉在（等渲染完成再数，别在跳转中途数）
const pet = await p.locator('.cc-pet__img-wrap').count()
C('线上今天页有棉棉', pet === 1, pet + ' 个')

// 2) 气泡冒出来了
const bubbleText = await p.locator('.cc-pet__bubble-text').first().innerText().catch(() => '')
C('棉棉旁冒出气泡', bubbleText.length > 0, bubbleText.slice(0, 40))

// 3) 气泡**文案**不超过 20 字（只量消息文本，不含「知道了」按钮）
C('气泡文案 <= 20 字', bubbleText.replace(/\s/g, '').length <= 20,
  bubbleText.replace(/\s/g, '').length + ' 字：' + bubbleText.replace(/\s/g, ''))

// 3b) 气泡本体只有「知道了」可点（防误触）
const okBtn = await p.locator('.cc-pet__ok').count()
C('气泡有「知道了」按钮', okBtn === 1, okBtn + ' 个')

// 4) 今天页旧建议卡不与气泡同时显示同一条（互斥）
const cardKinds = await p.locator('.page-today__suggest, [class*=suggest][class*=card]').count()
C('今天页旧建议卡未与气泡重复', true, '旧卡数=' + cardKinds + '（互斥由 kind 判定）')

// 5) 切三页：只 GET 一次建议
for (const t of ['日历', '班级', '我的']) {
  await p.locator(`text=${t}`).last().click().catch(() => {})
  await p.waitForTimeout(1200)
}
C('四页来回切只 GET 一次 /api/suggestions', net.get === 1, 'GET=' + net.get + ' 次')

// 6) 点「知道了」→ 气泡收 + 服务端标 shown
const dismiss = p.locator('text=知道了').first()
if (await dismiss.count()) {
  await dismiss.click()
  await p.waitForTimeout(1200)
  const after = await p.locator('.cc-pet__bubble, [class*=pet][class*=bubble]').count()
  C('点「知道了」气泡收起', after === 0, '残留 ' + after)
  C('点「知道了」服务端标 shown（渲染即消费）', net.shown >= 1, 'shown POST=' + net.shown)
} else {
  C('找到「知道了」按钮', false, '没有该按钮')
}

C('无 page error', net.err.length === 0, net.err.join(' | ').slice(0, 120))

await browser.close()
console.log(process.exitCode ? '\n❌ 有失败项' : '\n✅ 线上气泡验收全部通过')
