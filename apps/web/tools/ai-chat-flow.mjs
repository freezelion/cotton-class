#!/usr/bin/env node
/**
 * 对话页草案链路探针（只读验证：只发草案，不点「就这样」，不写业务表）。
 * 验证：打字 → send → 出现草案卡或「我没听清」降级句；失败无 toast/5xx、输入不丢。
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
const ctx = await b.newContext({ viewport: { width: 390, height: 844 } })
const p = await ctx.newPage()
const errors = []
p.on('pageerror', (e) => errors.push(e.message))

await p.goto(BASE + '#/pages/login/login', { waitUntil: 'domcontentloaded' })
await p.waitForTimeout(1200)
const ins = p.locator('input.uni-input-input')
await ins.nth(0).fill('13800138008')
await ins.nth(1).fill('demo-123456')
await p.locator('uni-button, button').filter({ hasText: '登录' }).first().click()
await p.waitForTimeout(2200)

await p.goto(BASE + '#/pages/ai-chat/ai-chat?from=classes', { waitUntil: 'domcontentloaded' })
await p.waitForTimeout(1400)
const greeting = await p.evaluate(() => document.body.innerText.includes('来自班级页'))
console.log('入口预填上下文:', greeting ? '有' : '无')

const inputs = await p.evaluate(() => Array.from(document.querySelectorAll('input')).map((e) => String(e.className || '')))
console.log('输入框:', inputs)
await p.locator('input.uni-input-input').last().fill('钢琴课 每周六 10:00 90分钟 8节')
await p.locator('.page-ai-chat__send').click()
await p.waitForTimeout(4000)

const text = await p.evaluate(() => document.body.innerText)
const hasDraft = text.includes('草案') && text.includes('就这样')
const hasDegraded = text.includes('我没听清，再说一次')
const hasToast = /请求失败|保存失败|网络不通|5\d\d/.test(text)
console.log('草案卡:', hasDraft ? '出现' : '未出现')
const cardText = await p.evaluate(() => {
  const el = document.querySelector('.page-ai-chat__draft-card')
  return el ? el.innerText.replace(/\s+/g, ' ').slice(0, 200) : ''
})
console.log('草案内容:', cardText)
console.log('关键数字齐全:', /10:00/.test(cardText) && /90/.test(cardText) && /8/.test(cardText) ? '是' : '否')
if (hasDraft) {
  await p.locator('.page-ai-chat__draft-btn--ghost').first().click()
  await p.waitForTimeout(400)
  const back = await p.evaluate(() => {
    const el = document.querySelector('input.uni-input-input')
    return el ? el.value : ''
  })
  console.log('改一下回填输入框:', back ? '有（' + back.slice(0, 60) + '）' : '无')
}
console.log('降级句:', hasDegraded ? '出现' : '未出现')
console.log('错误文案/toast:', hasToast ? '有（不合规）' : '无')
console.log('page errors:', errors.length ? errors : '无')
await ctx.close()
await b.close()
if (!hasDraft && !hasDegraded) { console.error('❌ 既没出草案也没出降级句'); process.exit(1) }
if (hasToast || errors.length) { console.error('❌ 故障可见'); process.exit(1) }
console.log('✅ 草案链路验证通过（未点确认，未写业务表）')
