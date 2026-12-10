#!/usr/bin/env node
/**
 * 意图面板「🎙 说话」录音按钮门禁（P6-A U3）。
 *
 * 纯静态检查，不需要起服务、不需要浏览器：
 *   1. classes.vue 的意图面板里存在录音按钮（cc-intent-voice-btn，
 *      aria-label 含「说话/录音」，文案含 🎙，且挂了 u-btn--sm）。
 *   2. 该按钮命中区 ≥44px：
 *      · min-height 来自 .u-btn--sm → var(--cc-tap-md)
 *      · min-width  来自 .cc-intent-voice-btn
 *      解析 CSS 变量后断言两边都 ≥44。
 *
 * 用法：npm run check:voice   或   node tools/check-voice-button.mjs
 * 退出码 0 = 通过；1 = 有问题。
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = fileURLToPath(new URL('.', import.meta.url))
const src = join(here, '..', 'src')
const vue = readFileSync(join(src, 'pages', 'classes', 'classes.vue'), 'utf8')
const globalCss = readFileSync(join(src, 'styles', 'global.css'), 'utf8')
const tokensCss = readFileSync(join(src, 'styles', 'tokens.css'), 'utf8')

const errors = []
function check(cond, okMsg, errMsg) {
  if (cond) console.log('  ✓ ' + okMsg)
  else { console.error('  ✗ ' + errMsg); errors.push(errMsg) }
}

/** 从 tokens.css 抽出 --cc-* 变量表。 */
const tokens = {}
for (const m of tokensCss.matchAll(/(--cc-[a-z0-9-]+):\s*([^;]+);/g)) tokens[m[1]] = m[2]

/** 解析 px；支持 var(--x) 一层间接引用。 */
function px(raw) {
  const s = String(raw || '').trim()
  const v = /^var\(\s*(--[\w-]+)\s*\)$/.exec(s)
  const n = v ? tokens[v[1]] : s
  const m = /^([\d.]+)\s*px/.exec(String(n || '').trim())
  return m ? Number(m[1]) : NaN
}

/** 取某个 CSS 选择器块里某属性的原始值。 */
function prop(block, name) {
  const m = new RegExp('(?:^|;)\\s*' + name + '\\s*:\\s*([^;]+)', 'm').exec(block || '')
  return m ? m[1].trim() : null
}

// ── 1. 录音按钮存在且在意图面板里 ─────────────────────────
const btnTag = /<button\b([^>]*cc-intent-voice-btn[^>]*)>([\s\S]*?)<\/button>/.exec(vue)
check(!!btnTag, '意图面板存在 cc-intent-voice-btn 录音按钮', '未找到 cc-intent-voice-btn 录音按钮')
if (btnTag) {
  const attrs = btnTag[1]
  const label = /aria-label="([^"]*)"/.exec(attrs)
  check(/u-btn--sm/.test(attrs), '录音按钮使用 u-btn--sm（保证 ≥44px 高度）', '录音按钮缺少 u-btn--sm 类')
  check(!!label && /说话|录音/.test(label[1]), '录音按钮有无障碍标签（说话/录音）', '录音按钮缺少合适的 aria-label')
  check(/🎙/.test(btnTag[2]), '录音按钮文案含 🎙 说话', '录音按钮文案不含 🎙')
}

// ── 2. 命中区 ≥44px ──────────────────────────────────
const smBlock = /\.u-btn--sm\s*\{([^}]*)\}/.exec(globalCss)
const minHeightRaw = smBlock ? prop(smBlock[1], 'min-height') : null
const minHeight = px(minHeightRaw)
check(minHeight >= 44, `录音按钮 min-height = ${minHeight}px（≥44）`,
  `.u-btn--sm 的 min-height 解析为 ${minHeightRaw} → ${minHeight}px，未达到 44px`)

const voiceBlock = /\.cc-intent-voice-btn\s*\{([^}]*)\}/.exec(vue)
const minWidthRaw = voiceBlock ? prop(voiceBlock[1], 'min-width') : null
const minWidth = px(minWidthRaw)
check(minWidth >= 44, `录音按钮 min-width = ${minWidth}px（≥44）`,
  `.cc-intent-voice-btn 的 min-width 解析为 ${minWidthRaw} → ${minWidth}px，未达到 44px`)

if (errors.length) {
  console.error('\n❌ 录音按钮门禁未通过：')
  for (const e of errors) console.error('  · ' + e)
  process.exit(1)
}
console.log('\n✅ 意图面板录音按钮存在且命中区 ≥44px。')
