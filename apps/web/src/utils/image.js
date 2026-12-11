/**
 * 图片 → base64（不含 data: 前缀），并在转换前把长边压到 ≤1280px。
 *
 * 🚨 为什么要压缩：/api/intent/draft 把 image_base64 交给 LLM，原图动辄 3~5MB，
 *    既慢又容易撑爆请求体。classes.vue 里已有的 readImageBase64 不压缩，
 *    本模块在它基础上补一层长边限制；不修改 classes.vue（旧入口仍需保留）。
 *
 * 两端做法：
 *   · H5：canvas 等比缩小 + JPEG 0.72 → dataURL → base64；
 *   · 小程序：uni.compressImage（quality 70 + 目标宽高）→ 再读文件 base64。
 * 任何一步失败都回落到「原图 base64」，绝不让对话框卡住或弹错。
 */

const MAX_EDGE = 1280

/** 原图 → base64（照抄 classes.vue：H5 用 FileReader，小程序用文件系统）。 */
export function readImageBase64(filePath) {
  if (!filePath) return Promise.resolve('')
  if (typeof window !== 'undefined' && typeof document !== 'undefined') {
    return fetch(filePath)
      .then((res) => res.blob())
      .then((blob) => new Promise((resolve, reject) => {
        const reader = new FileReader()
        reader.onload = () => resolve(String(reader.result || '').split(',')[1] || '')
        reader.onerror = () => reject(new Error('读取图片失败'))
        reader.readAsDataURL(blob)
      }))
  }
  return new Promise((resolve, reject) => {
    try {
      uni.getFileSystemManager().readFile({
        filePath: filePath,
        encoding: 'base64',
        success: (res) => resolve(res.data || ''),
        fail: (err) => reject(err),
      })
    } catch (err) {
      reject(err)
    }
  })
}

/** 'HH' 等比缩放：返回不超过 maxEdge 的宽高整数。 */
export function fitSize(width, height, maxEdge) {
  const w = Number(width) || 0
  const h = Number(height) || 0
  const limit = Number(maxEdge) > 0 ? Number(maxEdge) : MAX_EDGE
  if (!w || !h) return { width: 0, height: 0 }
  if (w <= limit && h <= limit) return { width: w, height: h }
  const ratio = Math.min(limit / w, limit / h)
  return { width: Math.max(1, Math.round(w * ratio)), height: Math.max(1, Math.round(h * ratio)) }
}

function h5CompressedBase64(filePath) {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.onload = () => {
      try {
        const size = fitSize(img.naturalWidth || img.width, img.naturalHeight || img.height, MAX_EDGE)
        const canvas = document.createElement('canvas')
        canvas.width = size.width || 1
        canvas.height = size.height || 1
        const ctx = canvas.getContext('2d')
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
        const url = canvas.toDataURL('image/jpeg', 0.72)
        resolve(String(url || '').split(',')[1] || '')
      } catch (err) {
        reject(err)
      }
    }
    img.onerror = () => reject(new Error('图片解码失败'))
    img.src = filePath
  })
}

function mpCompressedPath(filePath) {
  return new Promise((resolve) => {
    // 拿不到图片尺寸 / 压缩不支持 → 原图，静默回落
    if (!uni.getImageInfo || !uni.compressImage) {
      resolve(filePath)
      return
    }
    uni.getImageInfo({
      src: filePath,
      success: (info) => {
        const size = fitSize(info.width, info.height, MAX_EDGE)
        uni.compressImage({
          src: filePath,
          quality: 70,
          compressedWidth: size.width,
          compressedHeight: size.height,
          success: (res) => resolve((res && res.tempFilePath) || filePath),
          fail: () => resolve(filePath),
        })
      },
      fail: () => resolve(filePath),
    })
  })
}

/** 选图 → 压缩 → base64；失败返回空串（调用方静默降级，不弹错）。 */
export async function chooseCompressedImageBase64() {
  try {
    const res = await new Promise((resolve, reject) => {
      uni.chooseImage({
        count: 1,
        sizeType: ['compressed'],
        success: resolve,
        fail: reject,
      })
    })
    const path = res && res.tempFilePaths && res.tempFilePaths[0]
    if (!path) return { path: '', base64: '' }
    if (typeof window !== 'undefined' && typeof document !== 'undefined') {
      let base64 = ''
      try {
        base64 = await h5CompressedBase64(path)
      } catch (err) {
        base64 = ''
      }
      if (!base64) base64 = await readImageBase64(path).catch(() => '')
      return { path: path, base64: base64 }
    }
    const compressed = await mpCompressedPath(path)
    const base64 = await readImageBase64(compressed).catch(() => '')
    return { path: path, base64: base64 }
  } catch (err) {
    // 取消选图 / 读图失败：静默，文字通道照常可用
    return { path: '', base64: '' }
  }
}
