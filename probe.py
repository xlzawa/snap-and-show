"""P1 探针：验证「手机浏览器 -> PC 收帧」这条链路。

用法：
    .venv\\Scripts\\python.exe probe.py
    .venv\\Scripts\\python.exe probe.py --port 8081

只做三件事：启动 phonesense 服务、打印手机访问地址与二维码、统计实际收到的帧。
不涉及界面和声音，用来单独确认网络与摄像头推送是否正常。
"""

from __future__ import annotations

import argparse
import io
import sys
import time

import segno

import config
from video_source import CameraSource, local_ipv4_addresses


def force_utf8_console() -> None:
    """Windows 控制台默认 GBK，二维码用的半块字符会直接报错。"""
    if sys.stdout.encoding and sys.stdout.encoding.lower().replace("-", "") == "utf8":
        return
    try:
        import ctypes

        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001 - 非 Windows 或重定向场景
        pass



def print_banner(source: CameraSource) -> None:
    line = "=" * 66
    print(line)
    print(" phonesense probe  --  phone camera -> PC")
    print(line)
    print(f" Phone URL : {source.phone_url}")
    print(f" Listening : {source.host}:{source.port}")
    print(f" Cert dir  : {config.CERT_DIR}")

    others = local_ipv4_addresses()
    if len(others) > 1:
        print(" Other addresses (not advertised):")
        for ip in others[1:]:
            print(f"   - https://{ip}:{source.port}/phone")
    print(line)

    # 二维码：先渲染到内存，避免失败时在终端留下半截字符
    try:
        buffer = io.StringIO()
        segno.make(source.phone_url, error="m").terminal(out=buffer, compact=True, border=1)
        sys.stdout.write(buffer.getvalue())
        sys.stdout.flush()
        print(line)
    except Exception as exc:  # noqa: BLE001 - 纯展示用途
        print(f" (terminal QR unavailable: {exc})")

    try:
        qr_path = config.ROOT / "phone_qr.png"
        segno.make(source.phone_url, error="m").save(qr_path, scale=8, border=2)
        print(f" QR image  : {qr_path}")
    except Exception as exc:  # noqa: BLE001
        print(f" (QR image failed: {exc})")

    print(" On the phone: open the URL, accept the self-signed cert,")
    print(" tap Connect, then Start camera.")
    print(" If nothing arrives, try one of the other addresses above")
    print(" (the phone must be on the same subnet as the URL you open).")
    print(" Still timing out? Windows Firewall is blocking inbound --")
    print(" run fix-firewall.bat once as Administrator, then retry.")
    print(" Waiting for frames... (Ctrl+C to stop)")
    print(line)


def main() -> int:
    parser = argparse.ArgumentParser(description="phonesense 链路探针")
    parser.add_argument("--port", type=int, default=config.PORT)
    parser.add_argument("--host", default=config.HOST)
    parser.add_argument(
        "--duration", type=float, default=0.0,
        help="运行指定秒数后自动退出；0 表示一直运行到 Ctrl+C",
    )
    args = parser.parse_args()

    force_utf8_console()

    source = CameraSource(port=args.port, host=args.host)
    try:
        source.start()
    except Exception as exc:  # noqa: BLE001
        print(f"[ERROR] phonesense failed to start: {exc}")
        return 1

    print_banner(source)

    started = time.monotonic()
    window_start = started
    window_frames = 0
    total_frames = 0
    last_report = 0.0

    try:
        while True:
            frame = source.latest_frame()
            if frame is not None:
                window_frames += 1
                total_frames += 1
                width, height = frame.size
            else:
                width = height = 0

            now = time.monotonic()
            elapsed = now - started

            if args.duration and elapsed >= args.duration:
                print(f" reached --duration {args.duration}s, stopping")
                break

            # 每秒出一行统计
            if now - last_report >= 1.0:
                last_report = now
                window_elapsed = max(now - window_start, 1e-6)
                fps = window_frames / window_elapsed
                window_start = now

                jpeg = source.latest_jpeg()
                kb = len(jpeg) / 1024.0 if jpeg else 0.0

                if source.is_streaming:
                    status = "STREAMING"
                    detail = (
                        f"res={width}x{height}  bytes={kb:7.1f} KB  "
                        f"decode={source.decode_ms:5.1f} ms"
                    )
                else:
                    status = "WAITING"
                    detail = "no frames yet"

                print(
                    f"[{elapsed:6.1f}s] {status:9} fps={fps:5.1f}  "
                    f"frames={total_frames:6d}  {detail}",
                    flush=True,
                )
                window_frames = 0

            time.sleep(0.004)
    except KeyboardInterrupt:
        print()
    finally:
        total_elapsed = max(time.monotonic() - started, 1e-6)
        print("-" * 66)
        print(
            f" stopped after {total_elapsed:.1f}s | unique frames={total_frames} | "
            f"avg={total_frames / total_elapsed:.1f} fps"
        )
        source.stop()
        print(" server stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
