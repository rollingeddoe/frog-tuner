"""App 图标：奶油色圆角底 + 抱着吉他的毛毡小青蛙半身像（风格和 typing-cat 的图标一样）。
运行：python3 tools/draw_icon.py   然后：npx tauri icon app-icon.png   生成各个尺寸
"""
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import draw_tuner as T  # noqa: E402

ICON_PT = 256
K = 1.15                      # 青蛙放大倍数
FROG_TOP = 202                # 场景里眼睛鼓包顶部往上一点
SS = T.SS


def merge(parts, key):
    out = T.layer()
    for p in parts:
        if key in p:
            out.alpha_composite(p[key])
    return out


def to_icon(img):
    """场景坐标（280×430pt）→ 图标坐标（256×256pt），以青蛙为中心放大。"""
    a = 1 / K
    c = SS * 140 - (SS * 128) * a
    f = SS * FROG_TOP - (SS * 40) * a
    return img.transform((ICON_PT * SS, ICON_PT * SS), Image.AFFINE, (a, 0, c, 0, a, f), resample=Image.BICUBIC)


def main():
    # 先在场景坐标里画（复用小窗里的同一只青蛙）
    body, arm, head = T._body(), T._arm(), T._head()
    eyes, smile = T._eyes(), T._mouth_smile()
    fur = merge([body, arm, head], "fur")
    det = merge([body, head, eyes, smile], "det")
    fine = merge([body], "fine")
    fur, det, fine = to_icon(fur), to_icon(det), to_icon(fine)

    # 再按图标大小“毡”一遍
    T.PT_W = T.PT_H = ICON_PT
    frog = T.felt_sprite(T.to2x(fur))
    frog.alpha_composite(T.felt_detail(T.to2x(det)))
    frog.alpha_composite(T.felt_detail(T.to2x(fine), warp=0.3, contrast=0.08))

    size = ICON_PT * 2
    card = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    box = (52, 52, size - 52, size - 52)
    ImageDraw.Draw(card).rounded_rectangle(box, radius=92, fill=(238, 229, 212, 255))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=92, fill=255)
    frog.putalpha(Image.fromarray(np.minimum(np.asarray(frog.getchannel("A")), np.asarray(mask))))
    card.alpha_composite(frog)

    out = card.resize((1024, 1024), Image.LANCZOS)
    path = os.path.join(T.ROOT, "app-icon.png")
    out.save(path)
    print("wrote", os.path.abspath(path))


if __name__ == "__main__":
    main()
