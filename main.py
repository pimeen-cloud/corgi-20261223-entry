#!/usr/bin/env python3
"""Draws one original picture: a corgi astronaut slurping ramen in zero gravity.

Pure standard library. The scene is rasterised from scratch (scanline
ellipses, polygons and thick strokes) at twice the final resolution and
box-downsampled, which gives clean anti-aliased edges without any image
library or external asset. Output: entry.png (1024x1024) in
$MAKEFUN_OUTPUT_DIR (default /output).
"""

import math
import os
import struct
import zlib

SIZE = 1024
SS = 2  # supersampling factor

# Palette
INK = (38, 32, 58)          # outlines
WALL_TOP = (31, 47, 92)
WALL_BOT = (13, 22, 52)
PANEL = (44, 63, 116)
RIVET = (90, 112, 160)
SPACE = (7, 16, 44)
EARTH = (52, 130, 220)
EARTH_DK = (34, 96, 186)
LAND = (74, 190, 110)
LAND_DK = (52, 158, 92)
CLOUD = (240, 248, 255)
ATMOS = (140, 220, 255)
METAL = (154, 172, 198)
METAL_DK = (104, 122, 154)
METAL_LT = (205, 218, 236)
ORANGE = (242, 158, 62)
ORANGE_DK = (214, 120, 40)
CREAM = (255, 243, 224)
PINK = (255, 158, 170)
PINK_DK = (240, 110, 130)
SUIT = (248, 249, 252)
SUIT_SH = (203, 213, 230)
RED = (224, 58, 62)
RED_DK = (178, 38, 48)
YELLOW = (255, 205, 66)
NOODLE = (255, 222, 130)
NOODLE_DK = (238, 186, 84)
BROTH = (245, 166, 66)
BROWN = (146, 94, 52)
TEAL = (46, 196, 182)
GREEN = (84, 200, 96)


def lerp(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    """RGB raster with row-span primitives; coordinates are logical pixels."""

    def __init__(self, size, ss):
        self.size = size
        self.ss = ss
        self.w = size * ss
        self.h = size * ss
        self.buf = bytearray(self.w * self.h * 3)

    def _span(self, y, x0, x1, color):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        start = (y * self.w + x0) * 3
        self.buf[start:start + (x1 - x0 + 1) * 3] = bytes(color) * (x1 - x0 + 1)

    def _clip_span(self, y, x0, x1, clip):
        """Intersect [x0, x1] (device px) with a circular clip on row y."""
        if clip is None:
            return x0, x1
        cx, cy, r = clip
        dy = y - cy
        if abs(dy) > r:
            return 1, 0
        half = math.sqrt(r * r - dy * dy)
        return max(x0, round(cx - half)), min(x1, round(cx + half))

    def _dev_clip(self, clip):
        if clip is None:
            return None
        cx, cy, r = clip
        return cx * self.ss, cy * self.ss, r * self.ss

    def gradient(self, top, bottom):
        for y in range(self.h):
            color = lerp(top, bottom, y / max(1, self.h - 1))
            self._span(y, 0, self.w - 1, color)

    def ellipse(self, cx, cy, rx, ry, color, clip=None):
        clip = self._dev_clip(clip)
        cx, cy, rx, ry = cx * self.ss, cy * self.ss, rx * self.ss, ry * self.ss
        y0, y1 = math.ceil(cy - ry), math.floor(cy + ry)
        for y in range(y0, y1 + 1):
            t = (y - cy) / ry
            half = rx * math.sqrt(max(0.0, 1.0 - t * t))
            x0, x1 = self._clip_span(y, round(cx - half), round(cx + half), clip)
            self._span(y, x0, x1, color)

    def rot_ellipse(self, cx, cy, rx, ry, deg, color, clip=None):
        clip = self._dev_clip(clip)
        cx, cy, rx, ry = cx * self.ss, cy * self.ss, rx * self.ss, ry * self.ss
        a = math.radians(deg)
        ca, sa = math.cos(a), math.sin(a)
        reach = math.hypot(rx, ry)
        # (u/rx)^2 + (v/ry)^2 <= 1 with u = ca*dx + sa*dy, v = -sa*dx + ca*dy
        A = (ca / rx) ** 2 + (sa / ry) ** 2
        for y in range(math.ceil(cy - reach), math.floor(cy + reach) + 1):
            dy = y - cy
            B = 2.0 * dy * (ca * sa / rx ** 2 - sa * ca / ry ** 2)
            C = (sa * dy / rx) ** 2 + (ca * dy / ry) ** 2 - 1.0
            disc = B * B - 4.0 * A * C
            if disc < 0:
                continue
            root = math.sqrt(disc)
            x0 = round(cx + (-B - root) / (2.0 * A))
            x1 = round(cx + (-B + root) / (2.0 * A))
            x0, x1 = self._clip_span(y, x0, x1, clip)
            self._span(y, x0, x1, color)

    def polygon(self, points, color, clip=None):
        clip = self._dev_clip(clip)
        pts = [(x * self.ss, y * self.ss) for x, y in points]
        ys = [p[1] for p in pts]
        for y in range(math.ceil(min(ys)), math.floor(max(ys)) + 1):
            hits = []
            for i in range(len(pts)):
                x_a, y_a = pts[i]
                x_b, y_b = pts[(i + 1) % len(pts)]
                if (y_a <= y < y_b) or (y_b <= y < y_a):
                    hits.append(x_a + (y - y_a) * (x_b - x_a) / (y_b - y_a))
            hits.sort()
            for i in range(0, len(hits) - 1, 2):
                x0, x1 = self._clip_span(y, round(hits[i]), round(hits[i + 1]), clip)
                self._span(y, x0, x1, color)

    def capsule(self, p, q, r, color, clip=None):
        dist = math.hypot(q[0] - p[0], q[1] - p[1])
        steps = max(1, int(dist / max(1.5, r * 0.45)))
        for i in range(steps + 1):
            t = i / steps
            self.ellipse(p[0] + (q[0] - p[0]) * t,
                         p[1] + (q[1] - p[1]) * t, r, r, color, clip)

    def polyline(self, points, r, color, clip=None):
        for i in range(len(points) - 1):
            self.capsule(points[i], points[i + 1], r, color, clip)

    def outlined_polyline(self, points, r, color, outline=INK, extra=3.2, clip=None):
        self.polyline(points, r + extra, outline, clip)
        self.polyline(points, r, color, clip)

    def alpha_ellipse(self, cx, cy, rx, ry, color, alpha):
        cx, cy, rx, ry = cx * self.ss, cy * self.ss, rx * self.ss, ry * self.ss
        buf, w = self.buf, self.w
        keep = 1.0 - alpha
        for y in range(max(0, math.ceil(cy - ry)), min(self.h - 1, math.floor(cy + ry)) + 1):
            t = (y - cy) / ry
            half = rx * math.sqrt(max(0.0, 1.0 - t * t))
            x0 = max(0, round(cx - half))
            x1 = min(w - 1, round(cx + half))
            base = (y * w + x0) * 3
            for x in range(x0, x1 + 1):
                i = base + (x - x0) * 3
                buf[i] = round(buf[i] * keep + color[0] * alpha)
                buf[i + 1] = round(buf[i + 1] * keep + color[1] * alpha)
                buf[i + 2] = round(buf[i + 2] * keep + color[2] * alpha)

    def downsample(self):
        """Box-average SSxSS blocks into final-size RGB bytes."""
        ss, w, buf = self.ss, self.w, self.buf
        out = bytearray(self.size * self.size * 3)
        area = ss * ss
        for y in range(self.size):
            for x in range(self.size):
                r = g = b = 0
                for dy in range(ss):
                    base = ((y * ss + dy) * w + x * ss) * 3
                    for dx in range(ss):
                        i = base + dx * 3
                        r += buf[i]
                        g += buf[i + 1]
                        b += buf[i + 2]
                o = (y * self.size + x) * 3
                out[o] = r // area
                out[o + 1] = g // area
                out[o + 2] = b // area
        return bytes(out)


def bezier(p0, p1, p2, p3, n=42):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1.0 - t
        pts.append((
            u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
            u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1],
        ))
    return pts


def arc(cx, cy, r, a0, a1, n=64, ry=None):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + (ry if ry is not None else r) * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)]


def wave(p, q, amp, waves, n=64):
    """Wavy strand from p to q, bulging perpendicular to the direction."""
    dx, dy = q[0] - p[0], q[1] - p[1]
    length = max(1.0, math.hypot(dx, dy))
    nx, ny = -dy / length, dx / length
    pts = []
    for i in range(n + 1):
        t = i / n
        off = amp * math.sin(t * waves * 2 * math.pi) * math.sin(t * math.pi)
        pts.append((p[0] + dx * t + nx * off, p[1] + dy * t + ny * off))
    return pts


def rounded_rect(x, y, w, h, r):
    pts = []
    for cx, cy, a0 in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0),
                       (x + r, y + h - r, 90), (x + r, y + r, 180)):
        pts += arc(cx, cy, r, a0, a0 + 90, 10)
    return pts


def write_png(path, size, rgb):
    raw = bytearray()
    stride = size * 3
    for y in range(size):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)


def draw_cabin(c):
    c.gradient(WALL_TOP, WALL_BOT)
    # Wall panels and rivets.
    for x in (128, 384, 896):
        c.polygon([(x, 0), (x + 5, 0), (x + 5, SIZE), (x, SIZE)], PANEL)
    c.polygon([(0, 872), (SIZE, 872), (SIZE, 877), (0, 877)], PANEL)
    for x in range(48, SIZE, 128):
        for y in (40, 984):
            c.ellipse(x, y, 6, 6, RIVET)
            c.ellipse(x - 2, y - 2, 2, 2, METAL_LT)
    # Warm glow behind the dog so the hero pops off the wall.
    for i in range(26, 0, -1):
        t = i / 26
        c.ellipse(420, 520, 120 + 330 * t, 110 + 320 * t,
                  lerp((62, 72, 114), WALL_BOT, t * 0.96))
    # A pipe running along the top of the cabin.
    c.capsule((-10, 46), (1034, 46), 17, METAL_DK)
    c.capsule((-10, 40), (1034, 40), 10, METAL)
    for x in (210, 520, 830):
        c.polygon(rounded_rect(x, 22, 26, 48, 8), METAL_DK)
        c.polygon(rounded_rect(x + 4, 26, 7, 40, 3), METAL_LT)


def draw_window(c):
    cx, cy, r_out, r_in = 718, 348, 292, 248
    clip = (cx, cy, r_in)
    # Rim with a drop shadow on the wall.
    c.ellipse(cx + 10, cy + 14, r_out, r_out, (8, 14, 36))
    c.ellipse(cx, cy, r_out, r_out, METAL_DK)
    c.ellipse(cx, cy, r_out - 16, r_out - 16, METAL)
    c.ellipse(cx, cy, r_in + 8, r_in + 8, METAL_DK)
    # Space inside.
    c.ellipse(cx, cy, r_in, r_in, SPACE)
    for i in range(18, 0, -1):
        t = i / 18
        c.ellipse(cx, cy - 60, r_in * t, r_in * t, lerp((26, 44, 96), SPACE, t), clip)
    stars = [(560, 180, 4), (640, 130, 3), (760, 150, 5), (860, 210, 3),
             (905, 320, 4), (600, 300, 3), (820, 120, 3), (690, 220, 3),
             (545, 400, 3), (920, 430, 3), (655, 330, 2), (790, 260, 2)]
    for x, y, r in stars:
        c.ellipse(x, y, r, r, CLOUD, clip)
        c.capsule((x - r * 2.6, y), (x + r * 2.6, y), 1.4, (180, 205, 240), clip)
        c.capsule((x, y - r * 2.6), (x, y + r * 2.6), 1.4, (180, 205, 240), clip)
    # A little moon.
    c.ellipse(872, 168, 30, 30, (232, 236, 244), clip)
    c.ellipse(862, 158, 7, 7, (196, 204, 218), clip)
    c.ellipse(884, 182, 5, 5, (196, 204, 218), clip)
    # Earth rising across the bottom of the window.
    ex, ey, er = 718, 688, 372
    c.ellipse(ex, ey, er, er, EARTH, clip)
    c.ellipse(ex - 90, ey - 60, er * 0.82, er * 0.82, lerp(EARTH, CLOUD, 0.16), clip)
    land = [(560, 428, 86, 40, -18), (645, 402, 60, 30, 12), (795, 414, 96, 44, 8),
            (885, 462, 64, 34, -24), (705, 482, 74, 36, 20), (595, 508, 52, 26, 0)]
    for x, y, rx, ry, deg in land:
        c.rot_ellipse(x, y, rx, ry, deg, LAND, clip)
        c.rot_ellipse(x - rx * 0.25, y - ry * 0.3, rx * 0.55, ry * 0.55, deg, LAND_DK, clip)
    clouds = [(605, 398, 62, 15), (750, 384, 78, 17), (872, 420, 56, 14),
              (670, 456, 84, 16), (820, 496, 72, 15), (570, 478, 48, 12)]
    for x, y, rx, ry in clouds:
        c.ellipse(x, y, rx, ry, CLOUD, clip)
        c.ellipse(x - rx * 0.4, y - ry * 0.7, rx * 0.45, ry * 0.9, CLOUD, clip)
    # Atmosphere glow along Earth's limb.
    c.polyline(arc(ex, ey, er - 4, 205, 335, 72), 7, ATMOS, clip)
    c.polyline(arc(ex, ey, er - 13, 212, 328, 72), 4, (205, 240, 255), clip)
    # Bolts around the rim and a glass sheen.
    for i in range(12):
        a = math.radians(i * 30 + 15)
        x, y = cx + (r_out - 24) * math.cos(a), cy + (r_out - 24) * math.sin(a)
        c.ellipse(x, y, 9, 9, METAL_DK)
        c.ellipse(x - 3, y - 3, 3.5, 3.5, METAL_LT)
    c.polyline(arc(cx, cy, r_in - 26, 128, 196, 40), 13, (196, 226, 252), clip)
    c.polyline(arc(cx, cy, r_in - 52, 140, 182, 32), 7, (220, 240, 255), clip)


def outlined_ellipse(c, cx, cy, rx, ry, color, deg=0, extra=6):
    if deg:
        c.rot_ellipse(cx, cy, rx + extra, ry + extra, deg, INK)
        c.rot_ellipse(cx, cy, rx, ry, deg, color)
    else:
        c.ellipse(cx, cy, rx + extra, ry + extra, INK)
        c.ellipse(cx, cy, rx, ry, color)


def outlined_polygon(c, points, color, grow=1.045):
    cx = sum(p[0] for p in points) / len(points)
    cy = sum(p[1] for p in points) / len(points)
    big = [(cx + (x - cx) * grow, cy + (y - cy) * grow) for x, y in points]
    c.polygon(big, INK)
    c.polygon(points, color)


def limb(c, p, q, r, color=SUIT):
    c.capsule(p, q, r + 6, INK)
    c.capsule(p, q, r, color)
    # soft shading along the underside
    c.capsule((p[0], p[1] + r * 0.55), (q[0], q[1] + r * 0.55), r * 0.42, SUIT_SH)


def paw(c, x, y, r):
    outlined_ellipse(c, x, y, r, r * 0.92, ORANGE)
    c.ellipse(x, y + r * 0.34, r * 0.52, r * 0.4, CREAM)
    for dx in (-0.42, 0.0, 0.42):
        c.capsule((x + dx * r, y - r * 0.72), (x + dx * r, y - r * 0.34), 3.4, INK)


def draw_corgi(c):
    # Backpack with two tanks, peeking out behind the suit.
    outlined_polygon(c, rounded_rect(172, 548, 128, 244, 34), METAL)
    for x in (208, 258):
        c.capsule((x, 580), (x, 748), 25, METAL_DK)
        c.capsule((x - 6, 588), (x - 6, 740), 11, METAL_LT)
    c.ellipse(236, 566, 17, 17, RED)
    c.ellipse(236, 566, 8, 8, YELLOW)
    # Air hose looping from the pack up to the helmet.
    hose = bezier((228, 560), (112, 478), (100, 368), (168, 318), 40)
    c.outlined_polyline(hose, 15, METAL, extra=5)
    for i in range(4, len(hose), 7):
        c.ellipse(hose[i][0], hose[i][1], 16, 16, METAL_DK)
        c.ellipse(hose[i][0], hose[i][1], 12, 12, METAL)

    # Stubby tail nub.
    outlined_ellipse(c, 272, 772, 46, 40, CREAM, deg=-24)

    # Kicking legs with chunky boots.
    limb(c, (345, 812), (262, 892), 43)
    limb(c, (498, 822), (572, 898), 43)
    for x, y, deg in ((238, 916, -18), (596, 920, 16)):
        outlined_ellipse(c, x, y, 56, 36, METAL_DK, deg=deg)
        c.rot_ellipse(x, y + 16, 56, 17, deg, RED_DK)
        c.rot_ellipse(x - 14, y - 13, 26, 12, deg, METAL_LT)
    c.capsule((300, 848), (282, 878), 9, RED)
    c.capsule((538, 856), (554, 886), 9, RED)

    # Left arm flailing happily.
    limb(c, (305, 648), (188, 560), 41)
    c.capsule((238, 596), (218, 574), 10, RED)
    paw(c, 168, 544, 41)

    # Round little suit body.
    outlined_ellipse(c, 418, 702, 150, 160, SUIT, deg=10, extra=7)
    c.rot_ellipse(452, 742, 118, 122, 10, SUIT_SH)
    c.rot_ellipse(404, 690, 122, 136, 10, SUIT)
    c.polyline(bezier((418, 588), (430, 680), (438, 770), (452, 848), 30), 4, METAL_DK)
    # Chest control pack.
    outlined_polygon(c, rounded_rect(352, 632, 152, 112, 20), SUIT_SH, grow=1.03)
    c.polygon(rounded_rect(368, 648, 66, 44, 9), TEAL)
    c.polyline([(376, 678), (392, 662), (404, 674), (426, 656)], 4, CLOUD)
    for i, col in enumerate((RED, YELLOW, GREEN)):
        c.ellipse(458 + (i % 2) * 30, 660 + (i // 2) * 32, 11, 11, col)
        c.ellipse(454 + (i % 2) * 30, 656 + (i // 2) * 32, 4, 4, CLOUD)
    c.ellipse(473, 716, 17, 17, CLOUD)
    c.capsule((473, 716), (484, 704), 4, RED_DK)
    # Mission patch: a tiny bone.
    c.ellipse(312, 700, 29, 29, RED)
    c.polyline(arc(312, 700, 29, 0, 360, 40), 4, CLOUD)
    c.capsule((298, 710), (326, 690), 7, CLOUD)
    for x, y in ((294, 704), (302, 716), (322, 684), (330, 696)):
        c.ellipse(x, y, 8, 8, CLOUD)

    # Right arm reaching up with the chopsticks (paw drawn later, over them).
    limb(c, (528, 648), (688, 492), 41)
    c.capsule((616, 562), (640, 538), 10, RED)

    # ---- Head inside the helmet ----
    # Big upright corgi ears.
    outlined_polygon(c, [(262, 360), (252, 240), (276, 228), (374, 272), (378, 348)], ORANGE)
    outlined_polygon(c, [(392, 272), (490, 226), (514, 240), (504, 362), (416, 350)], ORANGE)
    c.polygon([(284, 334), (276, 256), (348, 290)], PINK)
    c.polygon([(420, 290), (490, 254), (486, 338)], PINK)
    c.polygon([(284, 334), (276, 256), (306, 302)], PINK_DK)
    c.polygon([(420, 290), (490, 254), (460, 308)], PINK_DK)
    # Face.
    outlined_ellipse(c, 382, 398, 150, 134, ORANGE, extra=7)
    c.ellipse(382, 452, 128, 92, ORANGE_DK)
    c.ellipse(382, 440, 132, 96, ORANGE)
    # White blaze and muzzle.
    c.rot_ellipse(382, 338, 42, 86, 0, CREAM)
    c.ellipse(382, 468, 96, 70, CREAM)
    c.ellipse(310, 452, 52, 46, CREAM)
    c.ellipse(454, 452, 52, 46, CREAM)
    # Rosy cheeks.
    c.ellipse(278, 448, 31, 20, (255, 178, 168))
    c.ellipse(486, 448, 31, 20, (255, 178, 168))
    # Eyes, glancing right at the noodles.
    for x in (326, 438):
        c.ellipse(x, 388, 23, 29, INK)
        c.ellipse(x + 8, 378, 8, 10, CLOUD)
        c.ellipse(x - 6, 398, 4, 5, (150, 170, 210))
    c.polyline(arc(326, 344, 30, 205, 320, 20, ry=16), 7, ORANGE_DK)
    c.polyline(arc(438, 344, 30, 220, 335, 20, ry=16), 7, ORANGE_DK)
    # Nose and open, slurping mouth with tongue out.
    c.ellipse(382, 440, 31, 22, INK)
    c.ellipse(371, 432, 11, 7, (120, 118, 150))
    c.capsule((382, 460), (382, 474), 4, INK)
    outlined_ellipse(c, 412, 502, 42, 31, (124, 42, 56), deg=8, extra=4)
    c.rot_ellipse(420, 524, 27, 19, 14, PINK)
    c.capsule((408, 512), (428, 532), 3.4, PINK_DK)
    c.polygon([(382, 480), (404, 478), (400, 496), (386, 496)], CLOUD)
    # Fur tuft.
    c.polygon([(362, 274), (378, 250), (390, 270), (402, 252), (408, 274)], ORANGE)

    # ---- Helmet bubble over the head ----
    c.alpha_ellipse(382, 398, 206, 206, (190, 226, 255), 0.10)
    c.polyline(arc(382, 398, 206, 0, 360, 96), 22, INK)
    c.polyline(arc(382, 398, 206, 0, 360, 96), 15, METAL)
    c.polyline(arc(382, 398, 196, 118, 205, 44), 9, (224, 242, 255))
    c.polyline(arc(382, 398, 172, 132, 188, 36), 12, (240, 250, 255))
    # Side lamps on the ring.
    for x in (178, 586):
        outlined_ellipse(c, x, 398, 21, 21, METAL_DK, extra=4)
        c.ellipse(x, 398, 11, 11, YELLOW)
        c.ellipse(x - 4, 394, 4, 4, CLOUD)
    # Neck ring where bubble meets suit.
    outlined_ellipse(c, 382, 604, 92, 27, METAL, extra=6)
    c.ellipse(382, 598, 74, 16, METAL_LT)
    c.ellipse(382, 608, 56, 11, METAL_DK)


def droplet(c, x, y, r, color=BROTH):
    c.ellipse(x, y, r, r * 1.12, color)
    c.ellipse(x - r * 0.34, y - r * 0.4, r * 0.32, r * 0.32, CLOUD)


def draw_ramen(c):
    # The cup floats free in zero gravity, just below the chopsticks.
    cup = [(596, 592), (742, 592), (722, 706), (700, 726), (638, 726), (616, 706)]
    outlined_polygon(c, cup, RED, grow=1.025)
    c.polygon([(612, 640), (728, 640), (720, 690), (620, 690)], CREAM)
    c.ellipse(670, 665, 27, 23, RED)
    for i in range(3):
        c.polyline(wave((652, 656 + i * 9), (688, 656 + i * 9), 3.4, 2, 24), 3.2, CREAM)
    c.ellipse(670, 592, 79, 25, RED_DK)
    c.ellipse(670, 588, 79, 25, CREAM)
    c.ellipse(670, 589, 66, 19, BROTH)
    for x, y, rx in ((632, 586, 26), (672, 580, 30), (708, 587, 24)):
        c.ellipse(x, y, rx, 13, NOODLE)
        c.polyline(wave((x - rx + 6, y), (x + rx - 6, y), 4, 2.4, 30), 3.6, NOODLE_DK)
    droplet(c, 586, 668, 11)
    droplet(c, 762, 640, 9)
    droplet(c, 740, 742, 12)
    droplet(c, 612, 756, 8)

    # Noodle strands escaping upward from the cup to the chopstick tips.
    tips = (616, 402)
    for dx, amp, waves in ((-34, 17, 2.2), (-12, 13, 2.8), (12, 15, 2.4), (34, 11, 3.0)):
        strand = wave((670 + dx, 584), (tips[0] + dx * 0.35, tips[1] + 26), amp, waves)
        c.outlined_polyline(strand, 6.5, NOODLE, outline=NOODLE_DK, extra=2.6)
    # The lifted bundle pinched in the sticks.
    outlined_ellipse(c, tips[0], tips[1], 40, 30, NOODLE, deg=-18, extra=4)
    for i in range(4):
        c.polyline(wave((tips[0] - 30, tips[1] - 14 + i * 10),
                        (tips[0] + 30, tips[1] - 18 + i * 10), 5, 2.2, 30), 4, NOODLE_DK)
    for dx in (-24, -6, 14, 30):
        c.outlined_polyline(wave((tips[0] + dx, tips[1] + 22),
                                 (tips[0] + dx * 1.25, tips[1] + 74), 7, 1.6, 36),
                            5.5, NOODLE, outline=NOODLE_DK, extra=2.4)

    # One heroic strand loops through the air straight into the mouth.
    mouth = (446, 494)
    loop_c = (540, 388)
    seg1 = bezier((tips[0] - 26, tips[1] - 12), (578, 330), (562, 348), (loop_c[0] + 5, loop_c[1] - 26), 36)
    loop = arc(loop_c[0], loop_c[1], 26, -80, 262, 52)
    seg2 = bezier((loop_c[0] - 20, loop_c[1] + 17), (492, 448), (466, 472), mouth, 36)
    for seg in (seg1, loop, seg2):
        c.outlined_polyline(seg, 7, NOODLE, outline=NOODLE_DK, extra=2.8)
    droplet(c, 566, 318, 9)
    droplet(c, 478, 356, 7)
    droplet(c, 492, 520, 8)

    # Chopsticks, gripped by the paw drawn over their ends.
    for tip, end in (((606, 388), (734, 456)), ((630, 408), (744, 490))):
        c.capsule(end, tip, 8.5, INK)
        c.capsule(end, tip, 5.5, BROWN)
        mid = ((end[0] + tip[0]) / 2, (end[1] + tip[1]) / 2)
        c.capsule(mid, tip, 3.2, (196, 140, 84))
    paw(c, 718, 488, 40)


def draw_floating_food(c):
    # A runaway noodle curled into a heart.
    heart = []
    for i in range(73):
        t = i / 72 * 2 * math.pi
        hx = 16 * math.sin(t) ** 3
        hy = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        heart.append((858 + hx * 2.9, 806 - hy * 2.9))
    c.outlined_polyline(heart, 6, NOODLE, outline=NOODLE_DK, extra=2.6)
    # Half a boiled egg, drifting.
    outlined_ellipse(c, 872, 548, 42, 34, CLOUD, deg=24, extra=4)
    c.rot_ellipse(872, 548, 21, 18, 24, (255, 176, 40))
    c.ellipse(864, 540, 6, 5, (255, 214, 120))
    # Narutomaki fish cake with its pink swirl.
    outlined_ellipse(c, 548, 168, 36, 36, CLOUD, extra=4)
    swirl = []
    for i in range(61):
        t = i / 60
        a = t * 2.7 * math.pi
        r = 3 + 21 * t
        swirl.append((548 + r * math.cos(a), 168 + r * math.sin(a)))
    c.polyline(swirl, 5, PINK_DK)
    # A shrimp making its escape.
    body = arc(118, 806, 44, -128, 96, 44)
    c.outlined_polyline(body, 17, (255, 150, 128), extra=5)
    for a in (-96, -58, -20, 18, 56):
        x = 118 + 44 * math.cos(math.radians(a))
        y = 806 + 44 * math.sin(math.radians(a))
        c.capsule((x, y), (118 + 26 * math.cos(math.radians(a)),
                            806 + 26 * math.sin(math.radians(a))), 4, RED_DK)
    c.polygon([(84, 758), (48, 726), (58, 772), (38, 786), (78, 792)], RED)
    c.ellipse(150, 764, 6, 6, INK)
    # Spring onion rings.
    for x, y in ((566, 812), (806, 700), (908, 908), (168, 660)):
        c.polyline(arc(x, y, 11, 0, 360, 28), 5, GREEN)
    # Sparkles and a small heart by the helmet.
    for x, y, r in ((120, 300, 17), (930, 660, 15), (250, 120, 13), (700, 880, 14)):
        c.polygon([(x, y - r), (x + r * 0.26, y - r * 0.26), (x + r, y),
                   (x + r * 0.26, y + r * 0.26), (x, y + r), (x - r * 0.26, y + r * 0.26),
                   (x - r, y), (x - r * 0.26, y - r * 0.26)], YELLOW)
    small_heart = []
    for i in range(49):
        t = i / 48 * 2 * math.pi
        hx = 16 * math.sin(t) ** 3
        hy = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        small_heart.append((150 + hx * 1.35, 428 - hy * 1.35))
    c.polygon(small_heart, PINK_DK)


GLYPHS = {
    "S": [[(0.86, 0.16), (0.52, 0.0), (0.16, 0.16), (0.16, 0.4), (0.5, 0.52),
           (0.86, 0.62), (0.86, 0.86), (0.5, 1.0), (0.14, 0.84)]],
    "L": [[(0.22, 0.0), (0.22, 1.0), (0.86, 1.0)]],
    "U": [[(0.16, 0.0), (0.16, 0.74), (0.5, 1.0), (0.84, 0.74), (0.84, 0.0)]],
    "R": [[(0.22, 1.0), (0.22, 0.0), (0.68, 0.0), (0.86, 0.24), (0.68, 0.5), (0.22, 0.5)],
          [(0.54, 0.5), (0.88, 1.0)]],
    "P": [[(0.22, 1.0), (0.22, 0.0), (0.7, 0.0), (0.88, 0.25), (0.7, 0.52), (0.22, 0.52)]],
    "!": [[(0.5, 0.0), (0.5, 0.66)]],
}


def draw_caption(c):
    word = "SLURP!"
    x, y, w, h, step = 54, 104, 40, 60, 50
    for i, ch in enumerate(word):
        bounce = -7 if i % 2 else 4
        for stroke in GLYPHS[ch]:
            pts = [(x + i * step + px * w, y + bounce + py * h) for px, py in stroke]
            c.polyline(pts, 11.5, INK)
            c.polyline(pts, 7.5, YELLOW)
        if ch == "!":
            c.ellipse(x + i * step + w / 2, y + bounce + h * 0.92, 9, 9, INK)
            c.ellipse(x + i * step + w / 2, y + bounce + h * 0.92, 6, 6, YELLOW)


def main():
    c = Canvas(SIZE, SS)
    draw_cabin(c)
    draw_window(c)
    draw_corgi(c)
    draw_ramen(c)
    draw_floating_food(c)
    draw_caption(c)
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    write_png(path, SIZE, c.downsample())
    print(f"wrote {path} ({os.path.getsize(path)} bytes)")


if __name__ == "__main__":
    main()
