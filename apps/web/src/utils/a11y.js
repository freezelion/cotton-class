/**
 * H5 无障碍属性补丁（全局，仅 H5 生效）。
 *
 * 🚨 为什么需要：
 *   uni-app H5 的 `<image>` / `<input>` / `<textarea>` 组件都设了
 *   `inheritAttrs: false` —— 写在模板上的 `alt` / `aria-label`
 *   **不会**透传到内部真实的 `<img>` / `<input>` 元素上。
 *   ⇒ axe-core 扫到的仍是「图片没有替代文本」「表单控件没有标签」。
 *
 *   小程序端没有这个问题（原生组件有自己的 a11y 映射），所以本补丁
 *   只在 H5（存在 window/document）时生效。
 *
 * 做法：
 *   1. 找到带 alt / aria-label 的 uni 组件宿主
 *   2. 把属性复制到内部真实的 img / input / textarea
 *   3. MutationObserver 兜底：后续动态渲染的节点也补上
 *
 * 注意：只做「透传」，不自己发明标签文案 —— 文案由源码里的 alt/aria-label 决定。
 */

const PATCH_KEY = '__ccA11yPatched'

function isH5() {
  return typeof window !== 'undefined' && typeof document !== 'undefined'
}

function copyAttr(host, inner) {
  if (!host || !inner || inner[PATCH_KEY]) return
  const tag = inner.tagName.toLowerCase()
  // alt：img 需要（装饰图传空串即可）
  const alt = host.getAttribute('alt')
  if (alt !== null && tag === 'img' && !inner.hasAttribute('alt')) {
    inner.setAttribute('alt', alt)
  }
  // aria-label：任何可交互/有语义元素
  const aria = host.getAttribute('aria-label')
  if (aria && !inner.hasAttribute('aria-label')) {
    inner.setAttribute('aria-label', aria)
  }
  // aria-hidden：装饰性图片
  const hidden = host.getAttribute('aria-hidden')
  if (hidden !== null && !inner.hasAttribute('aria-hidden')) {
    inner.setAttribute('aria-hidden', hidden)
  }
  inner[PATCH_KEY] = true
}

function patchOnce(root) {
  const scope = root || document
  // uni-image → 内部 img
  scope.querySelectorAll('uni-image[alt], uni-image[aria-hidden]').forEach((host) => {
    copyAttr(host, host.querySelector('img'))
  })
  // uni-input / uni-textarea → 内部 input/textarea
  scope.querySelectorAll('uni-input[aria-label], uni-textarea[aria-label]').forEach((host) => {
    copyAttr(host, host.querySelector('input, textarea'))
  })
  // 兜底：任何带 aria-label 的宿主
  scope.querySelectorAll('[aria-label]').forEach((host) => {
    if (host.tagName.toLowerCase().startsWith('uni-')) {
      const inner = host.querySelector('img, input, textarea')
      if (inner) copyAttr(host, inner)
    }
  })
  // 底部导航图标：uni 的 tabBar 自己渲染 <img>，既不是 uni-image 也没有 alt。
  // 这些图标是**装饰**（旁边有文字标签），按 a11y 规范应标 aria-hidden。
  document.querySelectorAll('.uni-tabbar__icon img, .uni-tabbar img').forEach((img) => {
    if (!img.hasAttribute('alt')) img.setAttribute('alt', '')
    if (!img.hasAttribute('aria-hidden')) img.setAttribute('aria-hidden', 'true')
  })
  // 兜底：任何没有 alt 的 img（uni 内部生成的）→ 视为装饰
  document.querySelectorAll('img:not([alt])').forEach((img) => {
    img.setAttribute('alt', '')
  })
}

function startA11yPatch() {
  if (!isH5()) return
  if (window.__ccA11yPatchStarted) return
  window.__ccA11yPatchStarted = true

  patchOnce(document)

  const observer = new MutationObserver((mutations) => {
    for (const m of mutations) {
      m.addedNodes.forEach((node) => {
        if (node.nodeType !== 1) return
        patchOnce(node)
        if (node.matches && node.matches('uni-image[alt], uni-input[aria-label], uni-textarea[aria-label]')) {
          patchOnce(node.parentNode || document)
        }
      })
    }
  })
  observer.observe(document.body, { childList: true, subtree: true })
}

export default startA11yPatch
