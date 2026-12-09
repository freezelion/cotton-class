# 贡献指南

欢迎提 Issue / PR。本项目优先保持**简单、可自部署、家庭可用**，不追求机构级功能堆叠。

## 开发流程

1. `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
2. `.venv/bin/python -m pytest -q` —— 142 条测试必须全绿
3. 前端：`cd apps/web && npm install && npm run dev:h5`；改完 `npm run build:h5` 与 `npm run build:mp-weixin` 都要通过
4. 提交前：`.venv/bin/python tools/sanitize_check.py` —— 脱敏门必须过（真实人名/手机号/内网信息零命中，公开示例号段白名单）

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
