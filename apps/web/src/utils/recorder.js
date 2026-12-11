/**
 * 录音工具：uni.getRecorderManager() 封装 + **H5 MediaRecorder 回退**（P6-A U2 / §14A）。
 *
 * 口径（任务书 §0，两版必须一致）：
 *   · 默认 15 秒自动停：到点调 stop()，结果由 onStop 回调带回。
 *   · 任何失败（含权限被拒）只走 onError 回调：前端不弹错、不转圈。
 *   · 单例 + 一次性回调注册：重复调用不叠加监听，结果只回填一次。
 *
 * 🚨 2026-12-11 修复「点说话没反应」：H5 上 `uni.getRecorderManager` **不存在**
 * （真浏览器实测 typeof === 'undefined'），原实现同步抛错 → 静默 onError ⇒ 按钮看着没反应。
 * ⇒ 加 H5 回退；**原生（App/小程序）路径逐字保留，零行为变更**。
 *
 * 用法：
 *   startRecording({ maxSeconds: 15, onStop: (filePath) => {}, onError: () => {} })
 *   stopRecording()
 *   isRecording()
 */

let manager = null          // 原生 recorderManager
let h5Recorder = null       // H5 MediaRecorder
let h5Stream = null
let h5Chunks = []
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

function isH5() {
  // 🚨 不能靠 `typeof uni.getRecorderManager === 'function'` 判断平台：
  //    uni-app 编译期会把这个点号访问**静态改写**成框架 chunk 里的导入绑定，
  //    H5 上它是个「存在但一调用就抛」的函数桩 ⇒ 检查假阳性，永远走原生分支。
  //    真浏览器实测：typeof === 'function' 但调用即 error（点说话没反应的真因）。
  //    改用运行时平台特征（小程序 wx/my、App plus 都不具备 DOM）。
  return typeof window === 'object' && !!window.document
    && typeof navigator === 'object'
    // ⚠️ 不能排除 wx：uni-app H5 里 wx 是个兼容 shim（typeof wx === 'object'），
    //    拿它当「小程序特征」会假阴性，又走回原生分支。小程序本身没有 DOM ⇒ 已被上面排除。
    && typeof plus === 'undefined'   // App-Plus（含 App-Vue 的 WebView）有 plus，但也不是 H5
}

function hasNativeRecorder() {
  if (isH5()) return false
  return typeof uni !== 'undefined' && uni && typeof uni.getRecorderManager === 'function'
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

/* ── H5 回退：MediaRecorder ─────────────────────────────── */

function stopH5Tracks() {
  if (h5Stream) {
    try {
      h5Stream.getTracks().forEach((t) => t.stop && t.stop())
    } catch (err) {
      // 静默
    }
    h5Stream = null
  }
}

function pickMimeType() {
  if (typeof MediaRecorder === 'undefined') return ''
  const candidates = [
    'audio/webm;codecs=opus',
    'audio/webm',
    'audio/mp4',
    'audio/mpeg',
  ]
  if (typeof MediaRecorder.isTypeSupported !== 'function') return ''
  return candidates.find((m) => MediaRecorder.isTypeSupported(m)) || ''
}

async function startH5() {
  try {
    const md = typeof navigator !== 'undefined' ? navigator.mediaDevices : null
    if (!md || typeof md.getUserMedia !== 'function' || typeof MediaRecorder === 'undefined') {
      settle('error', null)
      return
    }
    const stream = await md.getUserMedia({ audio: true })
    // 权限弹窗期间用户点了停止 → 立刻释放，不留"幽灵录音"
    if (!recording) {
      try {
        stream.getTracks().forEach((t) => t.stop && t.stop())
      } catch (err) {
        // 静默
      }
      return
    }
    h5Stream = stream
    const mime = pickMimeType()
    const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined)
    h5Recorder = rec
    h5Chunks = []
    rec.ondataavailable = (ev) => {
      if (ev && ev.data && ev.data.size > 0) h5Chunks.push(ev.data)
    }
    rec.onstop = () => {
      const blob = new Blob(h5Chunks, { type: rec.mimeType || 'audio/webm' })
      h5Chunks = []
      h5Recorder = null
      stopH5Tracks()
      // blob: 前缀是给 apiTranscribeAudio 的指纹（H5 走 fetch 上传，不走 uni.uploadFile）
      settle('stop', URL.createObjectURL(blob))
    }
    rec.onerror = () => {
      h5Recorder = null
      stopH5Tracks()
      settle('error', null)
    }
    // timeslice 让长录音持续产出分片，15s 到点 stop 时一定有数据
    rec.start(250)
  } catch (err) {
    h5Recorder = null
    stopH5Tracks()
    settle('error', null)
  }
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

  if (!hasNativeRecorder()) {
    // H5：没有 uni.getRecorderManager ⇒ 走浏览器原生录音
    recording = true
    startH5()
    clearAutoStop()
    autoStopTimer = setTimeout(() => {
      autoStopTimer = null
      stopRecording()
    }, maxSeconds * 1000)
    return
  }

  // 原生路径（App / 小程序）：与修复前逐字一致。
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
  if (!recording) return
  if (!hasNativeRecorder()) {
    if (h5Recorder && h5Recorder.state !== 'inactive') {
      try {
        h5Recorder.stop()
      } catch (err) {
        settle('error', null)
      }
    }
    return
  }
  if (!manager) return
  try {
    manager.stop()
  } catch (err) {
    settle('error', null)
  }
}

export function isRecording() {
  return recording
}
