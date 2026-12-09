#!/usr/bin/env node
/** UX 走查：真浏览器把全流程走一遍，记录"迷惑点/死路/重复操作"清单。
 *  不修任何东西，只产出证据（截图 + JSON 报告）。
 */
import { createRequire } from 'node:module'
import { existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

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
  throw new Error('未找到 Playwright（npx 缓存或 node_modules）')
}
const { chromium } = loadPlaywright()
const CHROME = process.env.COTTON_CHROME || join(
  HOME, 'Library/Caches/ms-playwright/chromium-1248/chrome-mac-arm64',
  'Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing')
const BASE = process.env.COTTON_H5_BASE || 'http://localhost:8300/'
const OUT = join(HOME, 'Documents/cotton-class-taskbooks/ux-review')
mkdirSync(OUT, { recursive: true })

const findings = []
const F = (sev, area, what, evidence) => { findings.push({ sev, area, what, evidence }); console.log(`[${sev}] ${area}: ${what}`) }

const b = await chromium.launch({ executablePath: CHROME, headless: true })
const ctx = await b.newContext({ viewport: { width: 390, height: 844 } })
const p = await ctx.newPage()
const btn = (page, t) => page.locator('uni-button, button').filter({ hasText: t }).first()
const shot = async (n) => { await p.screenshot({ path: join(OUT, n) }); return n }

try {
  // ── 1. 注册：是否讲清"一家一号"和 PIN ──
  await p.goto(BASE + '#/pages/register/register', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1200)
  const regText = await p.evaluate(() => document.body.innerText)
  F('info', '注册', '首屏是否解释 PIN=生日', /生日|PIN/.test(regText) ? '有提及' : '未提及')
  await shot('01-注册第1步.png')

  // ── 2. 登录演示账号 ──
  await p.goto(BASE + '#/pages/login/login', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1000)
  const ins = p.locator('input.uni-input-input')
  await ins.nth(0).fill('13800138008'); await ins.nth(1).fill('demo-123456')
  await btn(p, '登录').click(); await p.waitForTimeout(2000)
  F('info', '登录', '登录后落在哪', await p.evaluate(() => location.hash))

  // ── 3. 我是谁 ──
  await p.goto(BASE + '#/pages/whoami/whoami', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1500)
  await shot('02-我是谁.png')
  const whoText = await p.evaluate(() => document.body.innerText)
  F('info', '我是谁', '是否有"选我/选孩子"的语义说明', /点一下|选|谁/.test(whoText) ? '有' : '无')
  // 点小棉头像 → 键盘输生日 PIN 0304（2016-03-04）
  await p.locator('.page-whoami__cell').filter({ hasText: '小棉' }).first().click()
  await p.waitForTimeout(600)
  await shot('02b-我是谁-PIN键盘.png')
  for (const d of ['0', '3', '0', '4']) {
    await p.locator('uni-view, uni-button').filter({ hasText: new RegExp('^' + d + '$') }).last().click()
    await p.waitForTimeout(120)
  }
  await p.waitForTimeout(1500)
  F('info', '我是谁', 'PIN 后进到', await p.evaluate(() => location.hash))

  // ── 4. 我的页：新增成员弹窗是否自动弹出（用户报的问题3）──
  await p.goto(BASE + '#/pages/me/me', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1500)
  const maskVisible = await p.locator('.u-sheet__mask').count()
  const dialogVisible = await p.locator('.cc-member').count()
  F(maskVisible > 0 ? 'P0' : 'ok', '我的页', `进入即弹出新增成员（遮罩=${maskVisible} 面板=${dialogVisible}）`, await shot('03-我的页-弹窗.png'))
  // 点取消看是否消失
  if (dialogVisible > 0) {
    const cancel = p.locator('.cc-member').locator('uni-button, button').filter({ hasText: '取消' }).first()
    if (await cancel.count()) { await cancel.click(); await p.waitForTimeout(600) }
    const still = await p.locator('.cc-member').count()
    F(still > 0 ? 'P0' : 'ok', '我的页', `点取消后弹窗仍存在=${still > 0}`, await shot('04-取消后.png'))
  }

  // ── 5. 建课向导：步骤2与步骤3的"选人"重复（用户报的问题1）──
  await p.goto(BASE + '#/pages/classes/classes', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1200)
  const hasNew = await btn(p, '新增').count()
  if (hasNew) { await btn(p, '新增').click(); await p.waitForTimeout(800) }
  const step1 = await p.evaluate(() => document.body.innerText)
  await shot('05-向导步骤1.png')
  F('info', '建课向导', '步骤1 是否有"什么情况怎么填"的介绍', /灵活|多个时段|固定|共用|分开/.test(step1) ? '有' : '无（用户要求加）')
  const wizIns = p.locator('.cc-wizard input.uni-input-input')
  if (await wizIns.count()) await wizIns.nth(0).fill('UX走查课')
  await btn(p, '下一步').click(); await p.waitForTimeout(700)
  const step2 = await p.evaluate(() => document.body.innerText)
  await shot('06-向导步骤2-时段与人.png')
  const s2hasPerson = /默认谁来|谁来/.test(step2)
  F('info', '建课向导', `步骤2 出现"选人"文案=${s2hasPerson}`, step2.match(/.{0,20}(默认谁来|谁来).{0,20}/)?.[0] || '')
  await btn(p, '下一步').click(); await p.waitForTimeout(700)
  const step3 = await p.evaluate(() => document.body.innerText)
  await shot('07-向导步骤3-又选人.png')
  const s3hasPerson = /谁在上/.test(step3)
  F(s2hasPerson && s3hasPerson ? 'P0' : 'ok', '建课向导', `两步都让选人（步骤2=${s2hasPerson} 步骤3=${s3hasPerson}）——用户明确困惑`, '')
  await btn(p, '下一步').click(); await p.waitForTimeout(700)
  await shot('08-向导步骤4-确认.png')
  const step4 = await p.evaluate(() => document.body.innerText)
  F('info', '建课向导', '确认页回显内容', step4.slice(0, 160).replace(/\n/g, ' | '))

  // ── 6. 今天页空态 / 首课引导 ──
  await p.goto(BASE + '#/pages/today/today', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1500)
  await shot('09-今天页.png')
  const todayText = await p.evaluate(() => document.body.innerText)
  F('info', '今天页', '空态/引导文案', todayText.slice(0, 120).replace(/\n/g, ' | '))

  // ── 7. 日历 ──
  await p.goto(BASE + '#/pages/calendar/calendar', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1500)
  await shot('10-日历.png')

  // ── 8. 班级卡信息密度 ──
  await p.goto(BASE + '#/pages/classes/classes', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1500)
  await shot('11-班级列表.png')
  const clsText = await p.evaluate(() => document.body.innerText)
  F('info', '班级列表', '是否说明共享池含义', /共用|共享|⇄/.test(clsText) ? '有标记' : '无说明')

  // ── 8b. §114 新增断言：页头渐变 / 班级卡插画 banner / 旧色残留 ──
  await p.goto(BASE + '#/pages/today/today', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1500)
  const heroBg = await p.evaluate(() => {
    const el = document.querySelector('.u-hero')
    return el ? getComputedStyle(el).backgroundImage : ''
  })
  F(/gradient/.test(heroBg) ? 'ok' : 'P0', '§114页头', `页头渐变 backgroundImage=${heroBg.slice(0, 90)}`, await shot('12b-页头渐变.png'))

  await p.goto(BASE + '#/pages/classes/classes', { waitUntil: 'domcontentloaded' })
  await p.waitForTimeout(1800)
  const banner = await p.evaluate(async () => {
    // uni-app 的 <image> 在 H5 是 uni-image 包装组件：取真实图片 URL，用探针图解码验 naturalWidth>0
    const el = document.querySelector('.cc-classcard__banner-img')
    if (!el) return 'no-cover'
    let url = el.getAttribute('src') || ''
    if (!url) {
      const inner = el.querySelector('img, div[style*="background-image"]')
      if (!inner) return 'no-url'
      url = inner.getAttribute('src')
        || (getComputedStyle(inner).backgroundImage.match(/url\("?([^")]+)"?\)/) || [])[1]
        || ''
    }
    if (!url) return 'no-url'
    return await new Promise((resolve) => {
      const probe = new Image()
      probe.onload = () => resolve('loaded naturalWidth=' + probe.naturalWidth)
      probe.onerror = () => resolve('broken')
      probe.src = url
      setTimeout(() => resolve('timeout'), 8000)
    })
  })
  F(/^loaded naturalWidth=\d+$/.test(banner) ? 'ok' : 'P0', '§114班级卡', `插画 banner 图加载=${banner}`, '')

  const OLD_COLOR = /#(F7F5F1|8B929C|5A6069|1F2328|FDF3E0)/i
  const colorHits = []
  const walkSrc = (dir) => {
    for (const name of readdirSync(dir)) {
      const full = join(dir, name)
      if (statSync(full).isDirectory()) walkSrc(full)
      else if (/\.(vue|js|scss|css|json)$/.test(name)) {
        if (OLD_COLOR.test(readFileSync(full, 'utf8'))) {
          colorHits.push(full.split(/[/\\]src[/\\]/)[1] || full)
        }
      }
    }
  }
  walkSrc(fileURLToPath(new URL('../src', import.meta.url)))
  F(colorHits.length === 0 ? 'ok' : 'P0', '§114色板', `旧色残留 grep=${colorHits.length}`, colorHits.join(', ').slice(0, 200))

  // ── 9. tabBar 导航一致性 ──
  const tabs = await p.locator('uni-tabbar').count()
  F('info', '导航', `tabBar 存在=${tabs > 0}`, '')
} catch (e) {
  F('P0', '走查中断', String(e.message).slice(0, 200), '')
} finally {
  writeFileSync(join(OUT, 'findings.json'), JSON.stringify(findings, null, 1))
  await b.close()
}
console.log(`\n共 ${findings.length} 条，报告: ${OUT}/findings.json`)
