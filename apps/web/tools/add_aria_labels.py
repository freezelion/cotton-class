#!/usr/bin/env python3
"""给 uni-app 的 <input>/<textarea> 补 aria-label（可访问性）。

⚠️ 为什么需要：uni-app 的 `<input>` **不会**自动关联旁边的
   `<text class="u-field__label">`（那是视觉标签，不是 <label>），
   读屏软件读不到字段名 → axe 判 `label` violation（critical）。
   手动补 `aria-label` 是 uni-app 侧最稳的做法（<label for> 在小程序端无效）。

用法：python3 tools/add_aria_labels.py [--dry]
"""
import re
import sys
import glob
import os

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")

# 输入框 → aria-label 文案（按 label 文本自动推断，人工补过的地方用 EXPLICIT 覆盖）
EXPLICIT = {
    # 字段名不唯一，必须手写
    "confirmPassword": "确认密码",
    "phone": "手机号",
    "password": "密码",
}


def infer(text):
    """从相邻 label 文本推断 aria-label。"""
    t = (text or "").strip().rstrip(":").strip()
    return t


def process(path, dry=False):
    src = open(path, encoding="utf-8").read()
    orig = src
    out = []
    i = 0
    # 逐个匹配 <input ...> 与 <textarea ...>
    for m in re.finditer(r"<(input|textarea)\b([^>]*?)(/?)>", src, re.S):
        tag, attrs, self_close = m.group(1), m.group(2), m.group(3)
        if "aria-label" in attrs:
            continue
        # 找这个 input 前 260 字符里的 u-field__label 文本
        prefix = src[max(0, m.start() - 400):m.start()]
        labels = re.findall(r'u-field__label[^>]*>([^<]+)<', prefix)
        label = labels[-1] if labels else ""
        # 也可能 label 在后面（控制区）
        if not label:
            suffix = src[m.end():m.end() + 400]
            lm = re.search(r'u-field__label[^>]*>([^<]+)<', suffix)
            if lm:
                label = lm.group(1)
        name = infer(label)
        if not name:
            # 兜底：看 placeholder
            pm = re.search(r'placeholder="([^"]+)"', attrs)
            name = pm.group(1) if pm else ""
        if not name:
            continue
        new_attrs = attrs.rstrip()
        if new_attrs and not new_attrs.endswith(" "):
            new_attrs += " "
        new_attrs += 'aria-label="%s"' % name
        out.append((m.start(), m.end(), "<%s%s%s>" % (tag, new_attrs, self_close)))
    if not out:
        return 0
    for start, end, repl in reversed(out):
        src = src[:start] + repl + src[end:]
    if src != orig and not dry:
        open(path, "w", encoding="utf-8").write(src)
    return len(out)


def main():
    dry = "--dry" in sys.argv
    total = 0
    for f in sorted(glob.glob(os.path.join(SRC, "pages/**/*.vue"), recursive=True) +
                    glob.glob(os.path.join(SRC, "components/**/*.vue"), recursive=True)):
        n = process(f, dry)
        if n:
            total += n
            print("%-58s +%d aria-label" % (os.path.relpath(f, SRC), n))
    print("合计补 %d 个 aria-label%s" % (total, "（dry-run，未写盘）" if dry else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
