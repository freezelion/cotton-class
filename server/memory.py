# -*- coding: utf-8 -*-
"""家庭长期记忆（§19.3）。

用户拍板（2026-12-12）：「做」—— 有限长期记忆。

口径（设计文档 §19.3，硬约束）：
  1. **每家庭一个小事实本，1500 字符硬上限**（满了要合并/删除，不无限增长）
  2. **只存稳定事实**（孩子叫什么、常问哪个班、偏好什么时间）；
     **不存实时数据** —— 课表/打卡/余额永远走工具查，记忆不算真相来源
  3. **只有用户明说「记住…」才写**，写入走 PIN 身份 + 确认 + 审计
  4. **不存** PIN/密码/证件号/手机号/健康与病历等敏感内容
  5. 记忆是**上下文**，不是真相来源 —— 具体事实仍以工具/业务库为准
"""
import re
import uuid

from . import db


# 硬上限（字符，含分隔符）
MAX_CHARS = 1500
# 单条上限
MAX_ITEM_CHARS = 120
# 敏感内容：宁可漏记也不存
_SENSITIVE = (
    re.compile(r"密码|口令|验证码|身份证|护照|银行卡|医保|病历|诊断|药量|过敏|"
               r"出生日期|手机号|手机号码|家庭住址|门锁|储物柜"),
    re.compile(r"\b\d{6,}\b"),          # 长数字串（证件/卡号）
    re.compile(r"\b\d{3}-\d{4}-\d{4}\b"),
)


class MemoryError(Exception):
    """带机器可读 code 的记忆错误（前端据此提示，**话术仍由 LLM 组织**）。"""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _rows(family_id, conn=None):
    own = conn is None
    c = conn or db.connect()
    try:
        return c.execute(
            "SELECT id, kind, text, created_at FROM agent_memory "
            "WHERE family_id = ? ORDER BY created_at ASC", (family_id,)).fetchall()
    finally:
        if own:
            c.close()


def list_facts(family_id, conn=None):
    """列出这个家庭的记忆（只读）。"""
    return [{"id": r[0], "kind": r[1], "text": r[2], "created_at": r[3]}
            for r in _rows(family_id, conn)]


def used_chars(family_id, conn=None):
    """已用字符数（含换行分隔）。"""
    items = list_facts(family_id, conn)
    return sum(len(i["text"]) + 1 for i in items)


def as_prompt(family_id, conn=None):
    """给模型看的记忆段（**明确标注：可能过时，实时数据以工具为准**）。"""
    items = list_facts(family_id, conn)
    if not items:
        return ""
    lines = ["- " + i["text"] for i in items]
    return ("\n".join(lines))


def check_text(text):
    """校验一条待存事实；不合格抛 MemoryError（**不代 LLM 写拒绝话术**）。"""
    t = str(text or "").strip()
    if not t:
        raise MemoryError("E_MEMORY_EMPTY", "没听清要记住什么。")
    if len(t) > MAX_ITEM_CHARS:
        raise MemoryError("E_MEMORY_TOO_LONG",
                          "这条太长了，压缩成一句短话再记。")
    for pat in _SENSITIVE:
        if pat.search(t):
            raise MemoryError("E_MEMORY_SENSITIVE",
                              "这条涉及密码/证件/健康信息，不适合存进记忆。")
    return t


def add_fact(family_id, text, kind="fact", actor_id=None, source="user_explicit",
             conn=None):
    """写入一条记忆；重复/超限/敏感都抛 MemoryError。"""
    t = check_text(text)
    own = conn is None
    c = conn or db.connect()
    try:
        exists = c.execute(
            "SELECT id FROM agent_memory WHERE family_id = ? AND text = ?",
            (family_id, t)).fetchone()
        if exists:
            raise MemoryError("E_MEMORY_DUP", "这条已经记着了。")
        if used_chars(family_id, c) + len(t) + 1 > MAX_CHARS:
            raise MemoryError("E_MEMORY_FULL",
                              "记忆本满了（上限 %d 字），先删一条再记。" % MAX_CHARS)
        now = db.to_time_str(db.time_now()) if hasattr(db, "time_now") else None
        c.execute(
            "INSERT INTO agent_memory (id, family_id, kind, text, source, created_by, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,"
            "datetime('now','localtime'), datetime('now','localtime'))",
            (uuid.uuid4().hex, family_id, kind, t, source, actor_id))
        c.commit()
        return {"text": t, "kind": kind}
    finally:
        if own:
            c.close()


def forget(family_id, keyword, conn=None):
    """按关键词删记忆；返回删掉的条数。"""
    kw = str(keyword or "").strip()
    if not kw:
        raise MemoryError("E_MEMORY_EMPTY", "要说忘掉哪一条。")
    own = conn is None
    c = conn or db.connect()
    try:
        cur = c.execute(
            "DELETE FROM agent_memory WHERE family_id = ? AND text LIKE ?",
            (family_id, "%" + kw + "%"))
        c.commit()
        return cur.rowcount
    finally:
        if own:
            c.close()
