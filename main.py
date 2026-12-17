#!/usr/bin/env python3
"""Brewed to Perfection: a sleepy owl barista's first (crooked) latte art.

Pure-stdlib storybook illustration rendered with a tiny scanline rasteriser
at 2x supersampling, then box-downsampled and written as a PNG.
Output: /output/entry.png  (1024x1024, well under 1 MiB)
"""
import math
import os
import struct
import zlib

W = H = 1024
SS = 2                      # supersample factor for anti-aliasing
CW, CH = W * SS, H * SS
buf = bytearray(CW * CH * 3)


def C(hexs):
    return tuple(int(hexs[i:i + 2], 16) for i in (0, 2, 4))


# ---------------------------------------------------------------- palette
CREAM   = C("f7e8c9"); PEACH = C("f3cf9f"); WALL = C("f9ecd2")
WOOD    = C("9a5a34"); WOOD_D = C("77401f"); WOOD_L = C("b97747")
BROWN   = C("8a5a36"); BROWN_D = C("65401f"); BROWN_L = C("a97a4c")
FACE    = C("f6e3bd"); BELLY = C("f3ddb4")
TEAL    = C("2e7d74"); TEAL_D = C("1f5a53"); TEAL_L = C("46a396")
INK     = C("3a2415"); WHITE = C("fffaf0"); MILK = C("fffdf6")
COFFEE  = C("6b3a1e"); COFFEE_L = C("8a5228")
ORANGE  = C("f29a2e"); PINK = C("f2a0a0"); RED = C("d94f3d")
STEEL   = C("c9d2d8"); STEEL_D = C("8d9aa3"); GOLD = C("f6c453")
SAGE    = C("9db98a"); SKY = C("bfe3ee")


def px(x, y, col):
    if 0 <= x < CW and 0 <= y < CH:
        i = (y * CW + x) * 3
        buf[i:i + 3] = bytes(col)


def span(y, x0, x1, col):
    if y < 0 or y >= CH:
        return
    x0 = max(0, x0); x1 = min(CW - 1, x1)
    if x1 < x0:
        return
    i = (y * CW + x0) * 3
    buf[i:i + (x1 - x0 + 1) * 3] = bytes(col) * (x1 - x0 + 1)


def S(v):
    return int(round(v * SS))


def ellipse(cx, cy, rx, ry, col, rot=0.0):
    cx, cy, rx, ry = S(cx), S(cy), S(rx), S(ry)
    if rot:
        # rotated ellipse via inverse-mapped bounding box scan
        ext = int(math.hypot(rx, ry)) + 2
        ca, sa = math.cos(rot), math.sin(rot)
        for y in range(cy - ext, cy + ext + 1):
            x0 = x1 = None
            for x in range(cx - ext, cx + ext + 1):
                dx, dy = x - cx, y - cy
                u = (dx * ca + dy * sa) / rx
                v = (-dx * sa + dy * ca) / ry
                if u * u + v * v <= 1.0:
                    if x0 is None:
                        x0 = x
                    x1 = x
            if x0 is not None:
                span(y, x0, x1, col)
        return
    for y in range(cy - ry, cy + ry + 1):
        t = (y - cy) / ry
        if abs(t) > 1:
            continue
        dx = int(rx * math.sqrt(1 - t * t))
        span(y, cx - dx, cx + dx, col)


def polygon(pts, col):
    pts = [(S(x), S(y)) for x, y in pts]
    ys = [p[1] for p in pts]
    for y in range(max(0, min(ys)), min(CH - 1, max(ys)) + 1):
        nodes = []
        n = len(pts)
        for i in range(n):
            x0, y0 = pts[i]; x1, y1 = pts[(i + 1) % n]
            if (y0 <= y < y1) or (y1 <= y < y0):
                nodes.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            span(y, int(math.ceil(nodes[i])), int(math.floor(nodes[i + 1])), col)


def rect(x, y, w, h, col):
    for yy in range(S(y), S(y + h)):
        span(yy, S(x), S(x + w) - 1, col)


def rrect(x, y, w, h, r, col):
    rect(x + r, y, w - 2 * r, h, col)
    rect(x, y + r, w, h - 2 * r, col)
    for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                   (x + r, y + h - r), (x + w - r, y + h - r)):
        ellipse(cx, cy, r, r, col)


def disc(cx, cy, r, col):
    ellipse(cx, cy, r, r, col)


def line(x0, y0, x1, y1, wdt, col):
    steps = max(2, int(math.hypot(x1 - x0, y1 - y0) * SS))
    for i in range(steps + 1):
        t = i / steps
        disc(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, wdt / 2, col)


def curve(p0, p1, p2, p3, wdt, col):
    steps = 90
    prev = None
    for i in range(steps + 1):
        t = i / steps; u = 1 - t
        x = u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]
        if prev:
            line(prev[0], prev[1], x, y, wdt, col)
        prev = (x, y)


def arc(cx, cy, rx, ry, a0, a1, wdt, col):
    steps = 70; prev = None
    for i in range(steps + 1):
        a = math.radians(a0 + (a1 - a0) * i / steps)
        p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
        if prev:
            line(prev[0], prev[1], p[0], p[1], wdt, col)
        prev = p


def heart_pts(cx, cy, size, rot=0.0, squash_l=1.0, squash_r=1.0, wobble=0.0,
              yscale=1.0):
    """Parametric heart; squash_l/r make it hilariously lopsided,
    yscale flattens it onto the coffee surface (perspective)."""
    pts = []
    for i in range(140):
        t = 2 * math.pi * i / 140
        x = 16 * math.sin(t) ** 3
        y = (13 * math.cos(t) - 5 * math.cos(2 * t)
             - 2 * math.cos(3 * t) - math.cos(4 * t))
        x *= squash_l if x < 0 else squash_r
        y += wobble * math.sin(3 * t)
        x, y = x * size / 17.0, -y * size / 17.0 * yscale
        ca, sa = math.cos(rot), math.sin(rot)
        pts.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    return pts


# 5x7 pixel font (only the glyphs the picture needs)
FONT = {
    "M": "10001110111010110001100011000110001",
    "Y": "10001100010101000100001000010000100",
    "F": "11111100001000011110100001000010000",
    "I": "11111001000010000100001000010011111",
    "R": "11110100011000111110101001001010001",
    "S": "01111100001000001110000010000111110",
    "T": "11111001000010000100001000010000100",
    "L": "10000100001000010000100001000011111",
    "A": "01110100011000111111100011000110001",
    "E": "11111100001000011110100001000011111",
    "Z": "11111000010001000100010001000011111",
    "!": "00100001000010000100001000000000100",
    " ": "00000000000000000000000000000000000",
}


def text(x, y, s, scale, col):
    for ch in s.upper():
        g = FONT.get(ch, FONT[" "])
        for r in range(7):
            for c in range(5):
                if g[r * 5 + c] == "1":
                    rect(x + c * scale, y + r * scale, scale * 0.94,
                         scale * 0.94, col)
        x += 6 * scale


def zzz(x, y, scale, col):
    text(x, y, "Z", scale, col)


# ---------------------------------------------------------------- scene
def background():
    for y in range(H):                      # warm morning gradient
        t = y / H
        col = tuple(int(WALL[i] + (PEACH[i] - WALL[i]) * t) for i in range(3))
        for yy in range(y * SS, (y + 1) * SS):
            span(yy, 0, CW - 1, col)
    # arched window, top-left, with sunrise
    rrect(52, 60, 250, 330, 120, WOOD_D)
    rrect(68, 76, 218, 298, 104, SKY)
    disc(150, 300, 58, GOLD)                # low sun
    disc(150, 300, 44, C("ffd977"))
    for cx, cy, r in ((105, 150, 34), (150, 138, 42), (198, 152, 32)):
        disc(cx, cy, r, WHITE)              # sleepy cloud
    rect(170, 76, 12, 298, WOOD_D)
    rect(68, 218, 218, 12, WOOD_D)
    # shelf with cups, top-right
    rect(700, 196, 280, 16, WOOD)
    rect(700, 210, 280, 8, WOOD_D)
    for i, col in enumerate((RED, TEAL, GOLD)):
        x = 724 + i * 86
        rrect(x, 140, 56, 56, 10, col)
        arc(x + 62, 168, 16, 18, -80, 80, 9, col)
    # bunting
    curve((330, 46), (520, 120), (700, 110), (990, 40), 5, BROWN_D)
    cols = (RED, GOLD, TEAL_L, PINK, SAGE)
    for i in range(9):
        t = i / 8
        x = 345 + t * 620
        y = 58 + math.sin(t * math.pi) * 52 - t * 8
        polygon([(x, y), (x + 44, y + 4), (x + 22, y + 52)], cols[i % 5])
    # counter
    rect(0, 806, W, H - 806, WOOD)
    rect(0, 806, W, 20, WOOD_L)
    for y in (866, 928, 982):
        rect(0, y, W, 6, WOOD_D)
    for x in range(40, W, 150):
        line(x, 830, x - 26, 1010, 4, WOOD_D)


def mug_and_latte():
    cx, top = 752, 664
    # saucer + shadow
    ellipse(cx, 912, 238, 34, C("d9b98a"))
    ellipse(cx, 900, 232, 36, WHITE)
    ellipse(cx, 896, 180, 26, C("e8dcc4"))
    # handle behind body
    arc(cx + 196, 782, 62, 78, -95, 95, 34, RED)
    arc(cx + 196, 782, 62, 78, -95, 95, 20, C("e86a55"))
    # body: tapered ceramic mug
    polygon([(cx - 198, top), (cx + 198, top), (cx + 168, 892),
             (cx - 168, 892)], RED)
    polygon([(cx - 198, top), (cx - 120, top), (cx - 104, 892),
             (cx - 168, 892)], C("e86a55"))          # highlight side
    ellipse(cx, 892, 168, 20, C("b93a2a"))
    # little painted stars on the mug
    for sx, sy in ((cx - 110, 800), (cx + 96, 826), (cx + 20, 856)):
        polygon([(sx, sy - 18), (sx + 6, sy - 5), (sx + 19, sy - 4),
                 (sx + 9, sy + 5), (sx + 12, sy + 18), (sx, sy + 10),
                 (sx - 12, sy + 18), (sx - 9, sy + 5), (sx - 19, sy - 4),
                 (sx - 6, sy - 5)], GOLD)
    # coffee surface (seen from above enough to read the latte art)
    ellipse(cx, top, 198, 80, WHITE)
    ellipse(cx, top, 182, 70, COFFEE)
    ellipse(cx - 40, top - 10, 120, 44, COFFEE_L)
    # THE crooked heart: one huge lobe, one tiny lobe, tilted, wobbly,
    # flattened onto the coffee surface so it reads as latte art
    polygon(heart_pts(cx + 22, top + 4, 96, rot=math.radians(-11),
                      squash_l=1.28, squash_r=0.58, wobble=2.4, yscale=0.64),
            MILK)
    # a stray foam drip escaping to the right, plus two foam dots
    curve((cx + 84, top + 22), (cx + 128, top + 34),
          (cx + 140, top + 48), (cx + 160, top + 44), 11, MILK)
    disc(cx + 168, top + 42, 9, MILK)
    disc(cx - 142, top + 34, 9, MILK)
    disc(cx - 124, top - 38, 7, MILK)
    # steam curls
    for dx, ph in ((-90, 0), (30, 2), (120, 4)):
        pts = [(cx + dx + 16 * math.sin(ph + i / 9), top - 70 - i * 4.4)
               for i in range(34)]
        for a, b in zip(pts, pts[1:]):
            line(a[0], a[1], b[0], b[1], 9, C("cfdde2"))


def pitcher_and_milk():
    # milk stream first (behind pitcher lip, lands in the heart's dip)
    curve((676, 470), (706, 552), (732, 606), (766, 640), 15, MILK)
    curve((676, 470), (706, 552), (732, 606), (766, 640), 7, WHITE)
    disc(768, 644, 13, MILK)
    # tilted steel pitcher held high
    polygon([(596, 356), (700, 404), (664, 512), (566, 486)], STEEL)
    polygon([(596, 356), (636, 374), (606, 500), (566, 486)], C("e2eaef"))
    ellipse(648, 380, 56, 20, STEEL_D, rot=math.radians(24))
    ellipse(648, 378, 46, 15, MILK, rot=math.radians(24))
    polygon([(688, 396), (716, 452), (676, 470)], STEEL_D)   # spout
    arc(566, 420, 34, 44, 100, 285, 15, STEEL_D)              # handle


def owl():
    cx = 392
    # tail feathers peeking out
    for dx, ang in ((-120, -30), (-60, -12), (0, 4), (60, 18)):
        ellipse(cx + dx, 806, 34, 74, BROWN_D, rot=math.radians(ang))
    # feet on the counter
    for dx in (-96, 96):
        for t in (-26, 0, 26):
            ellipse(cx + dx + t, 836, 17, 12, ORANGE)
    # body
    ellipse(cx, 540, 238, 292, BROWN)
    ellipse(cx - 70, 470, 150, 210, BROWN_L)       # soft light side
    # ruffled feather scallops on the body edges
    for i in range(14):
        a = math.radians(120 + i * 22)
        ex, ey = cx + 226 * math.cos(a), 540 + 280 * math.sin(a)
        if ey > 330:
            disc(ex, ey, 30, BROWN)
    # belly
    ellipse(cx, 640, 158, 188, BELLY)
    for row in range(4):                            # belly scallops
        for i in range(4 - (row % 2)):
            sx = cx - 84 + i * 56 + (row % 2) * 28
            arc(sx, 560 + row * 52, 26, 18, 15, 165, 6, C("dfc493"))
    # droopy left wing (half asleep)
    ellipse(cx - 218, 640, 62, 158, BROWN_D, rot=math.radians(14))
    ellipse(cx - 228, 660, 40, 120, BROWN, rot=math.radians(14))
    for i in range(3):
        line(cx - 252 + i * 22, 742, cx - 238 + i * 22, 792, 8, BROWN_D)
    # apron: bib + skirt + straps + pocket
    polygon([(cx - 128, 560), (cx + 128, 560), (cx + 152, 800),
             (cx - 152, 800)], TEAL)
    polygon([(cx - 128, 560), (cx - 60, 560), (cx - 74, 800),
             (cx - 152, 800)], TEAL_L)
    rrect(cx - 96, 452, 192, 128, 26, TEAL)
    line(cx - 84, 452, cx - 128, 384, 20, TEAL_D)   # neck straps
    line(cx + 84, 452, cx + 128, 384, 20, TEAL_D)
    rect(cx - 152, 700, 304, 18, TEAL_D)            # waist tie
    polygon([(cx + 152, 700), (cx + 208, 736), (cx + 158, 762)], TEAL_D)  # bow
    polygon([(cx + 152, 724), (cx + 214, 700), (cx + 196, 664)], TEAL_D)
    rrect(cx - 74, 724, 148, 66, 14, TEAL_D)        # pocket
    rrect(cx - 74, 724, 148, 20, 10, TEAL_L)
    polygon(heart_pts(cx, 762, 26), PINK)           # heart patch
    line(cx + 52, 724, cx + 66, 676, 9, STEEL_D)   # spoon in pocket
    ellipse(cx + 68, 664, 13, 18, STEEL, rot=math.radians(16))
    # right wing reaching up to the pitcher
    ellipse(cx + 212, 500, 58, 150, BROWN_D, rot=math.radians(-38))
    ellipse(cx + 222, 492, 38, 116, BROWN, rot=math.radians(-38))
    for i in range(3):                              # wingtip feathers on handle
        line(578 + i * 16, 452, 560 + i * 16, 500, 13, BROWN_D)
    # ---- head / face
    # ear tufts, ruffled zigzags
    polygon([(cx - 196, 330), (cx - 238, 196), (cx - 176, 252),
             (cx - 196, 168), (cx - 118, 246), (cx - 96, 300)], BROWN_D)
    polygon([(cx + 196, 330), (cx + 240, 210), (cx + 178, 258),
             (cx + 198, 176), (cx + 120, 250), (cx + 96, 300)], BROWN_D)
    # stray ruffled feathers on top
    for dx, dy, ang in ((-40, 196, -24), (6, 182, 6), (52, 198, 30)):
        ellipse(cx + dx, dy, 15, 44, BROWN, rot=math.radians(ang))
    # heart-shaped face disc
    ellipse(cx - 92, 356, 112, 122, FACE)
    ellipse(cx + 92, 356, 112, 122, FACE)
    ellipse(cx, 430, 130, 104, FACE)
    # blush
    ellipse(cx - 158, 452, 36, 20, PINK)
    ellipse(cx + 158, 452, 36, 20, PINK)
    # LEFT eye: half-shut, heavy curved lid, lashes — the sleepy one
    ellipse(cx - 92, 362, 52, 56, WHITE)
    disc(cx - 76, 384, 25, INK)                     # pupil peeking low-right
    disc(cx - 84, 374, 8, WHITE)
    lid = [(cx - 92 + 54 * math.cos(math.radians(a)),
            362 + 58 * math.sin(math.radians(a)))
           for a in range(180, 361, 10)]            # top of the eye
    lid += [(cx - 92 + 52 * math.cos(math.radians(a)),
             366 + 20 * math.sin(math.radians(a)))
            for a in range(0, 181, 10)]             # sagging lower edge
    polygon(lid, BROWN_L)
    arc(cx - 92, 366, 52, 20, 5, 175, 9, BROWN_D)   # lid line
    for dx in (-40, -14, 14, 40):                   # lashes under the lid
        ly = 366 + 20 * math.sqrt(max(0.0, 1 - (dx / 52) ** 2))
        line(cx - 92 + dx, ly, cx - 92 + dx * 1.22, ly + 18, 8, INK)
    arc(cx - 92, 300, 58, 30, 200, 335, 13, BROWN_D)      # sleepy brow
    # RIGHT eye: wide open, staring down at the mug in concentration
    ellipse(cx + 92, 362, 52, 58, WHITE)
    disc(cx + 112, 384, 27, INK)
    disc(cx + 103, 373, 10, WHITE)
    disc(cx + 122, 396, 5, WHITE)
    arc(cx + 92, 356, 56, 60, 180, 360, 9, BROWN_D)
    arc(cx + 92, 292, 56, 28, 205, 330, 13, BROWN_D)      # raised brow
    # tiny beak, slightly open in an earnest "ooh"
    polygon([(cx - 30, 428), (cx + 30, 428), (cx, 472)], ORANGE)
    ellipse(cx, 452, 13, 10, C("8a4a12"))
    ellipse(cx, 457, 8, 5, PINK)
    # Zzz drifting up, white halo so they read over the window
    for zx, zy, zs, zc in ((cx - 252, 236, 6, TEAL_D), (cx - 300, 168, 8.5, TEAL),
                           (cx - 362, 84, 12, TEAL_L)):
        for ox, oy in ((-3, 0), (3, 0), (0, -3), (0, 3)):
            zzz(zx + ox, zy + oy, zs, WHITE)
        zzz(zx, zy, zs, zc)
    # one earnest sweat drop of concentration by the wide eye
    polygon([(cx + 196, 300), (cx + 216, 340), (cx + 176, 340)], SKY)
    disc(cx + 196, 340, 20, SKY)
    disc(cx + 188, 334, 6, WHITE)


def foreground():
    # chalk sign bottom-left
    rrect(36, 842, 300, 140, 16, WOOD_D)
    rrect(50, 856, 272, 112, 12, C("33523f"))
    text(78, 880, "MY FIRST", 6.4, WHITE)
    text(96, 934, "LATTE!", 6.4, GOLD)
    # scattered coffee beans
    for bx, by, ang in ((420, 930, 20), (486, 964, -30), (368, 978, 50),
                        (948, 962, 12)):
        ellipse(bx, by, 22, 15, COFFEE, rot=math.radians(ang))
        a = math.radians(ang)
        line(bx - 18 * math.cos(a), by - 18 * math.sin(a),
             bx + 18 * math.cos(a), by + 18 * math.sin(a), 5, COFFEE_L)


def render():
    background()
    mug_and_latte()
    owl()
    pitcher_and_milk()
    foreground()
    # box downsample SSxSS -> final
    out = bytearray(W * H * 3)
    for y in range(H):
        for x in range(W):
            r = g = b = 0
            for dy in range(SS):
                base = ((y * SS + dy) * CW + x * SS) * 3
                for dx in range(SS):
                    i = base + dx * 3
                    r += buf[i]; g += buf[i + 1]; b += buf[i + 2]
            j = (y * W + x) * 3
            n = SS * SS
            out[j], out[j + 1], out[j + 2] = r // n, g // n, b // n
    return out


def write_png(path, pixels):
    raw = bytearray()
    for y in range(H):
        raw.append(0)
        raw += pixels[y * W * 3:(y + 1) * W * 3]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


if __name__ == "__main__":
    out_path = os.environ.get("ENTRY_OUT", "/output/entry.png")
    size = write_png(out_path, render())
    print(f"wrote {out_path}: {W}x{H} PNG, {size} bytes")
