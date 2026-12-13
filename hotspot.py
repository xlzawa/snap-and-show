"""Windows 移动热点：查状态、按需开启。

主路径直接调 WinRT（`winsdk`），思路与 UknownPerson/HotspotApp 一致：

    NetworkInformation.get_internet_connection_profile()          # 当前上网的连接
    NetworkOperatorTetheringManager.create_from_connection_profile(...)
    mgr.tethering_operational_state                               # ON / OFF / Unknown
    mgr.get_current_access_point_configuration().ssid/.passphrase  # 热点名和密码
    await mgr.configure_access_point_async(cfg)                   # 改配置（可选）
    await mgr.start_tethering_async()                             # 开热点

`winsdk` 缺失、或进程上下文被限制（AppContainer/沙箱里会 E_ACCESSDENIED）时，
回落到 `tools/hotspot.ps1` 子进程方案；再不行按网卡 `192.168.137.x` 启发式判断。

`netsh wlan hostednetwork` 在 Win11 已废弃（Status: Not available），不用它。
"""

from __future__ import annotations

import asyncio
import json
import logging
import socket
import subprocess
from dataclasses import dataclass

import config

log = logging.getLogger(__name__)

CREATE_NO_WINDOW = 0x08000000      # 不弹黑色控制台

# winsdk 能不能用：None=还没试过，True/False=试过并记住，避免每次探测都白等一次
_WINSDK_OK: bool | None = None


@dataclass(frozen=True)
class Hotspot:
    ok: bool
    on: bool
    ssid: str = ""
    password: str = ""
    state: str = ""
    error: str = ""


# --------------------------------------------------------------------------- #
# 主路径：winsdk（进程内直接调 WinRT）
# --------------------------------------------------------------------------- #
def _manager():
    from winsdk.windows.networking.connectivity import NetworkInformation
    from winsdk.windows.networking.networkoperators import NetworkOperatorTetheringManager

    profile = NetworkInformation.get_internet_connection_profile()
    if profile is None:
        raise RuntimeError("没有可共享的上网连接（先连上 Wi-Fi 或网线）")
    return NetworkOperatorTetheringManager.create_from_connection_profile(profile)


def _state_name(state) -> str:
    name = getattr(state, "name", None) or str(state)
    return name[:1].upper() + name[1:].lower()      # ON -> On


async def _read_async() -> Hotspot:
    mgr = _manager()
    state = _state_name(mgr.tethering_operational_state)
    ssid = password = ""
    try:
        cfg = mgr.get_current_access_point_configuration()
        ssid = (cfg.ssid or "").strip()
        password = (cfg.passphrase or "").strip()
    except OSError:
        log.debug("读热点配置失败（大概还没配置过热点）", exc_info=True)
    return Hotspot(ok=True, on=state == "On", ssid=ssid, password=password, state=state)


async def _start_async() -> Hotspot:
    mgr = _manager()
    try:
        cfg = mgr.get_current_access_point_configuration()
    except OSError:
        cfg = None

    ssid, password = _fallback_ssid(), _fallback_password()
    if cfg is not None and not (cfg.ssid or "").strip() and ssid and password:
        cfg.ssid = ssid
        cfg.passphrase = password
        await mgr.configure_access_point_async(cfg)

    await mgr.start_tethering_async()
    await asyncio.sleep(2.0)          # 热点起来要一点时间，立刻读会读到过渡态
    return await _read_async()


def _winsdk_call(factory):
    """跑一次 winsdk 协程；不可用时返回 None，后面直接走兜底。

    只有「缺包」和「权限被拒」才永久记住不再试；网络没连上之类是临时状态，
    下次还要继续用 winsdk 路径。
    """
    global _WINSDK_OK
    if _WINSDK_OK is False:
        return None
    try:
        result = asyncio.run(factory())
        _WINSDK_OK = True
        return result
    except ImportError as exc:
        _WINSDK_OK = False
        log.warning("winsdk 未安装（%s），改用 PowerShell 兜底", exc)
        return None
    except PermissionError as exc:
        _WINSDK_OK = False
        log.warning("winsdk 调热点接口被拒（%s），改用 PowerShell 兜底", exc)
        return None
    except Exception as exc:  # noqa: BLE001 - 其它异常先当作临时失败
        log.info("winsdk 调热点接口失败：%s", exc)
        return None


# --------------------------------------------------------------------------- #
# 兜底：tools/hotspot.ps1 子进程
# --------------------------------------------------------------------------- #
def _run_ps(action: str) -> Hotspot:
    script = config.HOTSPOT_SCRIPT
    if not script.is_file():
        return Hotspot(ok=False, on=False, error=f"缺少 {script}")

    cmd = [
        "powershell",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        "-Action",
        action,
        "-TimeoutSec",
        str(config.HOTSPOT_TIMEOUT_SEC),
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=config.HOTSPOT_TIMEOUT_SEC + 15,
            creationflags=CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("hotspot %s 调用失败: %s", action, exc)
        return Hotspot(ok=False, on=False, error=str(exc))

    # 脚本按 UTF-8 输出；万一落到 ANSI 代码页（没有控制台时老版本会这样），再按 GBK 试一次
    raw = proc.stdout or b""
    text = raw.decode("utf-8", "replace")
    if "\ufffd" in text:
        try:
            text = raw.decode("gbk")
        except UnicodeDecodeError:
            pass
    stderr = (proc.stderr or b"").decode("utf-8", "replace").strip()[:200]

    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return Hotspot(ok=False, on=False, error=stderr or "无输出")

    try:
        data = json.loads(lines[-1])
    except json.JSONDecodeError:
        return Hotspot(ok=False, on=False, error=lines[-1][:200])

    state = str(data.get("state") or "")
    return Hotspot(
        ok=bool(data.get("ok")),
        on=state == "On",
        ssid=str(data.get("ssid") or ""),
        password=str(data.get("pass") or ""),
        state=state,
        error=str(data.get("error") or ""),
    )


# --------------------------------------------------------------------------- #
# 网卡启发式（最后兜底）
# --------------------------------------------------------------------------- #
def _fallback_ssid() -> str:
    return config.HOTSPOT_SSID_FALLBACK.strip()


def _fallback_password() -> str:
    return config.HOTSPOT_PASSWORD_FALLBACK.strip()


def _local_ipv4() -> list[str]:
    try:
        return socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        return []


def _looks_on() -> bool:
    """读不到状态时的兜底判断：热点网卡上拿到 192.168.137.x 基本就是在共享。"""
    return any(ip.startswith(config.HOTSPOT_PREFIX) for ip in _local_ipv4())


def _fallback_spot(error: str) -> Hotspot | None:
    if not _looks_on():
        return None
    return Hotspot(
        ok=True,
        on=True,
        ssid=_fallback_ssid(),
        password=_fallback_password(),
        state="On(推断)",
        error=error,
    )


# --------------------------------------------------------------------------- #
# 对外接口
# --------------------------------------------------------------------------- #
def probe() -> Hotspot:
    spot = _winsdk_call(_read_async)
    if spot is not None:
        return spot

    spot = _run_ps("probe")
    if spot.ok:
        return spot

    inferred = _fallback_spot(spot.error)
    if inferred is not None:
        log.warning("热点状态读不到（%s），按网卡判断为已开启", spot.error)
        return inferred
    return spot


def ensure_on() -> Hotspot:
    """已开就直接返回；没开且允许自动开，就试一次。"""
    spot = probe()
    if spot.on or not config.HOTSPOT_ENSURE_ON:
        return spot

    log.info("热点未开启（%s），尝试自动打开", spot.state or spot.error)
    started = _winsdk_call(_start_async)
    if started is not None and started.on:
        return started

    started = _run_ps("start")
    if started.on:
        return started

    inferred = _fallback_spot(started.error)
    if inferred is not None:
        return inferred
    return started
