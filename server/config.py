"""配置层：全部配置走环境变量，**每次调用时读取**（测试可用 monkeypatch 注入）。

设计理由：
  · 测试要能对同一进程注入不同配置（临时库路径、限流开关…），
    所以不能在模块导入时把 env 读成常量。
  · 官方托管实例与自部署实例用同一份代码，靠 env 区分行为
    （例：COTTON_REG_RATE_PER_HOUR 官方设 5，自部署默认 0=关闭）。

约定：所有时间都是**本地时间字符串** `YYYY-MM-DD HH:MM:SS`（+08:00 语义）。
"""

import os

# ── 服务 ────────────────────────────────────────────────
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8300


def host() -> str:
    """监听地址（默认只听本机回环）。"""
    return os.environ.get("COTTON_HOST") or DEFAULT_HOST


def port() -> int:
    """监听端口（env `COTTON_PORT` 可改）。"""
    return _int_env("COTTON_PORT", DEFAULT_PORT)


# ── 数据库 ──────────────────────────────────────────────
DEFAULT_DB_PATH = "./cotton.db"


def db_path() -> str:
    """SQLite 文件路径（env `COTTON_DB`）。"""
    return os.environ.get("COTTON_DB") or DEFAULT_DB_PATH


# ── 会话 ────────────────────────────────────────────────
SESSION_DAYS = 30
"""登录态有效期（天）。30 天，与参考实现 auth_mw 一致。"""

SLIDE_RENEW_DAYS = 30
"""滑动续期：触发后续期后的**新**有效期（天）。"""

SLIDE_THRESHOLD_DAYS = 7
"""滑动续期阈值：剩余不足这么多天才续期（否则每次请求都写库）。"""


def session_days() -> int:
    return _int_env("COTTON_SESSION_DAYS", SESSION_DAYS)


def slide_renew_days() -> int:
    return _int_env("COTTON_SLIDE_RENEW_DAYS", SLIDE_RENEW_DAYS)


def slide_threshold_days() -> int:
    return _int_env("COTTON_SLIDE_THRESHOLD_DAYS", SLIDE_THRESHOLD_DAYS)


# ── 注册限流（进程内计数）────────────────────────────────
REG_RATE_PER_HOUR = 0
"""同 IP 每小时注册上限。**0 = 关闭**（自部署友好）；官方托管实例设 5。"""


def reg_rate_per_hour() -> int:
    return _int_env("COTTON_REG_RATE_PER_HOUR", REG_RATE_PER_HOUR)


TRUST_PROXY = False
"""是否信任 X-Forwarded-For 取真实客户端 IP。**默认 False**（自部署直连时
头部可伪造）；官方实例跑在 nginx 反代后面必须设 True（systemd Environment），
否则所有用户共用网关 IP，注册限流会全站误伤。"""


def trust_proxy() -> bool:
    val = os.environ.get("COTTON_TRUST_PROXY")
    if val is None:
        return TRUST_PROXY
    return val.strip().lower() in ("1", "true", "yes", "on")


# ── PIN ────────────────────────────────────────────────
PIN_TOKEN_TTL_SECONDS = 300
"""个人视图票 TTL（秒）。5 分钟，票在有效期内**可重复使用**（对齐 §39）。"""

PIN_FAIL_LIMIT = 5
"""连续失败多少次锁死。"""

PIN_LOCK_MINUTES = 5
"""锁死时长（分钟）。"""

PIN_MIN_LENGTH = 4
PIN_MAX_LENGTH = 8


def pin_token_ttl() -> int:
    return _int_env("COTTON_PIN_TOKEN_TTL", PIN_TOKEN_TTL_SECONDS)


def pin_fail_limit() -> int:
    return _int_env("COTTON_PIN_FAIL_LIMIT", PIN_FAIL_LIMIT)


def pin_lock_minutes() -> int:
    return _int_env("COTTON_PIN_LOCK_MINUTES", PIN_LOCK_MINUTES)


def demo_family_name() -> str:
    """演示家庭名（登录页「一键体验演示」免 PIN 直通用）。

    ⚠️ 改这个值要同步改 scripts/seed_demo.py 的 FAMILY_NAME 与
    scripts/reset_demo.py 的 FAMILY_NAME，否则复原脚本会找不到家。
    """
    return os.environ.get("COTTON_DEMO_FAMILY", "棉花家（演示）").strip()


# ── 内部工具 ────────────────────────────────────────────
def _int_env(name: str, default: int) -> int:
    """读整型 env；空值/非法值回落默认值（不让脏 env 把服务打挂）。"""
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return default
