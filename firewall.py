"""防火墙放行：启动阶段一次性完成，避免手机连上却被静默丢包。

Windows 防火墙按 profile 生效，热点网卡会被归到 Public；默认入站是 Block，
且不会自动为 venv 里的 python.exe 建规则，所以必须显式放行端口。
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import tempfile
import winreg
from pathlib import Path

import config

log = logging.getLogger(__name__)

CREATE_NO_WINDOW = 0x08000000
_PS = shutil.which("powershell") or r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"

FIREWALL_REG_KEY = (
    r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules"
)


def _run(args: list[str], timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )


def port_rule_name() -> str:
    lo, hi = config.FIREWALL_PORT_RANGE
    return f"{config.FIREWALL_RULE_PREFIX} HTTP {lo}-{hi}"


def rules_present() -> bool:
    """直接读注册表判断，不用 Get-NetFirewallRule。

    原因：非管理员调用 Get-NetFirewallRule 会报「拒绝访问」，而本程序平时就是
    普通权限运行；注册表里 FirewallRules 键普通用户可读，且能拿到规则是否
    Active / Allow / Inbound，判断同等可靠。
    """
    marker = f"Name={port_rule_name()}|"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, FIREWALL_REG_KEY, 0, winreg.KEY_READ) as key:
            index = 0
            while True:
                try:
                    _name, value, _type = winreg.EnumValue(key, index)
                except OSError:
                    break
                index += 1
                data = value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)
                if (
                    marker in data
                    and "Active=TRUE" in data
                    and "Action=Allow" in data
                    and "Dir=In" in data
                ):
                    return True
    except OSError:
        log.debug("firewall registry key not readable", exc_info=True)
    return False


def _script_body() -> str:
    """生成纯 ASCII 的放行脚本：这台机器的 PowerShell 5.1 按 GBK 读脚本，
    UTF-8 中文会让解析器直接报错，所以注释也一律英文。"""
    lo, hi = config.FIREWALL_PORT_RANGE
    port_rule = port_rule_name()
    exes = _interpreter_paths()
    lines = [
        "$ErrorActionPreference = 'Stop'",
        f"$portRuleName = '{port_rule}'",
        "$existing = Get-NetFirewallRule -DisplayName $portRuleName -ErrorAction SilentlyContinue",
        "if ($existing) { $existing | Remove-NetFirewallRule }",
        "New-NetFirewallRule -DisplayName $portRuleName -Direction Inbound -Action Allow "
        f"-Protocol TCP -LocalPort {lo}-{hi} -Profile Any "
        "-Description 'phonesense phone camera (snap-and-show)' | Out-Null",
        "Write-Output 'PORT_RULE_OK'",
    ]
    for i, exe in enumerate(exes, 1):
        lines += [
            f"$prog{i} = '{exe}'",
            f"if (Test-Path -LiteralPath $prog{i}) {{",
            f"  $n{i} = 'snap-and-show program {i}'",
            f"  $e{i} = Get-NetFirewallRule -DisplayName $n{i} -ErrorAction SilentlyContinue",
            f"  if ($e{i}) {{ $e{i} | Remove-NetFirewallRule }}",
            f"  New-NetFirewallRule -DisplayName $n{i} -Direction Inbound -Action Allow "
            f"-Program $prog{i} -Profile Any -Description 'snap-and-show python' | Out-Null",
            f"  Write-Output 'PROGRAM_RULE_{i}_OK'",
            "}",
        ]
    return "\n".join(lines) + "\n"


def _interpreter_paths() -> list[str]:
    """真实 base 解释器 + venv 里的重定向器都要放行：venv 的 python.exe 只是
    个 launcher，防火墙匹配的是进程映像路径，两者可能不同。"""
    paths: list[str] = []
    if sys.executable:
        paths.append(str(Path(sys.executable)))
    base = Path(sys.base_prefix) / "python.exe"
    if base.exists() and str(base) not in paths:
        paths.append(str(base))
    return paths


def is_admin() -> bool:
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False


def ensure_rules(timeout: int = 600) -> bool:
    """确保防火墙已放行；需要时弹一次 UAC（已提权就直接跑脚本）。返回最终是否放行。"""
    if rules_present():
        log.info("firewall rule already present")
        return True

    script = _script_body()
    fd, path = tempfile.mkstemp(prefix="snap_and_show_fw_", suffix=".ps1")
    tmp = Path(path)
    try:
        with open(fd, "w", encoding="ascii", newline="\r\n") as fh:
            fh.write(script)

        if is_admin():
            # 整个程序已经是管理员：直接执行，别再弹一次 UAC
            log.info("running firewall script in-process (already elevated)")
            proc = _run(
                [_PS, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(tmp)],
                timeout=timeout,
            )
            if proc.returncode != 0:
                log.warning("firewall script failed (rc=%s): %s", proc.returncode, (proc.stderr or "").strip()[:400])
        else:
            # 用 Start-Process -Verb RunAs 拉起管理员 PowerShell 执行脚本，-Wait 等它跑完
            cmd = (
                f"Start-Process -FilePath '{_PS}' -Verb RunAs -Wait -WindowStyle Hidden "
                f"-ArgumentList @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File','{tmp}')"
            )
            log.info("requesting elevation for firewall rules ...")
            proc = _run([_PS, "-NoProfile", "-NonInteractive", "-Command", cmd], timeout=timeout)
            if proc.returncode != 0:
                log.warning("elevation failed (rc=%s): %s", proc.returncode, (proc.stderr or "").strip()[:400])
    except subprocess.TimeoutExpired:
        log.warning("elevation timed out")
    except Exception:  # noqa: BLE001
        log.exception("failed to request elevation")
    finally:
        tmp.unlink(missing_ok=True)

    ok = rules_present()
    log.info("firewall rule now %s", "present" if ok else "missing")
    return ok


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    print("present before:", rules_present())
    print("ensure ->", ensure_rules())
