#!/usr/bin/env node
/**
 * 棉棉气泡纯逻辑单测（node --test，不依赖浏览器 / uni）。
 *
 * 覆盖任务书点名的三块：本地存储容错、气泡节流、长按判定；
 * 另加文案截断与「已关」上限，防止两处实现漂移。
 *
 * 用法：cd apps/web && node --test tools/pet-logic.test.mjs
 */
import test from 'node:test'
import assert from 'node:assert/strict'

import {
  BIRTH_COST,
  shortClassName,
  BUBBLE_INTERVAL_MS,
  DISMISSED_LIMIT,
  addDismissed,
  birthButton,
  bubbleReady,
  bubbleText,
  defaultPetState,
  equippedLayers,
  feedbackKindFor,
  feedbackText,
  fallbackFor,
  hungerHint,
  isMatureStage,
  mergeFeedback,
  normalizePetState,
  petActionHint,
  petActionReason,
  petChips,
  pickSuggestion,
  resolvePress,
  seasonBadge,
  seasonBanner,
  shopButton,
  shopItemImage,
  suggestionCardsForPage,
  todayISO,
} from '../src/utils/pet-logic.js'
import {
  MOOD_IMAGE,
  stageImage,
  stageLabel,
  stageProgressText,
} from '../src/utils/pet-care.js'

const IMPORTANT = ['sessions_low', 'missed_streak']

test('存储损坏：非对象 / 数组 / null 一律回落默认值，不抛', () => {
  for (const raw of [null, undefined, '', 42, 'not json', []]) {
    assert.deepEqual(normalizePetState(raw), defaultPetState())
  }
})

test('存储容错：dismissed 去重、只留字符串、最多 50 个且丢最旧', () => {
  const raw = { dismissed: ['a', 'b', 'a', 7, null, ...Array.from({ length: 60 }, (_, i) => 'k' + i)] }
  const state = normalizePetState(raw)
  assert.equal(state.dismissed.length, DISMISSED_LIMIT)
  assert.equal(new Set(state.dismissed).size, DISMISSED_LIMIT)
  assert.equal(state.dismissed[0], 'k10')     // 最早的 k0..k9 被挤掉
  assert.equal(state.dismissed.includes('a'), false)
})

test('存储容错：lastBubbleAt / mode 非法值回落，不把 NaN 写回', () => {
  const bad = normalizePetState({ lastBubbleAt: 'oops', mode: 'everything', dismissed: {} })
  assert.equal(bad.lastBubbleAt, 0)
  assert.equal(bad.mode, 'important')
  const ok = normalizePetState({ lastBubbleAt: 1000000000000, mode: 'off' })
  assert.equal(ok.lastBubbleAt, 1000000000000)
  assert.equal(ok.mode, 'off')
})

test('addDismissed：同 id 不重复、超上限丢最旧', () => {
  let list = []
  for (let i = 0; i < DISMISSED_LIMIT + 5; i++) list = addDismissed(list, 'id-' + i)
  assert.equal(list.length, DISMISSED_LIMIT)
  assert.equal(list[0], 'id-5')
  list = addDismissed(list, 'id-100')
  assert.equal(list.filter((x) => x === 'id-100').length, 1)
  assert.equal(list[list.length - 1], 'id-100')
})

test('气泡节流：距上次气泡满 10 分钟才可再冒', () => {
  const last = 1000000000000
  assert.equal(bubbleReady(0, last), true)
  assert.equal(bubbleReady(last, last + BUBBLE_INTERVAL_MS - 1), false)
  assert.equal(bubbleReady(last, last + BUBBLE_INTERVAL_MS), true)
  assert.equal(bubbleReady('坏值', last), true)
})

test('长按判定：400ms 是 pet 与 open 的精确分界', () => {
  const start = 1000000000000
  assert.equal(resolvePress(start, start + 399), 'open')
  assert.equal(resolvePress(start, start + 400), 'pet')
  assert.equal(resolvePress(start, start + 1200), 'pet')
  assert.equal(resolvePress(undefined, start), '')
})

test('气泡文案：超 40 字截断（含省略号），≤40 字原样，空白折叠', () => {
  // ★ 2026-12-13 用户反馈「文字总是显示不全」⇒ 上限 20→40，气泡可换行 2~3 行
  const long = '一'.repeat(60)
  const out = bubbleText(long)
  assert.equal(Array.from(out).length, 40)
  assert.ok(out.endsWith('…'))
  // 常规长度（≤32，源头 LLM 的限制）**不截断**，完整显示
  assert.equal(bubbleText('一'.repeat(32)), '一'.repeat(32))
  assert.equal(bubbleText('一'.repeat(40)), '一'.repeat(40))
  assert.equal(bubbleText('这周还有 3 节课没记呢'), '这周还有 3 节课没记呢')
  assert.equal(bubbleText('  篮球课  连着六次没人打卡  '), '篮球课 连着六次没人打卡')
  assert.equal(bubbleText(null), '')
})

test('选建议：off 关掉 / important 过滤 / 已关跳过 / 节流拦截 / 空文案跳过', () => {
  const items = [
    { kind: 'week_idle', title: '周活跃提醒' },
    { kind: 'missed_streak', title: '篮球课连着 6 次没人打卡' },
    { kind: 'sessions_low', title: '这周还有 3 节课没记呢' },
  ]
  const now = 1000000000000
  assert.equal(pickSuggestion(items, { ...defaultPetState(), mode: 'off' }, now), null)
  assert.equal(pickSuggestion(items, defaultPetState(), now).kind, 'missed_streak')
  assert.equal(
    pickSuggestion(items, { ...defaultPetState(), dismissed: ['missed_streak'] }, now).kind,
    'sessions_low',
  )
  assert.equal(
    pickSuggestion(items, { ...defaultPetState(), lastBubbleAt: now - 1000 }, now),
    null,
  )
  assert.equal(pickSuggestion([{ kind: 'sessions_low', title: '  ' }], defaultPetState(), now), null)
})

test('选建议：important 模式下只放两类默认启用的建议', () => {
  const out = pickSuggestion(
    [{ kind: 'sessions_expiring', title: '有课要到期了' }],
    defaultPetState(),
    1000000000000,
  )
  assert.equal(out, null)
  assert.ok(IMPORTANT.includes('missed_streak'))
})

// §0.5.2：气泡与今天页旧卡互斥——同一 kind 只显示一处，谁先渲染谁显示。
test('气泡与今天页旧卡按 kind 互斥，且已消费的不再渲染', () => {
  const items = [
    { kind: 'missed_streak', title: '篮球课连着 6 次没人打卡' },
    { kind: 'sessions_low', title: '这周还有 3 节课没记呢' },
  ]
  // 气泡正显示第一条 → 旧卡只显示第二条
  assert.deepEqual(
    suggestionCardsForPage(items, 'missed_streak', []).map((x) => x.kind),
    ['sessions_low'],
  )
  // 气泡已收回但该条已「渲染即消费」→ 旧卡仍然不显示（不会二次打扰）
  assert.deepEqual(
    suggestionCardsForPage(items, '', ['missed_streak']).map((x) => x.kind),
    ['sessions_low'],
  )
  // 气泡显示第二条 → 旧卡只显示第一条
  assert.deepEqual(
    suggestionCardsForPage(items, 'sessions_low', []).map((x) => x.kind),
    ['missed_streak'],
  )
  // 双方都无 → 两条都显示；脏输入不抛
  assert.equal(suggestionCardsForPage(items, '', []).length, 2)
  assert.deepEqual(suggestionCardsForPage(null, null, null), [])
})

// ── S1 成长值：进度文案 / 棉星阶段名 / 阶段图回落 ────────────────
test('stageProgressText：阶段名 + 10 格进度条 + 天数/门槛', () => {
  assert.equal(
    stageProgressText({
      stage: 'cloud', stage_name: '棉云', days: 12, next_threshold: 18, percent: 60,
    }),
    '棉云 ▓▓▓▓▓▓░░░░ 12/18 天',
  )
  assert.ok(stageProgressText(null).length > 0)   // 脏输入不抛、有非空文案
  assert.equal(
    stageProgressText({ stage: 'star1', stage_name: '棉星 1 阶', days: 90, next_threshold: null }),
    '已是最高阶 🌟',
  )
})

test('stageLabel：棉星 N 阶（含多位数）与普通阶段名', () => {
  assert.equal(stageLabel('star3'), '棉星 3 阶')
  assert.equal(stageLabel('star1'), '棉星 1 阶')
  assert.equal(stageLabel('cloud'), '棉云')
})

test('stageImage：清单命中的 (stage,mood) 给阶段图，未命中回落 mood 图且结果非空', () => {
  // ★ 2026-12-12 装机 8 阶段 × 4 表情素材后：cloud/happy 已有阶段图（陈旧断言修正）
  assert.equal(stageImage('cloud', 'happy'),
    '/static/cotton/pet_stage_cloud_happy.webp')
  const img = stageImage('cloud', 'happy')
  assert.ok(img)                              // 关键断言：不空、不裂图
  assert.equal(stageImage('__none__', 'happy'), MOOD_IMAGE.happy) // 未知 stage 回落
  assert.ok(stageImage('__none__', '__none__')) // 未知 stage/mood 也一定有回落
})

// ── S2 智能化反馈：兜底 / LLM 回来后替换（纯函数）────────────────
test('反馈文案兜底：LLM 没回来先显示预置，绝不空白', () => {
  assert.equal(fallbackFor('pet'), '棉棉好舒服')
  assert.equal(feedbackText('pet', ''), '棉棉好舒服')
  assert.equal(feedbackText('feed', null), '棉棉吃饱了')
  assert.equal(feedbackText('__unknown__', undefined), '棉棉好舒服')
})

test('反馈文案替换：服务端有文案就覆盖预置，脏输入保留原样', () => {
  assert.equal(feedbackText('pet', '  棉棉好舒服呀  '), '棉棉好舒服呀')
  assert.equal(mergeFeedback('pet', '棉棉好舒服', 'LLM 写的第一句'), 'LLM 写的第一句')
  assert.equal(mergeFeedback('pet', '棉棉好舒服', '  '), '棉棉好舒服')
  assert.equal(mergeFeedback('feed', '', null), '棉棉吃饱了')
})

test('抚摸反馈：给铃 +1，6 小时窗口回放有说明，不许点了没反应', () => {
  assert.equal(petActionHint({ gained: 1, replay: false }), '棉铃 +1')
  assert.equal(petActionHint({ gained: 0, replay: true }), '棉棉刚摸过，歇会儿')
  assert.equal(petActionReason({ gained: 0, replay: true }), '6 小时内再摸不再给铃')
  assert.ok(petActionHint(null))              // 脏输入也非空
  assert.equal(petActionHint({ gained: 0, replay: false, message: '棉棉很舒服' }), '棉棉很舒服')
})

test('反馈类型推断：进阶 / 虚弱 / 重生按前后状态判定', () => {
  assert.equal(feedbackKindFor({ stage: 'sprout' }, { stage: 'puff' }), 'evolve')
  assert.equal(feedbackKindFor({ mood: 'smile' }, { mood: 'hungry' }), 'weak')
  assert.equal(feedbackKindFor({ generation: 1 }, { generation: 2 }), 'rebirth')
  assert.equal(feedbackKindFor({ stage: 'sprout' }, { stage: 'sprout' }), '')
})

// ── S4 生宝宝 / 虚弱 / 多只切换：纯函数 ─────────────────────
test('S4 虚弱：hunger_state=weak 给常驻提示，不虚弱/脏输入给空串', () => {
  assert.equal(hungerHint({ hunger_state: 'weak' }), '棉棉有点没力气了，喂喂它吧')
  assert.equal(hungerHint({ hunger_state: 'ok' }), '')
  assert.equal(hungerHint(null), '')
  assert.equal(hungerHint({}), '')
})

test('S4 生宝宝按钮：未成熟置灰、铃不够置灰带还差N铃、成熟够铃可点', () => {
  const young = birthButton({ stage: 'cloud', shells: 99 })
  assert.equal(young.disabled, true)
  assert.ok(/棉花糖/.test(young.note))
  const poor = birthButton({ stage: 'candy', shells: 12 })
  assert.equal(poor.disabled, true)
  assert.ok(/还差 18 铃/.test(poor.note))
  const ok = birthButton({ stage: 'royal', shells: BIRTH_COST })
  assert.equal(ok.disabled, false)
  assert.ok(ok.label.includes('-30 铃'))
  const star = birthButton({ stage: 'star2', shells: 50 })
  assert.equal(star.disabled, false)
  assert.equal(birthButton(null).disabled, true)
  assert.equal(birthButton({ shells: 99 }).disabled, true)   // 没阶段 = 未成熟
})

test('S4 成熟判定：candy / royal / starN 算成熟，其余不算', () => {
  for (const stage of ['candy', 'royal', 'star1', 'star3']) {
    assert.equal(isMatureStage(stage), true, stage)
  }
  for (const stage of ['sprout', 'puff', 'ball', 'cloud', 'fluff', '', 'candyx']) {
    assert.equal(isMatureStage(stage), false, stage)
  }
})

test('S4 多只切换列表：脏输入回落空数组、字段归一、weak 归一', () => {
  assert.deepEqual(petChips(null), [])
  assert.deepEqual(petChips([{}, 42]), [])
  const chips = petChips([
    { pet_id: 'main', name: '', stage: 'candy', shells: 30, hunger_state: 'ok', generation: 1 },
    { pet_id: 'baby-abc', name: '棉棉宝宝', stage: 'sprout', shells: -3, hunger_state: 'weak' },
  ])
  assert.equal(chips.length, 2)
  assert.deepEqual(chips[0], {
    pet_id: 'main', name: '棉棉', stage: 'candy', shells: 30, weak: false, generation: 1,
  })
  assert.equal(chips[1].shells, 0)          // 负数夹紧
  assert.equal(chips[1].weak, true)
})

test('S4 反馈语：虚弱 / 重生用拍板文案（温柔不吓唬）', () => {
  assert.equal(fallbackFor('weak'), '棉棉有点没力气了，喂喂它吧')
  assert.equal(fallbackFor('rebirth'), '棉棉睡着了，醒来又是小小的棉苗啦')
})

test('S4 反馈类型：hunger_state 转弱也算 weak（不只看 mood）', () => {
  assert.equal(feedbackKindFor({ hunger_state: 'ok' }, { hunger_state: 'weak' }), 'weak')
  assert.equal(feedbackKindFor({ hunger_state: 'weak' }, { hunger_state: 'weak' }), '')
  // 重生优先于进阶：generation 变了就不再报 evolve
  assert.equal(
    feedbackKindFor({ stage: 'candy', generation: 1 }, { stage: 'sprout', generation: 2 }),
    'rebirth',
  )
})

// ── S3 棉铃商店：纯函数（素材回落 / 按钮状态 / 叠图分层）────────
const SLOTS = { hat_crown: 'hat', snow_ground: 'bg', scarf_red: 'scarf' }

test('商店素材：image 优先，seed_ 前缀剥离后命中清单才给路径，否则空串不裂图', () => {
  assert.equal(shopItemImage({ image: '/static/cotton/x.webp' }, SLOTS),
    '/static/cotton/x.webp')
  assert.equal(shopItemImage({ id: 'seed_hat_crown', image: '' }, SLOTS),
    '/static/cotton/pet_item_hat_crown.webp')
  assert.equal(shopItemImage({ id: 'seed_hat_beret', image: '' }, SLOTS), '')
  assert.equal(shopItemImage(null, SLOTS), '')
  assert.equal(shopItemImage({ id: 'seed_hat_crown' }, null), '')
})

test('商店按钮：余额不足置灰并带「还差 N 铃」，已拥有分穿上/脱下', () => {
  const poor = shopButton({ id: 'a', owned: false, equipped: '', price: 5 }, 2)
  assert.equal(poor.disabled, true)
  assert.ok(/还差 3 铃/.test(poor.note))
  const rich = shopButton({ id: 'a', owned: false, equipped: '', price: 5 }, 9)
  assert.equal(rich.disabled, false)
  assert.equal(rich.label, '买')
  const worn = shopButton({ id: 'a', owned: true, equipped: 'hat', price: 5 }, 9)
  assert.equal(worn.label, '脱下')
  const bare = shopButton({ id: 'a', owned: true, equipped: '', price: 5 }, 9)
  assert.equal(bare.label, '穿上')
  assert.equal(shopButton(null, 9).disabled, true)
})

// ── S5 节日限定：徽标 / 横幅（真实日期，不写死）────────────────

test('节日徽标：season_tag 命中节日给 emoji，非节日/脏输入给空串', () => {
  assert.equal(seasonBadge({ id: 'a', season_tag: 'christmas' }), '🎄')
  assert.equal(seasonBadge({ id: 'a', season_tag: 'spring_festival' }), '🧨')
  assert.equal(seasonBadge({ id: 'a', season_tag: 'winter' }), '')
  assert.equal(seasonBadge({ id: 'a' }), '')
  assert.equal(seasonBadge(null), '')
})

test('节日横幅：`🎄 圣诞限定上架中（还剩 N 天）`，N 按真实日期算（含今天）', () => {
  const season = { tag: 'christmas', name: '圣诞', emoji: '🎄',
    start: '2026-12-20', end: '2026-12-26' }
  // 倒计时用真实日历差：12/25 → 还剩 2 天（25、26 共两天）
  assert.equal(seasonBanner(season, '2026-12-25'),
    '🎄 圣诞限定上架中（还剩 2 天）')
  assert.equal(seasonBanner(season, '2026-12-26'),
    '🎄 圣诞限定上架中（还剩 1 天）')
  // 窗口外 / 脏数据 → 不显示
  assert.equal(seasonBanner(season, '2026-12-27'), '')
  assert.equal(seasonBanner(season, '2026-12-19'), '')
  assert.equal(seasonBanner(null, '2026-12-25'), '')
  assert.equal(seasonBanner({ tag: 'christmas' }, '2026-12-25'), '')
  assert.equal(seasonBanner(season, 'not-a-date'), '')
})

test('节日横幅：跨年窗口（元旦 12-28~1-3）在 1 月初照常显示', () => {
  const season = { tag: 'new_year', name: '元旦', emoji: '🧧',
    start: '2026-12-28', end: '2027-01-03' }
  assert.equal(seasonBanner(season, '2027-01-02'),
    '🧧 元旦限定上架中（还剩 2 天）')
})

test('todayISO：本地时区今天，格式 YYYY-MM-DD', () => {
  assert.match(todayISO(), /^\d{4}-\d{2}-\d{2}$/)
  assert.equal(todayISO(new Date(2026, 11, 25, 23, 59)), '2026-12-25')
})

test('叠图分层：只取穿戴中的件，bg 槽排最底（背景垫底，配件在上）', () => {
  const layers = equippedLayers([
    { id: 'seed_hat_crown', equipped: 'hat', slot: 'hat' },
    { id: 'seed_bg_meadow', equipped: 'bg', slot: 'bg' },
    { id: 'seed_scarf_mint', equipped: '', slot: 'scarf' },
  ])
  assert.deepEqual(layers.map((x) => x.slot), ['bg', 'hat'])
  assert.deepEqual(layers.map((x) => x.id), ['seed_bg_meadow', 'seed_hat_crown'])
  assert.deepEqual(equippedLayers(null), [])
})

test('★ 日历课条简称：中文取前 2 字，英文取首词，技术课名不截符号', () => {
  // 中文：格窄放不下全名 ⇒ 取前 2 字（比 1 字可辨识度高）
  assert.equal(shortClassName('英语阅读'), '英语')
  assert.equal(shortClassName('钢琴课'), '钢琴')
  assert.equal(shortClassName('篮球课'), '篮球')
  assert.equal(shortClassName('临时课'), '临时')
  // 英文：取首词（仍受 2 字上限约束）
  assert.equal(shortClassName('Piano Class'), 'Pi')
  assert.equal(shortClassName('Piano'), 'Pi')
  assert.equal(shortClassName('Piano', 5), 'Piano')
  // 技术课名：不能截成 "C+"
  assert.equal(shortClassName('C++'), 'C++')
  assert.equal(shortClassName('C++ 编程'), 'C++')
  // 边界
  assert.equal(shortClassName(''), '')
  assert.equal(shortClassName(null), '')
  assert.equal(shortClassName('  英语  阅读 '), '英语')
})
