"""生成程序图标 assets/app.ico（可重复运行）。

用法：.venv\\Scripts\\python.exe tools\\make_icon.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "assets" / "app.ico"
SIZES = [16, 24, 32, 48, 64, 128, 256]

BG_TOP = (31, 111, 235)      # 蓝
BG_BOTTOM = (22, 163, 74)    # 绿
BODY = (245, 247, 250)
LENS = (23, 23, 28)
GLINT = (140, 200, 255)


def draw_icon(size: int) -> Image.Image:
    scale = 8 if size < 64 else 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    # 圆角底 + 竖直渐变
    grad = Image.new("RGB", (1, s))
    for y in range(s):
        t = y / max(1, s - 1)
        grad.putpixel(
            (0, y),
            (
                int(BG_TOP[0] + (BG_BOTTOM[0] - BG_TOP[0]) * t),
                int(BG_TOP[1] + (BG_BOTTOM[1] - BG_TOP[1]) * t),
                int(BG_TOP[2] + (BG_BOTTOM[2] - BG_TOP[2]) * t),
            ),
        )
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.23), fill=255)
    img.paste(grad.resize((s, s)), (0, 0), mask)

    d = ImageDraw.Draw(img)
    # 相机机身
    left, top, right, bottom = s * 0.16, s * 0.30, s * 0.84, s * 0.76
    d.rounded_rectangle([left, top, right, bottom], radius=s * 0.09, fill=BODY)
    # 顶部取景凸起
    d.rounded_rectangle(
        [s * 0.36, s * 0.21, s * 0.62, s * 0.33], radius=s * 0.04, fill=BODY
    )
    # 镜头
    cx, cy, r = s * 0.50, s * 0.53, s * 0.155
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=LENS)
    d.ellipse([cx - r * 0.55, cy - r * 0.55, cx + r * 0.55, cy + r * 0.55], fill=(60, 70, 90))
    # 高光
    d.ellipse(
        [cx - r * 0.52, cy - r * 0.60, cx - r * 0.12, cy - r * 0.20], fill=GLINT
    )
    # 闪光灯
    d.ellipse([s * 0.70, s * 0.36, s * 0.78, s * 0.44], fill=(255, 214, 102))

    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    frames = [draw_icon(n) for n in SIZES]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    frames[-1].save(OUT, format="ICO", sizes=[(n, n) for n in SIZES])
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes, sizes={SIZES})")


if __name__ == "__main__":
    main()
