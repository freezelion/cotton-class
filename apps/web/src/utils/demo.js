/**
 * 演示账号（公开沙盒）—— 登录页「一键体验演示」用。
 *
 * ⚠️ 这是一个**公开共享**账号：任何人点「一键体验演示」都会进同一个家庭。
 * 访客可以随便加班/改成员/打卡 —— 所以演示家庭由 scripts/reset_demo.py 定期复原。
 *
 * 改密码时三处要同步：
 *   1. 本文件
 *   2. scripts/seed_demo.py 的 PASSWORD
 *   3. scripts/reset_demo.py 的 PASSWORD
 */
export const DEMO_ACCOUNT = {
  phone: '13800138008',
  password: 'demo-123456',
}
