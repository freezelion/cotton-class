"""密码 / PIN 哈希。

存储格式（**与参考实现逐字符兼容**，未来可导入既有账号库）：

    pbkdf2$<hex-salt>$<hex-dk>

  · 算法：PBKDF2-HMAC-SHA256
  · 迭代：200000
  · salt：16 字节（随机，hex 存 32 个字符）
  · dk   ：32 字节（hex 存 64 个字符）

⚠️ 密码与成员 PIN **共用同一套哈希函数**（同一威胁模型：都是"猜"）。
"""

import hashlib
import hmac
import secrets

ALGORITHM = "pbkdf2"
ITERATIONS = 200000
SALT_BYTES = 16
DIGEST = "sha256"


def hash_password(password: str) -> str:
    """生成 `pbkdf2$<hex-salt>$<hex-dk>`。"""
    if password is None:
        password = ""
    salt = secrets.token_bytes(SALT_BYTES)
    dk = hashlib.pbkdf2_hmac(DIGEST, str(password).encode("utf-8"), salt, ITERATIONS)
    return "%s$%s$%s" % (ALGORITHM, salt.hex(), dk.hex())


def verify_password(password: str, stored: str) -> bool:
    """校验密码。存量格式不是 pbkdf2 → False（不抛异常）。"""
    if not stored or not isinstance(stored, str):
        return False
    parts = stored.split("$")
    if len(parts) != 3 or parts[0] != ALGORITHM:
        return False
    try:
        salt = bytes.fromhex(parts[1])
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac(DIGEST, str(password or "").encode("utf-8"), salt, ITERATIONS)
    return hmac.compare_digest(dk.hex(), parts[2])


def is_supported_format(stored: str) -> bool:
    """这个存量哈希是不是本项目认得的格式。"""
    if not stored or not isinstance(stored, str):
        return False
    parts = stored.split("$")
    if len(parts) != 3 or parts[0] != ALGORITHM:
        return False
    try:
        bytes.fromhex(parts[1])
        bytes.fromhex(parts[2])
    except ValueError:
        return False
    return True
