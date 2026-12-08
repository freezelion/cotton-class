# 棉花-辅导班管理 · 施工铁律（worker 必读）

- 本项目绿地开源（Apache-2.0）：仓库内**禁止**出现内部路径/人名/手机号/IP/密钥形态；参考代码 `~/Documents/cotton-class-ref/` **只读**，不许拷入或引用。
- 每完成一个可独立回滚单元立即 `git add <精确路径> && git commit`（中文 message）；**不许 git push**。
- 改已有文件用精准替换，不许整文件重写；写测试不许假绿（守卫类用例回退实现必须变红）。
- 时间一律本地时间字符串（+08:00 语义）；金额整数元；余额现算不落库。
- 所有业务查询强制带 family_id；鉴权 fail-closed，公开端点白名单写死：/api/health /api/register /api/login。
- 本机 macOS：没有 timeout 命令；Python 用仓库 .venv。
