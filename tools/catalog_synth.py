# -*- coding: utf-8 -*-
"""铃声合成器（Python 标准库；numpy 可用时自动加速）。

浏览器与 ffmpeg 都不能直接解码的老式手机铃声，这里按格式解析成音符后合成 WAV：
  * Standard MIDI File（.mid / .midi；也用于从 .mxmf 中提取内嵌的 SMF）
  * iMelody（.imy 文本铃声）
输出为 22050 Hz / 单声道 / 16-bit PCM WAV 字节串；解析失败返回 None，由调用方回退。
"""
import array
import io
import math
import re
import struct
import wave

SR = 22050
TABLE = 1024
TWO_PI = 2.0 * math.pi
MAX_SECONDS = 90.0          # 单次合成最长时长（超出部分截断并淡出）
FADE_OUT = 0.35

try:
    import numpy as _np
except Exception:  # pragma: no cover - numpy 是可选的加速项
    _np = None


def _make_table(harmonics):
    n = TABLE
    t = [0.0] * n
    for i in range(n):
        a = TWO_PI * i / n
        s = 0.0
        for h, amp in harmonics:
            s += math.sin(a * h) * amp
        t[i] = s
    peak = max(abs(x) for x in t) or 1.0
    return [x / peak for x in t]


# 名称: (谐波, 起音秒, 衰减时间常数秒, 延音电平, 放音秒, 增益)
INSTRUMENTS = {
    "piano":   ([(1, 1.0), (2, 0.45), (3, 0.22), (4, 0.12), (5, 0.06)], 0.004, 0.55, 0.18, 0.08, 1.0),
    "bell":    ([(1, 1.0), (2, 0.5), (4, 0.35), (6, 0.2)], 0.002, 0.9, 0.08, 0.2, 0.9),
    "organ":   ([(1, 1.0), (2, 0.15), (3, 0.55), (4, 0.10), (6, 0.25)], 0.015, 2.5, 0.85, 0.05, 0.75),
    "pluck":   ([(1, 1.0), (2, 0.55), (3, 0.32), (4, 0.18), (5, 0.10)], 0.002, 0.30, 0.05, 0.05, 1.0),
    "strings": ([(1, 1.0), (2, 0.55), (3, 0.35), (4, 0.22), (5, 0.15), (6, 0.10)], 0.08, 4.0, 0.85, 0.14, 0.75),
    "brass":   ([(1, 1.0), (2, 0.7), (3, 0.5), (4, 0.38), (5, 0.28), (6, 0.2), (7, 0.14)], 0.03, 2.0, 0.8, 0.08, 0.7),
    "bass":    ([(1, 1.0), (2, 0.35), (3, 0.2), (4, 0.08)], 0.006, 0.7, 0.3, 0.07, 1.0),
    "synth":   ([(1, 1.0), (2, 0.3), (3, 0.18), (4, 0.08)], 0.008, 1.2, 0.7, 0.06, 0.8),
    "buzzer":  ([(1, 1.0), (3, 0.33), (5, 0.2), (7, 0.14), (9, 0.11)], 0.003, 1e9, 1.0, 0.012, 0.55),
    "drum":    ([(1, 1.0), (2, 0.6), (3, 0.4), (4, 0.25)], 0.001, 0.045, 0.0, 0.04, 0.9),
}
TABLES = {k: _make_table(v[0]) for k, v in INSTRUMENTS.items()}
MASTER = 0.30          # 总混音基准（多声部叠加后的余量）


def _gm_family(program):
    fam = program // 8
    if fam == 0:
        return "piano"
    if fam == 1:
        return "bell"
    if fam == 2:
        return "organ"
    if fam in (3, 4):
        return "pluck"
    if fam in (5, 6):
        return "strings"
    if fam == 7:
        return "brass"
    if fam in (8, 9, 10, 11, 12, 13, 14, 15):
        return "synth"
    return "piano"


def _vlq(data, i):
    n = 0
    for _ in range(4):
        b = data[i]
        i += 1
        n = (n << 7) | (b & 0x7F)
        if not (b & 0x80):
            return n, i
    return n, i


# ---------------------------------------------------------------- SMF 解析
def locate_smf(data):
    """返回内嵌 SMF 字节（从 MThd 起截到最后一轨结束）；找不到返回 None。"""
    if not data:
        return None
    starts = []
    if data[:4] == b"MThd":
        starts.append(0)
    else:
        pos = 0
        while len(starts) < 4:
            j = data.find(b"MThd", pos)
            if j < 0:
                break
            starts.append(j)
            pos = j + 4
    for off in starts:
        if off + 14 > len(data):
            continue
        hlen = struct.unpack(">I", data[off + 4:off + 8])[0]
        if hlen < 6 or hlen > 64 or off + 8 + hlen > len(data):
            continue
        fmt, ntrk, div = struct.unpack(">HHH", data[off + 8:off + 14])
        if fmt not in (0, 1, 2) or ntrk < 1 or ntrk > 128 or div == 0 or div == 0xFFFF:
            continue
        pos = off + 8 + hlen
        ok = True
        for _ in range(ntrk):
            if pos + 8 > len(data) or data[pos:pos + 4] not in (b"MTrk", b"SEM0", b"SEM1"):
                ok = False
                break
            tlen = struct.unpack(">I", data[pos + 4:pos + 8])[0]
            if tlen == 0 or tlen > 4_000_000 or pos + 8 + tlen > len(data):
                ok = False
                break
            pos += 8 + tlen
        if ok:
            chunk = data[off:pos]
            # 部分爱立信/索尼爱立信手机用 SEM0/SEM1 作为轨块头，内容仍是 SMF 事件流
            if b"SEM0" in chunk or b"SEM1" in chunk:
                chunk = chunk.replace(b"SEM0", b"MTrk").replace(b"SEM1", b"MTrk")
            return chunk
    return None


def parse_smf(data):
    """解析 SMF，返回 (notes, duration_s)。notes: (start_s, dur_s, midi, vel01, family)。"""
    if len(data) < 14 or data[:4] != b"MThd":
        return None, 0.0
    hlen = struct.unpack(">I", data[4:8])[0]
    fmt, ntrk, div = struct.unpack(">HHH", data[8:14])
    pos = 8 + hlen
    smpte = False
    if div & 0x8000:
        fps = 256 - ((div >> 8) & 0xFF)
        tpf = div & 0xFF
        div_ticks = (fps or 24) * (tpf or 1)
        smpte = True
    else:
        div_ticks = div or 96
    raw = []  # (tick, order, kind, a, b)
    order = 0
    for _ in range(ntrk):
        if pos + 8 > len(data) or data[pos:pos + 4] != b"MTrk":
            break
        tlen = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        tr = data[pos + 8:pos + 8 + tlen]
        pos += 8 + tlen
        i = 0
        tick = 0
        running = 0
        n = len(tr)
        try:
            while i < n:
                delta, i = _vlq(tr, i)
                tick += delta
                if i >= n:
                    break
                b = tr[i]
                if b & 0x80:
                    st = b
                    i += 1
                    if st < 0xF0:
                        running = st
                else:
                    st = running
                    if not st:
                        break
                if st == 0xFF:
                    mt = tr[i]
                    i += 1
                    ml, i = _vlq(tr, i)
                    payload = tr[i:i + ml]
                    i += ml
                    if mt == 0x51 and ml >= 3:
                        tempo = (payload[0] << 16) | (payload[1] << 8) | payload[2]
                        raw.append((tick, order, "tempo", tempo, 0))
                        order += 1
                    elif mt == 0x2F:
                        break
                    continue
                if st in (0xF0, 0xF7):
                    sl, i = _vlq(tr, i)
                    i += sl
                    continue
                hi = st & 0xF0
                ch = st & 0x0F
                if hi in (0xC0, 0xD0):
                    a = tr[i]
                    i += 1
                    if hi == 0xC0:
                        raw.append((tick, order, "prog", ch, a))
                        order += 1
                    continue
                if hi == 0xE0:
                    i += 2
                    continue
                a = tr[i]
                b2 = tr[i + 1]
                i += 2
                if hi == 0x90 and b2 > 0:
                    raw.append((tick, order, "on", ch, a, b2))
                    order += 1
                elif hi == 0x80 or (hi == 0x90 and b2 == 0):
                    raw.append((tick, order, "off", ch, a, 0))
                    order += 1
        except (IndexError, ValueError):
            pass
    raw.sort(key=lambda e: (e[0], e[1]))
    program = {}
    pending = {}
    notes = []
    end_sec = 0.0
    tempo = 500000
    last_tick = 0
    sec = 0.0
    for ev in raw:
        tick = ev[0]
        if smpte:
            sec = tick / div_ticks
        elif tick != last_tick:
            sec += (tick - last_tick) / div_ticks * (tempo / 1e6)
            last_tick = tick
        kind = ev[2]
        if kind == "tempo":
            if not smpte:
                tempo = ev[3] or 500000
                if tempo < 15000:
                    tempo = 15000
                elif tempo > 4000000:
                    tempo = 4000000
        elif kind == "prog":
            program[ev[3]] = ev[4]
        elif kind == "on":
            ch = ev[3]
            fam = "drum" if ch == 9 else _gm_family(program.get(ch, 0))
            pending.setdefault((ch, ev[4]), []).append((sec, ev[5], fam))
        elif kind == "off":
            q = pending.get((ev[3], ev[4]))
            if q:
                st, vel, fam = q.pop(0)
                if sec - st > 0.012:
                    notes.append((st, sec - st, ev[4], vel / 127.0, fam))
    end_sec = max(end_sec, sec)
    for (ch, note), q in pending.items():
        for st, vel, fam in q:
            if end_sec - st > 0.012:
                notes.append((st, end_sec - st, note, vel / 127.0, fam))
    notes.sort(key=lambda x: x[0])
    return notes or None, end_sec


# ---------------------------------------------------------------- iMelody 解析
_IM_CMDS = ("vibeon", "vibeoff", "ledon", "ledoff", "backon", "backoff")
_IM_OFFSET = {"c": -9, "d": -7, "e": -5, "f": -4, "g": -2, "a": 0, "b": 2}
_IM_DUR = (1.0, 0.5, 0.25, 0.125, 0.0625, 0.03125)
_IM_MOD = {"": 1.0, ".": 1.5, ":": 1.75, ";": 1.0 / 1.5}


def _im_body(text):
    """取出 MELODY: 之后的旋律文本（处理折行：行首空白视为续行）。"""
    lines = text.replace("\r", "").split("\n")
    joined = []
    for ln in lines:
        if ln[:1] in (" ", "\t") and joined:
            joined[-1] += ln.strip()
        else:
            joined.append(ln)
    out = []
    in_mel = False
    for ln in joined:
        up = ln.strip().upper()
        if up.startswith("MELODY:"):
            in_mel = True
            out.append(ln.strip()[7:])
            continue
        if in_mel:
            if up.startswith("END:") or re.match(r"^[A-Z]+\s*:", up):
                break
            out.append(ln.strip())
    return "".join(out)


def parse_imelody(data):
    """解析 iMelody 文本，返回 (notes, duration_s)；失败返回 (None, 0)。"""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    head = text.upper()
    if "MELODY" not in head:
        return None, 0.0
    mb = re.search(r"BEAT\s*:\s*(\d+)", head)
    beat = int(mb.group(1)) if mb else 120
    beat = max(25, min(900, beat))
    ms = re.search(r"STYLE\s*:\s*S(\d)", head)
    gate = {0: 0.952, 1: 1.0, 2: 0.5}.get(int(ms.group(1)) if ms else 0, 0.952)
    mv = re.search(r"VOLUME\s*:\s*V(\d+)", head)
    vol = int(mv.group(1)) if mv else 7
    vol = max(0, min(15, vol))
    gain = 0.35 + 0.65 * vol / 15.0
    full = 4.0 * 60.0 / beat
    s = _im_body(text)
    n = len(s)
    fallback = [0.7]

    def parse_seq(start, end, depth=0):
        toks = []  # ("n", midi, dur, vel) / ("r", 0, dur, 0)
        i = start
        while i < end:
            c = s[i]
            if c in " \t\r\n":
                i += 1
                continue
            low = s[i:i + 7].lower()
            if c == "(" and depth < 4:
                # 找 "@次数)"，不支持嵌套时也能容错
                j = i + 1
                rep = None
                k = j
                while k < end:
                    if s[k] == "@":
                        m = re.match(r"@(\d+)\s*\)", s[k:end])
                        if m:
                            rep = int(m.group(1))
                            k = k + m.end() - 1
                            break
                    if s[k] == ")":
                        break
                    k += 1
                if rep is None:
                    i += 1
                    continue
                inner, _dummy = parse_seq(i + 1, k - len(str(rep)) - 1, depth + 1)
                body_dur = sum(t[2] for t in inner)
                if inner and body_dur > 0:
                    reps = rep if rep > 0 else max(1, int(MAX_SECONDS / body_dur))
                    reps = max(1, min(reps, 64, int(MAX_SECONDS / body_dur) + 1))
                    for _ in range(reps):
                        toks.extend(inner)
                i = k + 1
                continue
            if low.startswith("v+") or low.startswith("v-"):
                gain = max(0.15, min(1.0, fallback[0] + (0.08 if low[0] == "v" and low[1] == "+" else -0.08)))
                fallback[0] = gain
                i += 2
                continue
            hit = None
            for cmd in _IM_CMDS:
                if low.startswith(cmd):
                    hit = cmd
                    break
            if hit:
                i += len(hit)
                continue
            if c in "rR":
                i += 1
                d, i = _im_digit(s, i, end)
                mod, i = _im_mod(s, i, end)
                toks.append(("r", 0, full * _IM_DUR[d] * mod, 0.0))
                continue
            acc = 0
            if c in "#&":
                acc = 1 if c == "#" else -1
                i += 1
            octv = 4
            if i < end and s[i] == "*":
                i += 1
                m = re.match(r"(\d)", s[i:end])
                if m:
                    octv = int(m.group(1))
                    i += 1
                while i < end and s[i].isdigit():
                    i += 1
            if i < end and s[i].lower() in _IM_OFFSET:
                letter = s[i].lower()
                i += 1
                d, i = _im_digit(s, i, end)
                mod, i = _im_mod(s, i, end)
                midi = 33 + 12 * octv + _IM_OFFSET[letter] + acc
                midi = max(24, min(108, midi))
                dur = full * _IM_DUR[d] * mod
                toks.append(("n", midi, dur, fallback[0]))
                continue
            i += 1
        return toks, 0

    if not s:
        return None, 0.0
    toks, _ = parse_seq(0, n)
    notes = []
    t = 0.0
    for kind, midi, dur, vel in toks:
        if kind == "n" and dur > 0.004 and t < MAX_SECONDS + 1:
            nd = max(0.02, dur * gate)
            notes.append((t, nd, midi, min(1.0, vel * gain), "buzzer"))
        t += dur
    if not notes:
        return None, 0.0
    return notes, t


def _im_digit(s, i, end):
    if i < end and s[i] in "012345":
        return int(s[i]), i + 1
    return 4, i


def _im_mod(s, i, end):
    j = i
    mult = 1.0
    while j < end and s[j] in ".:;":
        mult *= _IM_MOD[s[j]]
        j += 1
        if j - i >= 2:
            break
    return mult, j


# ---------------------------------------------------------------- 渲染
def _render_numpy(voices, total_n, sr, max_work):
    buf = _np.zeros(total_n, dtype=_np.float32)
    work = 0
    for start, dur, midi, vel, fam in voices:
        if start >= total_n / sr:
            break
        freq = 440.0 * (2.0 ** ((midi - 69) / 12.0))
        if freq < 20.0 or freq > sr * 0.45:
            continue
        _harm, atk, tau, sus, rel, gain = INSTRUMENTS[fam]
        table = _np.asarray(TABLES[fam], dtype=_np.float32)
        amp = (0.22 + 0.78 * vel) * gain * MASTER
        i0 = int(start * sr)
        hold_n = int(max(0.02, min(dur, (total_n - i0) / sr)) * sr)
        rel_n = max(1, int(rel * sr))
        n = min(hold_n + rel_n, total_n - i0)
        if n <= 0:
            continue
        work += n
        if work > max_work:
            break
        idx = (_np.arange(n, dtype=_np.float64) * (freq * TABLE / sr)).astype(_np.int32) & (TABLE - 1)
        wav = table[idx]
        a_n = min(n, max(1, int(atk * sr)))
        env = _np.empty(n, dtype=_np.float32)
        env[:a_n] = _np.arange(1, a_n + 1, dtype=_np.float32) / a_n * amp
        if n > a_n:
            m = n - a_n
            if sus > 0.5:
                base = amp * sus
                env[a_n:] = base + (amp - base) * _np.exp(-_np.arange(1, m + 1, dtype=_np.float32) / (tau * sr))
            else:
                env[a_n:] = amp * _np.exp(-_np.arange(1, m + 1, dtype=_np.float32) / (tau * sr))
        if hold_n < n:
            r = n - hold_n
            env[hold_n:] *= _np.exp(-_np.arange(1, r + 1, dtype=_np.float32) / (rel * 0.45 * sr))
        buf[i0:i0 + n] += wav * env
    return buf


def _render_python(voices, total_n, sr, max_work):
    buf = array.array("f", bytes(4 * total_n))
    work = 0
    for start, dur, midi, vel, fam in voices:
        if start >= total_n / sr:
            break
        freq = 440.0 * (2.0 ** ((midi - 69) / 12.0))
        if freq < 20.0 or freq > sr * 0.45:
            continue
        _harm, atk, tau, sus, rel, gain = INSTRUMENTS[fam]
        table = TABLES[fam]
        amp = (0.22 + 0.78 * vel) * gain * MASTER
        i0 = int(start * sr)
        hold_n = int(max(0.02, min(dur, (total_n - i0) / sr)) * sr)
        rel_n = max(1, int(rel * sr))
        n = min(hold_n + rel_n, total_n - i0)
        if n <= 0:
            continue
        work += n
        if work > max_work:
            break
        step = freq * TABLE / sr
        a_n = max(1, min(n, int(atk * sr)))
        k = math.exp(-1.0 / (tau * sr)) if tau < 1e8 else 1.0
        krel = math.exp(-1.0 / (rel * 0.45 * sr))
        sustaining = sus > 0.5
        base = amp * sus
        env = 0.0
        phase = 0.0
        for j in range(n):
            if j < a_n:
                env = amp * (j + 1) / a_n
            elif j < hold_n:
                env = base + (env - base) * k if sustaining else env * k
            else:
                env *= krel
            buf[i0 + j] += table[int(phase) & (TABLE - 1)] * env
            phase += step
            if phase >= TABLE:
                phase -= TABLE * int(phase / TABLE)
    return buf


def render_wav(voices, duration, sr=SR, min_tail=0.6):
    """把音符列表渲染为 WAV 字节串；没有任何有效音符时返回 None。"""
    if not voices:
        return None
    duration = max(0.05, min(float(duration or 0.0), MAX_SECONDS))
    total = min(MAX_SECONDS, duration + min_tail)
    total_n = int(total * sr)
    if total_n <= 0:
        return None
    if _np is not None:
        buf = _render_numpy(voices, total_n, sr, max_work=260_000_000)
    else:
        buf = _render_python(voices, total_n, sr, max_work=42_000_000)
    # 归一化 + 末尾淡出
    fade_n = int(FADE_OUT * sr)
    peak = float(_np.max(_np.abs(buf))) if _np is not None else max(max(buf), -min(buf))
    if peak <= 1e-5:
        return None
    scale = (0.86 / peak) if peak > 0.86 else 1.0
    if _np is not None:
        out = _np.clip(buf * scale * 32767.0, -32768, 32767).astype("<i2")
        if fade_n and total_n > fade_n:
            out[total_n - fade_n:] = (out[total_n - fade_n:] * _np.linspace(1.0, 0.0, fade_n, dtype=_np.float32)).astype("<i2")
        pcm = out.tobytes()
    else:
        samples = array.array("h", bytes(2 * total_n))
        lim = 32767
        for i in range(total_n):
            v = buf[i] * scale
            if v > 1.0:
                v = 1.0
            elif v < -1.0:
                v = -1.0
            samples[i] = int(v * lim)
        pcm = samples.tobytes()
    bio = io.BytesIO()
    w = wave.open(bio, "wb")
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(sr)
    w.writeframes(pcm)
    w.close()
    return bio.getvalue()



# ---------------------------------------------------------------- SMAF（MMF）解析
# 规则参照 yamaha-smaf-player（cyrus07424/mmfPlayer 的 TypeScript 移植，Apache-2.0）。
_SMAF_TB = {0x00: 1.0, 0x01: 2.0, 0x02: 4.0, 0x03: 5.0,
            0x10: 1.0, 0x11: 2.0, 0x12: 4.0, 0x13: 5.0}


def _be32(d, p):
    return (d[p] << 24) | (d[p + 1] << 16) | (d[p + 2] << 8) | d[p + 3]


def _hps(data, i, end):
    """HandyPhone 变长数：1 或 2 字节。"""
    if i >= end:
        return 0, i
    b0 = data[i]
    i += 1
    if b0 < 0x80:
        return b0, i
    if i >= end:
        return b0 & 0x7F, i
    b1 = data[i]
    i += 1
    return (((b0 & 0x7F) + 1) << 7) | b1, i


def _vlq5(data, i, end):
    v = 0
    for _ in range(5):
        if i >= end:
            break
        b = data[i]
        i += 1
        v = (v << 7) | (b & 0x7F)
        if not (b & 0x80):
            break
    return v, i


def _smaf_huffman(data, n):
    """Mobile format 1 的 Okumura 树 Huffman 解压；失败返回 b""。"""
    if n < 4:
        return b""
    decoded = _be32(data, 0)
    if decoded == 0 or decoded > 8 * 1024 * 1024:
        return b""
    bits = data[4:n]
    bn = len(bits)
    bit_pos = [0]

    def get_bit():
        bp = bit_pos[0]
        if bp >> 3 >= bn:
            return -1
        b = (bits[bp >> 3] >> (7 - (bp & 7))) & 1
        bit_pos[0] = bp + 1
        return b

    def get_byte():
        v = 0
        for _ in range(8):
            b = get_bit()
            if b < 0:
                return -1
            v = (v << 1) | b
        return v

    left = [0] * 511
    right = [0] * 511
    nxt = [256]
    fail = [False]

    def read_tree(depth):
        if fail[0] or depth > 256:
            fail[0] = True
            return 0
        bit = get_bit()
        if bit < 0:
            fail[0] = True
            return 0
        if bit == 1:
            if nxt[0] > 510:
                fail[0] = True
                return 0
            idx = nxt[0]
            nxt[0] += 1
            left[idx] = read_tree(depth + 1)
            right[idx] = read_tree(depth + 1)
            return idx
        val = get_byte()
        if val < 0:
            fail[0] = True
            return 0
        return val

    root = read_tree(0)
    if fail[0]:
        return b""
    out = bytearray()
    for _ in range(decoded):
        node = root
        guard = 0
        while node >= 256 and guard < 256:
            guard += 1
            bit = get_bit()
            if bit < 0:
                return bytes(out)
            node = right[node] if bit else left[node]
        out.append(node & 0xFF)
    return bytes(out)


def _smaf_track(data, p, n, track_no):
    """取 MTR* 轨道的 (format, seqtype, tbD, tbG, channel_status, seq_bytes)。"""
    if n < 4:
        return None
    fmt = data[p]
    seqtype = data[p + 1]
    tb_d = data[p + 2]
    tb_g = data[p + 3]
    cs_len = 2 if fmt == 0 else (32 if fmt == 3 else 16)
    hdr = min(4 + cs_len, n)
    ch_stat = data[p + 4:p + hdr]
    seq = b""
    pos = hdr
    while pos + 8 <= n:
        c = p + pos
        if not all(0x20 <= data[c + k] <= 0x7E for k in range(3)):
            pos += 1
            continue
        sz = _be32(data, c + 4)
        body = pos + 8
        if body + sz > n:
            sz = n - body
        if data[c:c + 3] == b"Mts" and data[c + 3] == 0x71:  # Mtsq
            seq = data[p + body:p + body + sz]
            break
        pos = body + sz
        if sz == 0:
            pos += 1
    if not seq:
        return None
    return fmt, seqtype, tb_d, tb_g, ch_stat, seq, track_no


def _smaf_collect(data, start, end, out, depth=0):
    pos = start
    while pos + 8 <= end and depth < 3:
        if not all(0x20 <= data[pos + k] <= 0x7E for k in range(3)):
            pos += 1
            continue
        sz = _be32(data, pos + 4)
        body = pos + 8
        if body + sz > len(data):
            sz = len(data) - body
        head = data[pos:pos + 3]
        if head == b"MMM" and data[pos + 3:pos + 4] == b"D":
            _smaf_collect(data, body, body + sz, out, depth + 1)
        elif head == b"MTR":
            t = _smaf_track(data, body, sz, data[pos + 3])
            if t:
                out.append(t)
        pos = body + sz
        if sz == 0:
            pos += 1


def parse_smaf(data):
    """解析 SMAF MMF，返回 (notes, duration_s)；无音符或结构异常返回 (None, 0.0)。"""
    if not data or len(data) < 16 or data[:4] != b"MMMD":
        return None, 0.0
    declared = _be32(data, 4)
    end = min(8 + declared, len(data))
    tracks = []
    _smaf_collect(data, 8, end, tracks)
    if not tracks:
        return None, 0.0
    notes = []
    max_ms = (MAX_SECONDS + 2.0) * 1000.0
    # 每个全局通道的状态
    prog = [0] * 48
    drum = [False] * 48
    vol = [1.0] * 48
    oct_shift = [0] * 48

    def add_note(ch, start_ms, dur_ms, midi, velocity):
        if dur_ms <= 0 or midi < 0 or midi > 127:
            return
        if start_ms > max_ms:
            return
        midi = midi + oct_shift[ch]
        if midi < 0:
            midi = 0
        elif midi > 127:
            midi = 127
        fam = "drum" if drum[ch] else _gm_family(prog[ch])
        v = max(0.05, min(1.0, velocity)) * vol[ch]
        notes.append((start_ms / 1000.0, dur_ms / 1000.0, midi, min(1.0, v), fam))

    for (fmt, seqtype, tb_d, tb_g, ch_stat, seq, track_no) in tracks:
        base = track_no * (4 if fmt == 0 else 16)
        if base < 0 or base > 112:
            base = 0
        cap = min(base + 32, 48)
        for i in range(cap - base):
            if fmt == 0:
                if (i // 2) < len(ch_stat):
                    nib = (ch_stat[i // 2] >> 4) if i % 2 == 0 else (ch_stat[i // 2] & 0x0F)
                    drum[(base + i) % 48] = (nib & 0x03) == 3
            else:
                if i < len(ch_stat):
                    drum[(base + i) % 48] = (ch_stat[i] & 0x03) == 3
        tb_d_ms = _SMAF_TB.get(tb_d, 4.0)
        tb_g_ms = _SMAF_TB.get(tb_g, 4.0)
        if fmt == 1:
            seq = _smaf_huffman(seq, len(seq))
            if not seq:
                continue
        if fmt == 0:
            _smaf_decode_hps(seq, base, tb_d_ms, tb_g_ms, add_note, prog, drum, vol, oct_shift, max_ms)
        elif fmt == 3:
            _smaf_decode_mobile3(seq, base, tb_d_ms, tb_g_ms, add_note, prog, drum, vol, max_ms)
        else:
            _smaf_decode_mobile(seq, base, tb_d_ms, tb_g_ms, add_note, prog, drum, vol, max_ms)
    if not notes:
        return None, 0.0
    end_s = max(st + du for st, du, _, _, _ in notes)
    notes.sort(key=lambda x: x[0])
    return notes, end_s


def _smaf_decode_hps(seq, base, tb_d, tb_g, add_note, prog, drum, vol, oct_shift, max_ms):
    """HandyPhone Standard（format 0）事件流。"""
    i, end = 0, len(seq)
    cur = 0.0
    guard = 0
    run_vel = {}
    while i < end and guard < 1500000:
        guard += 1
        dur, i = _hps(seq, i, end)
        cur += dur * tb_d
        if cur > max_ms + 10000:
            break
        if i >= end:
            break
        e1 = seq[i]
        i += 1
        if e1 == 0xFF:
            if i >= end:
                break
            e2 = seq[i]
            i += 1
            if e2 == 0x00:
                continue
            if e2 == 0xF0:
                ln, i = _hps(seq, i, end)
                i = min(end, i + ln)
                continue
            if i >= end:
                break
            ln = seq[i]
            i += 1
            i = min(end, i + ln)
            continue
        if e1 == 0x00:
            if i >= end:
                break
            e2 = seq[i]
            i += 1
            if e2 == 0x00:
                if i >= end:
                    break
                e3 = seq[i]
                i += 1
                if e3 == 0x00:
                    break
                continue
            gch = (base + ((e2 >> 6) & 3)) % 48
            cls = (e2 >> 4) & 3
            data_b = e2 & 0x0F
            if cls == 3:
                if i >= end:
                    break
                v = seq[i]
                i += 1
                if data_b == 0x0:
                    prog[gch] = v & 0x7F
                elif data_b == 0x1:
                    drum[gch] = bool(v & 0x80)
                elif data_b == 0x2:
                    if 0x81 <= v <= 0x84:
                        oct_shift[gch] = -12 * (v - 0x80)
                    elif 0x01 <= v <= 0x04:
                        oct_shift[gch] = 12 * v
                elif data_b == 0x7 or data_b == 0xB:
                    vol[gch] = max(0.1, min(1.0, (v & 0x7F) / 100.0))
            elif cls == 0:
                v = 0 if data_b <= 1 else min(0x7F, data_b * 8 + 15)
                vol[gch] = max(0.1, min(1.0, v / 100.0))
            continue
        # 音符：cc oo nnnn
        gch = (base + ((e1 >> 6) & 3)) % 48
        octave = (e1 >> 4) & 3
        note = e1 & 0x0F
        gate, i = _hps(seq, i, end)
        if gate == 0:
            continue
        midi = note + octave * 12 + 36
        add_note(gch, cur, gate * tb_g, midi, 0.85)


def _smaf_decode_mobile(seq, base, tb_d, tb_g, add_note, prog, drum, vol, max_ms):
    """Mobile Standard（format 1 解压后 / format 2）事件流。"""
    i, end = 0, len(seq)
    cur = 0.0
    guard = 0
    run_vel = [0.5] * 16
    while i < end and guard < 1500000:
        guard += 1
        dur, i = _vlq5(seq, i, end)
        cur += dur * tb_d
        if cur > max_ms + 10000:
            break
        if i >= end:
            break
        s = seq[i]
        i += 1
        if s < 0x80:
            continue
        gch = (base + (s & 0x0F)) % 48
        hi = s & 0xF0
        if hi in (0x80, 0x90):
            if i >= end:
                break
            note = seq[i]
            i += 1
            if hi == 0x90:
                if i >= end:
                    break
                vel = seq[i]
                i += 1
                run_vel[s & 0x0F] = max(0.05, min(1.0, (vel & 0x7F) / 127.0))
            else:
                vel = int(run_vel[s & 0x0F] * 127)
            gate, i = _vlq5(seq, i, end)
            if gate == 0:
                continue
            add_note(gch, cur, gate * tb_g, note & 0x7F, vel / 127.0)
        elif hi == 0xA0:
            i = min(end, i + 2)
        elif hi == 0xB0:
            if i + 1 >= end:
                break
            cc = seq[i]
            val = seq[i + 1]
            i += 2
            if cc == 0x00:
                drum[gch] = bool(val & 0x80)
            elif cc == 0x20:
                drum[gch] = bool(val & 0x80)
            elif cc == 0x07 or cc == 0x0B:
                vol[gch] = max(0.1, min(1.0, (val & 0x7F) / 100.0))
        elif hi == 0xC0:
            if i >= end:
                break
            prog[gch] = seq[i] & 0x7F
            i += 1
        elif hi == 0xD0:
            i = min(end, i + 1)
        elif hi == 0xE0:
            i = min(end, i + 2)
        elif hi == 0xF0:
            if s == 0xF0:
                ln, i = _vlq5(seq, i, end)
                if i + ln > end:
                    break
                i += ln
            else:
                if i >= end:
                    break
                m = seq[i]
                i += 1
                if m == 0x2F:
                    break
                if m != 0x00:
                    if i >= end:
                        break
                    ln = seq[i]
                    i += 1
                    i = min(end, i + ln)


def _smaf_decode_mobile3(seq, base, tb_d, tb_g, add_note, prog, drum, vol, max_ms):
    """Mobile Standard 32 通道变体（format 3）：状态字节不带 bit7，时长用 HandyPhone 变长数。"""
    i, end = 0, len(seq)
    cur = 0.0
    guard = 0
    run_vel = [0.5] * 32
    while i < end and guard < 1500000:
        guard += 1
        dur, i = _hps(seq, i, end)
        cur += dur * tb_d
        if cur > max_ms + 10000:
            break
        if i >= end:
            break
        s = seq[i] | 0x80
        i += 1
        gch = (base + (s & 0x0F)) % 48
        hi = s & 0xF0
        if hi in (0x80, 0x90):
            if i >= end:
                break
            note = seq[i]
            i += 1
            if hi == 0x90:
                if i >= end:
                    break
                vel = seq[i]
                i += 1
                run_vel[s & 0x1F] = max(0.05, min(1.0, (vel & 0x7F) / 127.0))
            else:
                vel = int(run_vel[s & 0x1F] * 127)
            gate, i = _hps(seq, i, end)
            if gate == 0:
                continue
            add_note(gch, cur, gate * tb_g, note & 0x7F, vel / 127.0)
        elif hi == 0xA0:
            i = min(end, i + 2)
        elif hi == 0xB0:
            if i + 1 >= end:
                break
            cc = seq[i]
            val = seq[i + 1]
            i += 2
            if cc in (0x00, 0x20):
                drum[gch] = bool(val & 0x80)
            elif cc in (0x07, 0x0B):
                vol[gch] = max(0.1, min(1.0, (val & 0x7F) / 100.0))
        elif hi == 0xC0:
            if i >= end:
                break
            prog[gch] = seq[i] & 0x7F
            i += 1
        elif hi == 0xD0:
            i = min(end, i + 1)
        elif hi == 0xE0:
            i = min(end, i + 2)
        elif hi == 0xF0:
            if s == 0xF0:
                ln, i = _vlq5(seq, i, end)
                if i + ln > end:
                    break
                i += ln
            else:
                if i >= end:
                    break
                m = seq[i]
                i += 1
                if m == 0x2F:
                    break
                if m != 0x00:
                    if i >= end:
                        break
                    ln = seq[i]
                    i += 1
                    i = min(end, i + ln)


def synth_wav(data, ext):
    """按扩展名合成 WAV；ext 为不带点的小写扩展名。失败返回 None。"""
    ext = (ext or "").lower().lstrip(".")
    if not data or len(data) > 8_000_000:
        return None
    if ext in ("mid", "midi", "mxmf"):
        smf = locate_smf(data)
        if not smf:
            return None
        notes, dur = parse_smf(smf)
        if not notes:
            return None
        return render_wav(notes, dur)
    if ext == "imy":
        notes, dur = parse_imelody(data)
        if not notes:
            return None
        return render_wav(notes, dur)
    if ext in ("mmf", "mfm"):
        notes, dur = parse_smaf(data)
        if not notes:
            return None
        return render_wav(notes, dur)
    return None
