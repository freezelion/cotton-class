#!/usr/bin/env node
/**
 * 养成面板纯逻辑单测（node --test，不依赖浏览器 / uni）。
 * 只测映射到文案/图片与「不可喂」说明，交互防连点在页面层用 finally 保证。
 *
 * 用法：cd apps/web && node --test tools/pet-care.test.mjs
 */
import test from 'node:test'
import assert from 'node:assert/strict'

import {
  feedHint,
  moodImage,
  moodLabel,
  stageLabel,
} from '../src/utils/pet-care.js'

test('阶段名与情绪名：未知值回落，不出现 undefined', () => {
  assert.equal(stageLabel('sprout'), '棉苗')
  assert.equal(stageLabel('puff'), '棉朵')
  assert.equal(stageLabel('ball'), '棉球')
  assert.equal(stageLabel(undefined), '棉苗')
  assert.equal(moodLabel('sleepy'), '困了')
  assert.equal(moodLabel('hungry'), '饿了')
  assert.equal(moodLabel('celebrate'), '开心')
  assert.equal(moodLabel('wink'), '眨眼')
  assert.equal(moodLabel(null), '开心')
})

test('情绪到图片：饿与困都落到 sleep，庆祝落到 celebrate', () => {
  assert.match(moodImage('smile'), /smile\.webp$/)
  assert.match(moodImage('happy'), /smile\.webp$/)
  assert.match(moodImage('wink'), /wink\.webp$/)
  assert.match(moodImage('sleepy'), /sleep\.webp$/)
  assert.match(moodImage('hungry'), /sleep\.webp$/)
  assert.match(moodImage('celebrate'), /celebrate\.webp$/)
  assert.match(moodImage(undefined), /smile\.webp$/)
})

test('不可喂必须有文字说明：铃不足 vs 今日已喂满，两种都能讲清', () => {
  assert.equal(feedHint({ shells: 5, can_feed: true }), '')
  assert.match(feedHint({ shells: 3, can_feed: false }), /还差 2 铃/)
  assert.match(feedHint({ shells: 12, can_feed: false }), /今天已经喂过 2 次/)
  // 空输入也给出兜底说明，绝不出现「按钮灰了但没理由」
  assert.ok(feedHint(null))
})
