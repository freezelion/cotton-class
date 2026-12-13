// 棉棉多时机说话的时序常量回归（2026-12-13 用户「多种说话时机的组合」）
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readFileSync } from 'node:fs'

const src = readFileSync(new URL('../src/utils/pet-suggestions.js', import.meta.url), 'utf8')

test('三时机常量齐全且量级合理', () => {
  const num = (name) => {
    const m = src.match(new RegExp(`export const ${name}\\s*=\\s*(\\d+)`))
    assert.ok(m, `缺少常量 ${name}`)
    return Number(m[1])
  }
  const hide = num('BUBBLE_AUTO_HIDE_MS')
  const gap = num('SAY_GAP_MS')
  const repeat = num('REPEAT_SAY_MS')
  assert.equal(hide, 8000, '气泡 8s 自动收起不变')
  assert.equal(gap, 45000, '切页 45s 冷却防刷屏不变')
  assert.ok(repeat > gap * 2, '定时再冒间隔须明显大于切页冷却')
})

test('force 通道跳过冷却、手动触发函数存在', () => {
  assert.ok(/force \|\| at - \(Number\(petState\.state\.lastBubbleAt\)/.test(src),
    'applyPetBubble 须支持 force 跳过冷却')
  assert.ok(/export function sayNow\(/.test(src), '须有手动触发 sayNow')
  assert.ok(/onPetPageHide\(/.test(src), '须有页面切后台停定时的钩子')
  assert.ok(/pageVisible/.test(src), '定时再冒须有前台守卫')
})

test('多时机全部复用同一 sayText 通道，不新建接口', () => {
  assert.ok(/apiPetSay\(/.test(src), '仍走 /api/pet/say')
  assert.ok(!/api[A-Z]\w*Say[A-Z]/.test(src.replace('apiPetSay', '')), '不得新增第二个 say 接口')
})
