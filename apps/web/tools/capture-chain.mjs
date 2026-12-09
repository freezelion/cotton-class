#!/usr/bin/env node
/**
 * §113 §6 §8 全链截图验收（S5b-3）。
 *
 * 真跑 Playwright chromium：注册(选动物) → 我是谁 → 建课 → 打卡(彩纸) →
 * 班级卡(果汁瓶) → 日历；重拍 13 张 + 新增 3 张，附 reduced-motion 与对比度扫描。
 *
 * 用法（需先起后端 :8300 与 `npm run dev:h5` :5173）：
 *   node apps/web/tools/capture-chain.mjs
 * 输出：~/Documents/cotton-class-taskbooks/shots/*.png 与 chain-diag/
 */
import { createRequire } from 'node:module'
import { existsSync, mkdirSync, readdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const require = createRequire(import.meta.url)
const HOME = process.env.HOME
const BASE = process.env.COTTON_H5_BASE || 'http://localhost:5173/'
const SHOTS = join(HOME, 'Documents/cotton-class-taskbooks/shots')
const PRE = join(SHOTS, 'pre-114')
const DIAG = join(HOME, 'Documents/cotton-class-taskbooks/chain-diag')
const CHROME = process.env.COTTON_CHROME || join(
  HOME, 'Library/Caches/ms-playwright/chromium-1248/chrome-mac-arm64',
  'Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing')

/** 复用本机已缓存的 Playwright（npx 缓存或项目依赖），不向仓库新增依赖。 */
function loadPlaywright() {
  for (const id of ['playwright', 'playwright-core']) {
    try { return require(id) } catch (err) { /* 继续找 */ }
  }
  const npxRoot = join(HOME, '.npm/_npx')
  if (existsSync(npxRoot)) {
    for (const dir of readdirSync(npxRoot)) {
      for (const pkg of ['playwright', 'playwright-core']) {
        const path = join(npxRoot, dir, 'node_modules', pkg)
        if (existsSync(path)) return require(path)
      }
    }
  }
  throw new Error('未找到 Playwright：请在本机 npx 缓存或 node_modules 安装后重试')
}

const { chromium } = loadPlaywright()
const shotList = []
const logs = []
function log(text) {
  const line = '[' + new Date().toISOString() + '] ' + text
  logs.push(line)
  console.log(line)
}
async function shot(page, name, locator) {
  const path = join(SHOTS, name)
  if (locator) await locator.screenshot({ path })
  else await page.screenshot({ path })
  shotList.push(path)
  log('SHOT ' + name)
}
const btn = (page, text) => page.locator('uni-button, button').filter({ hasText: text }).first()
async function gotoPage(page, route, ready) {
  await page.goto(BASE + '#' + route, { waitUntil: 'domcontentloaded' })
  await page.waitForSelector(ready, { timeout: 20000 })
  await page.waitForTimeout(350)
}
function assert(cond, label) {
  if (!cond) throw new Error('ASSERT_FAIL ' + label)
  log('ASSERT_OK ' + label)
}

/** 浏览器端对比度扫描：所有可见文字节点 vs 有效背景色，列出 <4.5:1。 */
function contrastScan() {
  const parse = (input) => {
    const m = String(input || '').match(/rgba?\(([^)]+)\)/)
    if (!m) return null
    const p = m[1].split(',').map(v => parseFloat(v))
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }
  }
  const lum = (c) => {
    const f = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4) }
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b)
  }
  const ratio = (a, b) => {
    const x = lum(a), y = lum(b)
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)
  }
  const blend = (fg, bg) => ({
    r: fg.r * fg.a + bg.r * (1 - fg.a),
    g: fg.g * fg.a + bg.g * (1 - fg.a),
    b: fg.b * fg.a + bg.b * (1 - fg.a), a: 1,
  })
  const white = { r: 255, g: 255, b: 255, a: 1 }
  const out = []
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  while (walker.nextNode()) {
    const node = walker.currentNode
    const text = (node.nodeValue || '').trim()
    if (!text) continue
    const el = node.parentElement
    if (!el || /^(SCRIPT|STYLE)$/.test(el.tagName)) continue
    const cs = getComputedStyle(el)
    if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) continue
    const rect = el.getBoundingClientRect()
    if (!rect.width || !rect.height) continue
    let fg = parse(cs.color)
    let bg = null
    let cur = el
    while (cur) {
      const candidate = parse(getComputedStyle(cur).backgroundColor)
      if (candidate && candidate.a > 0) { bg = candidate; break }
      cur = cur.parentElement
    }
    if (!fg || !bg) continue
    fg = fg.a < 1 ? blend(fg, bg) : fg
    bg = bg.a < 1 ? blend(bg, white) : bg
    const value = ratio(fg, bg)
    if (value < 4.5) {
      out.push({
        text: text.slice(0, 30),
        fg: cs.color, bg: cs.backgroundColor,
        ratio: Math.round(value * 100) / 100,
        cls: String(el.className || el.parentElement?.className || '').slice(0, 70),
      })
    }
  }
  return out
}

/** 今天页打卡：KeepAlive 缓存可能先渲染旧课次，等目标班级卡片真正出现再点。 */
async function checkIn(page, className, total) {
  for (let attempt = 0; attempt < 2; attempt++) {
    await gotoPage(page, '/pages/today/today', '.page-today__card')
    const card = page.locator('.page-today__card').filter({ hasText: className })
    try {
      await card.waitFor({ timeout: 6000 })
      await card.locator('button').filter({ hasText: '保存' }).click()
      return
    } catch (err) {
      log('CHECKIN_RETRY ' + className + ' (' + total + ') attempt=' + attempt)
      await page.reload({ waitUntil: 'domcontentloaded' })
      await page.waitForTimeout(500)
    }
  }
  throw new Error('找不到课次卡片：' + className)
}

async function createClass(page, name, total, weekdayName) {
  await gotoPage(page, '/pages/classes/classes', '.page-classes')
  await btn(page, '新增').click()
  await page.waitForSelector('.cc-wizard')
  // 第1步：名字
  await page.locator('.cc-wizard input.uni-input-input').nth(0).fill(name)
  await btn(page, '下一步').click()
  await page.waitForTimeout(200)
  // 第2步：选今天对应的星期
  await page.locator('.cc-wizard__days .u-chip').filter({ hasText: weekdayName }).first().click()
  await btn(page, '下一步').click()
  await page.waitForTimeout(200)
  // 第3步：上课人 + 总节数
  await page.locator('.cc-wizard__enrolled .u-chip').filter({ hasText: '小棉' }).first().click()
  await page.locator('.cc-wizard input.uni-input-input').nth(0).fill(String(total))
  await btn(page, '下一步').click()
  await page.waitForTimeout(200)
  // 第4步：建课
  await btn(page, '完成，建课').click()
  await page.waitForSelector('.cc-wizard', { state: 'detached', timeout: 15000 })
  await page.waitForTimeout(400)
}

async function main() {
  if (!existsSync(CHROME)) throw new Error('Chrome 不存在：' + CHROME)
  mkdirSync(DIAG, { recursive: true })
  const oldShots = readdirSync(SHOTS).filter(f => f.endsWith('.png'))
  assert(oldShots.length >= 16 && existsSync(join(PRE, oldShots[0])), '旧 16 张已备份到 pre-114')

  const browser = await chromium.launch({ executablePath: CHROME, headless: true })
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 })
  const page = await context.newPage()
  page.on('pageerror', err => log('PAGE_ERR ' + err.message))
  const weekdayName = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][new Date().getDay()]

  // ── 登录页 / 注册 ─────────────────────────────────
  await page.goto(BASE, { waitUntil: 'networkidle' })
  await page.waitForSelector('input.uni-input-input')
  await shot(page, '01-登录页.png')

  await gotoPage(page, '/pages/register/register', 'input.uni-input-input')
  const reg = page.locator('input.uni-input-input')
  // ⚠️ 手机号必须**每次运行唯一**（库是持久化的）：固定号第二次跑会撞
  //    「409 手机号已注册」→ 提交失败 → 页面不跳转 → waitForURL 超时，
  //    看起来像注册功能坏了，其实是测试数据污染。
  const uniqPhone = '138' + String(Date.now()).slice(-8)
  await reg.nth(0).fill(uniqPhone)
  await reg.nth(1).fill('abc12345')
  await reg.nth(2).fill('abc12345')
  await reg.nth(3).fill('截图验收家庭')
  await btn(page, '下一步').click()
  await page.waitForSelector('.page-register__animals')
  await page.waitForTimeout(300)
  await shot(page, '02-注册第2步.png')
  await page.locator('.page-register__animal').nth(4).click() // 🦄
  await shot(page, '22-动物选择器.png')
  assert(await page.locator('.page-register__animal--on').count() === 1, '动物选择器选中态唯一')

  await page.locator('.page-register__member input.uni-input-input').first().fill('小棉')
  await page.locator('.page-register__relations .u-chip').filter({ hasText: '妈妈' }).first().click()
  // H5 uni-picker 是虚拟滚轮，Playwright 无法可靠点选；直接写页面组件响应式数据（仍走真实提交接口）
  await page.evaluate(() => {
    let c = document.querySelector('.page-register').__vueParentComponent
    while (c && !(c.data && c.data.members)) c = c.parent
    if (!c) throw new Error('找不到注册页组件实例')
    c.data.members[0].birthDate = '2018-05-20'
  })
  await page.waitForTimeout(200)
  await btn(page, '注册').click()
  await page.waitForURL(/register-success/, { timeout: 15000 })
  log('REGISTER_OK')

  // ── 我是谁 ───────────────────────────────────────
  await gotoPage(page, '/pages/whoami/whoami', '.page-whoami__avatar')
  await shot(page, '03-我是谁.png')
  assert((await page.locator('.page-whoami__avatar-text').first().innerText()).includes('🦄'), '我是谁展示动物 emoji 头像')
  await page.locator('.page-whoami__skip').click()
  await page.waitForSelector('.page-today')

  // ── 建课向导（41 节）─────────────────────────────
  await gotoPage(page, '/pages/classes/classes', '.page-classes')
  await btn(page, '新增').click()
  await page.waitForSelector('.cc-wizard')
  await shot(page, '04-向导第1步.png')
  await page.locator('.cc-wizard input.uni-input-input').nth(0).fill('篮球课')
  await btn(page, '下一步').click()
  await page.waitForTimeout(250)
  await shot(page, '05-向导第2步.png')
  await page.locator('.cc-wizard__days .u-chip').filter({ hasText: weekdayName }).first().click()
  await btn(page, '下一步').click()
  await page.waitForTimeout(250)
  await shot(page, '06-向导第3步.png')
  await page.locator('.cc-wizard__enrolled .u-chip').filter({ hasText: '小棉' }).first().click()
  await page.locator('.cc-wizard input.uni-input-input').nth(0).fill('41')
  await btn(page, '下一步').click()
  await page.waitForTimeout(250)
  await shot(page, '07-向导确认页.png')
  await btn(page, '完成，建课').click()
  await page.waitForSelector('.cc-wizard', { state: 'detached', timeout: 15000 })
  await page.waitForTimeout(400)

  // ── 班级卡（未打卡）──────────────────────────────
  await gotoPage(page, '/pages/classes/classes', '.cc-classcard__bottle')
  await shot(page, '08-班级卡.png')
  assert(await page.locator('.cc-classcard__bottle').count() === 1, '班级卡画出果汁瓶')
  assert(await page.locator('.cc-classcard__bottle-flag').count() === 0, '剩 41 节时无快见底啦角标')

  // ── 打卡 + 彩纸两帧 ───────────────────────────────
  await gotoPage(page, '/pages/today/today', '.page-today__save')
  await shot(page, '09-今天打卡.png')
  // §114：页头特写（天空渐变 + 日期云朵胶囊 + 棉棉）
  await page.locator('.page-today__hero').screenshot({ path: join(SHOTS, '30-页头特写.png') })
  shotList.push(join(SHOTS, '30-页头特写.png'))
  log('SHOT 30-页头特写.png')
  // 先预热截图通道（首帧含编码初始化会偏慢），保证彩纸帧落在 200ms 内
  await page.screenshot({ path: join(DIAG, 'warm.png') })
  const t0 = Date.now()
  await page.locator('.page-today__save').first().click()
  const tc = Date.now()
  await page.screenshot({ path: join(DIAG, '彩纸帧1.png') })
  const t1 = Date.now()
  await page.screenshot({ path: join(SHOTS, '20-彩纸瞬间.png') })
  const t2 = Date.now()
  shotList.push(join(SHOTS, '20-彩纸瞬间.png'), join(DIAG, '彩纸帧1.png'))
  log(`CONFETTI frame1=${t1 - t0}ms (点击返回后 ${t1 - tc}ms) frame2=${t2 - t0}ms (点击返回后 ${t2 - tc}ms)`)
  const stars = await page.locator('.page-today__confetti-star').count()
  assert(stars === 12, '彩纸 12 颗星（实测 ' + stars + '）')
  await page.waitForTimeout(750)
  assert(await page.locator('.page-today__confetti').count() === 0, '600ms 后彩纸 DOM 清除')
  assert((await page.locator('.page-today__status-text').innerText()).includes('全部完成'), '全打完状态卡显示完成')

  // ── 班级卡（剩 40）───────────────────────────────
  await gotoPage(page, '/pages/classes/classes', '.cc-classcard__quota')
  await shot(page, '10-班级卡剩40.png')
  assert((await page.locator('.cc-classcard__quota').first().innerText()).includes('剩 40 / 41 节'), '班级卡显示剩 40 / 41 节')
  const fillHeight = await page.locator('.cc-classcard__bottle-liquid').first().evaluate(e => e.style.height)
  log('BOTTLE_FILL_41=' + fillHeight)

  // ── 第二门课（4 节）→ 打卡 1 节 → 果汁瓶红态 ────
  await createClass(page, '游泳课', 4, weekdayName)
  await gotoPage(page, '/pages/today/today', '.page-today__card')
  // uni-app 把 <button> 编译成 <uni-button> → 必须用 .page-today__save 类选择器（btn() 同款兼容写法）
  await page.locator('.page-today__card').filter({ hasText: '游泳课' }).locator('uni-button.page-today__save, button.page-today__save').first().click()
  await page.waitForTimeout(800)
  await gotoPage(page, '/pages/classes/classes', '.cc-classcard__bottle')
  await shot(page, '21-果汁瓶红态.png')
  assert(await page.locator('.cc-classcard__bottle--low').count() === 1, '剩 3 节果汁瓶进入红态')
  assert(await page.locator('.cc-classcard__bottle-flag').first().innerText() === '快见底啦', '红态角标文案正确')
  log('BOTTLE_FILL_4=' + await page.locator('.cc-classcard__bottle--low .cc-classcard__bottle-liquid').evaluate(e => e.style.height))

  // ── 日历 ─────────────────────────────────────────
  await gotoPage(page, '/pages/calendar/calendar', '.page-calendar__grid')
  await shot(page, '11-日历月视图.png')
  await page.locator('.page-calendar__switch-item').filter({ hasText: '周' }).first().click()
  await page.waitForSelector('.page-calendar__week')
  await shot(page, '12-日历周视图.png')
  await page.locator('.page-calendar__week-item').first().click()
  await page.waitForSelector('.u-sheet__panel')
  await shot(page, '13-课次状态弹窗.png')
  await page.locator('.u-sheet__mask').last().click()
  await page.waitForTimeout(200)

  // ── 我的页（诊断图，不在 26 张清单内）───────────
  await gotoPage(page, '/pages/me/me', '.page-me__avatar')
  await page.screenshot({ path: join(DIAG, '我的页头像化.png') })
  assert((await page.locator('.page-me__avatar-text').first().innerText()).includes('🦄'), '我的页成员头像 emoji')
  assert(await page.locator('.page-me__settings-group').count() === 3, '设置分 3 个分组卡片')

  // ── 对比度扫描（今天 + 班级两页）─────────────────
  const contrast = {}
  for (const [name, route, ready] of [
    // ⚠️ 状态卡只在「全部完成」时出现 → 不能拿它当就绪标记（可能一直不出现）
    ['今天', '/pages/today/today', '.page-today__card'],
    ['班级', '/pages/classes/classes', '.cc-classcard'],
  ]) {
    await gotoPage(page, route, ready)
    contrast[name] = await page.evaluate(contrastScan)
    log(`CONTRAST ${name}: 扫描文字组合，低于 4.5:1 = ${contrast[name].length}`)
    for (const item of contrast[name]) log('  LOW ' + JSON.stringify(item))
  }

  // ── reduced-motion：新页模拟，不创建彩纸节点 ────
  // ⚠️ 状态卡语义已改为「**仅全部完成时出现**」（未完成时不再重复报数），
  //    所以降级 ✓ 的断言必须先把所有课打完，状态卡才会渲染。
  await createClass(page, '瑜伽课', 2, weekdayName)
  const rmPage = await context.newPage()
  rmPage.on('pageerror', err => log('RM_PAGE_ERR ' + err.message))
  await rmPage.emulateMedia({ reducedMotion: 'reduce' })
  await gotoPage(rmPage, '/pages/today/today', '.page-today__card')
  // 逐张课程卡点击保存 → 全部打卡完成 → 状态卡（完成态）出现
  const rmCards = rmPage.locator('.page-today__card')
  const rmCardCount = await rmCards.count()
  for (let i = 0; i < rmCardCount; i++) {
    const card = rmCards.nth(i)
    const saveBtn = card.locator('uni-button.page-today__save, button.page-today__save').first()
    if (await saveBtn.count()) {
      await saveBtn.click()
      await rmPage.waitForTimeout(200)
    }
  }
  await rmPage.waitForTimeout(300)
  const rmConfetti = await rmPage.locator('.page-today__confetti').count()
  const rmStatus = await rmPage.locator('.page-today__status').count()
  const rmCheck = await rmPage.locator('.page-today__status-check').count()
  const rmCheckText = rmCheck ? await rmPage.locator('.page-today__status-check').innerText() : ''
  assert(rmConfetti === 0, 'reduced-motion 下无彩纸节点（实测 ' + rmConfetti + '）')
  assert(rmStatus === 1, '全部打卡完成后状态卡出现（实测 ' + rmStatus + '）')
  assert(rmCheck === 1 && rmCheckText.includes('✓'), 'reduced-motion 下状态卡显示 ✓')
  log('REDUCED_MOTION confettiNodes=' + rmConfetti + ' statusCards=' + rmStatus +
    ' check=' + JSON.stringify(rmCheckText))
  await rmPage.screenshot({ path: join(DIAG, 'reduced-motion-✓.png') })

  // ── 结果落盘 ─────────────────────────────────────
  const report = {
    shots: shotList,
    confetti: { frame1Ms: t1 - t0, frame2Ms: t2 - t0, stars },
    reducedMotion: { confettiNodes: rmConfetti, check: rmCheckText },
    contrast,
    logs,
  }
  writeFileSync(join(DIAG, 'chain-report.json'), JSON.stringify(report, null, 2))
  log('DONE shots=' + shotList.length + ' contrastLow=' +
    (contrast['今天'].length + contrast['班级'].length))
  await browser.close()
}

main().catch((err) => { console.error('CHAIN_FAIL', err); process.exit(1) })
