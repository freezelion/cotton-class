#!/usr/bin/env python3
"""发布前脱敏门：扫描 git 受控文件中的内部信息形态，命中即退出码 1。

用法:  python3 tools/sanitize_check.py
CI 可直接调用（零依赖，只用标准库）。
"""
import re
import subprocess
import sys

PATTERNS = [
    # (名称, 正则, 豁免说明)
    # ⚠️ 豁免 = 审阅过的「刻意公开」，不是静音：README.md 与门面图生成脚本里的
    #    class.shanbo.fun 是对外托管实例地址（本来就要发给用户看），与仓库描述、
    #    badge 同源；内部真实家庭/内网信息绝不允许出现在这些文件里。
    ("内部人名/品牌", re.compile(r"shanbo|[内部品牌]|[姓名已脱敏]|[姓名已脱敏]|[姓名已脱敏]|[姓名已脱敏]|[姓名已脱敏]|[姓名已脱敏]|[姓名已脱敏]|[姓名已脱敏]", re.I), ("tools/sanitize_check.py", "README.md", "deploy/deploy_vps.sh", "tools/make_readme_banner.py")),
    ("内部主机/账号", re.compile(r"\bgeorge\b|/home/george|192\.168\.\d+\.\d+|shanbo\.fun", re.I), ("tools/sanitize_check.py", "README.md", "deploy/deploy_vps.sh", "tools/make_readme_banner.py")),
    ("内部路径/仓库", re.compile(r"cotton-class-ref|health\.db|tuition\.db|http_root", re.I), ("tools/sanitize_check.py", "AGENTS.md", "docs/")),
    ("密钥形态", re.compile(r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|-----BEGIN (RSA |EC )?PRIVATE KEY"), None),
    ("真实号段手机号", re.compile(r"1[3-9]\d{9}"), None),  # 下面白名单放行示例号段
]

# 公开示例号段（运营商文档号 1380013800X、整零哨号 13X0000000X、顺号哨兵），允许出现在测试与文档里
FAKE_PHONE_OK = re.compile(r"^1380013800\d$|^13[3-9]0000000\d$|^13[3-9]0{4}\d{5}$")


def main() -> int:
    files = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.splitlines()
    hits = []
    for f in files:
        try:
            text = open(f, encoding="utf-8").read()
        except (UnicodeDecodeError, IsADirectoryError, FileNotFoundError):
            continue
        for name, pat, exempt in PATTERNS:
            if exempt and any(f.startswith(e) for e in exempt):
                continue
            for i, line in enumerate(text.splitlines(), 1):
                m = pat.search(line)
                if not m:
                    continue
                if name == "真实号段手机号":
                    nums = re.findall(r"1[3-9]\d{9}", line)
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
