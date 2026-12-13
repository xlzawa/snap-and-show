# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置（onedir）。

产物目录：
    dist/snap-and-show/snap-and-show.exe   ← 用户双击
    dist/snap-and-show/assets/             ← 音效（用户可替换）
    dist/snap-and-show/bgm/                ← 背景音乐（用户自己放）
    dist/snap-and-show/_internal/          ← Python 运行时 + web/ + tools/

用法：build.bat（会顺手复制 assets/ 与 bgm/）
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH)

# phonesense 带 web/ 包数据；winsdk 是 WinRT 投影，官方 hook 覆盖不全，
# 这里统一 collect_all 兜住（submodules + datas + binaries）。
datas, binaries, hiddenimports = [], [], []
for pkg in ("phonesense", "winsdk"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

hiddenimports += [
    "winsdk.windows.networking.connectivity",
    "winsdk.windows.networking.networkoperators",
    "pygame",
    "segno",
    "PIL._tkinter_finder",
]

# 只有程序内部要用的资源才塞进 _internal；assets/ 与 bgm/ 由 build.bat 放到 exe 旁边
datas += [
    (str(ROOT / "web"), "web"),
    (str(ROOT / "tools" / "hotspot.ps1"), "tools"),
]

a = Analysis(
    [str(ROOT / "app.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "cv2",              # 改用 Pillow 解码 JPEG，砍掉 ~125MB
        "numpy",
        "pytest",
        "matplotlib",
        "pandas",
        "scipy",
        "IPython",
        "notebook",
        "jupyter",
        "PyQt5",
        "PySide2",
        "PySide6",
        "wx",
        "tkinter.test",
        "unittest",
        "pydoc_data",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="snap-and-show",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # 窗口化：双击不出黑窗
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "app.ico"),
    uac_admin=False,        # asInvoker：运行时自己决定是否提权（保留 --no-elevate）
    contents_directory="_internal",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="snap-and-show",
)
