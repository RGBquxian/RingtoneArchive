# -*- coding: utf-8 -*-
"""生成 PWA 所需 PNG 图标（192 / 512 / 512 maskable）。

仅用 Pillow 绘制几何图形，不依赖外部素材；脚本幂等，可重复运行。
用法：python tools/build_icons.py
"""
import os
from PIL import Image, ImageDraw

if __package__:
    from . import catalog_paths as paths
else:
    import catalog_paths as paths

ACCENT = (37, 99, 235, 255)
WHITE = (255, 255, 255, 255)


def overlay(base, draw_fn):
    """在独立透明层上绘制后合成，避免半透明色直接覆盖底色。"""
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(layer))
    return Image.alpha_composite(base, layer)


def draw_icon(size, maskable=False):
    """绘制「唱片 + 声波」图标；maskable 时主体缩进安全区（80%）。"""
    scale = 4  # 超采样后缩小，边缘更干净
    S = size * scale
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    if maskable:
        # maskable 图标需铺满整块，不留透明圆角
        d.rectangle([0, 0, S, S], fill=ACCENT)
        inset = int(S * 0.10)
    else:
        r = int(S * 0.22)
        d.rounded_rectangle([0, 0, S - 1, S - 1], radius=r, fill=ACCENT)
        inset = 0

    aw = S - inset * 2
    cx = cy = S * 0.5

    # 外圈柔光（半透明叠层）
    def soft(dr):
        dr.ellipse([cx - aw * 0.36, cy - aw * 0.36, cx + aw * 0.36, cy + aw * 0.36], fill=(255, 255, 255, 46))
    img = overlay(img, soft)

    # 唱片盘面 + 声波（不透明白色）
    def art(dr):
        dr.ellipse([cx - aw * 0.27, cy - aw * 0.27, cx + aw * 0.27, cy + aw * 0.27], outline=WHITE, width=max(2, int(aw * 0.035)))
        bars = [(-0.13, 0.09), (0.0, 0.17), (0.13, 0.11)]
        bw = aw * 0.045
        for dx, h in bars:
            x = cx + aw * dx
            dr.rounded_rectangle(
                [x - bw / 2, cy - aw * h, x + bw / 2, cy + aw * h],
                radius=bw / 2, fill=WHITE,
            )
    img = overlay(img, art)

    return img.resize((size, size), Image.LANCZOS)


def main(argv=None):
    OUT = paths.parse_paths("生成目录页 PNG 图标", argv).index_dir
    os.makedirs(OUT, exist_ok=True)
    targets = [
        ("icon-192.png", 192, False),
        ("icon-512.png", 512, False),
        ("icon-maskable-512.png", 512, True),
    ]
    for name, size, maskable in targets:
        path = os.path.join(OUT, name)
        draw_icon(size, maskable).save(path, "PNG", optimize=True)
        print("icon:", name, size, os.path.getsize(path))


if __name__ == "__main__":
    main()
