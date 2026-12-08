# 棉花-辅导班管理

家庭视角的辅导班课时管理工具：**一家人一个账号**（手机号 + 密码），
家庭成员是「档案」不是账号（初始 PIN = 生日，可改）。

> 状态：**S0 后端地基**（仓库骨架 + 家庭账号体系）。业务功能（班级/排课/打卡/缴费）
> 与前端在后续阶段落地。

## 快速开始

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python run.py            # http://127.0.0.1:8300
```

打开 <http://127.0.0.1:8300/api/health> 看存活；接口文档在 `/docs`。

## 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `COTTON_HOST` | `127.0.0.1` | 监听地址 |
| `COTTON_PORT` | `8300` | 监听端口 |
| `COTTON_DB` | `./cotton.db` | SQLite 文件路径 |
| `COTTON_REG_RATE_PER_HOUR` | `0`（关闭） | 同 IP 每小时注册上限；官方托管实例设 5 |
| `COTTON_SESSION_DAYS` | `30` | 登录态有效期 |
| `COTTON_SLIDE_RENEW_DAYS` | `30` | 滑动续期后的新有效期 |
| `COTTON_SLIDE_THRESHOLD_DAYS` | `7` | 剩余不足这么多天才续期 |
| `COTTON_PIN_TOKEN_TTL` | `300` | 个人视图票 TTL（秒） |
| `COTTON_PIN_FAIL_LIMIT` | `5` | 连错几次锁 |
| `COTTON_PIN_LOCK_MINUTES` | `5` | 锁多久 |

## 目录

```
server/   后端（app / auth / pins / deps / db / security / config）
tests/    pytest 用例
docs/     架构说明
```

## 测试

```bash
.venv/bin/python -m pytest -q
```

## 许可

Apache-2.0，见 [LICENSE](LICENSE)。
