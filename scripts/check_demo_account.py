#!/usr/bin/env python3
"""校验演示账号在各处的定义**一致**（防止改了密码只改一处）。

被校验的副本：
  1. demo_account.json           —— 唯一真相（Python 脚本读它）
  2. apps/web/src/utils/demo.js  —— 前端登录页「一键体验演示」读它

用法：python scripts/check_demo_account.py   （不一致时 exit 1）
"""
import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ACCOUNT_FILE = os.path.join(REPO, "demo_account.json")
FRONTEND_FILE = os.path.join(REPO, "apps", "web", "src", "utils", "demo.js")


def main():
    with open(ACCOUNT_FILE, encoding="utf-8") as fh:
        acct = json.load(fh)
    with open(FRONTEND_FILE, encoding="utf-8") as fh:
        fe = fh.read()

    problems = []
    for key, pattern in (("phone", r"phone:\s*'([^']+)'"),
                          ("password", r"password:\s*'([^']+)'")):
        m = re.search(pattern, fe)
        if not m:
            problems.append("前端 demo.js 里找不到 %s" % key)
        elif m.group(1) != acct[key]:
            problems.append("%s 不一致：json=%s 前端=%s" % (key, acct[key], m.group(1)))

    # 手机号必须是公开示例号段（脱敏门要求：不能出现真实号段）
    if not re.match(r"^1380013800\d$", acct["phone"]):
        problems.append("演示手机号必须是公开示例号段 1380013800X（当前 %s）" % acct["phone"])

    if problems:
        print("❌ 演示账号定义不一致：")
        for p in problems:
            print("  -", p)
        print("\n修复：改 demo_account.json 并同步 apps/web/src/utils/demo.js")
        return 1
    print("✅ 演示账号定义一致：%s / %s（唯一真相 demo_account.json）" % (acct["phone"], acct["password"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
