/**
 * 录音工具：uni.getRecorderManager() 封装，**纯前端，不含业务**（P6-A U2）。
 *
 * 口径（任务书 §0）：
 *   · 默认 15 秒自动停：到点调 stop()，文件路径由 onStop 回调带回。
 *   · 任何失败（含 H5 浏览器录音权限被拒）只走 onError 回调：前端不弹错、不转圈。
 *   · 单例 manager + 一次性回调注册：重复调用不会叠加监听，结果只回填一次。
 *
 * 用法：
 *   startRecording({ maxSeconds: 15, onStop: (filePath) => {}, onError: () => {} })
 *   stopRecording()
 *   isRecording()
 */

let manager = null
let recording = false
let autoStopTimer = null
let handlers = { onStop: null, onError: null }

function clearAutoStop() {
  if (autoStopTimer !== null) {
    clearTimeout(autoStopTimer)
    autoStopTimer = null
  }
}

/** 收尾并清空回调：onStop / onError 都只触发一次。 */
function settle(kind, payload) {
  // 迟到的 onStop（已被 error 清场）直接忽略，避免旧录音串进新流程。
  if (kind === 'stop' && !recording) return
  recording = false
  clearAutoStop()
  const cb = kind === 'stop' ? handlers.onStop : handlers.onError
  handlers = { onStop: null, onError: null }
  if (typeof cb === 'function') {
    try {
      cb(payload)
    } catch (err) {
      // 调用方异常不外抛，保持静默
    }
  }
}

function ensureManager() {
  if (manager) return manager
  manager = uni.getRecorderManager()
  manager.onStop((res) => settle('stop', (res && res.tempFilePath) || ''))
  manager.onError(() => settle('error', null))
  // 来电/切后台等打断：能停就停，结果照常走 onStop；H5 无此 API 时跳过。
  if (typeof manager.onInterruptionEnd === 'function') {
    manager.onInterruptionEnd(() => {
      if (recording) {
        try {
          manager.stop()
        } catch (err) {
          // 静默
        }
      }
    })
  }
  return manager
}

/** 开始录音；已在录音中则直接返回，避免两次结果串台。 */
export function startRecording(options = {}) {
  if (recording) return
  const opts = options || {}
  const maxSeconds = Math.max(1, Number(opts.maxSeconds) || 15)
  handlers = {
    onStop: typeof opts.onStop === 'function' ? opts.onStop : null,
    onError: typeof opts.onError === 'function' ? opts.onError : null,
  }

  let mgr
  try {
    mgr = ensureManager()
  } catch (err) {
    settle('error', null)
    return
  }

  recording = true
  try {
    mgr.start({
      format: 'mp3',
      sampleRate: 16000,
      numberOfChannels: 1,
    })
  } catch (err) {
    // H5 未授权等同步抛错 → 静默
    settle('error', null)
    return
  }

  clearAutoStop()
  autoStopTimer = setTimeout(() => {
    autoStopTimer = null
    if (recording) {
      try {
        mgr.stop()
      } catch (err) {
        settle('error', null)
      }
    }
  }, maxSeconds * 1000)
}

/** 主动停止；不在这里清状态，等 onStop 带文件路径回来。 */
export function stopRecording() {
  if (!recording || !manager) return
  try {
    manager.stop()
  } catch (err) {
    settle('error', null)
  }
}

export function isRecording() {
  return recording
}
