# 贡献指南

欢迎提 Issue / PR。本项目优先保持**简单、可自部署、家庭可用**，不追求机构级功能堆叠。

## 开发流程

1. `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
2. `.venv/bin/python -m pytest -q` —— 313 条测试必须全绿
3. 前端：`cd apps/web && npm install && npm run dev:h5`；改完 `npm run build:h5` 与 `npm run build:mp-weixin` 都要通过
4. 设计门禁（改界面必跑）：
   ```bash
   cd apps/web
   node tools/check-class-names.mjs    # 类名语义唯一
   node tools/contrast-check.mjs      # 对比度不达标必须为 0
   node tools/a11y-check.mjs          # axe-core WCAG 2.1 AA 违规必须为 0
   node tools/design-audit.mjs        # 野生色 / 字阶 / 命中区体检
   ```
5. 提交前：`.venv/bin/python tools/sanitize_check.py` —— 脱敏门必须过（真实人名/手机号/内网信息零命中，公开示例号段白名单）

> ⚠️ 脱敏门只扫 `git ls-files` 的**已跟踪**文件。新加的文件在 `git add` 之前不在扫描范围内，
> 「commit 前跑门」会漏掉它 —— 正确顺序是 `git add` → 跑门 → `git commit`，
> 或 commit 后再跑一次兜底。另外别把门写进 `cmd | tail` 这类管道里，
> 管道返回的是 `tail` 的退出码，会把 `rc=1` 吞成 0 让后续 `&&` 照常放行。

> 颜色/字号/圆角的唯一真相是 `apps/web/src/styles/tokens.css` 与 `utils/palette.js`，
> **不要再往组件里写十六进制色值**（历史上有 15 种野生色，收敛到 0 才过的门）。

## 铁律（违反会被拒）

- **租户隔离**：任何新查询必须带 `family_id`；跨家庭数据返回 404，不区分「不存在/不属于你」
- **余额现算**：`used` 由 attendance 现算，绝不往 classes 落冗余字段
- **共享池**：`enrolled_student_ids` 是 JSON 字符串，**先解析再用**（直接对字符串求 len 是历史事故）
- **按需补生成**：只写未来、幂等、尊重跳过日与结束日、归档班不补
- **文案语义**：现有界面文案不可随意改写（家庭用户依赖固定说法）；改交互不等于删功能
- **触控档位**：主操作 72 / 决策 52 / 导航 48；正文 ≥16px；弹窗可滚不截断
- **测试不许假绿**：安全/隔离类守卫要有「回退实现 → 测试变红」的证据

## PR 建议

- 一个 PR 一件事，中文描述动机与验收判据（可测的数字/截图，不是形容词）
- 新功能附真浏览器截图（Playwright 脚本在 `apps/web/tools/capture-chain.mjs`）
- 遵守 `AGENTS.md` 的施工纪律：精确 `git add`、单元化提交、不提交生成物与个人数据
