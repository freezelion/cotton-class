#!/usr/bin/env python3
"""生成 README 首屏门面图：多页并排 + 标题条。

为什么要拼图而不是直接贴手机长截图：
· 单张手机长截图在 GitHub README 里**占首屏高度很大**，而且下半页大量留白
  （Vision 评审：留白占四成，看起来像没填完）。
· 并排图能一眼展示「今天/日历/班级/我的」四个页面，也更有"产品"感。
"""
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG_DIR = os.path.join(REPO, "docs", "images")
OUT = os.path.join(IMG_DIR, "banner.png")

# 顺序：今天 / 日历 / 班级 / 我的
PAGES = [
    ("03-今天页.png", "今天"),
    ("04-日历.png", "日历"),
    ("05-班级.png", "班级"),
    ("06-我的.png", "我的"),
]
BG = (250, 247, 240)
INK = (67, 56, 43)
INK2 = (115, 101, 79)
BRAND = (31, 122, 107)

SCALE = 0.62          # 手机图 780px → 484px
# 各页裁切高度（裁掉底部留白 / 被导航遮挡的半张卡）——Vision 评审意见
# 各页裁切高度（原图坐标 780x1688）。
# ⚠️ 裁切点必须落在**卡片之间的空隙**，不能切在卡片中间（会露出半张卡，像坏了）。
#    找不到干净空隙就**不裁**（留白可以接受，半张卡不能）。
# 裁切高度（原图坐标 = CSS 高度 × 2）。
# ⚠️ 必须按**每页自身内容**裁到「最后一张完整卡片的下沿」：
#    统一截到最长页 ⇒ 短页底部大片留白、长页底部露半张卡（Vision 两轮都判为"没截好"）。
#    裁切点落在卡片中间 = 露半张卡 = 更糟。
# 裁切高度（原图坐标 = CSS 高度 × 2），由 measure-crops.mjs 实测 DOM 下沿得出，
# 不是猜的 —— 落在卡片中间就会露半张卡（Vision 两轮都判为"没截好"）。
#   今天  : 3 张课卡，末卡下沿 CSS 816   → 820×2 = 1640
#   日历  : 月历+图例，CSS 938            → 940×2 = 1880
#   班级  : 3 张班卡，末卡下沿 CSS 1041  → 1045×2 = 2090
#   我的  : 成员/订阅/设置组，CSS 1085   → 1090×2 = 2180
#        （我的页共 8 张卡到 CSS 1982，全放会失衡 —— 门面图只展示核心三块）
CROPPED_H = {
    # 由 measure-crops.mjs 实测 DOM 下沿 × 2 得出（不是猜的）：
    #   今天  末卡下沿 CSS  816 → 1640
    #   日历  内容底   CSS  938 → 1880
    #   班级  末卡下沿 CSS 1041 → 2090
    #   我的  设置组底 CSS 1085 → 2180（我的页共 8 张卡到 1982，全放会失衡）
    "03-今天页.png": 1640,
    "04-日历.png": 1880,
    "05-班级.png": 2090,
    "06-我的.png": 2180,
}
CARD_W = 484
GAP = 28
PAD = 44
HEAD_H = 118
LABEL_H = 46
FOOT = 34


def load_font(size, bold=False):
    """找一个能显示中文的字体。"""
    candidates = [
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
    ]
    for path in candidates:
        if not os.path.exists(path):
            continue
        try:
            idx = 1 if (bold and "PingFang" in path) else 0
            return ImageFont.truetype(path, size, index=idx)
        except Exception:
            continue
    return ImageFont.load_default()


def main():
    imgs = []
    for name, label in PAGES:
        path = os.path.join(IMG_DIR, name)
        if not os.path.exists(path):
            print("缺图:", path)
            return 1
        raw = Image.open(path).convert("RGB")
        # ✂️ 先按**原图坐标**裁底：留白过多 + 底部导航遮挡的半张卡（Vision 评审意见）
        keep_raw = CROPPED_H.get(name, raw.height)
        raw = raw.crop((0, 0, raw.width, min(keep_raw, raw.height)))
        w = int(raw.width * SCALE)
        h = int(raw.height * SCALE)
        im = raw.resize((w, h), Image.LANCZOS)
        imgs.append((im, label))

    total_w = PAD * 2 + CARD_W * len(imgs) + GAP * (len(imgs) - 1)
    # 高度：头部 + 手机图（取最高的）+ 标签 + 底部
    max_h = max(i.height for i, _ in imgs)
    total_h = PAD + HEAD_H + max_h + LABEL_H + FOOT + PAD

    canvas = Image.new("RGB", (total_w, total_h), BG)
    d = ImageDraw.Draw(canvas)

    # 顶部标题条
    f_title = load_font(40, bold=True)
    f_sub = load_font(23)
    d.text((PAD, PAD), "棉花 · 辅导班管理", font=f_title, fill=INK)
    d.text((PAD, PAD + 52),
           "一家一个账号 · 安排课程与点名 · 记录出勤和剩余课时",
           font=f_sub, fill=INK2)

    # 右上角品牌小标
    f_brand = load_font(22, bold=True)
    brand = "免费 · 开源 · 免部署"
    bw = d.textlength(brand, font=f_brand)
    d.rounded_rectangle(
        [total_w - PAD - bw - 36, PAD + 6, total_w - PAD, PAD + 6 + 44],
        radius=22, fill=(31, 122, 107))
    d.text((total_w - PAD - bw - 18, PAD + 15), brand, font=f_brand, fill=(255, 255, 255))

    # 手机图（圆角裁切 + 描边，像设备截图）
    y_img = PAD + HEAD_H
    f_label = load_font(24, bold=True)
    for idx, (im, label) in enumerate(imgs):
        x = PAD + idx * (CARD_W + GAP)
        # 圆角遮罩
        mask = Image.new("L", im.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, im.width - 1, im.height - 1],
                                                radius=18, fill=255)
        canvas.paste(im, (x, y_img), mask)
        d.rounded_rectangle([x, y_img, x + im.width - 1, y_img + im.height - 1],
                            radius=18, outline=(226, 214, 196), width=2)
        # 标签
        tw = d.textlength(label, font=f_label)
        d.text((x + (im.width - tw) / 2, y_img + im.height + 12), label,
               font=f_label, fill=BRAND)

    # 底部署名
    f_foot = load_font(21)
    foot = "class.shanbo.fun  ·  github.com/freezelion/cotton-class"
    d.text((PAD, total_h - FOOT - 4), foot, font=f_foot, fill=INK2)

    canvas.save(OUT, "PNG", optimize=True)
    print("生成:", OUT, canvas.size, os.path.getsize(OUT), "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
