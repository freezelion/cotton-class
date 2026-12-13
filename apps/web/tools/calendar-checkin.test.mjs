#!/usr/bin/env node
/** 日历打卡状态判定单测（node --test，不依赖浏览器 / uni） */
import test from 'node:test'
import assert from 'node:assert/strict'

import { checkinState, checkinBadge } from '../src/utils/calendar-checkin.js'

const student = (id) => ({ id, name: id })

function session(patch) {
  return Object.assign({
    plan_date: '2026-12-13',
    expected_students: [student('a'), student('b')],
    attendees: [],
  }, patch || {})
}

test('全打卡 → all，无角标', () => {
  const s = session({ attendees: [{ member_id: 'a' }, { member_id: 'b' }] })
  assert.deepEqual(checkinState(s, '2026-12-13'),
    { state: 'all', attended: 2, expected: 2 })
  assert.equal(checkinBadge('all'), '')
})

test('一个都没打 → none，显示「未」角标', () => {
  const s = session()
  assert.deepEqual(checkinState(s, '2026-12-13'),
    { state: 'none', attended: 0, expected: 2 })
  assert.equal(checkinBadge('none'), '未')
})

test('打了一部分 → partial，显示「半」角标', () => {
  const s = session({ attendees: [{ member_id: 'a' }] })
  assert.deepEqual(checkinState(s, '2026-12-13'),
    { state: 'partial', attended: 1, expected: 2 })
  assert.equal(checkinBadge('partial'), '半')
})

test('未来课 → future，不显示「没打卡」', () => {
  const s = session({ plan_date: '2026-12-25' })
  assert.equal(checkinState(s, '2026-12-13').state, 'future')
  assert.equal(checkinBadge('future'), '')
})

test('过去的课没人打 → none（不是 future）', () => {
  const s = session({ plan_date: '2026-12-10' })
  assert.equal(checkinState(s, '2026-12-13').state, 'none')
})

test('attendees 里不在应到名单的人不计入已打卡数', () => {
  const s = session({ attendees: [{ member_id: 'x' }] })  // x 不在 a/b 里
  assert.equal(checkinState(s, '2026-12-13').attended, 0)
})

test('空 session / 空应到名单不崩', () => {
  assert.equal(checkinState(null, '2026-12-13').state, 'future')
  assert.equal(checkinState(session({ expected_students: [] }), '2026-12-13').state, 'all')
})
