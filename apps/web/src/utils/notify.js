/**
 * 轻提示 / 确认弹窗：统一出口，避免各页面各写一套。
 *
 * · toast：uni.showToast（icon none，文字原样透传）
 * · confirm：uni.showModal，**破坏性操作必走这里**
 */

/** 顶部/居中文字提示。 */
export function toast(message, duration = 2000) {
  const text = String(message == null ? '' : message)
  if (!text) return
  uni.showToast({ title: text, icon: 'none', duration })
}

/** 成功态提示（勾号）。 */
export function toastOk(message, duration = 1500) {
  const text = String(message == null ? '' : message)
  if (!text) return
  uni.showToast({ title: text, icon: 'success', duration })
}

/**
 * 确认弹窗。resolve(true) = 用户点了确定。
 * @param {string} content 主文案
 * @param {object} opts {title, confirmText, cancelText, danger}
 */
export function confirm(content, opts = {}) {
  const options = {
    title: opts.title || '确认一下',
    confirmText: opts.confirmText || '确定',
    cancelText: opts.cancelText || '取消',
    confirmColor: opts.danger ? '#C92A2A' : '#1F7A6B',
  }
  return new Promise((resolve) => {
    uni.showModal({
      title: options.title,
      content: String(content == null ? '' : content),
      confirmText: options.confirmText,
      cancelText: options.cancelText,
      confirmColor: options.confirmColor,
      cancelColor: '#5A6069',
      success: (res) => resolve(!!res.confirm),
      fail: () => resolve(false),
    })
  })
}
