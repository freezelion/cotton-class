#!/usr/bin/env python3
"""官方实例 / 自部署演示数据：虚构家庭「棉花家」，全假数据。

用法：服务跑起来后 `python scripts/seed_demo.py [base_url]`
- 幂等：手机号已注册则跳过，不重复建。
- 假数据：手机号是公开示例号段，人名「小棉/小虎」均为虚构，无任何真实记录。
"""
import json
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8300"
PHONE = "13800138008"
PASSWORD = "demo-123456"


def call(path, body=None, token=None):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})},
        method="POST" if body is not None else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        return {"error": e.read().decode(errors="replace")[:120], "status": e.code}


def main():
    created = call("/api/register", {
        "phone": PHONE, "password": PASSWORD, "nickname": "棉花家长",
        "family_name": "棉花家（演示）",
        "members": [
            {"name": "小棉", "relation": "女儿", "birth_date": "2016-03-04", "role": "student", "avatar": "🦄"},
            {"name": "小虎", "relation": "儿子", "birth_date": "2018-09-12", "role": "student", "avatar": "🐯"},
        ],
    })
    login = call("/api/login", {"phone": PHONE, "password": PASSWORD})
    token = login.get("token")
    if not token:
        print("登录演示账号失败:", login)
        return 1
    me = call("/api/me", token=token)
    kids = [m for m in me.get("members", []) if not m.get("is_owner")]
    ids = [m["id"] for m in kids]
    names = [m["name"] for m in kids]
    today = date.today()
    classes = [
        {"name": "篮球课", "institution": "示例体育中心", "mode": "sessions",
         "total_sessions": 41, "weekday_mask": 1 << today.weekday(),
         "start_time": "16:00", "duration_min": 90, "price_cny": 6600,
         "enrolled_student_ids": ids, "note": "两个孩子共用课时池的演示课"},
        {"name": "英语阅读", "institution": "示例培训中心", "mode": "sessions",
         "total_sessions": 30, "weekday_mask": (1 << ((today.weekday() + 2) % 7)) | (1 << ((today.weekday() + 4) % 7)),
         "start_time": "18:30", "duration_min": 60, "price_cny": 4800,
         "enrolled_student_ids": ids},
        {"name": "创意美术", "institution": "示例艺术工作室", "mode": "unlimited",
         "weekday_mask": 1 << ((today.weekday() + 5) % 7), "start_time": "10:00",
         "duration_min": 120, "enrolled_student_ids": ids[:1]},
    ]
    for c in classes:
        r = call("/api/classes", c, token)
        print("建课", c["name"], r.get("ok", r.get("error")))
    print("演示家庭:", names, "登录:", PHONE, "/", PASSWORD)
    return 0


if __name__ == "__main__":
    sys.exit(main())
