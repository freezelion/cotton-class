#!/usr/bin/env python3
"""发布前脱敏门：扫描 git 受控文件中的内部信息形态，命中即退出码 1。

用法:  python3 tools/sanitize_check.py
CI 可直接调用（零依赖，只用标准库）。
"""
import json
import os
import re
import subprocess
import sys

# ★ 2026-12-13 安全审计处置项 #1：真实姓名/品牌、家庭内网账号这类「要防的东西清单」
#   本身绝不能明文放在公开仓库里（否则等于把防什么名单公之于众）。
#   私有规则放仓库外 ~/.cotton-class/sanitize-private.json（600），本机/CI 有则加载；
#   没有该文件时提示并跳过私有规则，通用形态扫描照常生效。
PRIVATE_RULES_FILE = os.environ.get(
    "COTTON_SANITIZE_PRIVATE", os.path.expanduser("~/.cotton-class/sanitize-private.json"))

PATTERNS = [
    # (名称, 正则, 豁免前缀)
    # ⚠️ 豁免 = 审阅过的「刻意公开」：README.md / 门面图脚本里的 class.shanbo.fun
    #    是对外托管实例地址，本来就要给用户看。
    ("内部路径/仓库", re.compile(r"cotton-class-ref|health\.db|tuition\.db|http_root", re.I), ("tools/sanitize_check.py", "AGENTS.md", "docs/")),
    ("密钥形态", re.compile(r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|-----BEGIN (RSA |EC )?PRIVATE KEY"), None),
    ("真实号段手机号", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), None),  # 数字边界：身份证中间 11 位不算手机号
]


def load_private_patterns():
    """从仓库外的私有 JSON 加载内部名单；缺文件不报错（公开克隆无私有名单是正常态）。"""
    if not os.path.isfile(PRIVATE_RULES_FILE):
        return []
    try:
        with open(PRIVATE_RULES_FILE, encoding="utf-8") as fh:
            rules = json.load(fh)
        out = []
        for r in rules:
            out.append((r["name"], re.compile(r["regex"], re.I), tuple(r.get("exempt", []))))
        return out
    except (ValueError, KeyError, re.error, OSError) as e:
        print(f"⚠️ 私有脱敏规则加载失败（{e}），本轮仅跑通用形态扫描", file=sys.stderr)
        return []

# 公开示例号段（运营商文档号 1380013800X、整零哨号 13X0000000X、顺号哨兵），允许出现在测试与文档里
FAKE_PHONE_OK = re.compile(r"^1380013800\d$|^13[3-9]0000000\d$|^13[3-9]0{4}\d{5}$")


def main() -> int:
    files = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.splitlines()
    all_patterns = PATTERNS + load_private_patterns()
    hits = []
    for f in files:
        try:
            text = open(f, encoding="utf-8").read()
        except (UnicodeDecodeError, IsADirectoryError, FileNotFoundError):
            continue
        for name, pat, exempt in all_patterns:
            if exempt and any(f.startswith(e) for e in exempt):
                continue
            for i, line in enumerate(text.splitlines(), 1):
                m = pat.search(line)
                if not m:
                    continue
                if name == "真实号段手机号":
                    nums = re.findall(r"(?<!\d)1[3-9]\d{9}(?!\d)", line)
                    if all(FAKE_PHONE_OK.match(n) for n in nums):
                        continue
                hits.append(f"{f}:{i}: [{name}] {line.strip()[:90]}")
    if hits:
        print(f"❌ 脱敏门未通过（{len(hits)} 处）:")
        for h in hits[:40]:
            print("  " + h)
        return 1
    print(f"✅ 脱敏门通过：{len(files)} 个受控文件无内部信息形态。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
