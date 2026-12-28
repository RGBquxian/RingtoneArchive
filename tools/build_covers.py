# -*- coding: utf-8 -*-
"""第 40 项（系统封面图）P0：构建时自动生成「系统 / 品牌 / 音频分类」原创封面（WebP，480x270）。

合规原则（2026-12-25 修订）：
  - **不使用**任何品牌官方 Logo、官方宣传图/产品图，也**不按品牌主色/官方视觉语言**做仿制：
    所有封面统一为项目原创的「墨色档案卡」模板 —— 中性低饱和配色 + 原创声波/条纹抽象图形 +
    纯文字排版的系统/品牌/分类名称（名称仅作分类识别、指示性使用），并带「非官方整理」小字。
  - 这样对 GitHub / 酷安公开分发的开源工具箱更稳：品牌名只承担信息标注，不用品牌 Logo 与官方配色
    营造"官方感"（详见仓库根目录 NOTICE.md 与 README「非官方声明与商标」）。
  - 覆盖：索引里 88 个 os_family、140 个 brand、12 个音频分类（kinds 标签），全部走同一模板；
    配色按名字哈希在中性色板中取，声波柱高按名字哈希确定（同输入同输出，确定性）。
  - 输出：
      index/covers/family-<slug>.webp / brand-<slug>.webp / kind-<slug>.webp
      index/covers_map.json   {families:{原名:文件名}, brands:{...}, kinds:{...}, packages:{}}
    slug：纯 ASCII 名字转小写、非字母数字变 '-'；含非 ASCII 的名字用 'x'+sha1 前 10 位。
    covers_map.json 由 build_catalog.py 读入并写入 catalog_data.js 的 covers；前端按
    「pXXXX 单包覆盖 → 系统家族 → 品牌 → 音频分类」取图，缺图/加载失败回退文字渐变卡片。

用法：
  python tools/build_covers.py            # 增量：缺图才生成，并重写 index/covers_map.json
  python tools/build_covers.py --force    # 全部重新生成
  python tools/build_covers.py --check    # 只检查 Pillow/输入，不写文件
"""
import argparse
import hashlib
import json
import math
import os
import sys
import time

if __package__:
    from . import catalog_paths as paths
else:
    import catalog_paths as paths

W, H = 480, 270
KICKER_ARCHIVE = "系统铃声档案馆"
UNOFFICIAL = "非官方整理 · 仅供识别"

# 中性低饱和色板（刻意避开各品牌标志性主色；按名字哈希选取，不与品牌对应）
PALETTES = [
    ("#273244", "#0c111b"),   # 石墨蓝灰
    ("#2e3138", "#101215"),   # 深灰
    ("#24383c", "#0c181b"),   # 暗青灰
    ("#35303f", "#131019"),   # 暗紫灰
    ("#353a2c", "#14170f"),   # 暗橄榄灰
    ("#3b352f", "#18140f"),   # 暖褐灰
]
FONT_DIR = r"C:\Windows\Fonts"


def _font(size, weight="bold"):
    from PIL import ImageFont
    table = {"bold": ("msyhbd.ttc", "segoeuib.ttf", "arialbd.ttf"),
             "regular": ("msyh.ttc", "segoeui.ttf", "arial.ttf"),
             "light": ("segoeuil.ttf", "segoeui.ttf", "arial.ttf")}
    for fn in table.get(weight, table["bold"]):
        p = os.path.join(FONT_DIR, fn)
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def _font_ready():
    for fn in ("msyhbd.ttc", "msyh.ttc", "simhei.ttf"):
        if os.path.isfile(os.path.join(FONT_DIR, fn)):
            return os.path.join(FONT_DIR, fn)
    return ""


def slugify(name):
    s = str(name or "").strip()
    if s and s.isascii():
        out = []
        for ch in s.lower():
            if ch.isalnum():
                out.append(ch)
            elif out and out[-1] != "-":
                out.append("-")
        slug = "".join(out).strip("-")
        if slug:
            return slug
    return "x" + hashlib.sha1(s.encode("utf-8")).hexdigest()[:10]


def _rgb(c):
    c = c.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def _spaced_width(d, text, font, spacing):
    return sum(d.textlength(ch, font=font) for ch in text) + spacing * max(0, len(text) - 1)


def _spaced_text(d, cx, cy, text, font, fill, spacing=0.0):
    total = _spaced_width(d, text, font, spacing)
    x = cx - total / 2.0
    for ch in text:
        d.text((x, cy), ch, font=font, fill=fill, anchor="lm")
        x += d.textlength(ch, font=font) + spacing


def _wave_bars(seed, n=24):
    """由名字哈希确定一组声波柱高（0.18..1.0），保证确定性。"""
    digest = hashlib.sha256(str(seed).encode("utf-8")).digest()
    out = []
    for i in range(n):
        b0, b1 = digest[(i * 2) % len(digest)], digest[(i * 2 + 1) % len(digest)]
        v = ((b0 << 8) | b1) / 65535.0
        # 中间略高的包络，更像一段音频波形
        env = 0.55 + 0.45 * math.sin(math.pi * (i + 0.5) / n)
        out.append(0.16 + 0.84 * (v ** 1.35) * env)
    return out


def render_cover(title, kicker, seed):
    """原创「墨色档案卡」：中性渐变底 + 声波柱抽象图形 + 文字排版（无任何品牌 Logo / 官方视觉）。"""
    from PIL import Image, ImageDraw, ImageFilter
    title = str(title or "")
    hseed = int(hashlib.sha1(("p:" + str(seed)).encode("utf-8")).hexdigest()[:8], 16)
    c1, c2 = PALETTES[hseed % len(PALETTES)]
    r1, g1, b1 = _rgb(c1)
    r2, g2, b2 = _rgb(c2)

    # 1) 渐变底
    img = Image.new("RGB", (W, H), (r2, g2, b2))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / float(H - 1)
        d.line([(0, y), (W, y)], fill=(int(r1 + (r2 - r1) * t), int(g1 + (g2 - g1) * t), int(b1 + (b2 - b1) * t)))

    # 2) 柔和光斑（左上一团、右下一团），保持低对比
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.ellipse([-120, -150, 190, 150], fill=(255, 255, 255, 16))
    od.ellipse([W - 190, H - 170, W + 130, H + 120], fill=(255, 255, 255, 12))
    ov = ov.filter(ImageFilter.GaussianBlur(30))

    # 3) 原创声波柱（右侧，作抽象主视觉）：圆角竖条，底部对齐
    bars_n = 22
    bar_w, gap = 7, 6
    total_w = bars_n * bar_w + (bars_n - 1) * gap
    x0 = W - 30 - total_w
    base_y = H - 40
    heights = _wave_bars(seed, bars_n)
    wave = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    wd = ImageDraw.Draw(wave)
    for i, v in enumerate(heights):
        bh = int(12 + v * 150)
        x = x0 + i * (bar_w + gap)
        alpha = 86 if i % 4 == 1 else 46
        wd.rounded_rectangle([x, base_y - bh, x + bar_w, base_y], radius=bar_w // 2, fill=(255, 255, 255, alpha))
    # 底部细基线
    wd.line([(34, base_y + 1), (W - 30, base_y + 1)], fill=(255, 255, 255, 40), width=1)

    img = Image.alpha_composite(img.convert("RGBA"), ov)
    img = Image.alpha_composite(img, wave).convert("RGB")
    d = ImageDraw.Draw(img)

    # 4) 文字层
    # 左上：分类小标（带一条短横线）
    d.line([(34, 30), (54, 30)], fill=(255, 255, 255, 200), width=2)
    d.text((64, 22), kicker, font=_font(16, "regular"), fill=(255, 255, 255, 205))
    # 右上：NON-OFFICIAL 小胶囊（从右往左排）
    tag = "NON-OFFICIAL ARCHIVE"
    tf = _font(10, "bold")
    tw = _spaced_width(d, tag, tf, 1.2)
    d.rounded_rectangle([W - 30 - tw - 20, 20, W - 30, 42], radius=11, outline=(255, 255, 255, 90), width=1)
    _spaced_text(d, W - 30 - 10 - tw / 2.0, 31, tag, tf, (255, 255, 255, 165), 1.2)

    # 标题（左下，自动缩字号；不压到右侧声波柱：最大宽 W - 68 - 150? 长名称可延伸到声波上方）
    maxw = W - 68
    size = 60
    font = _font(size, "bold")
    while size > 24:
        bb = d.textbbox((0, 0), title, font=font)
        if (bb[2] - bb[0]) <= maxw:
            break
        size -= 2
        font = _font(size, "bold")
    bb = d.textbbox((0, 0), title, font=font)
    if (bb[2] - bb[0]) > maxw:
        t = title
        while len(t) > 1:
            t = t[:-1]
            bb2 = d.textbbox((0, 0), t + "…", font=font)
            if (bb2[2] - bb2[0]) <= maxw:
                title = t + "…"
                bb = bb2
                break
    th = bb[3] - bb[1]
    ty = base_y - 34 - th - bb[1]
    # 文字后压一层很淡的横向暗带，保证长标题压到声波柱时也可读
    band = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(band).rectangle([0, base_y - 30 - th - 14, W, base_y - 2], fill=(0, 0, 0, 58))
    img = Image.alpha_composite(img.convert("RGBA"), band).convert("RGB")
    d = ImageDraw.Draw(img)
    for dx, dy, col in ((2, 2, (0, 0, 0)), (0, 0, (255, 255, 255))):
        d.text((34 + dx, ty + dy), title, font=font, fill=col)

    # 底部：左「非官方整理 · 仅供识别」 / 右档案字标
    d.text((34, H - 26), UNOFFICIAL, font=_font(11, "regular"), fill=(255, 255, 255, 150))
    wm = "RINGTONE ARCHIVE"
    wf = _font(10, "bold")
    ww = _spaced_width(d, wm, wf, 1.4)
    _spaced_text(d, W - 30 - ww / 2.0, H - 21, wm, wf, (255, 255, 255, 140), 1.4)
    return img


def load_catalog(CATALOG_DATA):
    with open(CATALOG_DATA, encoding="utf-8") as fh:
        raw = fh.read()
    i, j = raw.find("{"), raw.rfind("}")
    if i < 0 or j <= i:
        raise SystemExit("无法解析 index/catalog_data.js（先跑 python tools/build_catalog.py）")
    return json.loads(raw[i:j + 1])


def main(argv=None):
    ap = argparse.ArgumentParser(description="生成系统/品牌/分类原创封面（WebP，480x270）并写 index/covers_map.json")
    ap.add_argument("--force", action="store_true", help="全部重新生成（默认只补缺失的图）")
    ap.add_argument("--check", action="store_true", help="只检查依赖与输入，不写文件")
    args = paths.add_arguments(ap).parse_args(argv)
    CATALOG_DATA = os.path.join(args.index_dir, "catalog_data.js")
    COVERS_DIR = os.path.join(args.index_dir, "covers")
    MAP_FILE = os.path.join(args.index_dir, "covers_map.json")
    try:
        from PIL import Image  # noqa: F401
    except Exception as exc:
        print("缺少 Pillow：%s（pip install pillow）" % exc)
        return 1
    if not os.path.isfile(CATALOG_DATA):
        print("缺少 %s；请先运行 python tools/build_catalog.py" % CATALOG_DATA)
        return 1
    cat = load_catalog(CATALOG_DATA)
    pkgs = cat.get("packages") or []
    families = sorted({p.get("os_family") for p in pkgs if p.get("os_family")})
    brands = sorted({p.get("brand") for p in pkgs if p.get("brand")})
    kinds = list((cat.get("labels") or {}).get("kind", {}).keys())
    kind_labels = (cat.get("labels") or {}).get("kind", {})

    if args.check:
        have = len([f for f in os.listdir(COVERS_DIR) if f.endswith(".webp")]) if os.path.isdir(COVERS_DIR) else 0
        print("Pillow ok；字体：%s；系统 %d / 品牌 %d / 分类 %d；已有封面文件 %d 个"
              % (_font_ready() or "默认", len(families), len(brands), len(kinds), have))
        return 0

    os.makedirs(COVERS_DIR, exist_ok=True)
    out_map = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "width": W, "height": H,
               "style": "original-ink-wave", "families": {}, "brands": {}, "kinds": {}, "packages": {}}
    used = set()
    made = skipped = 0

    def ensure(tag, name, title, kicker):
        nonlocal made, skipped
        slug = slugify(name)
        while (tag, slug) in used:
            slug += "-" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:4]
        used.add((tag, slug))
        fn = "%s-%s.webp" % (tag, slug)
        path = os.path.join(COVERS_DIR, fn)
        if args.force or not os.path.isfile(path) or os.path.getsize(path) < 1000:
            img = render_cover(title, kicker, tag + ":" + name)
            tmp = path + ".tmp"
            img.save(tmp, "WEBP", quality=76, method=4)
            os.replace(tmp, path)
            made += 1
        else:
            skipped += 1
        return fn

    for fam in families:
        out_map["families"][fam] = ensure("family", fam, fam, KICKER_ARCHIVE + "  ·  系统")
    for brand in brands:
        out_map["brands"][brand] = ensure("brand", brand, brand, KICKER_ARCHIVE + "  ·  品牌")
    for k in kinds:
        out_map["kinds"][k] = ensure("kind", k, kind_labels.get(k) or k, KICKER_ARCHIVE + "  ·  分类")

    total_bytes = 0
    for fn in os.listdir(COVERS_DIR):
        if fn.endswith(".webp"):
            total_bytes += os.path.getsize(os.path.join(COVERS_DIR, fn))
    tmp = MAP_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(out_map, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, MAP_FILE)
    print("封面生成完成：系统 %d / 品牌 %d / 分类 %d（新生成 %d、复用 %d）；目录共 %d 个 webp / %.1f MB；映射 %s"
          % (len(families), len(brands), len(kinds), made, skipped,
             len([f for f in os.listdir(COVERS_DIR) if f.endswith(".webp")]), total_bytes / 1048576.0, MAP_FILE))
    return 0


if __name__ == "__main__":
    sys.exit(main())
