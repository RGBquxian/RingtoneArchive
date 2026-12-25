# -*- coding: utf-8 -*-
"""二维码工具（仅 Python 标准库）：为局域网手机访问地址生成 SVG / PNG。

用法：
  python tools/catalog_qr.py                 # 输出当前局域网访问地址的二维码 SVG
  python tools/catalog_qr.py --text "..."    # 指定文本（<= 120 字节）
  python tools/catalog_qr.py --png out.png   # 顺便保存 PNG 到文件
  python tools/catalog_qr.py --svg out.svg   # 顺便保存 SVG 到文件

内置纯 Python QR 编码器（Byte 模式，纠错级别 M，自动选版本 1–10，8 种掩码按 ISO 罚分规则择优）。
无第三方依赖，可供 serve_catalog.py 的 /__qr 接口与命令行共用。
"""
import argparse
import sys

VERSION_MAX = 10

# 纠错级别 M 的分块方案：版本 -> [(块数, 每块数据码字), ...]（版本 1–10，ISO 表）
RS_BLOCKS_M = {
    1: [(1, 16)],
    2: [(1, 28)],
    3: [(1, 44)],
    4: [(2, 32)],
    5: [(2, 43)],
    6: [(4, 27)],
    7: [(4, 31)],
    8: [(2, 38), (2, 39)],
    9: [(3, 36), (2, 37)],
    10: [(4, 43), (1, 44)],
}
# 纠错级别 M：每块纠错码字数（版本 1–10）
ECC_PER_BLOCK_M = {1: 10, 2: 16, 3: 26, 4: 18, 5: 24, 6: 16, 7: 18, 8: 22, 9: 22, 10: 26}
# 各版本可容纳的 M 级数据码字数（含填充）
DATA_CODEWORDS_M = {1: 16, 2: 28, 3: 44, 4: 64, 5: 86, 6: 108, 7: 124, 8: 154, 9: 182, 10: 216}

# GF(256) 预算表（本原多项式 0x11D）
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a, b):
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_generator(n):
    g = [1]
    for i in range(n):
        ng = [0] * (len(g) + 1)
        for j, c in enumerate(g):
            ng[j] ^= c
            ng[j + 1] ^= _gf_mul(c, _EXP[i])
        g = ng
    return g


def _rs_remainder(data, n):
    g = _rs_generator(n)
    rem = list(data) + [0] * n
    for i in range(len(data)):
        coef = rem[i]
        if coef:
            for j in range(1, len(g)):
                rem[i + j] ^= _gf_mul(g[j], coef)
    return rem[len(data):]


def _encode_codewords(data, version):
    # 模式 0100（Byte）；字符计数在版本 1–9 为 8 位，版本 10 起为 16 位
    bits = []
    def put(val, n):
        for k in range(n - 1, -1, -1):
            bits.append((val >> k) & 1)
    put(0x4, 4)
    put(len(data), 16 if version >= 10 else 8)
    for b in data:
        put(b, 8)
    capacity = DATA_CODEWORDS_M[version] * 8
    if len(bits) + 4 > capacity:
        return None
    put(0, 4)
    while len(bits) % 8:
        bits.append(0)
    cw = []
    for i in range(0, len(bits), 8):
        v = 0
        for b in bits[i:i + 8]:
            v = (v << 1) | b
        cw.append(v)
    # 数据码字不足时用交替填充字节补齐
    if len(cw) > DATA_CODEWORDS_M[version]:
        return None
    pad = [0xEC, 0x11]
    i = 0
    while len(cw) < DATA_CODEWORDS_M[version]:
        cw.append(pad[i % 2])
        i += 1
    ecc_n = ECC_PER_BLOCK_M[version]
    data_blocks, ecc_blocks = [], []
    pos = 0
    for count, per in RS_BLOCKS_M[version]:
        for _ in range(count):
            chunk = cw[pos:pos + per]
            pos += per
            data_blocks.append(chunk)
            ecc_blocks.append(_rs_remainder(chunk, ecc_n))
    out = []
    max_per = max(per for _, per in RS_BLOCKS_M[version])
    for i in range(max_per):
        for chunk in data_blocks:
            if i < len(chunk):
                out.append(chunk[i])
    for i in range(ecc_n):
        for chunk in ecc_blocks:
            out.append(chunk[i])
    return out


def _function_patterns(size, version):
    fn = [[False] * size for _ in range(size)]
    def mark(r, c):
        if 0 <= r < size and 0 <= c < size:
            fn[r][c] = True
    # 定位图案 + 分隔符
    for (r0, c0) in ((0, 0), (0, size - 7), (size - 7, 0)):
        for r in range(r0 - 1, r0 + 8):
            for c in range(c0 - 1, c0 + 8):
                mark(r, c)
    # 定时图案所在行/列（含定位图案内也已占据的格）
    for i in range(size):
        fn[6][i] = True
        fn[i][6] = True
    # 对齐图案（版本 2–10 各 1 个，位置按 ISO 表）
    align = {
        1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34],
        7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50],
    }.get(version, [])
    for r0 in align:
        for c0 in align:
            if (r0, c0) in ((6, 6), (6, size - 7), (size - 7, 6)):
                continue
            for r in range(r0 - 2, r0 + 3):
                for c in range(c0 - 2, c0 + 3):
                    mark(r, c)
    # 格式信息区
    for i in range(9):
        if i != 6:
            mark(8, i)
            mark(i, 8)
    for i in range(8):
        mark(8, size - 1 - i)
        mark(size - 1 - i, 8)
    # 版本信息区（版本 >= 7）
    if version >= 7:
        for i in range(6):
            for j in range(3):
                mark(size - 11 + j, i)
                mark(i, size - 11 + j)
    return fn


def _base_matrix(version):
    size = 17 + version * 4
    m = [[0] * size for _ in range(size)]
    fn = _function_patterns(size, version)
    for (r0, c0) in ((0, 0), (0, size - 7), (size - 7, 0)):
        for r in range(7):
            for c in range(7):
                dark = (r in (0, 6) or c in (0, 6) or (2 <= r <= 4 and 2 <= c <= 4))
                m[r0 + r][c0 + c] = 1 if dark else 0
    # 定时图案（第 6 行/列，避开定位图案的 8 格范围）
    for i in range(8, size - 8):
        m[6][i] = 1 if i % 2 == 0 else 0
        m[i][6] = 1 if i % 2 == 0 else 0
        fn[6][i] = True
        fn[i][6] = True
    align = {
        1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34],
        7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50],
    }.get(version, [])
    for r0 in align:
        for c0 in align:
            if (r0, c0) in ((6, 6), (6, size - 7), (size - 7, 6)):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) in (0, 2)
                    m[r0 + dr][c0 + dc] = 1 if dark else 0
    # 暗模块
    m[size - 8][8] = 1
    fn[size - 8][8] = True
    return m, fn, size


def _format_bits(mask, version):
    data = (0 << 3) | mask  # M = 00
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ (0x537 if (rem & 0x200) else 0)
    bits = ((data << 10) | rem) ^ 0x5412
    out = [(bits >> i) & 1 for i in range(15)]
    vbits = None
    if version >= 7:
        rem = version
        for _ in range(12):
            rem = (rem << 1) ^ (0x1F25 if (rem & 0x800) else 0)
        vbits = ((version << 12) | rem)
    return out, vbits


def _apply_format(m, fn, size, mask, version):
    out, vbits = _format_bits(mask, version)
    for i in range(15):
        bit = out[i]
        # 列 8（左上竖向 0..7 + 左下 size-7..size-1）
        if i < 6:
            m[i][8] = bit
        elif i < 8:
            m[i + 1][8] = bit
        else:
            m[size - 15 + i][8] = bit
        # 行 8（右上 size-1..size-8 + 左上 7..0）
        if i < 8:
            m[8][size - 1 - i] = bit
        elif i == 8:
            m[8][7] = bit
        else:
            m[8][14 - i] = bit
    m[size - 8][8] = 1  # 固定暗模块
    if version >= 7 and vbits is not None:
        for i in range(18):
            bit = (vbits >> i) & 1
            # 右上 3 列 x 6 行（左下 6 行 x 3 列）编码版本号：两个 6x3 区域
            m[i // 3][size - 11 + (i % 3)] = bit
            m[size - 11 + (i % 3)][i // 3] = bit


def _place_data(m, fn, size, codewords):
    bits = []
    for cw in codewords:
        for k in range(7, -1, -1):
            bits.append((cw >> k) & 1)
    idx = 0
    col = size - 1
    up = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for r in rows:
            for c in (col, col - 1):
                if not fn[r][c]:
                    m[r][c] = bits[idx] if idx < len(bits) else 0
                    idx += 1
        col -= 2
        up = not up


def _mask_bit(mask, r, c):
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return (r // 2 + c // 3) % 2 == 0
    if mask == 5:
        return (r * c) % 2 + (r * c) % 3 == 0
    if mask == 6:
        return ((r * c) % 2 + (r * c) % 3) % 2 == 0
    return ((r + c) % 2 + (r * c) % 3) % 2 == 0


def _penalty(m):
    n = len(m)
    score = 0
    # 规则 1：同色连续 >= 5
    for line in list(m) + [[m[r][c] for r in range(n)] for c in range(n)]:
        run = 1
        for i in range(1, n):
            if line[i] == line[i - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    # 规则 2：2x2 同色块
    for r in range(n - 1):
        for c in range(n - 1):
            if m[r][c] == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1]:
                score += 3
    # 规则 3：1:1:3:1:1 且一侧有 4 个浅色
    pat1 = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0]
    pat2 = [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1]
    for line in list(m) + [[m[r][c] for r in range(n)] for c in range(n)]:
        for i in range(n - 10):
            seg = line[i:i + 11]
            if seg == pat1 or seg == pat2:
                score += 40
    # 规则 4：暗色比例偏离 50%
    dark = sum(sum(row) for row in m)
    percent = dark * 100.0 / (n * n)
    score += int(abs(percent - 50) / 5) * 10
    return score


def encode(text):
    """返回二维码矩阵（list[list[int]]，1 = 黑，不含静区）。"""
    if isinstance(text, str):
        data = text.encode("utf-8")
    else:
        data = bytes(text)
    if len(data) > 255:
        raise ValueError("text too long for QR byte mode (max 255 bytes)")
    version = None
    codewords = None
    for v in range(1, VERSION_MAX + 1):
        cw = _encode_codewords(data, v)
        if cw is not None:
            version, codewords = v, cw
            break
    if version is None:
        raise ValueError("text too long for QR version <= %d" % VERSION_MAX)
    m, fn, size = _base_matrix(version)
    _place_data(m, fn, size, codewords)
    best, best_score = None, None
    for mask in range(8):
        cand = [row[:] for row in m]
        for r in range(size):
            for c in range(size):
                if not fn[r][c] and _mask_bit(mask, r, c):
                    cand[r][c] ^= 1
        _apply_format(cand, fn, size, mask, version)
        sc = _penalty(cand)
        if best_score is None or sc < best_score:
            best, best_score = cand, sc
    return best


def to_svg(matrix, module=8, quiet=4, dark="#0f172a", light="#ffffff", title=""):
    n = len(matrix)
    total = (n + quiet * 2) * module
    parts = []
    for r in range(n):
        c = 0
        while c < n:
            if matrix[r][c]:
                start = c
                while c < n and matrix[r][c]:
                    c += 1
                x = (start + quiet) * module
                y = (r + quiet) * module
                w = (c - start) * module
                parts.append("M%d %dh%dv%dh-%dz" % (x, y, w, module, w))
            else:
                c += 1
    label = title or "QR code"
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" '
           'shape-rendering="crispEdges" role="img" aria-label="%s">'
           '<rect width="%d" height="%d" fill="%s"/>'
           '<path d="%s" fill="%s"/></svg>') % (
        total, total, total, total, _xml_escape(label), total, total, light, "".join(parts), dark)
    return svg


def _xml_escape(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def to_png_bytes(matrix, module=8, quiet=4, dark=(15, 23, 42), light=(255, 255, 255)):
    """用 Pillow 输出 PNG 字节（仅 CLI --png 时需要；服务端 /__qr 默认用 SVG，不依赖 Pillow）。"""
    from PIL import Image
    n = len(matrix)
    total = (n + quiet * 2) * module
    img = Image.new("RGB", (total, total), light)
    px = img.load()
    for r in range(n):
        for c in range(n):
            if matrix[r][c]:
                x0 = (c + quiet) * module
                y0 = (r + quiet) * module
                for y in range(y0, y0 + module):
                    for x in range(x0, x0 + module):
                        px[x, y] = dark
    import io
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def default_text():
    import os
    import socket
    port = 8765
    # 第 28 项：默认端口 8765 被占用时服务会改用空闲端口，实际端口记在状态文件 catalog_service.json
    try:
        _tools = os.path.dirname(os.path.abspath(__file__))
        if _tools not in sys.path:
            sys.path.append(_tools)
        import catalog_service as _svc
        port = _svc.current_port()
    except Exception:
        pass
    ip = "127.0.0.1"
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.2)
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        sock.close()
    except OSError:
        pass
    return "http://%s:%d/index/catalog.html" % (ip, port)


def main():
    parser = argparse.ArgumentParser(description="生成局域网手机访问地址的二维码（纯标准库）")
    parser.add_argument("--text", default="", help="二维码内容；缺省用当前局域网访问地址")
    parser.add_argument("--svg", default="", help="把 SVG 保存到该路径")
    parser.add_argument("--png", default="", help="把 PNG 保存到该路径（需要 Pillow，仅命令行可选）")
    ns = parser.parse_args()
    text = ns.text or default_text()
    if len(text.encode("utf-8")) > 120:
        parser.error("文本过长（Byte 模式上限 120 字节）")
    matrix = encode(text)
    svg = to_svg(matrix, title=text)
    if ns.svg:
        with open(ns.svg, "w", encoding="utf-8") as fh:
            fh.write(svg)
        print("SVG 已保存：%s" % ns.svg)
    if ns.png:
        with open(ns.png, "wb") as fh:
            fh.write(to_png_bytes(matrix))
        print("PNG 已保存：%s" % ns.png)
    if not ns.svg and not ns.png:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
        sys.stdout.write(svg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
