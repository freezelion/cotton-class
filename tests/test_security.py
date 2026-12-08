"""哈希层测试：存储格式必须与参考实现逐字符兼容。"""

import hashlib

from server import security


def test_hash_format():
    """`pbkdf2$<hex-salt>$<hex-dk>`：salt 16 字节、dk 32 字节。"""
    stored = security.hash_password("secret123")
    parts = stored.split("$")
    assert len(parts) == 3
    assert parts[0] == "pbkdf2"
    assert len(parts[1]) == 32          # 16 字节 hex
    assert len(parts[2]) == 64          # 32 字节 hex
    bytes.fromhex(parts[1])
    bytes.fromhex(parts[2])


def test_hash_matches_reference_algorithm():
    """按参考算法重算，必须得到同一个 dk（逐字符兼容 → 未来能导入旧库）。"""
    password = "兼容测试密码"
    stored = security.hash_password(password)
    _, salt_hex, dk_hex = stored.split("$")
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                             bytes.fromhex(salt_hex), 200000)
    assert dk.hex() == dk_hex


def test_verify_password():
    stored = security.hash_password("abc123456")
    assert security.verify_password("abc123456", stored) is True
    assert security.verify_password("abc123457", stored) is False
    assert security.verify_password("", stored) is False


def test_verify_rejects_garbage():
    """存量格式不认识 / 脏值 → False（不抛异常）。"""
    assert security.verify_password("x", "") is False
    assert security.verify_password("x", None) is False
    assert security.verify_password("x", "plaintext") is False
    assert security.verify_password("x", "argon2$abc$def") is False
    assert security.verify_password("x", "pbkdf2$zz$zz") is False
    assert security.is_supported_format("pbkdf2$aa$bb") is True
    assert security.is_supported_format("plain") is False


def test_salt_is_random_per_hash():
    """同一密码两次哈希结果不同（salt 随机）。"""
    a = security.hash_password("same-password")
    b = security.hash_password("same-password")
    assert a != b
    assert security.verify_password("same-password", a)
    assert security.verify_password("same-password", b)
