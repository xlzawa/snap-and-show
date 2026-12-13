"""视频源封装：启动 phonesense、挑选手机可达的地址、取最新帧。

对外只暴露一个 CameraSource，Tk 界面和探针脚本共用，保证两边看到的是同一套行为。
"""

from __future__ import annotations

import ipaddress
import logging
import socket
import time
from collections import deque

import cv2
import numpy as np
import phonesense
import psutil
from PIL import Image

import config

log = logging.getLogger(__name__)


def local_ipv4_addresses() -> list[str]:
    """本机所有可用 IPv4，热点网段排最前。

    过滤回环、169.254 链路本地与未指定地址。phonesense 的 lan_ips 是 start()
    那一刻的快照，热点晚于启动开启时它不会包含新地址，所以这里自己再算一遍。
    """
    found: list[str] = []

    # 默认路由网卡（只是 priming 路由表，不发包）
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("8.8.8.8", 80))
            found.append(probe.getsockname()[0])
        finally:
            probe.close()
    except OSError:
        pass

    for addrs in psutil.net_if_addrs().values():
        for addr in addrs:
            if addr.family == socket.AF_INET:
                found.append(addr.address)

    usable: list[str] = []
    for ip in found:
        try:
            parsed = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if parsed.is_loopback or parsed.is_link_local or parsed.is_unspecified:
            continue
        if ip not in usable:
            usable.append(ip)

    # 热点地址优先，其次保持默认路由顺序
    hotspot = [ip for ip in usable if ip.startswith(config.HOTSPOT_PREFIX)]
    others = [ip for ip in usable if ip not in hotspot]
    return hotspot + others


class CameraSource:
    """phonesense 的薄封装。所有方法都在 Tk 主线程调用，内部无阻塞。"""

    def __init__(self, port: int = config.PORT, host: str = config.HOST):
        self.port = port
        self.host = host
        self._cam = None
        self._ip: str | None = None
        self._last_jpeg: bytes | None = None
        self._last_image: Image.Image | None = None

        # 统计
        self.frames_decoded = 0
        self.decode_ms = 0.0
        self.last_frame_at: float | None = None
        self._frame_times: deque[float] = deque(maxlen=16)   # 最近若干帧的到达时刻

    # -- 生命周期 ---------------------------------------------------------- #
    def start(self) -> "CameraSource":
        config.CERT_DIR.mkdir(parents=True, exist_ok=True)
        self._use_custom_phone_page()
        self._cam = phonesense.start(
            port=self.port,
            host=self.host,
            cert_dir=str(config.CERT_DIR),
            qr=False,  # 进程内 API 不打印横幅，二维码由调用方自己出
        )
        self.refresh_ip()
        return self

    @staticmethod
    def _use_custom_phone_page() -> None:
        """把 phonesense 的静态目录指到项目内的 web/。

        server.py 里 `/phone` 与 `/` 每次请求才读模块全局 WEB_DIR，所以在启动前
        改这个变量就够了，不用动 site-packages；升级 phonesense 也不会丢。
        目录不存在时保持 phonesense 自带页面，功能不至于挂掉。
        """
        if not (config.WEB_DIR / "phone.html").is_file():
            log.warning("web/phone.html 不存在，使用 phonesense 自带页面")
            return
        from phonesense import server as ps_server

        ps_server.WEB_DIR = config.WEB_DIR
        log.info("phone page -> %s", config.WEB_DIR)

    def stop(self) -> None:
        if self._cam is not None:
            self._cam.stop()
            self._cam = None

    # -- 地址 -------------------------------------------------------------- #
    def refresh_ip(self) -> str:
        """重新挑选要向手机播报的地址（热点开/关后调用）。"""
        if self._cam is None:
            raise RuntimeError("CameraSource 尚未 start()")

        ips = local_ipv4_addresses()
        chosen = ips[0] if ips else self._cam.lan_ip

        # 能选中就让 phonesense 的仪表盘二维码同步；否则只影响我们自己打印的 URL
        if chosen in self._cam.lan_ips:
            self._cam.select_ip(chosen)
        self._ip = chosen
        return chosen

    @property
    def ip(self) -> str:
        return self._ip or "127.0.0.1"

    @property
    def phone_url(self) -> str:
        # 手动拼：即使该地址不在 start() 时的快照里也能用（服务监听 0.0.0.0）
        return f"https://{self.ip}:{self.port}/phone"

    @property
    def candidate_urls(self) -> list[str]:
        return [f"https://{ip}:{self.port}/phone" for ip in local_ipv4_addresses()]

    # -- 帧 ---------------------------------------------------------------- #
    @property
    def is_streaming(self) -> bool:
        return bool(self._cam is not None and self._cam.is_streaming)

    @property
    def fps(self) -> float:
        """即时帧率：用最近 16 帧的到达间隔算，掉帧/停住会立刻掉下来。"""
        times = self._frame_times
        if len(times) < 2:
            return 0.0
        span = times[-1] - times[0]
        return (len(times) - 1) / span if span > 0 else 0.0

    def describe(self) -> str:
        """状态栏用的一行描述。"""
        if not self.is_streaming:
            return ""
        img = self._last_image
        res = f"{img.width}×{img.height}" if img is not None else "—"
        if self.last_frame_at is None:
            return f"{res} · 等待首帧"
        age = time.monotonic() - self.last_frame_at
        fps = self.fps if age < 1.5 else 0.0
        return f"{res} · {fps:.0f} fps · {self.frames_decoded} 帧 · 最近 {age:.1f}s 前"

    def latest_jpeg(self) -> bytes | None:
        if self._cam is None:
            return None
        return self._cam.jpeg

    def latest_frame(self) -> Image.Image | None:
        """最新一帧的 PIL RGB 图；同一帧不重复解码。无帧返回 None。"""
        if self._cam is None:
            return None

        jpeg = self._cam.jpeg
        if jpeg is None:
            self._last_jpeg = None
            self._last_image = None
            return None

        # phonesense 在收到新帧前会一直返回同一个 bytes 对象
        if jpeg is self._last_jpeg and self._last_image is not None:
            return self._last_image

        started = time.perf_counter()
        array = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if array is None:  # 半帧/损坏帧，沿用上一张
            return self._last_image

        rgb = cv2.cvtColor(array, cv2.COLOR_BGR2RGB)
        self._last_image = Image.fromarray(rgb)
        self._last_jpeg = jpeg
        self.decode_ms = (time.perf_counter() - started) * 1000.0
        self.frames_decoded += 1
        self.last_frame_at = time.monotonic()
        self._frame_times.append(self.last_frame_at)
        return self._last_image
