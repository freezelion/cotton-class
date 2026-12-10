/**
 * 反馈接口（公开端点，无需登录）。
 * 函数仍统一走 request.js：一处一函数，页面不直接拼 URL。
 */
import { get, post } from '../utils/request.js'

/** 提交建议：text 必填、rating 1–5 可空、contact 选填且绝不公开。 */
export const apiSubmitFeedback = (body) => post('/api/feedback', body)

/**
 * 「大家的反馈」公开只读列表。
 * · before=<id>&limit=<n>，id DESC；后端做字段白名单 + 输出脱敏 + no-store。
 * · _t 是前端附加的缓存粉碎参数：部分端会缓存 GET，运营改完状态刷新页面
 *   必须立刻看到（60 秒内），不能让中间缓存挡住。
 */
export const apiListFeedback = (query) =>
  get('/api/feedback', Object.assign({}, query || {}, { _t: Date.now() }))
