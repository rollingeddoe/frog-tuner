"""CPU reference of the felt shader. Same passes and math as Shaders.metal.

Passes (all in 'point' space = capture resolution):
  1. kuwahara   C -> A        flat, wool-patch colours with kept edges
  2. edge       A -> E        colour gradient magnitude
  3. blurH/V    E -> Hgt      soft 'pillow' height (1 - blurred edges)
  4. final      A,Hgt -> out  fibre-warped sampling, fibre texture, pillow lighting
"""
import sys
import numpy as np
import cv2

U32 = np.uint32


def hash2(ix, iy):
    """Integer hash of two int lattice coords -> float in [0,1). Mirrors hash2() in MSL."""
    x = (ix.astype(np.int64) + 32768).astype(U32)
    y = (iy.astype(np.int64) + 32768).astype(U32)
    with np.errstate(over="ignore"):
        h = x * U32(374761393) + y * U32(668265263)
        h = (h ^ (h >> U32(13))) * U32(1274126177)
        h = h ^ (h >> U32(16))
    return (h >> U32(8)).astype(np.float32) / np.float32(16777216.0)


def vnoise(x, y):
    """Value noise, smoothstep interpolation. Mirrors vnoise() in MSL."""
    ix, iy = np.floor(x), np.floor(y)
    fx, fy = x - ix, y - iy
    ix, iy = ix.astype(np.int64), iy.astype(np.int64)
    a = hash2(ix, iy)
    b = hash2(ix + 1, iy)
    c = hash2(ix, iy + 1)
    d = hash2(ix + 1, iy + 1)
    ux = fx * fx * (3 - 2 * fx)
    uy = fy * fy * (3 - 2 * fy)
    return (a + (b - a) * ux) + ((c + (d - c) * ux) - (a + (b - a) * ux)) * uy


FIB_MEAN, FIB_STD = 0.413, 0.153
ANGLES = [0.35, 1.20, 2.05, 2.75]


def fibers(px, py, warp_amp):
    """Returns (fibre brightness 0..1, warp dx, warp dy) in points."""
    # slow curl so strands bend like real wool
    cx = (vnoise(px * 0.045, py * 0.045) - 0.5) * 14.0
    cy = (vnoise(px * 0.045 + 19.7, py * 0.045 + 7.3) - 0.5) * 14.0
    qx0, qy0 = px + cx, py + cy
    fsum = np.zeros_like(px)
    wx = np.zeros_like(px)
    wy = np.zeros_like(px)
    for i, a in enumerate(ANGLES):
        ca, sa = np.cos(a), np.sin(a)
        u = ca * qx0 + sa * qy0     # along the strand
        v = -sa * qx0 + ca * qy0    # across the strand
        n = vnoise(v * 0.85 + i * 31.0, u * 0.075 + i * 17.0)
        s = np.clip((n - 0.30) / 0.55, 0, 1)
        s = s * s * (3 - 2 * s)
        fsum += s
        # displace sampling along strand direction -> hairy edges
        k = (n - 0.5) * 2.0 * warp_amp
        wx += ca * k
        wy += sa * k
    fib = fsum / len(ANGLES)
    grain = vnoise(px * 1.7, py * 1.7)
    fib = fib * 0.8 + grain * 0.2
    return fib, wx * 0.5, wy * 0.5


def kuwahara(img, r):
    k = r + 1
    mean = cv2.blur(img, (k, k), borderType=cv2.BORDER_REFLECT)
    sq = cv2.blur(img * img, (k, k), borderType=cv2.BORDER_REFLECT)
    var = (sq - mean * mean).sum(axis=2)
    H, W = var.shape
    # cv2.blur with even kernel anchors at centre (k//2); compute quadrant centres via shifts
    pad = r + 2
    meanp = np.pad(mean, ((pad, pad), (pad, pad), (0, 0)), mode="edge")
    varp = np.pad(var, ((pad, pad), (pad, pad)), mode="edge")
    best = np.full((H, W), np.inf, np.float32)
    out = np.zeros_like(img)
    a = k // 2  # anchor offset of window start relative to centre in cv2
    for oy, ox in [(-r, -r), (-r, 0), (0, -r), (0, 0)]:
        # window covering [y+oy, y+oy+r] -> cv2 centre at y+oy+a
        sy, sx = oy + a, ox + a
        v = varp[pad + sy:pad + sy + H, pad + sx:pad + sx + W]
        m = meanp[pad + sy:pad + sy + H, pad + sx:pad + sx + W]
        sel = v < best
        best = np.where(sel, v, best)
        out = np.where(sel[..., None], m, out)
    return out


def bilinear(img, x, y):
    return cv2.remap(img, x.astype(np.float32), y.astype(np.float32), cv2.INTER_LINEAR,
                     borderMode=cv2.BORDER_REPLICATE)


def felt(img, strength=0.6, out_scale=1):
    """img float32 RGB 0..1 at capture (point) resolution."""
    s = strength
    r = 2
    warp_amp = 0.8 + 2.6 * s
    fiber_c = 0.035 + 0.06 * s
    poster = 0.0 if s < 0.25 else min(1.0, (s - 0.25) / 0.5) * 0.5
    levels = 12.0
    bump = 2.5 + 4.0 * s
    blur_sigma = 3.0

    K = kuwahara(img, r)
    # keep thin details (text, icons' glyphs) that Kuwahara would erase
    diff = np.abs(img - K).max(axis=2, keepdims=True)
    keep = np.clip((diff - 0.06) / 0.16, 0, 1)
    keep = keep * keep * (3 - 2 * keep) * (1.0 - 0.75 * s * s)
    A = K + (img - K) * keep

    # edge magnitude (colour Sobel)
    gx = cv2.Sobel(A, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(A, cv2.CV_32F, 0, 1, ksize=3)
    E = np.sqrt((gx * gx + gy * gy).sum(axis=2)) * 0.25
    E = np.clip(E * 2.2, 0, 1)
    # separable gaussian (9 taps each way in the shader)
    B = cv2.GaussianBlur(E, (0, 0), blur_sigma)
    Hgt = 1.0 - np.clip(B * 1.6, 0, 1)

    h, w = img.shape[:2]
    H2, W2 = h * out_scale, w * out_scale
    py, px = np.mgrid[0:H2, 0:W2].astype(np.float32)
    px = (px + 0.5) / out_scale
    py = (py + 0.5) / out_scale

    fib, wx, wy = fibers(px, py, warp_amp)
    c = bilinear(A, px + wx - 0.5, py + wy - 0.5)

    # pillow normal from height map
    hl = bilinear(Hgt, px - 1.5, py - 0.5)
    hr = bilinear(Hgt, px + 0.5, py - 0.5)
    hu = bilinear(Hgt, px - 0.5, py - 1.5)
    hd = bilinear(Hgt, px - 0.5, py + 0.5)
    hc = bilinear(Hgt, px - 0.5, py - 0.5)
    nx = -(hr - hl) * bump
    ny = -(hd - hu) * bump
    nz = np.ones_like(nx)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    L = np.array([-0.45, -0.6, 1.0], np.float32)
    L /= np.linalg.norm(L)
    diff = (nx * L[0] + ny * L[1] + nz * L[2]) * inv
    shade = 0.80 + 0.20 * (diff / L[2])          # flat surface -> 1.0
    ao = 1.0 - (1.0 - hc) * (0.35 * s)           # creases between felt pieces

    # colour: soft posterise, wool-ish saturation, lifted blacks
    q = np.round(c * levels) / levels
    c = c + (q - c) * poster
    lum = (c * np.array([0.299, 0.587, 0.114], np.float32)).sum(axis=2, keepdims=True)
    c = lum + (c - lum) * (1.0 + 0.12 * s)
    c = c * (1.0 - 0.10 * s) + 0.05 * s

    f = fib[..., None]
    fz = (f - FIB_MEAN) / FIB_STD
    c = c * (1.0 + fiber_c * fz)
    sheen = np.clip((f - 0.72) / 0.28, 0, 1)
    c = c + sheen * (0.06 * s)
    c = c * (shade * ao)[..., None]
    return np.clip(c, 0, 1)


if __name__ == "__main__":
    src = sys.argv[1]
    out = sys.argv[2]
    st = float(sys.argv[3]) if len(sys.argv) > 3 else 0.6
    sc = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    im = cv2.imread(src)[:, :, ::-1].astype(np.float32) / 255.0
    res = felt(im, st, sc)
    cv2.imwrite(out, (res[:, :, ::-1] * 255 + 0.5).astype(np.uint8))
