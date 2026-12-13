"""phonesense 摄像头枚举测试：把手机浏览器里能看到的摄像头全列出来。

这个目录是独立的实验台，不影响主程序（app.py）。它只做三件事：

1. 起一个 HTTPS 页面（默认 8090 端口，复用项目 certs/ 里的自签证书）；
2. 页面在手机上调用 ``enumerateDevices()`` + 逐个 ``getUserMedia()``，
   拿到每个 videoinput 的 label / facingMode / 分辨率 / 帧率 / 能力集；
3. 结果 POST 回来，终端打印汇总，同时落盘 report.json。

用法：
    .venv\\Scripts\\python.exe tests\\camera_enum\\server.py
    .venv\\Scripts\\python.exe tests\\camera_enum\\server.py --port 8091

手机浏览器打开终端打印的 https://<IP>:8090/ ，接受一次自签证书，点「开始检测」。
"""

from __future__ import annotations

import argparse
import json
import ssl
from datetime import datetime
from pathlib import Path

from aiohttp import web
from phonesense import server as ps_server
from phonesense import tls

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent.parent
REPORT_FILE = HERE / "report.json"
HISTORY_FILE = HERE / "report.jsonl"

NO_CACHE = {
    "Cache-Control": "no-cache, no-store, must-revalidate",
    "Pragma": "no-cache",
}


def _fmt_caps(caps: dict) -> str:
    """只挑对「是不是不同物理镜头」有判断价值的能力项。"""
    interesting = ("facingMode", "zoom", "focusMode", "torch", "whiteBalanceMode", "exposureMode")
    bits = []
    for key in interesting:
        if key not in caps:
            continue
        val = caps[key]
        if isinstance(val, dict) and "min" in val and "max" in val:
            bits.append(f"{key}={val['min']}..{val['max']}")
        elif isinstance(val, list):
            bits.append(f"{key}={','.join(map(str, val))}")
        elif isinstance(val, bool):
            if val:
                bits.append(key)
        else:
            bits.append(f"{key}={val}")
    return " ".join(bits)


def save_report(payload: dict) -> None:
    stamp = datetime.now().isoformat(timespec="seconds")
    record = {"received_at": stamp, **payload}
    REPORT_FILE.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    with HISTORY_FILE.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def print_report(payload: dict) -> None:
    devices = payload.get("devices", [])
    print("\n" + "=" * 78, flush=True)
    print(f"上报时间 {datetime.now():%H:%M:%S}   UA: {payload.get('ua', '?')[:70]}", flush=True)
    print(f"enumerateDevices() 返回 videoinput 共 {len(devices)} 个", flush=True)
    print("-" * 78)
    for dev in devices:
        idx = dev.get("index")
        label = dev.get("label") or "(无 label)"
        if dev.get("error"):
            print(f"[{idx}] {label}\n      打开失败: {dev['error']}")
            continue
        st = dev.get("settings") or {}
        res = f"{st.get('width')}x{st.get('height')}@{st.get('frameRate')}fps"
        print(f"[{idx}] {label}")
        print(f"      deviceId={dev.get('deviceId', '')[:16]}…  {res}  facingMode={st.get('facingMode', '?')}")
        caps = dev.get("caps") or {}
        if caps:
            print(f"      能力: {_fmt_caps(caps)}")
    print("=" * 78 + "\n", flush=True)


async def index(_request: web.Request) -> web.StreamResponse:
    return web.FileResponse(HERE / "index.html", headers=NO_CACHE)


async def report(request: web.Request) -> web.StreamResponse:
    payload = await request.json()
    save_report(payload)
    print_report(payload)
    return web.json_response({"ok": True})


def build_app() -> web.Application:
    app = web.Application()
    app.add_routes(
        [
            web.get("/", index),
            web.post("/report", report),
            web.get("/report.json", lambda _r: web.FileResponse(REPORT_FILE, headers=NO_CACHE)),
        ]
    )
    return app


def main() -> int:
    parser = argparse.ArgumentParser(description="phonesense 摄像头枚举测试服务器")
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--host", default="0.0.0.0")
    args = parser.parse_args()

    lan_ips = ps_server.get_lan_ips()
    cert_path, key_path = tls.ensure_cert(lan_ips, cert_dir=PROJECT_ROOT / "certs")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))

    print("摄像头枚举测试服务器已启动，手机浏览器打开：")
    for ip in lan_ips:
        print(f"    https://{ip}:{args.port}/", flush=True)
    print("（首次访问需点「高级 → 继续前往」跳过自签证书提示；端口换了要重新接受一次）")
    print("等待手机上报…… Ctrl+C 退出\n", flush=True)

    web.run_app(build_app(), host=args.host, port=args.port, ssl_context=ctx, print=None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
