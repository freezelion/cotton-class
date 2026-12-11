/**
 * 日期工具：**纯 JS Date，公共代码里不出现 window / document**。
 *
 * 星期口径与后端一致：**Python weekday**（Mon=0 … Sun=6），
 * 与 settings 的 `week_start`（0=周一, 6=周日）同一个坐标系。
 */

export const WEEKDAY_NAMES = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
export const WEEKDAY_SHORT = ['一', '二', '三', '四', '五', '六', '日']

export function pad2(value) {
  const n = Number(value)
  return n < 10 ? '0' + n : String(n)
}

/** 当前毫秒时间戳：全项目时间读取的统一入口（节流/时长计算都走这里）。 */
export function nowMs() {
  return new Date().getTime()
}

/** Date → 'YYYY-MM-DD'（本地时区）。 */
export function toDateText(date) {
  if (!date) return ''
  return date.getFullYear() + '-' + pad2(date.getMonth() + 1) + '-' + pad2(date.getDate())
}

/** 今天（本地 0 点）。 */
export function todayDate() {
  const now = new Date()
  return new Date(now.getFullYear(), now.getMonth(), now.getDate())
}

/** 今天（'YYYY-MM-DD'）。 */
export function todayText() {
  return toDateText(todayDate())
}

/** 'YYYY-MM-DD' → Date（本地 0 点）；非法 → null。 */
export function parseDate(text) {
  if (!text) return null
  const matched = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(text).trim())
  if (!matched) return null
  const date = new Date(Number(matched[1]), Number(matched[2]) - 1, Number(matched[3]))
  return isNaN(date.getTime()) ? null : date
}

/** Date + n 天（返回新对象）。 */
export function addDays(date, days) {
  const next = new Date(date.getTime())
  next.setDate(next.getDate() + Number(days || 0))
  return next
}

/** Date → Python weekday（Mon=0 … Sun=6）。 */
export function weekdayIndex(date) {
  return (date.getDay() + 6) % 7
}

/** Python weekday → 中文名。 */
export function weekdayName(index) {
  return WEEKDAY_NAMES[Number(index)] || ''
}

/** 两个日期相差天数（to - from）。 */
export function diffDays(from, to) {
  const a = new Date(from.getFullYear(), from.getMonth(), from.getDate())
  const b = new Date(to.getFullYear(), to.getMonth(), to.getDate())
  return Math.round((b.getTime() - a.getTime()) / 86400000)
}

/** 月视图网格：6 行 × 7 列 = 42 格，首尾用邻月补白。 */
export function monthGrid(year, month, weekStart) {
  const start = weekStartOf(new Date(year, month, 1), weekStart)
  const cells = []
  for (let index = 0; index < 42; index++) {
    const date = addDays(start, index)
    cells.push(makeCell(date, date.getMonth() === month))
  }
  return cells
}

/** 周视图：7 格。 */
export function weekCells(date, weekStart) {
  const start = weekStartOf(date, weekStart)
  const cells = []
  for (let index = 0; index < 7; index++) {
    cells.push(makeCell(addDays(start, index), true))
  }
  return cells
}

/** 所在周的起始日（按 weekStart 对齐）。 */
export function weekStartOf(date, weekStart) {
  const start = Number(weekStart || 0)
  const offset = (weekdayIndex(date) - start + 7) % 7
  return addDays(date, -offset)
}

/** 网格单元的统一结构。 */
export function makeCell(date, inMonth) {
  const text = toDateText(date)
  return {
    date: text,
    day: date.getDate(),
    inMonth: inMonth !== false,
    isToday: text === todayText(),
    weekday: weekdayIndex(date),
  }
}

/** 'YYYY-MM-DD' 区间列表（含首尾）。 */
export function dateRange(fromText, toText) {
  const from = parseDate(fromText)
  const to = parseDate(toText)
  if (!from || !to) return []
  const out = []
  let cursor = from
  while (cursor.getTime() <= to.getTime() && out.length < 500) {
    out.push(toDateText(cursor))
    cursor = addDays(cursor, 1)
  }
  return out
}

/**
 * 未来 N 周内按排课规则能排出的课次数。
 *
 * 口径与后端 `ensure_sessions_range` 对齐：
 *   · 按 slot 逐个匹配星期；
 *   · 同一天同一时间只算一节（后端按 (date, time) 去重）。
 */
export function countSessionsInWeeks(slots, weeks, fromDate) {
  const span = Math.max(1, Number(weeks || 4))
  const start = fromDate ? new Date(fromDate.getTime()) : todayDate()
  const keys = {}
  for (let index = 0; index < span * 7; index++) {
    const date = addDays(start, index)
    const weekday = weekdayIndex(date)
    for (const slot of slots || []) {
      const days = slot.days || []
      if (days.indexOf(weekday) < 0) continue
      const key = toDateText(date) + '@' + String(slot.time || '')
      keys[key] = true
    }
  }
  return Object.keys(keys).length
}

/** 'YYYY-MM-DD' → '3月8日'（页面展示用）。 */
export function friendlyDate(text) {
  const date = parseDate(text)
  if (!date) return String(text || '')
  return date.getMonth() + 1 + '月' + date.getDate() + '日'
}

/** 'YYYY-MM-DD' → '3月8日 周六'。 */
export function friendlyDateWithWeekday(text) {
  const date = parseDate(text)
  if (!date) return String(text || '')
  return friendlyDate(text) + ' ' + weekdayName(weekdayIndex(date))
}

/** 出生日期 → 默认 PIN（MMDD，弱 PIN 退化为 YYMMDD，与后端 pins.default_pin_for 一致）。 */
export function defaultPinFor(birthText) {
  const date = parseDate(birthText)
  if (!date) return ''
  const mm = pad2(date.getMonth() + 1)
  const dd = pad2(date.getDate())
  const mmdd = mm + dd
  const weak = ['0000', '1111', '2222', '3333', '4444', '5555', '6666', '7777', '8888', '9999',
    '1234', '4321', '1212', '6969', '2580', '1122', '1990', '2000', '2020', '1000',
    '12345', '54321', '11111', '00000', '000000', '111111', '222222', '333333', '444444',
    '555555', '666666', '777777', '888888', '999999', '123456', '654321', '121212', '010101']
  if (weak.indexOf(mmdd) < 0) return mmdd
  const yy = pad2(date.getFullYear() % 100)
  return yy + mm + dd
}
