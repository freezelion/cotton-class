/**
 * 极简事件总线：只用来解耦「请求层发现登录态过期」与「状态仓库清场」。
 * （避免 request.js ←→ stores/auth.js 循环依赖）
 */

const handlers = []

/** 注册会话过期回调，返回注销函数。 */
export function onSessionExpired(handler) {
  if (typeof handler !== 'function') return function () {}
  handlers.push(handler)
  return function off() {
    const index = handlers.indexOf(handler)
    if (index >= 0) handlers.splice(index, 1)
  }
}

/** 触发「会话过期」。 */
export function emitSessionExpired() {
  handlers.slice().forEach((handler) => {
    try {
      handler()
    } catch (err) {
      console.warn('[events] 会话过期回调异常', err)
    }
  })
}
