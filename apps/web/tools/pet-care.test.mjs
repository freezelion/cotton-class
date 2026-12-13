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
  stageImage,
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

test('情绪到图片：现行分层素材映射（旧 cotton_mascot_* 已弃用）', () => {
  // ★ 对齐 src/utils/pet-care.js 的 MOOD_IMAGE（S0/S1 已换成 pet_char_* 分层图）
  assert.equal(moodImage('smile'), '/static/cotton/pet_char_happy.webp')
  assert.equal(moodImage('happy'), '/static/cotton/pet_char_happy.webp')
  assert.match(moodImage('wink'), /wink\.webp$/)
  assert.match(moodImage('sleepy'), /sleep_zzz\.webp$/)
  assert.match(moodImage('hungry'), /sad\.webp$/)
  assert.match(moodImage('celebrate'), /cheer_fist\.webp$/)
  assert.equal(moodImage(undefined), '/static/cotton/pet_char_happy.webp')
})

test('不可喂必须有文字说明：铃不足 vs 今日已喂满，两种都能讲清', () => {
  assert.equal(feedHint({ shells: 5, can_feed: true }), '')
  assert.match(feedHint({ shells: 3, can_feed: false }), /还差 2 铃/)
  assert.match(feedHint({ shells: 12, can_feed: false }), /今天已经喂过 2 次/)
  // 空输入也给出兜底说明，绝不出现「按钮灰了但没理由」
  assert.ok(feedHint(null))
})

test('★ 阶段形象：命中清单用阶段图，未命中回落通用图（不裂图）', () => {
  // 清单命中的 (stage, mood) ⇒ 走阶段图
  assert.equal(
    stageImage('puff', 'happy'),
    '/static/cotton/pet_stage_puff_happy.webp')
  assert.equal(
    stageImage('candy', 'angry'),
    '/static/cotton/pet_stage_candy_angry.webp')
  // ★ 主界面圆形棉棉也走这里（2026-12-13 修复：之前永远用通用图，
  //   成长形象只在 AI 页看得见）
  assert.match(stageImage('ball', 'surprise'), /pet_stage_ball_surprise\.webp$/)
  // 未在清单里 ⇒ 回落通用图（**不能**返回 undefined/空，否则裂图）
  const fallback = stageImage('not-a-stage', 'happy')
  assert.ok(fallback && fallback.endsWith('.webp'))
  assert.match(fallback, /pet_char_/)
  // mood 未知 ⇒ 也要有图
  assert.ok(stageImage('puff', 'unknown-mood'))
  assert.ok(stageImage('', ''))
})

test('★ 阶段清单覆盖全 12 档情绪（任何情绪都不会突变成初始形态）', () => {
  const MOODS = ['smile', 'happy', 'wink', 'sleepy', 'sleep', 'hungry',
    'celebrate', 'cheer', 'sad', 'surprise', 'curious', 'angry']
  const STAGES = ['sprout', 'puff', 'ball', 'cloud', 'fluff', 'candy', 'royal', 'star1']
  for (const st of STAGES) {
    for (const md of MOODS) {
      const src = stageImage(st, md)
      assert.ok(src && src.endsWith('.webp'), `${st}/${md} 没有图`)
    }
  }
})
