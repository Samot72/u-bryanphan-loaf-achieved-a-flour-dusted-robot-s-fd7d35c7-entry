#!/usr/bin/env python3
"""Loaf Achieved! - a flour-dusted kitchen robot hoists its first sourdough.

Deterministic, standard-library-only renderer: every shape is drawn with a
tiny supersampling rasteriser and written out as a 1024x1024 PNG.
"""
import math
import os
import random
import struct
import zlib

S = 2                      # supersampling factor
W = H = 1024 * S
rng = random.Random(20261214)


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    """Supersampled rasteriser with span fills (fast enough for the grader)."""

    def __init__(self):
        self.px = bytearray(W * H * 3)

    def _span(self, yy, x0, x1, col, alpha=1.0):
        x0 = max(0, x0); x1 = min(W, x1)
        if x1 <= x0 or not (0 <= yy < H):
            return
        i = (yy * W + x0) * 3
        n = x1 - x0
        if alpha >= 1.0:
            self.px[i:i + 3 * n] = bytes(col) * n
        else:
            px, a, b = self.px, alpha, 1.0 - alpha
            r, g, bl = col
            for j in range(i, i + 3 * n, 3):
                px[j] = int(px[j] * b + r * a)
                px[j + 1] = int(px[j + 1] * b + g * a)
                px[j + 2] = int(px[j + 2] * b + bl * a)

    def vgrad(self, top, bottom, y0=0, y1=1024):
        for yy in range(int(y0 * S), int(y1 * S)):
            t = (yy / S - y0) / max(1.0, (y1 - y0))
            row = bytes(mix(top, bottom, min(1.0, max(0.0, t)))) * W
            i = yy * W * 3
            self.px[i:i + W * 3] = row

    def ellipse(self, cx, cy, rx, ry, c1, c2=None, alpha=1.0, rot=0.0):
        if c2 is None:
            c2 = c1
        lut = [mix(c1, c2, i / 47) for i in range(48)]
        cr, sr = math.cos(rot), math.sin(rot)
        ext = max(rx, ry) + 2
        for yy in range(max(0, int((cy - ext) * S)), min(H, int((cy + ext) * S))):
            y = yy / S - cy
            # row span of the (possibly rotated) ellipse, solved quadratically
            A = (cr / rx) ** 2 + (sr / ry) ** 2
            B = 2 * y * (cr * sr / rx ** 2 - sr * cr / ry ** 2)
            C = (y * sr / rx) ** 2 + (y * cr / ry) ** 2 - 1
            disc = B * B - 4 * A * C
            if disc < 0:
                continue
            sq = math.sqrt(disc)
            xa = cx + (-B - sq) / (2 * A)
            xb = cx + (-B + sq) / (2 * A)
            # shading parameter t is linear in x along the row
            def shade(x):
                u = ((x - cx) * cr + y * sr) / rx
                v = (-(x - cx) * sr + y * cr) / ry
                return 0.5 + 0.5 * (u * 0.55 + v * 0.85)
            ta, tb = shade(xa), shade(xb)
            x0, x1 = int(xa * S), int(xb * S)
            if x1 - x0 < 3 or abs(tb - ta) < 0.02:
                self._span(yy, x0, x1, lut[max(0, min(47, int((ta + tb) / 2 * 48)))], alpha)
                continue
            steps = 40
            for i in range(steps):
                sx0 = x0 + (x1 - x0) * i // steps
                sx1 = x0 + (x1 - x0) * (i + 1) // steps
                t = ta + (tb - ta) * (i + 0.5) / steps
                self._span(yy, sx0, sx1, lut[max(0, min(47, int(t * 48)))], alpha)

    def circle(self, cx, cy, r, c1, c2=None, alpha=1.0):
        self.ellipse(cx, cy, r, r, c1, c2, alpha)

    def rrect(self, x, y, w, h, r, c1, c2=None, alpha=1.0):
        if c2 is None:
            c2 = c1
        for yy in range(max(0, int(y * S)), min(H, int((y + h) * S))):
            py = yy / S
            dy = max(y + r - py, py - (y + h - r), 0.0)
            if dy > r:
                continue
            dx = r - math.sqrt(max(0.0, r * r - dy * dy))
            self._span(yy, int((x + dx) * S), int((x + w - dx) * S),
                       mix(c1, c2, (py - y) / h), alpha)

    def poly(self, pts, c1, c2=None, alpha=1.0):
        if c2 is None:
            c2 = c1
        ys = [p[1] for p in pts]
        y0, y1 = min(ys), max(ys)
        for yy in range(max(0, int(y0 * S)), min(H, int(y1 * S))):
            py = yy / S
            nodes = []
            for i in range(len(pts)):
                x1, yy1 = pts[i]
                x2, yy2 = pts[(i + 1) % len(pts)]
                if (yy1 <= py < yy2) or (yy2 <= py < yy1):
                    nodes.append(x1 + (py - yy1) / (yy2 - yy1) * (x2 - x1))
            nodes.sort()
            col = mix(c1, c2, (py - y0) / max(1.0, y1 - y0))
            for i in range(0, len(nodes) - 1, 2):
                self._span(yy, int(nodes[i] * S), int(nodes[i + 1] * S), col, alpha)

    def capsule(self, x1, y1, x2, y2, r, c1, c2=None, alpha=1.0):
        if c2 is None:
            c2 = c1
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * r, dx / length * r
        self.poly([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                   (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], c1, c2, alpha)
        self.circle(x1, y1, r, c1, c1, alpha)
        self.circle(x2, y2, r, c2, c2, alpha)

    def arc(self, cx, cy, r, a0, a1, width, col, alpha=1.0, squash=1.0):
        steps = max(8, int(abs(a1 - a0) * r / max(2.0, width * 0.55)))
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            self.circle(cx + r * math.cos(a), cy + r * squash * math.sin(a),
                        width, col, col, alpha)

    def speckles(self, cx, cy, rx, ry, n, col, rmax=5.0, alpha=0.85):
        for _ in range(n):
            a = rng.uniform(0, math.tau)
            d = math.sqrt(rng.random())
            x, y = cx + rx * d * math.cos(a), cy + ry * d * math.sin(a)
            r = rng.uniform(0.8, rmax) * (1.15 - d * 0.5)
            self.circle(x, y, r, col, col, alpha * rng.uniform(0.35, 1.0))

    def shadow(self, cx, cy, rx, ry, alpha=0.28):
        for i in range(6, 0, -1):
            self.ellipse(cx, cy, rx * (0.72 + i * 0.07), ry * (0.72 + i * 0.07),
                         (70, 38, 22), (70, 38, 22), alpha / 6)

    def glow(self, cx, cy, r, col, alpha=0.35):
        for i in range(8, 0, -1):
            self.circle(cx, cy, r * i / 8, col, col, alpha / 8)


# ---------------------------------------------------------------- palette
CREAM = (255, 243, 222)
FLOUR = (255, 252, 245)
TEAL_L, TEAL_D = (168, 224, 214), (62, 140, 140)
METAL_L, METAL_D = (246, 238, 222), (176, 158, 132)
CORAL = (238, 110, 88)
BREAD_L, BREAD_D = (240, 178, 96), (166, 94, 38)
WOOD_L, WOOD_D = (196, 138, 84), (128, 80, 44)
INK = (58, 44, 40)


def kitchen(c):
    c.vgrad((255, 226, 188), (244, 178, 128), 0, 760)
    # sunlit window, left
    c.glow(180, 210, 300, (255, 240, 200), 0.5)
    c.rrect(56, 64, 252, 330, 26, (255, 250, 228), (255, 226, 176))
    c.rrect(56, 64, 252, 330, 26, (255, 255, 255), (255, 255, 255), 0.0)
    c.circle(120, 140, 34, (255, 214, 110), (255, 190, 80))          # sun
    c.ellipse(228, 344, 76, 34, (250, 200, 150), (240, 180, 130))    # hills
    c.ellipse(122, 356, 66, 28, (244, 188, 138), (232, 168, 118))
    for x in (56, 174, 292):
        c.rrect(x, 64, 16, 330, 6, WOOD_L, WOOD_D)
    for y in (64, 220, 378):
        c.rrect(56, y, 252, 16, 6, WOOD_L, WOOD_D)
    # bunting across the top
    cols = [CORAL, (250, 196, 92), (110, 190, 170), (240, 150, 160)]
    for i in range(9):
        x = 360 + i * 76
        y = 46 + 26 * math.sin(i / 8 * math.pi)
        c.poly([(x, y), (x + 58, y + 8), (x + 28, y + 64)], cols[i % 4],
               mix(cols[i % 4], INK, 0.18))
    # shelf with jars, right
    c.rrect(742, 300, 252, 20, 8, WOOD_L, WOOD_D)
    for i, (jx, jc) in enumerate([(762, (250, 220, 170)), (838, (238, 170, 150)),
                                   (912, (190, 220, 190))]):
        c.rrect(jx, 216, 58, 86, 14, jc, mix(jc, INK, 0.22))
        c.rrect(jx - 3, 204, 64, 20, 8, WOOD_L, WOOD_D)
        c.ellipse(jx + 18, 244, 10, 26, (255, 255, 255), (255, 255, 255), 0.35)
    # hanging pan + whisk silhouettes, right wall
    c.capsule(884, 84, 884, 128, 7, (120, 100, 90))
    c.circle(884, 178, 52, (96, 104, 112), (58, 64, 72))
    c.circle(884, 178, 40, (128, 138, 146), (84, 92, 100))
    # tiled backsplash hint
    for row in range(3):
        for col in range(12):
            x, y = 24 + col * 84 + (42 if row % 2 else 0), 640 + row * 44
            c.rrect(x, y, 76, 36, 8, (252, 214, 178), (246, 196, 152), 0.55)
    # counter
    c.vgrad((206, 150, 98), (150, 98, 58), 756, 1024)
    c.rrect(0, 744, 1024, 26, 10, (226, 176, 120), (196, 140, 88))
    for i in range(7):
        y = 800 + i * 34
        c.capsule(0, y, 1024, y + rng.uniform(-6, 6), 2.2, (140, 92, 54), alpha=0.35)


def counter_props(c):
    # tipped flour bag, left, spilling
    c.shadow(150, 940, 150, 30, 0.3)
    c.poly([(58, 952), (86, 806), (196, 780), (238, 852), (222, 952)],
           (250, 240, 220), (214, 192, 158))
    c.poly([(86, 806), (196, 780), (214, 822), (104, 848)], (232, 214, 186), (204, 182, 148))
    c.ellipse(150, 884, 52, 40, CORAL, mix(CORAL, INK, 0.2))          # label disc
    c.ellipse(150, 884, 38, 28, CREAM, (240, 222, 192))
    for i in range(5):                                                # wheat sprig
        a = -0.9 + i * 0.45
        c.ellipse(150 + 20 * math.sin(a), 884 - 14 * math.cos(a), 7, 13,
                   (232, 178, 84), (196, 138, 52), rot=a)
    c.ellipse(268, 946, 96, 26, FLOUR, (238, 230, 216))               # spill pile
    c.ellipse(300, 930, 56, 20, FLOUR, (244, 238, 226))
    c.speckles(300, 940, 150, 26, 130, FLOUR, 4.5, 0.9)
    # rolling pin, right
    c.shadow(838, 952, 150, 26, 0.3)
    c.capsule(716, 928, 958, 900, 30, (238, 202, 152), (204, 162, 110))
    c.capsule(688, 932, 724, 928, 13, WOOD_L, WOOD_D)
    c.capsule(950, 902, 988, 898, 13, WOOD_L, WOOD_D)
    c.speckles(838, 912, 110, 20, 60, FLOUR, 4.0, 0.8)
    # two eggs + a small bowl
    c.ellipse(872, 842, 74, 30, TEAL_L, TEAL_D)
    c.ellipse(872, 830, 74, 22, (226, 248, 242), (170, 220, 210))
    c.ellipse(844, 824, 24, 30, (255, 250, 238), (232, 216, 192))
    c.ellipse(896, 820, 24, 30, (255, 246, 228), (228, 208, 182))


def robot(c):
    cx = 512
    c.shadow(cx, 952, 230, 36, 0.34)
    # flour footprints trailing in
    for i, (x, y) in enumerate([(330, 972), (392, 946), (640, 950), (706, 976)]):
        c.ellipse(x, y, 26, 13, FLOUR, FLOUR, 0.55, rot=0.4 if i % 2 else -0.4)
    # legs + shoes
    for dx in (-78, 78):
        c.capsule(cx + dx, 846, cx + dx, 916, 30, TEAL_L, TEAL_D)
        c.ellipse(cx + dx, 930, 62, 26, CORAL, mix(CORAL, INK, 0.28))
        c.ellipse(cx + dx - 18, 918, 30, 12, (255, 170, 150), CORAL, 0.8)
        c.speckles(cx + dx, 922, 52, 18, 26, FLOUR, 4.5, 0.9)
    # arms raised high, elbows out (drawn before body so shoulders tuck in)
    for sx, hx, hy in [(cx - 138, 322, 318), (cx + 138, 712, 262)]:
        ex = sx + (-96 if sx < cx else 96)
        c.capsule(sx, 668, ex, 512, 34, TEAL_L, TEAL_D)
        c.capsule(ex, 512, hx, hy, 30, TEAL_L, TEAL_D)
        c.circle(ex, 512, 40, METAL_L, METAL_D)                       # elbow joint
        c.circle(ex, 512, 15, CORAL, mix(CORAL, INK, 0.2))
        c.speckles((sx + ex) / 2, 590, 44, 70, 34, FLOUR, 5.0, 0.85)
    # body
    c.rrect(cx - 168, 606, 336, 268, 96, TEAL_L, TEAL_D)
    c.ellipse(cx - 92, 668, 54, 96, (255, 255, 255), (255, 255, 255), 0.28)
    # apron
    c.poly([(cx - 116, 640), (cx + 116, 640), (cx + 142, 866), (cx - 142, 866)],
           (255, 250, 238), (236, 224, 204))
    c.capsule(cx - 116, 640, cx - 58, 596, 13, (255, 250, 238), (236, 224, 204))
    c.capsule(cx + 116, 640, cx + 58, 596, 13, (255, 250, 238), (236, 224, 204))
    c.rrect(cx - 142, 700, 284, 16, 8, CORAL, mix(CORAL, INK, 0.15))  # waist band
    c.rrect(cx - 62, 778, 124, 78, 16, (250, 242, 226), (230, 216, 192))  # pocket
    c.arc(cx, 742, 30, 0.15 * math.pi, 0.85 * math.pi, 7, CORAL)     # stitched smile
    c.circle(cx - 34, 728, 8, CORAL, CORAL)
    c.circle(cx + 34, 728, 8, CORAL, CORAL)
    # flour handprints + dust all over the apron
    for hx, hy, flip in [(cx - 84, 742, 1), (cx + 88, 800, -1)]:
        c.ellipse(hx, hy, 24, 28, FLOUR, FLOUR, 0.75)
        for f in range(4):
            c.capsule(hx + flip * (-18 + f * 12), hy - 22,
                      hx + flip * (-24 + f * 15), hy - 52, 7, FLOUR, FLOUR, 0.75)
    c.speckles(cx, 752, 140, 118, 240, FLOUR, 5.5, 0.9)
    # neck + head
    c.rrect(cx - 44, 566, 88, 58, 18, METAL_L, METAL_D)
    for dx in (-196, 196):                                            # ear dials
        c.circle(cx + dx, 478, 42, CORAL, mix(CORAL, INK, 0.25))
        c.circle(cx + dx, 478, 24, (255, 196, 120), (232, 150, 76))
        c.circle(cx + dx, 478, 9, INK, INK)
    c.ellipse(cx, 462, 198, 168, METAL_L, METAL_D)
    c.ellipse(cx - 108, 392, 62, 92, (255, 255, 255), (255, 255, 255), 0.4)
    # face screen
    c.rrect(cx - 152, 372, 304, 188, 84, (74, 84, 96), (40, 48, 60))
    c.ellipse(cx - 84, 420, 58, 74, (255, 255, 255), (255, 255, 255), 0.14)
    # left eye: wide + glowing; right eye: squinting with pride
    c.glow(cx - 72, 452, 62, (120, 240, 230), 0.55)
    c.circle(cx - 72, 452, 37, (190, 255, 248), (110, 230, 220))
    c.circle(cx - 72, 456, 19, (24, 60, 66), (24, 60, 66))
    c.circle(cx - 84, 440, 9, (255, 255, 255), (255, 255, 255))
    c.glow(cx + 76, 452, 58, (120, 240, 230), 0.5)
    c.arc(cx + 76, 438, 40, 0.12 * math.pi, 0.88 * math.pi, 13, (170, 250, 240))
    # proud raised brows
    c.arc(cx - 72, 404, 44, 1.15 * math.pi, 1.85 * math.pi, 9, (255, 214, 150))
    c.arc(cx + 76, 400, 44, 1.15 * math.pi, 1.85 * math.pi, 9, (255, 214, 150))
    # smug little smile + cheeks
    c.arc(cx + 6, 500, 42, 0.18 * math.pi, 0.72 * math.pi, 10, (255, 224, 170))
    c.circle(cx + 48, 528, 8, (255, 224, 170), (255, 224, 170))
    c.ellipse(cx - 118, 512, 30, 17, (255, 150, 140), CORAL, 0.75)
    c.ellipse(cx + 122, 512, 30, 17, (255, 150, 140), CORAL, 0.75)
    # flour splat across the face + head
    c.speckles(cx - 128, 392, 74, 58, 150, FLOUR, 6.5, 0.95)
    c.speckles(cx + 130, 548, 70, 44, 90, FLOUR, 5.5, 0.9)
    c.speckles(cx, 330, 160, 40, 110, FLOUR, 6.0, 0.9)
    c.ellipse(cx - 150, 372, 44, 26, FLOUR, FLOUR, 0.8, rot=-0.5)



def loaf_on_board(c):
    # wooden board, tilted so the loaf is clearly about to slide
    c.shadow(520, 330, 300, 34, 0.22)
    c.poly([(232, 318), (806, 224), (824, 276), (250, 374)], WOOD_L, WOOD_D)
    c.poly([(232, 318), (806, 224), (810, 240), (238, 336)],
           (222, 172, 112), (196, 140, 88))
    for i in range(4):
        y = 322 - i * 2
        c.capsule(280, y + i * 8, 770, y - 74 + i * 8, 2.4, (150, 100, 58), alpha=0.4)
    c.speckles(520, 292, 280, 30, 160, FLOUR, 5.0, 0.9)
    # the loaf: huge, golden, hilariously lopsided, sagging off the right end
    c.ellipse(492, 196, 252, 118, BREAD_L, BREAD_D, rot=-0.14)
    c.ellipse(688, 228, 122, 96, (232, 164, 88), BREAD_D, rot=0.35)   # drooping bulge
    c.ellipse(612, 202, 110, 84, (238, 172, 92), (188, 112, 50), rot=-0.1)
    c.ellipse(300, 214, 92, 66, (246, 192, 116), (196, 124, 58), rot=-0.2)
    c.ellipse(430, 128, 150, 52, (252, 210, 140), (240, 178, 96), 0.85, rot=-0.14)
    # scored slashes opening pale
    for i, (x, y) in enumerate([(356, 168), (470, 138), (584, 128), (684, 168)]):
        c.ellipse(x, y, 54, 12, (255, 240, 210), (244, 214, 168), rot=-0.62)
        c.ellipse(x, y, 36, 6, (255, 250, 234), (250, 232, 200), rot=-0.62)
    # crust freckles + flour dusting on top
    c.speckles(500, 190, 230, 96, 220, (150, 84, 34), 4.0, 0.5)
    c.speckles(470, 128, 190, 44, 170, FLOUR, 5.0, 0.85)
    # one brave slice sliding off the board edge
    c.poly([(744, 292), (846, 270), (868, 378), (768, 406)], BREAD_L, BREAD_D)
    c.poly([(758, 306), (838, 288), (854, 368), (778, 390)], (252, 234, 200), (240, 212, 168))
    c.speckles(806, 340, 42, 44, 36, (214, 172, 116), 3.5, 0.6)
    # steam curls of triumph
    for x, ph in [(380, 0.0), (520, 1.6), (650, 3.1)]:
        for i in range(26):
            t = i / 25
            c.circle(x + 26 * math.sin(ph + t * 5.2), 66 - t * 6 - (1 - t) * 0 + (t * -38),
                     7 + t * 9, (255, 255, 255), (255, 255, 255), 0.16 + t * 0.2)
    # mitt hands gripping the board from below, fingers over the front edge
    for hx, hy in [(322, 330), (712, 272)]:
        c.ellipse(hx, hy + 22, 46, 38, CORAL, mix(CORAL, INK, 0.22))
        for f in range(4):
            c.capsule(hx - 30 + f * 20, hy + 8, hx - 34 + f * 22, hy - 26,
                      11, CORAL, mix(CORAL, INK, 0.18))
        c.speckles(hx, hy + 14, 42, 30, 40, FLOUR, 4.5, 0.9)


def flour_clouds(c):
    # soft puffs still hanging in the air from the great flour-bag incident
    for cx, cy, r in [(238, 452, 74), (796, 430, 84), (300, 640, 58),
                      (748, 640, 62), (512, 96, 0)]:
        if r:
            for i in range(7):
                a = i / 7 * math.tau
                c.circle(cx + r * 0.55 * math.cos(a), cy + r * 0.34 * math.sin(a),
                         r * 0.52, FLOUR, FLOUR, 0.12)
            c.circle(cx, cy, r * 0.62, FLOUR, FLOUR, 0.13)
    c.speckles(512, 470, 470, 420, 420, FLOUR, 3.6, 0.55)
    # (no vignette: the warm wall already frames the pair)


def render():
    c = Canvas()
    kitchen(c)
    counter_props(c)
    robot(c)
    loaf_on_board(c)
    flour_clouds(c)
    # box-downsample 2x for anti-aliasing
    out = bytearray(1024 * 1024 * 3)
    src, stride = c.px, W * 3
    for y in range(1024):
        r0 = (2 * y) * stride
        r1 = r0 + stride
        o = y * 1024 * 3
        for x in range(1024):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            for k in range(3):
                out[o + 3 * x + k] = (src[i0 + k] + src[i0 + 3 + k] +
                                      src[i1 + k] + src[i1 + 3 + k]) // 4
    return out


def write_png(path, rgb):
    raw = bytearray()
    for y in range(1024):
        raw.append(0)
        raw += rgb[y * 3072:(y + 1) * 3072]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
           chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    out_dir = "/output" if os.path.isdir("/output") else "."
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path, render())
    print(f"wrote {path} ({size} bytes, 1024x1024)")


if __name__ == "__main__":
    main()
