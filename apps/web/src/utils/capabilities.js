/**
 * 后端能力开关（前端集中声明，改一处即可）。
 *
 * ⚠️ **契约缺口 C1**：后端目前**没有**成员的新增 / 修改 / 归档端点。
 *    现有成员相关端点只有：
 *      · `GET  /api/me`                       —— 读家庭成员列表
 *      · `GET  /api/members/{id}/balance`     —— 读某成员余额
 *      · `POST /api/pins/{id}/set`            —— 改某成员 PIN
 *      · `GET  /api/pins/{id}/status`         —— 查 PIN 状态
 *    所以「新增 / 编辑 / 归档成员」这里先按后端约定的路径去调
 *    （`POST /api/members`、`PUT /api/members/{id}`、`DELETE /api/members/{id}`），
 *    端点补齐后**前端无需改动**即可生效；未补齐时页面会给出明确说明，
 *    而不是甩一个看不懂的 404。
 */
export const CAPABILITIES = {
  /** 成员的新增 / 修改 / 归档。 */
  memberMutations: true,
}

/** 成员操作失败时的友好说明（区分「后端还没这个端点」和「真出错」）。 */
export function memberMutationError(err, action) {
  const status = err && Number(err.statusCode)
  if (status === 404) {
    return '后端还没开放「' + action + '成员」这个接口（契约缺口 C1），稍后再试'
  }
  return err && err.message ? err.message : (action + '失败，请重试')
}
