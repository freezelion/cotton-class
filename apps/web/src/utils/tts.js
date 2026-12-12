/**
 * TTS 朗读（★ 2026-12-12 用户需求：小喇叭开关，默认开，可被任何操作打断）。
 *
 * 口径：
 *   · H5：用浏览器内置 Web Speech API（**不需要密钥、不需要服务端**）；
 *     不支持时静默降级（什么都不做，绝不报错打扰用户）。
 *   · 小程序端：uni-app 没有内置 TTS ⇒ 静默降级（返回 false 表示没念）。
 *   · **可打断**：任何时候调 stopSpeaking() 立即停（关喇叭/按发送/按说话/按拍照/离开页面）。
 *   · 不朗读技术性内容：只念给用户听的自然语言（调用方负责选文本）。
 */

const STORE_KEY = 'cotton_tts_on'
const VOICE_KEY = 'cotton_tts_voice'

let voicesReady = false

function synth() {
  if (typeof window === 'undefined' || typeof window.speechSynthesis === 'undefined') return null
  return window.speechSynthesis
}

/** 开关状态（默认开；localStorage 记忆；读不到就默认开）。 */
export function loadTtsSetting() {
  try {
    const v = window.localStorage.getItem(STORE_KEY)
    if (v === '0') return false
    if (v === '1') return true
  } catch (err) {
    // 读不到就用默认值
  }
  return true
}

export function saveTtsSetting(on) {
  try {
    window.localStorage.setItem(STORE_KEY, on ? '1' : '0')
  } catch (err) {
    // 存不了就算了，本次会话内仍然有效
  }
}

/** 立即停止朗读（打断）。 */
export function stopSpeaking() {
  const s = synth()
  if (!s) return
  try {
    s.cancel()
  } catch (err) {
    // 静默
  }
}

export function isSpeaking() {
  const s = synth()
  if (!s) return false
  try {
    return s.speaking || s.pending
  } catch (err) {
    return false
  }
}

/** 中文音色候选（用户 2026-12-12：「语音虽然是女生但是有些成熟，有其他选择吗」）。 */
const ZH_PREFERRED = [
  'Xiaoxiao', '晓晓', '晓晓',   // 微软女声，年轻
  'Xiaoyi', '晓伊',
  'Huihui', '婷婷', 'Ting-Ting', 'Tingting', '美嘉', 'Meijia',
  'Samantha', 'Karen', 'Moira',
  'Flo', 'Sandy', 'Shelley',   // macOS novelty 童声
  'Google 普通话', 'Google 粤語',
]

/** 系统里可用的中文音色（返回 [{name, lang, uri}]）。取不到就返回 []。 */
export function listVoices() {
  const s = synth()
  if (!s) return []
  let all = []
  try {
    all = s.getVoices() || []
  } catch (err) {
    return []
  }
  const zh = all.filter((v) => /zh|cmn|Chinese|中文|普通话/i.test((v.lang || '') + ' ' + (v.name || '')))
  if (!zh.length) return []
  // 排序：偏好名单靠前，其余按名称
  const rank = (v) => {
    const i = ZH_PREFERRED.findIndex((p) => (v.name || '').indexOf(p) >= 0)
    return i >= 0 ? i : 99
  }
  return zh
    .map((v) => ({ name: v.name, lang: v.lang, uri: v.voiceURI }))
    .sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name))
}

/** 用户上次选的音色（没有就用默认：第一个中文音色）。 */
export function loadVoice() {
  try {
    return window.localStorage.getItem(VOICE_KEY) || ''
  } catch (err) {
    return ''
  }
}

export function saveVoice(name) {
  try {
    if (name) window.localStorage.setItem(VOICE_KEY, name)
    else window.localStorage.removeItem(VOICE_KEY)
  } catch (err) {
    // 存不了也不影响本次会话
  }
}

/**
 * 朗读一段文字。
 * @returns {boolean} 是否真的开始念（false = 不支持/空文本/被拒绝）
 */
export function speak(text, options = {}) {
  const s = synth()
  const body = String(text || '').trim()
  if (!s || !body) return false
  try {
    s.cancel()                       // 新的来了就打断旧的
    const utter = new window.SpeechSynthesisUtterance(body)
    utter.lang = options.lang || 'zh-CN'
    utter.rate = Number(options.rate) || 1
    utter.pitch = Number(options.pitch) || 1
    // 选音色：优先用户指定的，其次偏好名单里的中文音色
    try {
      const want = options.voice || loadVoice()
      const vs = s.getVoices() || []
      let picked = null
      if (want) picked = vs.find((v) => v.name === want || v.voiceURI === want) || null
      if (!picked) {
        picked = vs.find((v) => ZH_PREFERRED.some((p) => (v.name || '').indexOf(p) >= 0)) || null
      }
      if (!picked) picked = vs.find((v) => /zh|cmn|Chinese/i.test(v.lang || '')) || null
      if (picked) utter.voice = picked
      voicesReady = true
    } catch (err) {
      // 取不到声音就用默认
    }
    utter.onend = () => {
      if (typeof options.onEnd === 'function') options.onEnd()
    }
    utter.onerror = () => {
      if (typeof options.onEnd === 'function') options.onEnd()
    }
    s.speak(utter)
    return true
  } catch (err) {
    return false
  }
}
