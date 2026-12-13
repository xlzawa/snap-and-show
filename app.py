"""手机摄像头拍照展示工具 —— 主程序。

启动顺序有讲究：
0. 先请求管理员权限（UAC 只在这一步弹一次，之后防火墙/热点都不用再提权）；
1. 再放行防火墙（需要 UAC 的都在这一步做，别等手机连上来才卡住）；
2. 再起音频与摄像头服务（端口从这一步开始被监听）；
3. 最后建界面，界面首屏就是二维码，手机扫完自动切预览。
"""

from __future__ import annotations

import ctypes
import logging
import logging.handlers
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk

from PIL import Image, ImageTk

import config
import hotspot
from audio import Audio
from video_source import CameraSource

try:  # 二维码不是硬依赖，缺了只影响首屏引导
    import segno
except Exception:  # noqa: BLE001
    segno = None

log = logging.getLogger("snap-and-show")

BG = "#101014"
PANEL_BG = "#17171c"
FG = "#e8e8ee"
FG_DIM = "#8b8b96"
ACCENT = "#2f9e5f"
FONT = ("Microsoft YaHei UI", 10)
FONT_TITLE = ("Microsoft YaHei UI", 13, "bold")
FONT_CAPTURE = ("Microsoft YaHei UI", 14, "bold")


# --------------------------------------------------------------------------- #
# 工具
# --------------------------------------------------------------------------- #
def fit_image(image: Image.Image, box_w: int, box_h: int) -> Image.Image | None:
    """等比缩放进 box，不裁剪也不拉伸。"""
    if box_w <= 1 or box_h <= 1:
        return None
    scale = min(box_w / image.width, box_h / image.height)
    size = (max(1, int(image.width * scale)), max(1, int(image.height * scale)))
    if size == image.size:
        return image.copy()
    return image.resize(size, Image.BILINEAR)


def make_qr_image(data: str, max_size: int = config.QR_MAX_SIZE) -> Image.Image | None:
    if segno is None:
        return None
    try:
        qr = segno.make(data, error="m")
        import io

        buf = io.BytesIO()
        qr.save(buf, kind="png", scale=12, border=2, dark="#ffffff", light="#17171c")
        buf.seek(0)
        img = Image.open(buf).convert("RGB")
        if img.width > max_size:
            img = img.resize((max_size, max_size), Image.NEAREST)
        return img
    except Exception:  # noqa: BLE001
        log.exception("failed to build QR code")
        return None


# --------------------------------------------------------------------------- #
# 全屏展示窗
# --------------------------------------------------------------------------- #
class PhotoWindow:
    """置顶、最大化（有边框）的照片展示窗；关闭按钮在屏幕正下方。"""

    def __init__(self, master: tk.Misc, image: Image.Image, title: str, on_closed) -> None:
        self._image = image
        self._on_closed = on_closed
        self._closed = False

        self.win = tk.Toplevel(master)
        self.win.title(title)
        self.win.configure(bg="#000000")
        self.win.attributes("-topmost", True)
        sw, sh = master.winfo_screenwidth(), master.winfo_screenheight()
        self.win.geometry(f"{sw}x{sh}+0+0")

        self.footer = tk.Frame(self.win, bg="#0b0b0f", height=76)
        self.footer.pack(side="bottom", fill="x")
        self.footer.pack_propagate(False)

        self.btn_close = tk.Button(
            self.footer,
            text="关闭  (Esc)",
            command=self.close,
            font=("Microsoft YaHei UI", 12, "bold"),
            bg="#2a2a33",
            fg=FG,
            activebackground="#3a3a46",
            activeforeground="#ffffff",
            relief="flat",
            padx=36,
            pady=8,
            cursor="hand2",
        )
        self.btn_close.pack(expand=True)

        self.body = tk.Frame(self.win, bg="#000000")
        self.body.pack(side="top", fill="both", expand=True)

        self.label = tk.Label(self.body, bg="#000000")
        self.label.pack(fill="both", expand=True)
        self.label.bind("<Configure>", lambda _e: self._render())

        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", lambda _e: self.close())
        self.win.after(10, self._maximize)
        self.win.after(120, self._render)
        self.win.focus_force()

    def _maximize(self) -> None:
        if not self._closed:
            self.win.state("zoomed")

    def _render(self) -> None:
        if self._closed:
            return
        w = self.label.winfo_width()
        h = self.label.winfo_height()
        img = fit_image(self._image, w, h)
        if img is None:
            return
        self._photo = ImageTk.PhotoImage(img)
        self.label.configure(image=self._photo)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.win.destroy()
        finally:
            self._on_closed()


# --------------------------------------------------------------------------- #
# 主程序
# --------------------------------------------------------------------------- #
class SnapApp:
    def __init__(self, root: tk.Tk, source: CameraSource, audio: Audio, firewall_ok: bool) -> None:
        self.root = root
        self.source = source
        self.audio = audio
        self.firewall_ok = firewall_ok

        self._closed = False
        self._last_frame = None
        self._photo_ref = None          # 防止 ImageTk 被 GC
        self._rendered_box = (0, 0)
        self._rendered_frame = None
        self._rendered_rot = 0
        self._rotation = 0              # 0/90/180/270，预览与存图共用
        self._viewers: list[PhotoWindow] = []
        self._syncing_volume = False
        self._qr_key: str | None = None
        self._hotspot: hotspot.Hotspot | None = None   # None = 还在探测
        self._hotspot_text = ""
        self._hotspot_busy = False
        self._hotspot_checked_at = 0.0

        self._build_ui()
        self._build_qr()
        self._sync_status()
        self._tick()
        self._tick_status()
        self._start_hotspot_check()

    # -- 热点 -------------------------------------------------------------- #
    def _start_hotspot_check(self) -> None:
        """WinRT 调用要几秒，放后台线程，别卡住首屏。"""
        if self._hotspot_busy:
            return
        self._hotspot_busy = True
        self._hotspot_checked_at = time.time()

        def worker() -> None:
            try:
                spot = hotspot.ensure_on() if config.HOTSPOT_ENSURE_ON else hotspot.probe()
            except Exception:  # noqa: BLE001 - 热点失败不能拖垮界面
                log.exception("hotspot check failed")
                spot = hotspot.Hotspot(ok=False, on=False, error="探测失败")
            # 每次都是现读的：日志里能看到这次读到了什么，便于确认不是缓存
            log.info(
                "热点读取：state=%s ssid=%r pass=%s",
                spot.state,
                spot.ssid or "",
                "已读到" if spot.password else "空",
            )
            self._hotspot = spot
            self._hotspot_busy = False

        threading.Thread(target=worker, name="hotspot", daemon=True).start()

    def _hotspot_label_text(self) -> str:
        spot = self._hotspot
        if spot is None:
            return "正在检查电脑热点…"
        if not spot.on:
            # Unknown = WinRT 被挡、又看不出 192.168.137.x，是「读不到」而不是「确定没开」
            if spot.state == "Unknown":
                return "无法读取热点状态（请确认 Windows 移动热点已开启）"
            return "请打开电脑热点！"
        if spot.ssid:
            tail = f"　密码 {spot.password}" if spot.password else ""
            return f"热点 {spot.ssid}{tail}"
        return "热点已开启（名称/密码见 Windows 移动热点设置）"

    # -- 布局 -------------------------------------------------------------- #
    def _build_ui(self) -> None:
        root = self.root
        root.title(config.APP_NAME)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda _e: self._close_top_viewer())
        root.bind("<space>", lambda _e: self._capture())

        # 左侧音量条：只占窗口高度 20%，整体垂直居中
        self.side = tk.Frame(root, bg=PANEL_BG, width=config.VOLUME_PANEL_WIDTH)
        self.side.pack(side="left", fill="y")
        self.side.pack_propagate(False)

        # 侧栏顶部再放一份二维码，宽度跟侧栏一致（手机没扫到中间那份时的备用）
        self.side_qr_label = tk.Label(self.side, bg=PANEL_BG, bd=0)
        self.side_qr_label.pack(side="top", pady=(10, 8))

        side_inner = tk.Frame(self.side, bg=PANEL_BG)
        side_inner.pack(expand=True)

        tk.Label(side_inner, text="音量", bg=PANEL_BG, fg=FG_DIM, font=FONT).pack(side="top", pady=(0, 8))

        self.volume_var = tk.IntVar(value=int(round(self.audio.volume * 100)))
        self.volume_scale = tk.Scale(
            side_inner,
            from_=100,                 # Tk 垂直 Scale 的上端对应 from_，所以 100 在最上
            to=0,
            orient="vertical",
            showvalue=False,
            resolution=1,
            width=16,
            sliderlength=30,
            length=200,
            variable=self.volume_var,
            command=self._on_volume_scale,
            bg="#3b4252",              # 滑块本体颜色，和面板拉开对比
            fg=FG,
            troughcolor="#08080b",
            activebackground="#55617a",
            highlightthickness=0,
            bd=0,
            sliderrelief="raised",
        )
        self.volume_scale.pack(side="top", pady=(0, 6))

        self.volume_value = tk.Label(side_inner, text=f"{self.volume_var.get()}%", bg=PANEL_BG, fg=FG, font=FONT)
        self.volume_value.pack(side="top")

        self.side.bind("<Configure>", self._on_side_resize)

        # 右侧主区
        self.main = tk.Frame(root, bg=BG)
        self.main.pack(side="left", fill="both", expand=True)

        header = tk.Frame(self.main, bg=BG)
        header.pack(side="top", fill="x", padx=16, pady=(10, 6))

        self.dot = tk.Label(header, text="●", bg=BG, fg="#777", font=("Microsoft YaHei UI", 12))
        self.dot.pack(side="left")
        self.status = tk.Label(header, text="启动中…", bg=BG, fg=FG, font=FONT, anchor="w")
        self.status.pack(side="left", padx=(6, 0))

        # 预览区：视频 Label + 二维码浮层
        self.stage = tk.Frame(self.main, bg="#000000")
        self.stage.pack(side="top", fill="both", expand=True, padx=16)

        self.video_label = tk.Label(self.stage, bg="#000000")
        self.video_label.pack(fill="both", expand=True)
        self.video_label.bind("<Configure>", lambda _e: self._render())

        self.qr_overlay = tk.Frame(self.stage, bg="#17171c", padx=26, pady=18)

        # 热点信息在二维码上方：名字 + 密码（WinRT 拿不到时降级成提示）
        self.hotspot_label = tk.Label(
            self.qr_overlay, text="正在检查电脑热点…", bg="#17171c", fg="#d8b25a",
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        self.hotspot_label.pack(side="top", pady=(0, 10))

        self.qr_image_label = tk.Label(self.qr_overlay, bg="#17171c", bd=0)
        self.qr_image_label.pack(side="top", pady=(0, 8))

        tk.Label(
            self.qr_overlay, text="连接电脑热点后", bg="#17171c", fg="#c9c9d4", font=FONT
        ).pack(side="top")

        tk.Label(
            self.qr_overlay, text="手机浏览器打开或扫码：", bg="#17171c", fg=FG_DIM, font=FONT
        ).pack(side="top", pady=(2, 0))

        self.qr_url_label = tk.Label(
            self.qr_overlay, text="", bg="#17171c", fg="#7fb2ff", font=("Consolas", 11, "bold")
        )
        self.qr_url_label.pack(side="top", pady=(3, 8))

        self.qr_hint_label = tk.Label(
            self.qr_overlay,
            text="首次访问点「高级 → 继续前往」跳过自签名证书提示，\n再点 Connect 和 Start camera。手机请保持亮屏、浏览器在前台。",
            bg="#17171c",
            fg="#6f6f7a",
            font=("Microsoft YaHei UI", 9),
            justify="center",
        )
        self.qr_hint_label.pack(side="top")

        # 底部操作条
        self.footer = tk.Frame(self.main, bg=BG)
        self.footer.pack(side="bottom", fill="x", padx=16, pady=(8, 12))

        self.btn_capture = tk.Button(
            self.footer,
            text="拍  摄",
            command=self._capture,
            font=FONT_CAPTURE,
            bg="#26313f",
            fg=FG,
            activebackground="#33455c",
            activeforeground="#ffffff",
            disabledforeground="#5a5a66",
            relief="flat",
            padx=44,
            pady=10,
            cursor="hand2",
        )
        self.btn_capture.pack(side="left")

        self.rot_style = dict(
            font=("Microsoft YaHei UI", 12, "bold"),
            bg="#22222a",
            fg=FG,
            activebackground="#33333d",
            activeforeground="#ffffff",
            disabledforeground="#4d4d57",
            relief="flat",
            padx=16,
            pady=9,
            cursor="hand2",
        )

        self.btn_rot_left = tk.Button(
            self.footer, text="左旋", command=lambda: self._rotate(-90), **self.rot_style
        )
        self.btn_rot_left.pack(side="left", padx=(8, 0))

        self.btn_rot_right = tk.Button(
            self.footer, text="右旋", command=lambda: self._rotate(90), **self.rot_style
        )
        self.btn_rot_right.pack(side="left", padx=(6, 0))

        self.btn_rotate_reset = tk.Button(
            self.footer, text="复位", command=lambda: self._rotate(None),
            font=FONT, bg="#22222a", fg=FG_DIM, activebackground="#33333d",
            activeforeground="#ffffff", relief="flat", padx=12, pady=9, cursor="hand2",
        )
        self.btn_rotate_reset.pack(side="left", padx=(10, 0))

        self.btn_quit = tk.Button(
            self.footer,
            text="退出展示",
            command=self._close_top_viewer,
            font=FONT,
            bg="#22222a",
            fg=FG,
            activebackground="#33333d",
            activeforeground="#ffffff",
            disabledforeground="#4d4d57",
            relief="flat",
            padx=22,
            pady=9,
            cursor="hand2",
        )
        self.btn_quit.pack(side="right")

        # 底部条必须先于 stage 占位，否则 stage 拿到全部空间后把按钮挤出可视区
        self.footer.pack_forget()
        self.footer.pack(side="bottom", fill="x", padx=16, pady=(8, 12))
        self.stage.pack_forget()
        self.stage.pack(side="top", fill="both", expand=True, padx=16)

    # -- 二维码首屏 -------------------------------------------------------- #
    def _build_qr(self) -> None:
        url = self.source.phone_url
        self.qr_url_label.configure(text=url)
        key = url
        if key == self._qr_key:
            return
        img = make_qr_image(url)
        self._qr_key = key
        if img is None:
            self.qr_image_label.configure(text="（缺少 segno，无法生成二维码）", fg=FG_DIM, image="")
            return
        self._qr_photo = ImageTk.PhotoImage(img)
        self.qr_image_label.configure(image=self._qr_photo)

        small = make_qr_image(url, config.QR_SIDE_MAX_SIZE)
        if small is not None:
            self._qr_side_photo = ImageTk.PhotoImage(small)
            self.side_qr_label.configure(image=self._qr_side_photo)

    def _show_qr(self) -> None:
        self.qr_overlay.place(relx=0.5, rely=0.5, anchor="center")

    def _hide_qr(self) -> None:
        self.qr_overlay.place_forget()

    # -- 音量 -------------------------------------------------------------- #
    def _on_side_resize(self, event) -> None:
        """滑块高度跟着窗口走：固定窗口高度的 20%。"""
        length = max(90, int(event.height * 0.2))
        if length != int(self.volume_scale.cget("length")):
            self.volume_scale.configure(length=length)

    def _on_volume_scale(self, _value: str) -> None:
        if self._syncing_volume:
            return
        level = self.volume_var.get() / 100.0
        self.audio.set_volume(level)
        self.volume_value.configure(text=f"{self.volume_var.get()}%")

    def _set_volume_ui(self, level: float) -> None:
        """程序内部改音量时回写滑块，两向同步。"""
        self._syncing_volume = True
        try:
            self.volume_var.set(int(round(level * 100)))
        finally:
            self._syncing_volume = False
        self.volume_value.configure(text=f"{self.volume_var.get()}%")

    # -- 旋转 -------------------------------------------------------------- #
    def _rotated(self, image: Image.Image) -> Image.Image:
        rot = self._rotation % 360
        if rot == 0:
            return image
        # PIL 的正角度是逆时针，所以顺时针转 90° 要传 -90
        return image.rotate(-rot, expand=True)

    def _rotate(self, delta: int | None) -> None:
        if delta is None:
            self._rotation = 0
        else:
            self._rotation = (self._rotation + delta) % 360
        # 尺寸与图像都可能变，强制下一次重绘
        self._rendered_box = (0, 0)
        self._rendered_frame = None
        self._render()

    # -- 预览渲染 ---------------------------------------------------------- #
    def _render(self) -> None:
        frame = self._last_frame
        if frame is None:
            return
        w = self.video_label.winfo_width()
        h = self.video_label.winfo_height()
        rot = self._rotation % 360
        if (w, h) != self._rendered_box or frame is not self._rendered_frame or rot != self._rendered_rot:
            img = fit_image(self._rotated(frame), w, h)
            self._rendered_box = (w, h)
            self._rendered_frame = frame
            self._rendered_rot = rot
            if img is None:
                return
            self._photo_ref = ImageTk.PhotoImage(img)
            self.video_label.configure(image=self._photo_ref)

    def _tick(self) -> None:
        if self._closed:
            return
        try:
            frame = self.source.latest_frame()
            if frame is not None:
                if frame is not self._last_frame:
                    self._last_frame = frame
                    self._render()
                self._hide_qr()
            else:
                self._show_qr()
            self._refresh_hotspot_text()
            self.audio.poll()
        except Exception:  # noqa: BLE001 - 单帧出错不该杀掉界面
            log.exception("tick failed")
        finally:
            if not self._closed:
                self.root.after(config.FRAME_INTERVAL_MS, self._tick)

    def _refresh_hotspot_text(self) -> None:
        text = self._hotspot_label_text()
        if text != self._hotspot_text:
            self._hotspot_text = text
            if self._hotspot and self._hotspot.on:
                self.hotspot_label.configure(text=text, fg=ACCENT)
            else:
                self.hotspot_label.configure(text=text, fg="#d8b25a")

    def _sync_status(self) -> None:
        streaming = self.source.is_streaming
        if not self.firewall_ok:
            self.dot.configure(fg="#c9a227")
            self.status.configure(text="防火墙未放行：手机可能连不上（请以管理员重开本程序）", fg="#d8b25a")
        elif streaming:
            self.dot.configure(fg=ACCENT)
            self.status.configure(text=f"已连接 · {self.source.describe()}", fg=ACCENT)
        else:
            self.dot.configure(fg="#c0392b")
            self.status.configure(text="未连接 · 等待手机接入", fg="#d8665a")

        state = "normal" if streaming else "disabled"
        self.btn_capture.configure(state=state)
        self.btn_rot_left.configure(state=state)
        self.btn_rot_right.configure(state=state)
        self.btn_quit.configure(state="normal" if self._viewers else "disabled")
        self.btn_rotate_reset.configure(fg=FG if self._rotation else FG_DIM)

    def _tick_status(self) -> None:
        if self._closed:
            return
        try:
            self._sync_status()
            spot = self._hotspot
            if spot is not None and not self._hotspot_busy:
                stale = time.time() - self._hotspot_checked_at
                # 没确认「已开」、或确认开了但没读到名称/密码 → 20 秒重试一次；
                # 名称密码都齐了也每 10 分钟刷新一次，防止用户中途改了热点密码
                incomplete = (not spot.on) or not (spot.ssid and spot.password)
                if (incomplete and stale > 20) or stale > 600:
                    self._start_hotspot_check()
        except Exception:  # noqa: BLE001
            log.exception("status update failed")
        finally:
            if not self._closed:
                self.root.after(config.STATUS_INTERVAL_MS, self._tick_status)

    # -- 拍摄 -------------------------------------------------------------- #
    def _save_photo(self, frame: Image.Image) -> Path:
        """落盘到 download/，文件名 yyyy_mm_dd-hh_mm_ss_ms.jpg（毫秒三位）。"""
        now = datetime.now()
        config.DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
        name = f"{now.strftime(config.CAPTURE_NAME_FORMAT)}{now.microsecond // 1000:03d}.jpg"
        path = config.DOWNLOAD_DIR / name
        frame.save(path, "JPEG", quality=config.JPEG_QUALITY)
        return path

    def _capture(self) -> None:
        frame = self._last_frame
        if frame is None:
            self.status.configure(text="还没有画面，先让手机点 Start camera", fg="#d8665a")
            self.root.after(1600, self._sync_status)
            return

        try:
            image = self._rotated(frame)     # 存盘与展示都跟随当前旋转角
            path = self._save_photo(image)
        except Exception:  # noqa: BLE001 - 磁盘满/无权限不该打断拍摄流程
            log.exception("failed to save capture")
            self.status.configure(text="保存失败：请检查 download 目录权限", fg="#d8665a")
            self.root.after(1600, self._sync_status)
            return

        self.audio.play_shutter()
        if not self._viewers:      # 多张同时展示时只压低一次，全部关完再恢复
            self.audio.duck()
        self._open_viewer(path, image)

    def _open_viewer(self, path: Path, frame: Image.Image) -> None:
        def on_closed() -> None:
            self._viewers = [v for v in self._viewers if v is not viewer]
            if not self._viewers:
                self.audio.unduck()
            self.status.configure(text=f"已保存 {path.name}", fg=FG_DIM)

        viewer = PhotoWindow(self.root, frame, f"展示 · {path.name}", on_closed)
        self._viewers.append(viewer)

    def _close_top_viewer(self) -> None:
        if self._viewers:
            self._viewers[-1].close()

    # -- 退出 -------------------------------------------------------------- #
    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for viewer in list(self._viewers):
            viewer.close()
        self._viewers.clear()
        try:
            self.source.stop()
        finally:
            try:
                self.audio.stop()
            finally:
                self.root.destroy()


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False


def relaunch_as_admin() -> bool:
    """用 UAC 以管理员身份重启自己。

    返回 True 表示已经拉起提升后的进程、当前进程应当退出；False 表示
    用户点了「否」或提权失败，可以继续用普通权限跑（功能大多还在）。
    """
    if getattr(sys, "frozen", False):
        # 打包后 sys.executable 就是 snap-and-show.exe：直接重启它自己
        exe = sys.executable
        params = subprocess.list2cmdline(sys.argv[1:])
        workdir = str(Path(exe).parent)
    else:
        exe = sys.executable
        # 用 pythonw 重启：提权后是独立进程，没有父控制台，避免多弹一个黑窗
        pythonw = Path(exe).with_name("pythonw.exe")
        if pythonw.is_file():
            exe = str(pythonw)

        script = str(Path(__file__).resolve())
        params = subprocess.list2cmdline([script, *sys.argv[1:]])
        workdir = str(Path(script).parent)

    try:
        rc = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", exe, params, workdir, 1
        )
    except Exception:  # noqa: BLE001
        log.exception("请求管理员权限时出错")
        return False

    if rc <= 32:  # ShellExecuteW 的约定：>32 才是成功
        log.warning("提权被取消或失败（ShellExecuteW=%s），继续以普通权限运行", rc)
        return False
    return True


def enable_dpi_awareness() -> None:
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:  # noqa: BLE001
        try:
            import ctypes

            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


def _ensure_stdio() -> None:
    """pythonw 启动时 sys.stdout/stderr 是 None，print 和 logging 都会炸，先垫一个黑洞。"""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _setup_logging() -> None:
    """控制台 + 文件双写：提权后用 pythonw 重启没有控制台，只能看文件。"""
    _ensure_stdio()
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S")
    handlers: list[logging.Handler] = []

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    handlers.append(console)

    try:
        config.LOG_DIR.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            config.LOG_FILE, maxBytes=2 * 1024 * 1024, backupCount=2, encoding="utf-8"
        )
        file_handler.setFormatter(fmt)
        handlers.append(file_handler)
    except Exception:  # noqa: BLE001 - 日志落盘失败不该阻止启动
        pass

    logging.basicConfig(level=logging.INFO, handlers=handlers)


def main() -> int:
    _setup_logging()

    if (
        config.REQUEST_ADMIN
        and sys.platform == "win32"
        and "--no-elevate" not in sys.argv
        and not is_admin()
    ):
        log.info("当前不是管理员，请求提权后重启")
        if relaunch_as_admin():
            print("已请求管理员权限，即将在新窗口启动…", flush=True)
            return 0
        log.warning("未能获得管理员权限，按普通权限继续")
    elif is_admin():
        log.info("已以管理员身份运行")

    enable_dpi_awareness()
    config.DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

    import firewall

    fw_ok = firewall.ensure_rules()

    audio = Audio()
    audio_ok = audio.start()

    source = CameraSource()
    try:
        source.start()
    except Exception:  # noqa: BLE001
        log.exception("failed to start camera service")
        audio.stop()
        return 1

    print(f"手机浏览器打开: {source.phone_url}", flush=True)
    print(f"防火墙: {'已放行' if fw_ok else '未放行'}", flush=True)
    print(f"音频: {'就绪' if audio_ok else '不可用（静音运行）'}", flush=True)

    root = tk.Tk()
    # 固定落在主屏左下角再最大化，避免多显示器时开在副屏
    root.geometry("1100x760+0+0")
    app = SnapApp(root, source, audio, fw_ok)
    root.state("zoomed")
    try:
        root.mainloop()
    finally:
        if not app._closed:
            app.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
