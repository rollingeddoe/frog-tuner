"""呱呱调音器的羊毛毡图片。运行：python3 tools/draw_tuner.py（需要 numpy、opencv-python、pillow）

画法和 typing-cat 的 draw_cat.py / draw_frog.py 一样：先用 PIL 画平面形状，
再用 felt.py（羊毛毡桌面的同一套效果）“毡”一遍：
  - 大块的毛（身体、头、吉他、底板）走 felt_sprite：纤维纹理 + 毛茸茸的边 + 鼓鼓的光影
  - 小零件（珠子眼睛、毛线嘴、缝线、字母）走 felt_detail：轻一点的毛，保持清楚

输出：src/felt/*.png（2 倍图）和 src/sprites.js（每张图在小窗里的位置，单位 pt）。
只想重画某几张：python3 tools/draw_tuner.py head eyes mouth-smile
"""
import json
import math
import os
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import felt as F  # noqa: E402

PT_W, PT_H = 280, 430          # 小窗大小（pt）
SS = 4                         # 画的时候的超采样倍数
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
OUT = os.path.join(ROOT, "src", "felt")
SPRITES_JS = os.path.join(ROOT, "src", "sprites.js")

FONT_LATIN = "/usr/share/fonts/truetype/google-fonts/ofl/comicrelief/ComicRelief-Bold.ttf"
FONT_CJK = ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2)

# ---------- 颜色（青蛙的颜色和 typing-cat 的小青蛙一样） ----------
GREEN = (134, 186, 104)
GREEN_DARK = (92, 148, 70)
GREEN_TIP = (186, 226, 148)
BELLY = (242, 236, 200)
BEAD = (40, 36, 42)
MOUTH = (62, 96, 54)
MOUTH_IN = (112, 48, 52)
TONGUE = (238, 140, 148)
BLUSH = (240, 168, 170)
OAT = (238, 228, 208)
OAT_STITCH = (196, 170, 132)
BADGE = (246, 222, 150)
BADGE_STITCH = (212, 176, 92)
INK = (98, 68, 48)
STRIP = (224, 208, 178)
STRIP_STITCH = (172, 146, 112)
GOOD = (160, 206, 136)
PICK = (236, 126, 90)
PICK_GOOD = (112, 188, 120)
GUITAR = (220, 152, 86)
GUITAR_STITCH = (178, 106, 52)
NECK = (150, 100, 66)
HEADSTOCK = (116, 78, 52)
HOLE = (70, 44, 32)
PEG = (244, 232, 206)
STRING = (255, 248, 232)
FRET = (232, 212, 176)
PAD = (88, 152, 112)
PAD_VEIN = (150, 202, 160)
FLOWER = (244, 168, 190)
FLOWER_MID = (246, 210, 104)
CHIP = (249, 242, 226)
CHIP_LOCKED = (166, 210, 146)
CHIP_HOT = (246, 194, 132)
DROP = (166, 212, 240)


# ---------- 画图小工具（和 draw_cat.py 同款） ----------
def P(*xy):
    return [v * SS for v in xy]


def layer():
    return Image.new("RGBA", (PT_W * SS, PT_H * SS), (0, 0, 0, 0))


def ell(d, cx, cy, rx, ry, fill):
    d.ellipse(P(cx - rx, cy - ry, cx + rx, cy + ry), fill=fill)


def poly(d, pts, fill):
    d.polygon([tuple(P(x, y)) for x, y in pts], fill=fill)


def thick_line(d, pts, w, fill):
    d.line([tuple(P(x, y)) for x, y in pts], fill=fill, width=int(w * SS), joint="curve")
    for x, y in (pts[0], pts[-1]):
        ell(d, x, y, w / 2, w / 2, fill)


def bezier(p0, p1, p2, n=24):
    t = np.linspace(0, 1, n)[:, None]
    p0, p1, p2 = map(np.array, (p0, p1, p2))
    return [tuple(v) for v in ((1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t ** 2 * p2)]


def cubic(p0, p1, p2, p3, n=20):
    t = np.linspace(0, 1, n)[:, None]
    p0, p1, p2, p3 = map(np.array, (p0, p1, p2, p3))
    pts = (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3
    return [tuple(v) for v in pts]


def arc_pts(cx, cy, rx, ry, a0, a1, n=40):
    """椭圆弧上的点，角度按 PIL 习惯（度，从 3 点钟方向顺时针）。"""
    t = np.radians(np.linspace(a0, a1, n))
    return list(zip(cx + rx * np.cos(t), cy + ry * np.sin(t)))


def rot(pts, ox, oy, deg):
    """把局部坐标的点旋转 deg 度后平移到 (ox, oy)。"""
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return [(ox + x * c - y * s, oy + x * s + y * c) for x, y in pts]


def rrect_pts(x0, y0, x1, y1, r, n=10):
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        pts += arc_pts(cx, cy, r, r, a0, a0 + 90, n)
    return pts + [pts[0]]


def lighten(c, k):
    return tuple(int(min(255, max(0, v + k))) for v in c[:3])


def stitch(img, pts, color, width=2.4, step=2.3):
    """绣上去的毛线（轮廓绣），和 draw_cat.py 一样。"""
    d = ImageDraw.Draw(img)
    pts = np.array(pts, dtype=float)
    seg = np.diff(pts, axis=0)
    lens = np.hypot(seg[:, 0], seg[:, 1])
    total = lens.sum()
    if total < 1e-3:
        return
    n = max(1, int(round(total / step)))
    cum = np.concatenate([[0], np.cumsum(lens)])
    ss = np.linspace(0, total, n + 1)
    q = np.stack([np.interp(ss, cum, pts[:, 0]), np.interp(ss, cum, pts[:, 1])], axis=1)
    r = width / 2
    for i in range(n):
        a, b = q[i], q[i + 1]
        t = b - a
        L = np.hypot(*t) + 1e-6
        t = t / L
        nrm = np.array([-t[1], t[0]])
        p0 = a - t * L * 0.35 + nrm * width * 0.22
        p1 = b + t * L * 0.35 - nrm * width * 0.22
        c = lighten(color, 34 if i % 2 else -10)
        d.line([tuple(P(*p0)), tuple(P(*p1))], fill=c, width=int(width * SS))
        for x, y in (p0, p1):
            ell(d, x, y, r, r, c)


def running_stitch(img, pts, color, width=2.0, dash=4.5, gap=3.6):
    """一针一针的平针（虚线缝线）。"""
    pts = np.array(pts, dtype=float)
    seg = np.diff(pts, axis=0)
    lens = np.hypot(seg[:, 0], seg[:, 1])
    cum = np.concatenate([[0], np.cumsum(lens)])
    total = cum[-1]
    s = gap / 2
    while s + dash <= total:
        ss = np.linspace(s, s + dash, 4)
        q = list(zip(np.interp(ss, cum, pts[:, 0]), np.interp(ss, cum, pts[:, 1])))
        stitch(img, q, color, width=width, step=dash)
        s += dash + gap


def wool_ball(img, cx, cy, rx, ry, color):
    ell(ImageDraw.Draw(img), cx, cy, rx, ry, color)


def text(img, x, y, s, size, fill, font=FONT_LATIN, anchor="ms"):
    if isinstance(font, tuple):
        f = ImageFont.truetype(font[0], int(size * SS), index=font[1])
    else:
        f = ImageFont.truetype(font, int(size * SS))
    ImageDraw.Draw(img).text(tuple(P(x, y)), s, font=f, fill=fill, anchor=anchor)


def note_glyph(img, x, y, s, color):
    """八分音符（以符头为原点）。"""
    d = ImageDraw.Draw(img)
    head = rot([(5.6 * math.cos(t), 4.3 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 40)], 0, 0, -20)
    poly(d, [(x + px * s, y + py * s) for px, py in head], color)
    poly(d, [(x + 3.4 * s, y - 18 * s), (x + 5.9 * s, y - 18 * s), (x + 5.9 * s, y), (x + 3.4 * s, y)], color)
    flag = cubic((5.6, -18.5), (11, -15.5), (13.5, -10), (10.6, -4.5)) + cubic((10.6, -4.5), (10.8, -9), (8.6, -11.6), (5.6, -12.2))
    poly(d, [(x + px * s, y + py * s) for px, py in flag], color)


# ---------- 羊毛毡（从 draw_cat.py 改成任意画布大小） ----------
def smooth_alpha_fill(rgb, a, sigma):
    num = cv2.GaussianBlur(rgb * a[..., None], (0, 0), sigma)
    den = cv2.GaussianBlur(a, (0, 0), sigma)[..., None] + 1e-4
    return rgb * a[..., None] + num / den * (1 - a[..., None])


def to2x(img):
    return img.resize((PT_W * 2, PT_H * 2), Image.LANCZOS)


def felt_sprite(img2x, s=0.45, fuzz=1.3):
    arr = np.asarray(img2x).astype(np.float32) / 255
    rgb2, a2 = arr[..., :3], arr[..., 3]
    a1 = cv2.resize(a2, (PT_W, PT_H), interpolation=cv2.INTER_AREA)
    pm1 = cv2.resize(rgb2 * a2[..., None], (PT_W, PT_H), interpolation=cv2.INTER_AREA)
    rgb1 = pm1 / (a1[..., None] + 1e-4)
    rgb1 = np.clip(smooth_alpha_fill(rgb1, np.clip(a1, 0, 1), 3.0), 0, 1)
    col = F.felt(rgb1, s, 2)

    py, px = np.mgrid[0:PT_H * 2, 0:PT_W * 2].astype(np.float32)
    px = (px + 0.5) / 2
    py = (py + 0.5) / 2
    _, wx, wy = F.fibers(px, py, (0.8 + 2.6 * s) * fuzz)
    a_out = F.bilinear(a2, (px + wx) * 2 - 0.5, (py + wy) * 2 - 0.5)

    h = cv2.GaussianBlur(a1, (0, 0), 5.0)
    hx = cv2.resize(cv2.Sobel(h, cv2.CV_32F, 1, 0, ksize=3), (PT_W * 2, PT_H * 2))
    hy = cv2.resize(cv2.Sobel(h, cv2.CV_32F, 0, 1, ksize=3), (PT_W * 2, PT_H * 2))
    k = 2.2
    nx, ny = -hx * k, -hy * k
    inv = 1 / np.sqrt(nx * nx + ny * ny + 1)
    L = np.array([-0.45, -0.6, 1.0])
    L /= np.linalg.norm(L)
    shade = 0.82 + 0.22 * ((nx * L[0] + ny * L[1] + L[2]) * inv / L[2])
    col = np.clip(col * shade[..., None], 0, 1)
    out = np.dstack([col, np.clip(a_out, 0, 1)])
    return Image.fromarray((out * 255 + 0.5).astype(np.uint8), "RGBA")


def felt_detail(det2x, warp=0.95, contrast=0.24):
    arr = np.asarray(det2x).astype(np.float32) / 255
    rgb, a = arr[..., :3], arr[..., 3]
    H2, W2 = a.shape
    py, px = np.mgrid[0:H2, 0:W2].astype(np.float32)
    px = (px + 0.5) / 2
    py = (py + 0.5) / 2
    fib, wx, wy = F.fibers(px, py, warp)
    pm = rgb * a[..., None]
    pm_w = F.bilinear(pm, (px + wx) * 2 - 0.5, (py + wy) * 2 - 0.5)
    a_w = F.bilinear(a, (px + wx) * 2 - 0.5, (py + wy) * 2 - 0.5)
    col = pm_w / np.maximum(a_w, 1e-3)[..., None]
    col = col * (1 + contrast * ((fib - F.FIB_MEAN) / F.FIB_STD))[..., None]
    h = cv2.GaussianBlur(a_w, (0, 0), 2.2)
    hx = cv2.Sobel(h, cv2.CV_32F, 1, 0, ksize=3)
    hy = cv2.Sobel(h, cv2.CV_32F, 0, 1, ksize=3)
    k = 1.6
    nx, ny = -hx * k, -hy * k
    inv = 1 / np.sqrt(nx * nx + ny * ny + 1)
    L = np.array([-0.45, -0.6, 1.0])
    L /= np.linalg.norm(L)
    shade = 0.84 + 0.2 * ((nx * L[0] + ny * L[1] + L[2]) * inv / L[2])
    col = np.clip(col * shade[..., None], 0, 1)
    a_w = cv2.GaussianBlur(a_w, (0, 0), 0.5)
    out = np.dstack([col, np.clip(a_w, 0, 1)])
    return Image.fromarray((out * 255 + 0.5).astype(np.uint8), "RGBA")


def soft(img2x, blur=4.0, alpha=1.0):
    """不毡，只做柔光（腮红、光晕）。"""
    im = img2x.filter(ImageFilter.GaussianBlur(blur * 2))
    if alpha < 1:
        a = np.asarray(im.getchannel("A")).astype(np.float32) * alpha
        im.putalpha(Image.fromarray(a.astype(np.uint8)))
    return im


def has_ink(img):
    return img.getbbox() is not None


# ---------- 各个部件 ----------
SPRITES = {}


def sprite(name):
    def deco(fn):
        SPRITES[name] = fn
        return fn
    return deco


def guitar_local(pts):
    return rot(pts, 114, 344, -24)


def circle_pts(cx, cy, r, n=48):
    return arc_pts(cx, cy, r, r, 0, 360, n)


@sprite("card")
def _card():
    fur, det = layer(), layer()
    d = ImageDraw.Draw(fur)
    d.rounded_rectangle(P(8, 8, 272, 418), radius=44 * SS, fill=OAT)
    running_stitch(det, rrect_pts(19, 19, 261, 407, 34), OAT_STITCH, width=2.2, dash=5.5, gap=4.2)
    return {"fur": fur, "det": det, "shadow": True}


@sprite("badge")
def _badge():
    fur, det = layer(), layer()
    ell(ImageDraw.Draw(fur), 140, 70, 36, 36, BADGE)
    running_stitch(det, circle_pts(140, 70, 29.5, 64), BADGE_STITCH, width=2.0, dash=4.2, gap=3.4)
    return {"fur": fur, "det": det}


ARC_R, ARC_SPAN = 176, 38


def arc_pt(deg, r):
    a = math.radians(deg)
    return 140 + r * math.sin(a), 340 - r * math.cos(a)


@sprite("arc")
def _arc():
    fur, det = layer(), layer()
    d = ImageDraw.Draw(fur)
    thick_line(d, [arc_pt(t, ARC_R) for t in np.linspace(-ARC_SPAN - 2, ARC_SPAN + 2, 80)], 18, STRIP)
    d.line([tuple(P(*arc_pt(t, ARC_R))) for t in np.linspace(-4.6, 4.6, 12)], fill=GOOD, width=12 * SS)
    for c in range(-50, 51, 10):
        if c == 0:
            continue
        t = c / 50 * ARC_SPAN
        stitch(det, [arc_pt(t, ARC_R - 5), arc_pt(t, ARC_R + 5)], STRIP_STITCH, width=1.9, step=3.4)
    stitch(det, [arc_pt(0, ARC_R - 11), arc_pt(0, ARC_R + 11)], (86, 62, 46), width=2.4, step=3.6)
    lx, ly = arc_pt(-ARC_SPAN - 1, ARC_R - 27)
    rx, ry = arc_pt(ARC_SPAN + 1, ARC_R - 27)
    text(det, lx, ly + 5, "低", 13, (150, 118, 92), FONT_CJK)
    text(det, rx, ry + 5, "高", 13, (150, 118, 92), FONT_CJK)
    return {"fur": fur, "det": det, "det_warp": 0.7}


@sprite("arc-glow")
def _arc_glow():
    g = layer()
    thick_line(ImageDraw.Draw(g), [arc_pt(t, ARC_R) for t in np.linspace(-6, 6, 16)], 22, GOOD + (230,))
    return {"soft": g, "blur": 5}


PICK_SHAPE = (cubic((140, 179), (134, 174), (127, 165), (127, 157.5)) + cubic((127, 157.5), (127, 151.5), (133, 148), (140, 148))
              + cubic((140, 148), (147, 148), (153, 151.5), (153, 157.5)) + cubic((153, 157.5), (153, 165), (146, 174), (140, 179)))
PICK_INNER = (cubic((140, 171.5), (136, 167.5), (132, 163), (132, 158)) + cubic((132, 158), (132, 154), (135.5, 152.5), (140, 152.5))
              + cubic((140, 152.5), (144.5, 152.5), (148, 154), (148, 158)) + cubic((148, 158), (148, 163), (144, 167.5), (140, 171.5)))


def _pick(color):
    fur, det = layer(), layer()
    poly(ImageDraw.Draw(fur), PICK_SHAPE, color)
    running_stitch(det, PICK_INNER, lighten(color, 70), width=1.5, dash=2.8, gap=2.6)
    return {"fur": fur, "det": det, "det_warp": 0.5, "fuzz": 0.55}


sprite("pick")(lambda: _pick(PICK))
sprite("pick-good")(lambda: _pick(PICK_GOOD))


# ---------- 小青蛙：蹲坐在荷叶上的胖青蛙（身体比头宽，两条后腿折起来） ----------
HEAD = (140, 257, 55, 35)                 # 头：中心 x、y，半宽、半高
BUMPS = ((115, 226), (165, 226))          # 眼睛鼓包
BUMP_R = (19.5, 18.5)
EYES = (115, 165)
EYE_Y = 227
BODY = (140, 330, 62, 47)
HAUNCHES = ((88, 352), (192, 352))        # 折起来的大腿
FEET = (75, 205)


@sprite("pad")
def _pad():
    fur, det = layer(), layer()
    # 荷叶：从 75° 顺时针绕到 415°（= 55°），右下角留一个缺口
    poly(ImageDraw.Draw(fur), [(160, 390)] + arc_pts(140, 386, 112, 19, 75, 415, 100), PAD)
    for a in (160, 198, 236, 274, 312, 350, 22):
        x, y = arc_pts(140, 386, 101, 15.5, a, a, 1)[0]
        running_stitch(det, [(158, 389), (x, y)], PAD_VEIN, width=1.6, dash=4, gap=3.4)
    for a in range(0, 360, 72):
        r = math.radians(a - 90)
        wool_ball(det, 42 + 5.6 * math.cos(r), 385 + 5.6 * math.sin(r), 5, 5, FLOWER)
    wool_ball(det, 42, 385, 3.3, 3.3, FLOWER_MID)
    return {"fur": fur, "det": det}


@sprite("frog-shadow")
def _frog_shadow():
    g = layer()
    ell(ImageDraw.Draw(g), 140, 384, 86, 9, (20, 60, 36, 160))
    return {"soft": g, "blur": 3}


@sprite("body")
def _body():
    fur, det, fine = layer(), layer(), layer()
    d = ImageDraw.Draw(fur)
    # 圆滚滚的身体 + 奶油色肚皮
    ell(d, *BODY, GREEN)
    ell(d, 140, 338, 42, 35, BELLY)
    # 两条折起来的后腿：圆圆的大腿，脚丫朝前踩在荷叶上
    for (hx, hy), fx in zip(HAUNCHES, FEET):
        ell(d, hx, hy, 29, 25, GREEN)
        ell(d, fx, 381, 19, 7.5, GREEN)
        for dx in (-10, -3.5, 3.5, 10):
            ell(d, fx + dx, 386, 3.6, 3.3, GREEN_TIP)
    for x, y, r in ((76, 343, 3.8), (95, 364, 2.8), (204, 343, 3.8), (185, 364, 2.8)):
        ell(d, x, y, r, r * 0.85, GREEN_DARK)
    # 吉他（局部坐标：琴身中心在原点，琴颈朝右）
    poly(d, guitar_local(circle_pts(0, 0, 30)), GUITAR)
    poly(d, guitar_local(circle_pts(36, 0, 22.5)), GUITAR)
    poly(d, guitar_local([(52, -5.5), (124, -5.5), (124, 5.5), (52, 5.5)]), NECK)
    poly(d, guitar_local(rrect_pts(120, -9.5, 144, 9.5, 5)), HEADSTOCK)
    poly(d, guitar_local(circle_pts(34, 0, 9)), HOLE)
    # 按住琴颈的手
    sh = layer()
    ell(ImageDraw.Draw(sh), 204, 307, 11, 8, (30, 50, 20, 140))
    fur.alpha_composite(sh.filter(ImageFilter.GaussianBlur(2 * SS)))
    d = ImageDraw.Draw(fur)
    thick_line(d, [(182, 300), (200, 302)], 13, GREEN)
    ell(d, 203, 302, 10, 9, GREEN)
    for x, y in ((197, 309.5), (203.5, 311), (210, 308.5)):
        ell(d, x, y, 3.8, 3.6, GREEN_TIP)
    # 小零件：弦钮、琴桥、音孔缝线
    for px, py in ((127, -12.5), (137, -12.5), (127, 12.5), (137, 12.5)):
        x, y = guitar_local([(px, py)])[0]
        wool_ball(det, x, y, 3.1, 3.1, PEG)
    poly(ImageDraw.Draw(det), guitar_local([(-17, -8.5), (-11, -8.5), (-11, 8.5), (-17, 8.5)]), HEADSTOCK)
    running_stitch(det, guitar_local(circle_pts(34, 0, 12.8, 60)), GUITAR_STITCH, width=1.7, dash=3, gap=2.8)
    running_stitch(det, guitar_local(arc_pts(0, 0, 25, 25, 60, 300, 50)), lighten(GUITAR, 36), width=1.6, dash=3, gap=3)
    # 琴弦和品丝：毛少一点，免得糊掉
    fd = ImageDraw.Draw(fine)
    for x in (64, 75, 86, 96, 105, 113):
        fd.line([tuple(P(*p)) for p in guitar_local([(x, -5), (x, 5)])], fill=FRET, width=int(1.1 * SS))
    for y in (-3.6, -1.2, 1.2, 3.6):
        fd.line([tuple(P(*p)) for p in guitar_local([(-14, y), (121, y)])], fill=STRING, width=int(0.95 * SS))
    return {"fur": fur, "det": det, "fine": fine}


@sprite("arm")
def _arm():
    fur = layer()
    sh = layer()
    ell(ImageDraw.Draw(sh), 125, 341, 13, 7, (40, 30, 20, 130))
    fur.alpha_composite(sh.filter(ImageFilter.GaussianBlur(2 * SS)))
    d = ImageDraw.Draw(fur)
    thick_line(d, bezier((98, 303), (104, 326), (120, 334)), 13, GREEN)
    ell(d, 124, 336, 11, 8.5, GREEN)
    for dx in (-8, -2.5, 3, 8.5):
        ell(d, 124 + dx, 341.5, 3.7, 3.4, GREEN_TIP)
    return {"fur": fur}


@sprite("head")
def _head():
    fur = layer()
    d = ImageDraw.Draw(fur)
    for bx, by in BUMPS:
        ell(d, bx, by, *BUMP_R, GREEN)
    hx, hy, rx, ry = HEAD
    ell(d, hx, hy, rx, ry, GREEN)
    # 腮红挨着嘴巴，五官往中间收
    ell(d, 109, 263, 8.5, 5.2, BLUSH)
    ell(d, 171, 263, 8.5, 5.2, BLUSH)
    return {"fur": fur}


@sprite("eyes")
def _eyes():
    det = layer()
    for cx in EYES:
        wool_ball(det, cx, EYE_Y, 9.5, 10.2, BEAD)
        wool_ball(det, cx - 3.2, EYE_Y - 3.8, 3.1, 3.1, (252, 252, 250))
        wool_ball(det, cx + 3.4, EYE_Y + 4.2, 1.3, 1.3, (236, 236, 236))
    return {"det": det}


@sprite("eyes-closed")
def _eyes_closed():
    det = layer()
    for cx in EYES:
        stitch(det, arc_pts(cx, EYE_Y - 1, 8.5, 5.5, 15, 165), BEAD, width=2.6)
    return {"det": det}


@sprite("eyes-happy")
def _eyes_happy():
    det = layer()
    for cx in EYES:
        stitch(det, arc_pts(cx, EYE_Y + 5, 8.5, 7.5, 200, 340), BEAD, width=2.8)
    return {"det": det}


@sprite("mouth-smile")
def _mouth_smile():
    det = layer()
    stitch(det, arc_pts(140, 258, 9, 6.5, 20, 160), MOUTH, width=2.6, step=2.2)
    return {"det": det}


@sprite("mouth-happy")
def _mouth_happy():
    det = layer()
    poly(ImageDraw.Draw(det), arc_pts(140, 259, 10, 10, 0, 180, 40), MOUTH_IN)
    mask = layer()
    poly(ImageDraw.Draw(mask), arc_pts(140, 259, 9.2, 9.2, 0, 180, 40), (255, 255, 255, 255))
    tongue = layer()
    ell(ImageDraw.Draw(tongue), 140, 267.5, 6, 3.6, TONGUE)
    tongue.putalpha(Image.fromarray(np.minimum(np.asarray(tongue.getchannel("A")), np.asarray(mask.getchannel("A")))))
    det.alpha_composite(tongue)
    return {"det": det}


@sprite("mouth-frown")
def _mouth_frown():
    det = layer()
    stitch(det, arc_pts(140, 267, 7.5, 5, 200, 340), MOUTH, width=2.6, step=2.2)
    return {"det": det}


@sprite("mouth-o")
def _mouth_o():
    det = layer()
    wool_ball(det, 140, 263, 3.9, 4.7, MOUTH_IN)
    return {"det": det}


@sprite("blush-glow")
def _blush_glow():
    g = layer()
    d = ImageDraw.Draw(g)
    ell(d, 109, 264, 11, 7, BLUSH + (200,))
    ell(d, 171, 264, 11, 7, BLUSH + (200,))
    return {"soft": g, "blur": 3.5}


@sprite("sweat")
def _sweat():
    det = layer()
    drop = cubic((195, 210), (191, 217), (189, 221), (189, 224.5)) + cubic((189, 224.5), (189, 228.5), (192, 231.5), (195, 231.5)) \
        + cubic((195, 231.5), (198, 231.5), (201, 228.5), (201, 224.5)) + cubic((201, 224.5), (201, 221), (199, 217), (195, 210))
    poly(ImageDraw.Draw(det), drop, DROP)
    wool_ball(det, 193, 224, 1.5, 2.4, (255, 255, 255))
    return {"det": det}


for _name, (_x, _y, _s, _c) in {
    "note1": (76, 312, 1.45, FLOWER),
    "note2": (54, 330, 1.25, FLOWER_MID),
    "note3": (88, 294, 1.15, (150, 200, 234)),
}.items():
    def _mk(x=_x, y=_y, s=_s, c=_c):
        det = layer()
        note_glyph(det, x, y, s, c)
        return {"det": det, "det_warp": 0.7}
    sprite(_name)(_mk)


# 音名牌上的字：字母有两个位置（没有升号 / 有升号时往左挪一点）
for _L in "CDEFGAB":
    for _shift, _suffix in ((0, ""), (-4, "-s")):
        def _mk(L=_L, sh=_shift):
            det = layer()
            text(det, 137 + sh, 85, L, 40, INK)
            return {"det": det, "det_warp": 0.55, "contrast": 0.18}
        sprite(f"letter-{_L}{_suffix}")(_mk)


@sprite("sharp")
def _sharp():
    det = layer()
    text(det, 148.5, 63, "#", 18, INK)
    return {"det": det, "det_warp": 0.5, "contrast": 0.18}


for _n in "123456":
    for _shift, _suffix in ((0, ""), (-4, "-s")):
        def _mk(n=_n, sh=_shift):
            det = layer()
            text(det, 155 + sh, 93, n, 14, INK)
            return {"det": det, "det_warp": 0.45, "contrast": 0.16}
        sprite(f"octave-{_n}{_suffix}")(_mk)


@sprite("badge-idle")
def _badge_idle():
    det = layer()
    note_glyph(det, 131.5, 85, 2.3, INK)
    return {"det": det, "det_warp": 0.6}


CHIP_POS = [(36, 80), (61, 74), (86, 70), (194, 70), (219, 74), (244, 80)]
for _i, _lab in enumerate("EADGBe"):
    for _state, _col in (("", CHIP), ("-locked", CHIP_LOCKED), ("-hot", CHIP_HOT)):
        def _mk(i=_i, lab=_lab, state=_state, col=_col):
            fur, det = layer(), layer()
            x, y = CHIP_POS[i]
            ell(ImageDraw.Draw(fur), x, y, 11.5, 11.5, col)
            if state == "-locked":
                running_stitch(det, circle_pts(x, y, 9, 40), (255, 250, 236), width=1.4, dash=2.4, gap=2.2)
            text(det, x, y + 4.8, lab, 13.5, INK)
            return {"fur": fur, "det": det, "det_warp": 0.5, "fuzz": 0.8}
        sprite(f"chip{_i}{_state}")(_mk)


@sprite("btn-pin")
def _btn_pin():
    fur, det = layer(), layer()
    ell(ImageDraw.Draw(fur), 38, 38, 9.5, 9.5, (204, 228, 190))
    stitch(det, [(38, 32.5), (38, 40.5)], (74, 58, 46), width=2.0, step=2)
    wool_ball(det, 38, 43.2, 1.4, 1.4, (74, 58, 46))
    return {"fur": fur, "det": det, "det_warp": 0.4, "fuzz": 0.7}


@sprite("btn-close")
def _btn_close():
    fur, det = layer(), layer()
    ell(ImageDraw.Draw(fur), 242, 38, 9.5, 9.5, (242, 182, 166))
    stitch(det, [(238.2, 34.2), (245.8, 41.8)], (74, 58, 46), width=2.0, step=2)
    stitch(det, [(245.8, 34.2), (238.2, 41.8)], (74, 58, 46), width=2.0, step=2)
    return {"fur": fur, "det": det, "det_warp": 0.4, "fuzz": 0.7}


# ---------- 渲染 ----------
def render(spec):
    out = Image.new("RGBA", (PT_W * 2, PT_H * 2), (0, 0, 0, 0))
    if "soft" in spec:
        return soft(to2x(spec["soft"]), spec.get("blur", 4))
    if "fur" in spec and has_ink(spec["fur"]):
        out.alpha_composite(felt_sprite(to2x(spec["fur"]), fuzz=spec.get("fuzz", 1.3)))
    if "det" in spec and has_ink(spec["det"]):
        out.alpha_composite(felt_detail(to2x(spec["det"]), warp=spec.get("det_warp", 0.95),
                                        contrast=spec.get("contrast", 0.24)))
    if "fine" in spec and has_ink(spec["fine"]):
        out.alpha_composite(felt_detail(to2x(spec["fine"]), warp=0.3, contrast=0.08))
    if spec.get("shadow"):
        a = out.getchannel("A")
        sh = Image.new("RGBA", out.size, (58, 40, 24, 0))
        sh.putalpha(a.point(lambda v: int(v * 0.32)))
        sh = sh.transform(sh.size, Image.AFFINE, (1, 0, 0, 0, 1, -6), resample=Image.BILINEAR)
        sh = sh.filter(ImageFilter.GaussianBlur(9))
        sh.alpha_composite(out)
        out = sh
    return out


def save_png256(img, path):
    """压成 256 色 PNG（体积小很多）。单独留一个全透明的颜色，免得透明的地方被量化成淡淡的灰。"""
    alpha = np.asarray(img.getchannel("A"))
    q = img.quantize(255, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG)
    pal = q.getpalette("RGBA")
    pal = pal + [0, 0, 0, 0] * (256 - len(pal) // 4)
    pal[255 * 4:256 * 4] = [0, 0, 0, 0]
    idx = np.array(q)
    idx[alpha < 4] = 255
    out = Image.fromarray(idx.astype(np.uint8), "P")
    out.putpalette(pal, "RGBA")
    out.save(path, optimize=True)


def main():
    os.makedirs(OUT, exist_ok=True)
    only = sys.argv[1:]
    manifest = {}
    if os.path.exists(SPRITES_JS) and only:
        with open(SPRITES_JS, encoding="utf-8") as f:
            manifest = json.loads(f.read().split("=", 1)[1].rstrip().rstrip(";"))
    for name, fn in SPRITES.items():
        if only and name not in only:
            continue
        im = render(fn())
        bbox = im.getchannel("A").point(lambda v: 255 if v > 3 else 0).getbbox()
        if not bbox:
            print("empty", name)
            continue
        x0, y0, x1, y1 = bbox
        x0, y0 = max(0, x0 - 2) & ~1, max(0, y0 - 2) & ~1     # 对齐到整 pt
        x1, y1 = min(im.width, x1 + 3), min(im.height, y1 + 3)
        x1 += (x1 - x0) % 2
        y1 += (y1 - y0) % 2
        crop = im.crop((x0, y0, x1, y1))
        save_png256(crop, os.path.join(OUT, name + ".png"))
        manifest[name] = [x0 // 2, y0 // 2, (x1 - x0) // 2, (y1 - y0) // 2]
        print(f"wrote {name:16s} {manifest[name]}")
    with open(SPRITES_JS, "w", encoding="utf-8") as f:
        f.write("// 由 tools/draw_tuner.py 生成：每张毛毡图在小窗里的位置 [x, y, 宽, 高]（pt）\n")
        f.write("export const SPRITES = " + json.dumps(manifest, indent=1) + ";\n")


if __name__ == "__main__":
    main()
