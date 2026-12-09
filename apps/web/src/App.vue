<script>
import { onSessionExpired } from './utils/events.js'
import { auth, restoreSession } from './stores/auth.js'

export default {
  onLaunch: function () {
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
