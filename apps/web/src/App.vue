<script>
import { onSessionExpired } from './utils/events.js'
import { auth, restoreSession } from './stores/auth.js'
import startA11yPatch from './utils/a11y.js'

export default {
  onLaunch: function () {
    // H5 无障碍补丁（uni 组件 inheritAttrs:false ⇒ alt/aria-label 不透传到真实 DOM）
    // ⚠️ 必须在这里启动（App 挂载后、页面渲染前），不能放 main.js 的 createApp ——
    //    那时 document.body 还没有内容，首屏图片补不到。
    startA11yPatch()
    // 启动即恢复会话（token 在 storage，失败就当未登录）
    restoreSession()
    // 会话过期（请求层判定）→ 回登录页
    onSessionExpired(() => {
      const pages = getCurrentPages()
      const current = pages.length ? pages[pages.length - 1].route : ''
      if (current === 'pages/login/login') return
      uni.reLaunch({ url: '/pages/login/login' })
    })
  },
  onShow: function () {
    console.log('[app] show', auth.logged ? '已登录' : '未登录')
  },
  onHide: function () {
    console.log('[app] hide')
  },
}
</script>

<style>
/* 全局样式拆成三个文件：
     tokens.css —— 设计令牌（颜色/字号/间距/圆角/阴影/触控目标）
     global.css —— 全局工具类（u-*）
   本文件只保留 App 自身逻辑，样式不再内联。 */
@import './styles/tokens.css';
@import './styles/global.css';
</style>
