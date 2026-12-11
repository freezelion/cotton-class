#!/usr/bin/env node
/**
 * 统一 AI 对话页纯逻辑单测（node --test，不依赖浏览器 / uni）。
 *
 * 任务书点名三块：红档二次确认判定 / 幂等键稳定性 / 失败不丢输入；
 * 另加：degraded 判定、总览口径（与今天页共用）、服务端 tier 回显解析。
 *
 * 用法：cd apps/web && node --test tools/ai-chat-logic.test.mjs
 */
import test from 'node:test'
import assert from 'node:assert/strict'

import {
  CREATE_ACTION,
  draftSummary,
  ensureIdempotencyKey,
  isDegradedDraft,
  isPendingSession,
  needsMember,
  needsSecondConfirm,
  MEMBER_HINT,
  editFillText,
  selectableMembers,
  memberSelected,
  toggleMember,
  memberHintText,
  roamSpot,
  roamAction,
  roamDelay,
  travelMs,
  moveAction,
  restAction,
  facingOf,
  ocrNotice,
  degradedReply,
  replyText,
  overviewCounts,
  parseTierFromError,
  restoreInputOnFailure,
  tierOfAction,
} from '../src/utils/ai-chat-logic.js'

test('动作名只用服务端 SUPPORTED_ACTIONS 里的 create_class', () => {
  assert.equal(CREATE_ACTION, 'create_class')
})

test('红档判定：create_class 在 affected>=5 时升红，未知动作 fail-closed 为红', () => {
  assert.equal(tierOfAction('create_class', 1), 'yellow')
  assert.equal(tierOfAction('create_class', 4), 'yellow')
  assert.equal(tierOfAction('create_class', 5), 'red')
  assert.equal(tierOfAction('draft_class', 1), 'yellow') // 服务端黄档清单成员
  assert.equal(tierOfAction('made_up_action', 1), 'red') // 未登记动作 → 红兜底
  assert.equal(tierOfAction('', 1), 'red')
})

test('二次确认：只有红档且还没警告过才需要再点一次', () => {
  assert.equal(needsSecondConfirm('red', false), true)
  assert.equal(needsSecondConfirm('red', true), false)
  assert.equal(needsSecondConfirm('yellow', false), false)
  assert.equal(needsSecondConfirm('', false), false)
})

test('幂等键稳定：同一张草案卡重试必须复用同一个 key', () => {
  const card = {}
  const a = ensureIdempotencyKey(card, 1000000000000, 'abc123')
  const b = ensureIdempotencyKey(card, 1000000999999, 'zzzzzz')
  assert.equal(b, a)
  assert.match(a, /^1000000000000-abc123$/)
  // 换一张卡才换 key
  const other = {}
  const c = ensureIdempotencyKey(other, 1000000000001, 'qwe')
  assert.notEqual(c, a)
})

test('degraded：source=degraded 或 degraded=true 都算，空值也算', () => {
  assert.equal(isDegradedDraft({ source: 'degraded' }), true)
  assert.equal(isDegradedDraft({ degraded: true }), true)
  assert.equal(isDegradedDraft(null), true)
  assert.equal(isDegradedDraft({ name: '篮球', slots: [{ days: [1], time: '19:30' }] }), false)
})

test('失败不丢输入：用户没再输入时回填原文，已经补过字就保留新内容', () => {
  assert.equal(restoreInputOnFailure('', '钢琴课 每周六 10:00'), '钢琴课 每周六 10:00')
  assert.equal(restoreInputOnFailure('钢琴课 每周六 11:00', '钢琴课 每周六 10:00'), '钢琴课 每周六 11:00')
  assert.equal(restoreInputOnFailure(null, '原话'), '原话')
})

test('总览口径与今天页一致：attended_count 或 attendees 任一有值即已打卡', () => {
  assert.equal(isPendingSession({ attended_count: 0, attendees: [] }), true)
  assert.equal(isPendingSession({ attended_count: 1, attendees: [] }), false)
  assert.equal(isPendingSession({ attended_count: 0, attendees: [{ member_id: 'm1' }] }), false)
  assert.equal(isPendingSession(null), false)
})

test('总览取不到数据只显示破折号，不猜数字', () => {
  assert.deepEqual(overviewCounts(null, 2), { total: '—', pending: '—', confirmations: 2 })
  assert.deepEqual(overviewCounts([{}, { attended_count: 1, attendees: [] }], 0), {
    total: 2, pending: 1, confirmations: 0,
  })
})

test('服务端 tier 回显：从 E_NEEDS_CONFIRM 的错误原文里读出 red', () => {
  const msg = '需用户明确确认：tier=red；preview={"name":"钢琴"}'
  assert.equal(parseTierFromError({ code: 'E_NEEDS_CONFIRM', message: msg }), 'red')
  assert.equal(parseTierFromError({ code: 'E_NEEDS_CONFIRM', message: 'tier=yellow；preview={}' }), 'yellow')
  assert.equal(parseTierFromError({ code: 'E_NETWORK', message: msg }), '')
  assert.equal(parseTierFromError(null), '')
})

test('复述句含关键数字；degraded 不编造内容', () => {
  const text = draftSummary({
    name: '钢琴', slots: [{ days: [6], time: '10:00', duration: 90 }],
    total_sessions: 8, enrolledIds: ['m1', 'm2'],
  })
  assert.match(text, /钢琴/)
  assert.match(text, /10:00/)
  assert.match(text, /90/)
  assert.match(text, /8/)
  assert.equal(draftSummary({ source: 'degraded' }), '我没看懂，能再说清楚一点吗')
})

/* ── ★ 2026-12-11 新增：缺成员判据（修「点了没反应」）──────────── */
test('needsMember：无 enrolledIds → 需要成员', () => {
  assert.equal(needsMember({ draft: { enrolledIds: [] } }), true)
})
test('needsMember：空串/空白 id 不算有人', () => {
  assert.equal(needsMember({ draft: { enrolledIds: ['', '  ', null] } }), true)
})
test('needsMember：有真实 id → 不拦', () => {
  assert.equal(needsMember({ draft: { enrolledIds: ['m-1'] } }), false)
})
test('needsMember：草案缺失也不炸', () => {
  assert.equal(needsMember(null), true)
  assert.equal(needsMember({}), true)
})
test('MEMBER_HINT：必须给出可执行下一步（含"名字"与示例）', () => {
  assert.ok(MEMBER_HINT.includes('名字'), MEMBER_HINT)
  assert.ok(MEMBER_HINT.includes('例如'), MEMBER_HINT)
})
test('editFillText：输出自然语序，能被规则层再解析（不含「· 」）', () => {
  const t = editFillText({ draft: {
    name: '钢琴课', enrolledIds: ['a', 'b'],
    slots: [{ days: [5], time: '10:00', duration: 90 }],
  } })
  assert.equal(t.includes('·'), false, t)
  assert.ok(t.includes('钢琴课'), t)
  assert.ok(t.includes('每周六'), t)
  assert.ok(t.includes('10:00'), t)
  assert.ok(t.includes('90 分钟'), t)
  assert.ok(t.includes('2 人上'), t)
})
test('editFillText：空草案返回空串（不编造）', () => {
  assert.equal(editFillText(null), '')
  assert.equal(editFillText({ draft: {} }), '')
})

/* ── ★ 2026-12-11 成员 chip 直选 ─────────────────────────── */
test('selectableMembers：排除家长，只留有 id 的', () => {
  const out = selectableMembers([
    { id: 'm1', name: '小棉', role: 'student' },
    { id: 'p1', name: '家长', role: 'parent' },
    { id: '', name: '空', role: 'student' },
    null,
  ])
  assert.equal(out.length, 1)
  assert.equal(out[0].id, 'm1')
})
test('selectableMembers：空输入不炸', () => {
  assert.deepEqual(selectableMembers(null), [])
  assert.deepEqual(selectableMembers(undefined), [])
})
test('memberSelected：已在 enrolledIds 里 → 选中', () => {
  assert.equal(memberSelected({ draft: { enrolledIds: ['m1'] } }, 'm1'), true)
  assert.equal(memberSelected({ draft: { enrolledIds: ['m1'] } }, 'm2'), false)
  assert.equal(memberSelected(null, 'm1'), false)
})
test('toggleMember：点一下加上、再点一下去掉（幂等顺序稳定）', () => {
  assert.deepEqual(toggleMember([], 'm1'), ['m1'])
  assert.deepEqual(toggleMember(['m1'], 'm1'), [])
  assert.deepEqual(toggleMember(['m1'], 'm2'), ['m1', 'm2'])
})
test('toggleMember：过滤空 id，不改原数组', () => {
  const src = ['', 'm1']
  const out = toggleMember(src, 'm2')
  assert.deepEqual(out, ['m1', 'm2'])
  assert.deepEqual(src, ['', 'm1'])
})
test('memberHintText：0 人给提示，>0 给计数', () => {
  assert.equal(memberHintText(0), '选谁上这门课')
  assert.equal(memberHintText(2), '已选 2 人')
})

/* ── ★ 2026-12-11 AI 界面自由游走 ───────────────────────── */
test('roamSpot：只在 title 条上左右移动（x 变、没有 y）', () => {
  for (let i = 0; i < 50; i += 1) {
    const p = roamSpot(() => Math.random())
    assert.ok(p.x >= 4 && p.x <= 86, 'x=' + p.x)
    assert.equal(p.y, undefined, '不应有纵向坐标（用户：不用上下）')
  }
})
test('roamSpot：随机源确定 ⇒ 同种子同结果（可复现）', () => {
  const a = roamSpot(() => 0.5)
  const b = roamSpot(() => 0.5)
  assert.deepEqual(a, b)
})
test('roamAction：不会连续两个相同动作（跑/跳/走/飘 轮换）', () => {
  for (let i = 0; i < 30; i += 1) {
    const prev = ['run', 'jump', 'walk', 'float'][i % 4]
    assert.notEqual(roamAction(prev), prev)
  }
})
test('roamDelay：间隔在 3.2–9 秒之间（不是固定节奏）', () => {
  const d = roamDelay(() => 0)
  assert.ok(d >= 3200 && d <= 9000, String(d))
  const d2 = roamDelay(() => 1)
  assert.ok(d2 >= 3200 && d2 <= 9000, String(d2))
  assert.notEqual(d, d2)
})

/* ── 游走连贯性（用户：「怎么是瞬移？不连贯啊」）── */
test('travelMs：距离越远时间越长（定值过渡是瞬移感来源之一）', () => {
  const near = travelMs(20, 26)
  const far = travelMs(10, 80)
  assert.ok(far > near * 1.4, 'near=' + near + ' far=' + far)
  assert.ok(near >= 900 && far <= 2600, '区间外: ' + near + '/' + far)
})

test('moveAction：远=跑、近=走（动作要和移动匹配）', () => {
  assert.equal(moveAction(10, 60), 'run')
  assert.equal(moveAction(50, 56), 'walk')
})

test('restAction：到位后的动作不和上一个重复', () => {
  for (let i = 0; i < 20; i += 1) {
    assert.notEqual(restAction('float'), 'float')
  }
})

test('facingOf：向左走朝左、向右走朝右', () => {
  assert.equal(facingOf(60, 20), 'left')
  assert.equal(facingOf(20, 60), 'right')
})

/* ── §14B 图片先 OCR 再判意图 ── */
test('ocrNotice：不是课表 → 念原文且明确没建课', () => {
  const n = ocrNotice({ intent: 'read_text', ocrText: '张三 男 25岁', reason: '缺少每周周期线索' })
  assert.ok(n.includes('张三 男 25岁'))
  assert.ok(n.includes('我没有建课'))
})

test('ocrNotice：是课表 → 先念原文，不替用户下结论', () => {
  const n = ocrNotice({ intent: 'create_class', ocrText: '钢琴课 每周六 10:00' })
  assert.ok(n.includes('钢琴课'))
  assert.ok(!n.includes('我没有建课'))
})

test('ocrNotice：读不到字 → 明确说没读到，不胡编', () => {
  assert.equal(ocrNotice({ intent: 'unreadable', ocrText: '' }), '照片上没读到可辨认的文字，我没有建课。')
  assert.equal(ocrNotice(null), '')
})

/* ── 降级文案按通道分层 ── */
test('degradedReply：语音才说「没听清」，打字要说「没找到课程信息」', () => {
  assert.equal(degradedReply('voice'), '我没听清，再说一次？')
  const t = degradedReply('text')
  assert.ok(t.includes('课程信息'))
  assert.ok(!t.includes('听清'))
})

/* ── §15 LLM 优先：模型回话 ≠ 故障 ── */
test('isDegradedDraft：action=reply 是合法回答，不算 degraded', () => {
  assert.equal(isDegradedDraft({ action: 'reply', reply: '今天不错。' }), false)
  assert.equal(isDegradedDraft({ source: 'degraded' }), true)
  assert.equal(isDegradedDraft({}), true)
})

test('replyText：只取 reply 动作的文本', () => {
  assert.equal(replyText({ action: 'reply', reply: '  我先看看  ' }), '我先看看')
  assert.equal(replyText({ action: 'create_class', name: '钢琴课' }), '')
  assert.equal(replyText(null), '')
})
