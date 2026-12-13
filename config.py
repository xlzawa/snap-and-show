"""全局配置：路径、端口、窗口与音视频参数。"""

import sys
from pathlib import Path

APP_NAME = "手机摄像头拍照工具"
APP_VERSION = "1.0.0"

# ---- 路径：源码运行 vs 打包成 exe 运行 ------------------------------------ #
# 打包后（PyInstaller onedir）目录长这样：
#   snap-and-show.exe           ← 用户双击
#   assets\  bgm\               ← 用户可见、可自行替换
#   _internal\                  ← Python 运行时 + web/ + tools/（用户不用管）
FROZEN = bool(getattr(sys, "frozen", False))


def _user_dir() -> Path:
    """用户数据放哪：exe 所在目录（绿色版，整个文件夹可搬走）。"""
    if FROZEN:
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _resource_dir() -> Path:
    """随程序分发的只读资源放哪：打包后是 _internal（sys._MEIPASS）。"""
    if FROZEN:
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


USER_DIR = _user_dir()
RESOURCE_DIR = _resource_dir()
ROOT = USER_DIR                      # 兼容旧引用


def _pick(candidates: tuple[Path, ...]) -> Path:
    """按顺序取第一个存在的目录，都不存在就返回第一个（后面会自己创建）。"""
    for path in candidates:
        if path.is_dir():
            return path
    return candidates[0]


# ---- 网络 ---------------------------------------------------------------- #
PORT = 8080
HOST = "0.0.0.0"  # 手机经热点访问，必须监听所有网卡

# 手机热点（Windows 移动热点）默认网段，优先向手机播报这个地址
HOTSPOT_PREFIX = "192.168.137."

# ---- 目录 ---------------------------------------------------------------- #
CERT_DIR = USER_DIR / "certs"          # 自签名证书，放程序目录避免写 AppData
DOWNLOAD_DIR = USER_DIR / "download"   # 拍摄结果，yyyy_mm_dd-hh_mm_ss_ms.jpg
BGM_DIR = _pick((USER_DIR / "bgm", RESOURCE_DIR / "bgm"))          # 背景音乐
ASSET_DIR = _pick((USER_DIR / "assets", RESOURCE_DIR / "assets"))  # 音效等固定资源
SHUTTER_SOUND = ASSET_DIR / "shutter.wav"
WEB_DIR = _pick((RESOURCE_DIR / "web", USER_DIR / "web"))          # 手机页面（打包装进 _internal）
LOG_DIR = USER_DIR / "logs"            # 运行日志（窗口化后没有控制台，靠它排查）
LOG_FILE = LOG_DIR / "app.log"

# ---- 启动 ---------------------------------------------------------------- #
REQUEST_ADMIN = True               # 启动时请求管理员权限（UAC）；命令行加 --no-elevate 可跳过

BGM_EXTS = {".ogg", ".mp3", ".wav", ".flac"}

JPEG_QUALITY = 95
CAPTURE_NAME_FORMAT = "%Y_%m_%d-%H_%M_%S_"

# ---- 界面 ---------------------------------------------------------------- #
WINDOW_MIN_SIZE = (760, 520)
FRAME_INTERVAL_MS = 33            # 约 30fps 刷新预览
STATUS_INTERVAL_MS = 400
VOLUME_PANEL_WIDTH = 96
QR_MAX_SIZE = 260
QR_SIDE_MAX_SIZE = VOLUME_PANEL_WIDTH - 12   # 侧栏里那份二维码，留一点边距

# ---- 移动热点 ------------------------------------------------------------ #
HOTSPOT_SCRIPT = _pick((RESOURCE_DIR / "tools", USER_DIR / "tools")) / "hotspot.ps1"
HOTSPOT_ENSURE_ON = True          # 启动时若热点没开，尝试自动打开
HOTSPOT_TIMEOUT_SEC = 25          # 等 Windows 打开热点的上限

# 热点名称/密码**每次运行都实时向 Windows 读取**（winsdk → PowerShell 两级），
# 不写盘、不缓存，换一台电脑自动显示那台机器的热点。
# 下面两项只在极端情况下（系统策略把 WinRT 完全挡住、又必须显示）才手工填，
# 属于「针对某台机器的手工覆盖」，一般保持空字符串。
HOTSPOT_SSID_FALLBACK = ""
HOTSPOT_PASSWORD_FALLBACK = ""

# ---- 音频 ---------------------------------------------------------------- #
AUDIO_FREQUENCY = 44100
AUDIO_SIZE = -16
AUDIO_CHANNELS = 2
AUDIO_BUFFER = 1024               # 512 在部分声卡上会爆音
AUDIO_CHANNELS_COUNT = 8

DEFAULT_VOLUME = 0.8              # 0.0 - 1.0
DUCK_VOLUME = 0.25                # 展示期间 BGM 压低到的比例（乘以当前音量）

# ---- 防火墙 -------------------------------------------------------------- #
FIREWALL_RULE_PREFIX = "snap-and-show"
FIREWALL_PORT_RANGE = (PORT, PORT + 19)
FIREWALL_SCRIPT = _pick((RESOURCE_DIR, USER_DIR)) / "firewall_allow.ps1"
