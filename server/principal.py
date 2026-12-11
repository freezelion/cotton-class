# -*- coding: utf-8 -*-
"""Principal 归一层（115 P0 遗留 / §18）。

用户拍板（2026-12-12）：
  1. **输入过 PIN** ⇒ 按 PIN 识别角色（pin_token → member_id），写操作以该身份执行
  2. **没输入过 PIN** ⇒ 写操作**前**必须先输 PIN，才能继续

口径（沿用已定规矩，不重新发明）：
  · PIN = 确定"谁在玩"，**不是消费确认**（消费/写操作另有绿黄红档 + confirm）
  · 个人视图票 pin_token：TTL 5 分钟、**可重复使用**（pins.py 已实现）
  · 票无效/过期/跨家庭 ⇒ 一律视为"没输入过 PIN"（fail-closed）
"""
from . import pins


def header_token(request):
    """从请求头取个人视图票（与 pins.py 的 pin_set 同款口径）。"""
    try:
        return str(request.headers.get("X-Pin-Token") or "").strip()
    except Exception:
        return ""


def body_token(body):
    try:
        return str((body or {}).get("pin_token") or "").strip()
    except Exception:
        return ""


def resolve(family_id, members, request=None, body=None):
    """返回 Principal dict 或 None（没验过 PIN / 票过期 / 跨家庭）。

    Principal = {member_id, name, role}，role 从家庭真实成员档案取
    （is_owner / role 字段；不信任请求体里的任何身份字段）。
    """
    token = header_token(request) or body_token(body)
    if not token or not family_id:
        return None
    member_id = pins.ticket_holder(token, family_id)
    if not member_id:
        return None
    for m in (members or []):
        if str(m.get("id") or "") == str(member_id):
            return {
                "member_id": str(member_id),
                "name": str(m.get("name") or ""),
                "role": str(m.get("role") or ("owner" if m.get("is_owner") else "member")),
            }
    return {"member_id": str(member_id), "name": "", "role": "member"}
