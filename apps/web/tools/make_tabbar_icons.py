#!/usr/bin/env python3
"""生成底部导航图标（tabBar 需要 81×81 PNG，普通态 + 选中态各一套）。

为什么不用 SVG：uni-app 的 tabBar 只接受 png/jpg 路径，不支持 SVG。
图形语言：2.5px 圆头描边、线性、不填色，与「棉花糖天空」的柔和风格一致。
普通态 #A8977E（弱文字色）／选中态 #1F7A6B（主色）。
"""
import os
from PIL import Image, ImageDraw

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src', 'static', 'tabbar')
os.makedirs(OUT, exist_ok=True)

S = 81          # 输出尺寸
SCALE = 8       # 超采样倍数（先画大再缩小 → 边缘平滑）
PAD = 14        # 图形边距（px，81 坐标系）
NORMAL = (115, 101, 79, 255)    # #73654F（= --cc-text-2，白底 5.67:1，AA）
ACTIVE = (31, 122, 107, 255)    # #1F7A6B
STROKE = 3.4                    # 描边粗细（81 坐标系）


def new_canvas():
    img = Image.new('RGBA', (S * SCALE, S * SCALE), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def sc(v):
    return v * SCALE


def stroke(draw, pts, color, width=STROKE, closed=False):
    p = [(sc(x), sc(y)) for x, y in pts]
    if closed:
        p = p + [p[0]]
    draw.line(p, fill=color, width=int(sc(width)), joint='curve')
    r = sc(width) / 2
    for x, y in p:
        draw.ellipse([x - r, y - r, x + r, y + r], fill=color)


def circle(draw, cx, cy, r, color, width=STROKE):
    draw.ellipse([sc(cx - r), sc(cy - r), sc(cx + r), sc(cy + r)],
                 outline=color, width=int(sc(width)))


def dot(draw, cx, cy, r, color):
    draw.ellipse([sc(cx - r), sc(cy - r), sc(cx + r), sc(cy + r)], fill=color)


def icon_today(d, color):
    """今天：太阳（圆 + 光芒）——代表「此刻/当天」
    ⚠️ 8 根光芒**等长**（严格对称），正交与斜向一致。"""
    circle(d, 40.5, 40.5, 14, color)
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0),
                   (-0.707, -0.707), (0.707, -0.707), (-0.707, 0.707), (0.707, 0.707)):
        stroke(d, [(40.5 + dx * 19, 40.5 + dy * 19),
                   (40.5 + dx * 26, 40.5 + dy * 26)], color, 2.8)


def icon_calendar(d, color):
    """日历：方框 + 上沿 + 两个挂耳 + 点阵（点阵 = 已排课程的日子）"""
    stroke(d, [(14, 22), (67, 22), (67, 67), (14, 67)], color, 3.4, closed=True)
    stroke(d, [(14, 34), (67, 34)], color, 3.0)
    stroke(d, [(28, 14), (28, 26)], color, 3.0)
    stroke(d, [(53, 14), (53, 26)], color, 3.0)
    for row in range(2):
        for col in range(3):
            dot(d, 25 + col * 15.5, 45 + row * 12, 2.6, color)


def icon_classes(d, color):
    """班级：教室 + 讲台上的老师（黑板 + 板书 + 人形）。
    ⚠️ normal / active 必须**同一几何**只换色（用户能一眼看出只是状态变化）。
    ⚠️ 人形与「我的」同款（圆头 + 开口肩），避免全 App 出现两套人形画法。"""
    # 黑板：近方形，避免在 1:1 格子里显得过扁
    stroke(d, [(16, 21), (65, 21), (65, 53), (16, 53)], color, 3.4, closed=True)
    # 粉笔槽：两端有短竖线连到板底（不是悬空的下划线）
    stroke(d, [(20, 60), (61, 60)], color, 3.0)
    stroke(d, [(20, 56), (20, 60)], color, 3.0)
    stroke(d, [(61, 56), (61, 60)], color, 3.0)
    # 板书：只保留一条横线（降低密度）
    stroke(d, [(23, 31), (38, 31)], color, 2.8)
    # 老师：圆头 + 开口肩（与「我的」同一造型语言），放在板内右侧
    circle(d, 51, 34, 6.2, color, 3.0)
    stroke(d, [(42, 47), (42, 40), (51, 35), (60, 40), (60, 47)], color, 3.0)


def icon_me(d, color):
    """我的：人（圆头 + 开口肩）——与「班级」板内老师**同一造型语言**。
    ⚠️ 两处人形必须同款，否则全 App 出现两套人形画法。"""
    circle(d, 40.5, 29, 9.5, color)
    stroke(d, [(20, 63), (20, 55), (31, 46), (50, 46), (61, 55), (61, 63)], color, 3.4)


ICONS = {
    'today': icon_today,
    'calendar': icon_calendar,
    'classes': icon_classes,
    'me': icon_me,
}

for name, fn in ICONS.items():
    for suffix, color in (('normal', NORMAL), ('active', ACTIVE)):
        img, d = new_canvas()
        fn(d, color)
        img = img.resize((S, S), Image.LANCZOS)
        path = os.path.join(OUT, f'{name}-{suffix}.png')
        img.save(path, 'PNG')
        print('wrote', os.path.relpath(path), img.size)
