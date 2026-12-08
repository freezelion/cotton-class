#!/usr/bin/env node
/**
 * 类名语义检查（任务书 §四.3：同名 class 全站只允许一种语义）。
 *
 * 规则：
 *   1. 命名约定：
 *      · `u-*`    全局工具类（App.vue 里定义，允许跨文件复用）
 *      · `cc-*`   组件内类（cc-<组件>-<语义>），**只允许出现在一个文件里**
 *      · `page-*` 页面内类（page-<页面>-<语义>），**只允许出现在一个文件里**
 *   2. 任何**非** `u-` 前缀的类名出现在 >1 个文件 → 报 ERROR（同名不同语义风险）
 *   3. 任何类名不满足前缀约定 → 报 ERROR
 *
 * 用法：npm run check:classes
 * 退出码 0 = 通过；1 = 有问题。
 */

import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = fileURLToPath(new URL('.', import.meta.url))
const srcDir = join(here, '..', 'src')

/** 递归列出 .vue 文件。 */
function listVue(dir) {
  const out = []
  for (const name of readdirSync(dir)) {
    const full = join(dir, name)
    if (statSync(full).isDirectory()) {
      out.push(...listVue(full))
    } else if (name.endsWith('.vue')) {
      out.push(full)
    }
  }
  return out
}

/** 抽出一个文件里用到的 class 名（静态 class + :class 里的字符串字面量）。 */
function extractClasses(source) {
  const names = new Set()
  const staticAttr = /(?<!:)class="([^"]*)"/g
  let match = staticAttr.exec(source)
  while (match) {
    match[1].split(/\s+/).forEach((token) => {
      const name = token.trim()
      if (name && !name.includes('\\') && !name.includes(':')) names.add(name)
    })
    match = staticAttr.exec(source)
  }
  // :class="{ 'a': cond }" → 只取对象的**键**；:class="['a','b']" → 取全部字面量
  const boundAttr = /:class="([^"]*)"/g
  match = boundAttr.exec(source)
  while (match) {
    const body = match[1].trim()
    if (body.startsWith('{')) {
      const keyLiteral = /['"]([A-Za-z][\w-]*)['"]\s*:/g
      let key = keyLiteral.exec(body)
      while (key) {
        names.add(key[1])
        key = keyLiteral.exec(body)
      }
    } else {
      const literal = /['"]([A-Za-z][\w-]*)['"]/g
      let inner = literal.exec(body)
      while (inner) {
        names.add(inner[1])
        inner = literal.exec(body)
      }
    }
    match = boundAttr.exec(source)
  }
  return names
}

const files = listVue(srcDir)
const usage = new Map()      // class 名 → Set(文件)
const unknownPrefix = []

for (const file of files) {
  const source = readFileSync(file, 'utf8')
  const rel = relative(join(here, '..'), file)
  for (const name of extractClasses(source)) {
    if (!usage.has(name)) usage.set(name, new Set())
    usage.get(name).add(rel)
    const ok = name.startsWith('u-') || name.startsWith('cc-') || name.startsWith('page-')
    if (!ok) unknownPrefix.push(`${name}  (${rel})`)
  }
}

const errors = []
for (const [name, fileSet] of usage) {
  if (fileSet.size > 1 && !name.startsWith('u-')) {
    errors.push(`同名 class「${name}」出现在 ${fileSet.size} 个文件：\n    ` + [...fileSet].join('\n    '))
  }
}
if (unknownPrefix.length) {
  errors.push('类名不符合前缀约定（u- / cc- / page-）：\n    ' + [...new Set(unknownPrefix)].join('\n    '))
}

const shared = [...usage.entries()].filter(([, set]) => set.size > 1)
console.log(`扫描文件：${files.length} 个 .vue`)
console.log(`类名总数：${usage.size}（跨文件复用的全局工具类 ${shared.length} 个）`)
if (shared.length) {
  console.log('全局工具类（唯一语义，需在 App.vue 里定义）：')
  for (const [name, set] of shared.sort()) {
    console.log(`  ${name}  ←  ${[...set].join(', ')}`)
  }
}

if (errors.length) {
  console.error('\n❌ 类名语义检查未通过：')
  for (const item of errors) {
    console.error('  · ' + item)
  }
  process.exit(1)
}
console.log('\n✅ 类名语义检查通过：同名 class 全站只有一种语义。')
