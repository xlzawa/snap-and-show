"""开发用自检：不接手机，用合成帧把主界面/二维码/展示窗各跑一遍并截图。

用法：.venv\\Scripts\\python.exe dev_smoke_ui.py [--no-capture]
产出：docs/ui-qr.png、docs/ui-main.png、docs/ui-photo.png

截图走 PrintWindow，不抢焦点、不受别的窗口遮挡影响，避免把桌面前台
的浏览器截进来。
"""

from __future__ import annotations

import ctypes
import sys
import time
import tkinter as tk
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

import app as appmod
import config
from audio import Audio

OUT = Path(__file__).resolve().parent / "docs"

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
gdi32.CreateCompatibleBitmap.restype = ctypes.c_void_p
gdi32.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.restype = ctypes.c_void_p
gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
gdi32.GetDIBits.argtypes = [
    ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint,
    ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint,
]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowDC.restype = ctypes.c_void_p
user32.GetWindowDC.argtypes = [wintypes.HWND]
user32.ReleaseDC.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.PrintWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_uint]


def grab_hwnd(hwnd: int, path: Path) -> tuple[int, int]:
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w = max(1, rect.right - rect.left)
    h = max(1, rect.bottom - rect.top)

    hdc = user32.GetWindowDC(hwnd)
    mem = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mem, bmp)
    try:
        # 2 = PW_RENDERFULLCONTENT，能抓到 DirectComposition 的 Tk 窗口
        user32.PrintWindow(hwnd, mem, 2)
        bi = BITMAPINFOHEADER()
        bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.biWidth = w
        bi.biHeight = -h  # 负数 = 自上而下
        bi.biPlanes = 1
        bi.biBitCount = 32
        bi.biCompression = 0
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bi), 0)
        img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
        path.parent.mkdir(parents=True, exist_ok=True)
        img.save(path)
    finally:
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(hwnd, hdc)
    return w, h


def grab(widget: tk.Misc, path: Path) -> None:
    widget.update_idletasks()
    widget.update()
    w, h = grab_hwnd(int(widget.winfo_id()), path)
    print(f"[shot] {path.name} {w}x{h}", flush=True)


class FakeSource:
    """冒充 CameraSource：帧由本地合成，其余接口签名保持一致。"""

    def __init__(self) -> None:
        self.phone_url = f"https://192.168.137.1:{config.PORT}/phone"
        self._streaming = False
        self._frame: Image.Image | None = None
        self.frames_decoded = 0
        self.last_frame_at: float | None = None

    @property
    def is_streaming(self) -> bool:
        return self._streaming

    def latest_frame(self) -> Image.Image | None:
        return self._frame if self._streaming else None

    def describe(self) -> str:
        if not self._streaming:
            return ""
        return "1280×720 · 25 fps · 12 帧 · 最近 0.1s 前"

    def feed(self, frame: Image.Image) -> None:
        self._streaming = True
        self._frame = frame
        self.frames_decoded += 1
        self.last_frame_at = time.monotonic()

    def stop(self) -> None:
        self._streaming = False


def synthetic_frame() -> Image.Image:
    w, h = 1280, 720
    img = Image.new("RGB", (w, h), (24, 26, 34))
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=(int(30 + 60 * t), int(34 + 40 * t), int(58 + 90 * t)))
    d.rounded_rectangle([40, 40, w - 40, h - 40], radius=18, outline=(90, 220, 150), width=6)
    d.text((90, 100), "SYNTHETIC FRAME 1280x720", fill=(240, 240, 255))
    d.text((90, 140), "dev_smoke_ui.py", fill=(180, 200, 230))
    d.text((90, 180), datetime.now().strftime("%Y-%m-%d %H:%M:%S"), fill=(180, 200, 230))
    return img


def main() -> int:
    do_capture = "--no-capture" not in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)

    audio = Audio()
    audio.start()
    source = FakeSource()

    root = tk.Tk()
    root.geometry("1100x760+40+40")
    ui = appmod.SnapApp(root, source, audio, firewall_ok=True)

    def step_qr() -> None:
        grab(root, OUT / "ui-qr.png")
        source.feed(synthetic_frame())
        root.after(500, step_main)

    def step_main() -> None:
        grab(root, OUT / "ui-main.png")
        root.after(300, step_rotate)

    def step_rotate() -> None:
        ui._rotate(90)          # 右旋，验证预览变成竖图
        root.after(400, step_rot_shot)

    def step_rot_shot() -> None:
        grab(root, OUT / "ui-rotated.png")
        if do_capture:
            ui._capture()       # 存图应跟随旋转，得到竖版 JPEG
            root.after(1000, step_photo)
        else:
            root.after(200, finish)

    def step_photo() -> None:
        if ui._viewers:
            grab(ui._viewers[0].win, OUT / "ui-photo.png")
        root.after(400, finish)

    def finish() -> None:
        for v in list(ui._viewers):
            v.close()
        ui.close()

    root.after(800, step_qr)
    root.after(15000, lambda: (print("[warn] watchdog", flush=True), finish()))

    t0 = time.time()
    print("smoke running ...", flush=True)
    root.mainloop()
    print(f"smoke done in {time.time() - t0:.1f}s, frames={source.frames_decoded}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
