# Snap & Show · 手机摄像头拍照展示工具

把安卓手机当电脑摄像头：手机浏览器打开一个网页就能推流，电脑全屏预览；一按「拍摄」就抓帧、
存图、弹出置顶展示窗并播放快门音。不用装 App，不用数据线，手机连上电脑热点即可。

## 特性

- **零安装的手机端**：手机浏览器访问 `https://<电脑IP>:8080/phone`，过自签证书提示后点两下就开始推流
- **手机端可调**：分辨率（4K / 2.7K / 1080P / 720P）、帧率（30 / 25 / 20）、画质、摄像头（下拉选择，
  带前摄/后摄标记和浏览器给出的设备名）；改任意一项都会重启摄像头生效
- **桌面端全屏预览**：等比缩放留黑边、不拉伸；断连自动回到「等待连接 + 二维码」界面
- **拍摄 → 存图 → 置顶展示**：照片存到 `download/yyyy_mm_dd-hh_mm_ss_ms.jpg`（JPEG 95），
  同时弹出一个全屏置顶的展示窗，`Esc` 或点按钮关闭
- **画面旋转**：左旋 / 右旋 / 复位，预览和存图同步旋转
- **音频**：快门音与 BGM 互不打断（`pygame.mixer` 的 music / Sound 双通道）；展示窗打开时
  自动压低 BGM，关完恢复；左侧音量滑块（顶部 = 100%）
- **省事的启动流程**：启动即申请管理员权限 → 自动放行防火墙入站规则 → 自动打开 Windows 移动热点
  → 显示**当前**热点名与密码（每次运行现读，不缓存）→ 启动 Web 服务与界面
- **状态可见**：顶栏实时显示 `已连接 · 1920×1080 · 25 fps · 12 帧 · 最近 0.1s 前`

## 环境要求

- Windows 10/11（开发与验证于 Win11）
- Python 3.12+
- 手机与电脑在同一局域网，推荐「手机连电脑热点」

## 快速开始

```bat
:: 1) 建虚拟环境并装依赖
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

:: 2) 启动
run.bat
```

首次运行会弹一次 **UAC**（用于放行防火墙入站规则），点「是」即可；之后不再弹。

窗口启动即最大化，首屏是二维码 + 地址：

1. 手机连上电脑热点（热点名/密码就显示在二维码上方）
2. 手机浏览器打开 `https://192.168.137.1:8080/phone`
3. 首次访问点「高级 → 继续前往」跳过自签名证书提示
4. 点「连接」→「开启摄像头」，电脑端画面立刻出现

不想提权可以用 `run.bat --no-elevate`，此时防火墙需要你手动放行（双击 `fix-firewall.bat`）。

## 使用

| 位置 | 操作 |
|------|------|
| 左下 | **拍摄**（无画面时禁用）；右侧是 **左旋 / 右旋 / 复位** |
| 右下 | **退出展示**：关闭最上层的全屏照片窗；程序本身用窗口右上角 × 关闭 |
| 左侧 | 音量滑块，高约窗口高度的 20%，垂直居中 |
| 顶部 | 连接状态灯 + 分辨率 / 帧率 / 已收帧数 / 最近一帧时间 |

快捷键：`空格` 拍摄，`Esc` 关闭最上层展示窗。

## 目录结构

```text
app.py             主界面：预览、二维码、拍摄、全屏展示窗、音量条
audio.py           pygame 音频：快门音、BGM 列表循环、展示期压低
video_source.py    phonesense 封装：启动服务、挑手机可达地址、取最新帧
firewall.py        防火墙规则检查/放行（提权后直接执行放行脚本）
hotspot.py         移动热点：WinRT 读状态/名称/密码，未开则尝试打开
config.py          端口、目录、界面、音频参数（含 exe 的路径分流）
web/               覆盖 phonesense 的手机端页面（phone.html / dashboard.html）
tools/hotspot.ps1  热点探测的 PowerShell 实现（app 以子进程调用）
tools/make_icon.py 用 Pillow 画 assets/app.ico
assets/shutter.wav 快门音效
docs/              界面与手机页面截图
probe.py           纯链路探针（不启动界面，排障用）
dev_smoke_ui.py    开发自检：合成帧跑一遍界面并截图到 docs/
run.bat            源码运行入口
snap-and-show.spec PyInstaller 打包配置（onedir）
build.ps1          打包脚本：PyInstaller → 布置 assets/bgm → 打 zip
build.bat          build.ps1 的双击入口
```

## 打包与分发

```bat
build.bat
```

产物（`dist\`）：

```text
dist\snap-and-show\
├── snap-and-show.exe      ← 双击启动，直接跑，不需要 .bat
├── assets\                音效（可替换）
├── bgm\                   背景音乐（用户自己放）
├── _internal\             Python 运行时 + web/ + tools/，勿删
└── 使用说明.txt
dist\snap-and-show-v1.0.0-win64.zip   ← 只在 Release 附件里，不入库
```

- 分发包从 **[Releases](https://github.com/xlzawa/snap-and-show/releases)** 下载；
  仓库里只保留 `dist\snap-and-show\` 的展开目录，zip 作为 Release 资源上传（避免仓库里
  同一份内容存两份）。
- 版本变更与下载校验值见 [CHANGELOG.md](CHANGELOG.md)。
- **onedir** 而不是 onefile：启动快、不需要每次解压到临时目录，杀毒软件误报也少。
- exe 清单是 `asInvoker`：双击后由程序自己决定是否 `ShellExecute(runas)` 提权，
  这样既保留「一次 UAC 直接启动」，又留了 `--no-elevate` 用于调试。
- 体积：目录约 107 MB / zip 约 42 MB。大头是 `winsdk`（40 MB，热点 API）与
  Python 运行时；`opencv + numpy` 已去掉（JPEG 改用 Pillow 解码，省约 145 MB）。
- 未做代码签名，首次运行 Windows 可能提示「未知发布者」，点「仍要运行」即可。

## 配置（`config.py`）

| 键 | 默认 | 说明 |
|----|------|------|
| `PORT` | `8080` | Web 服务端口，防火墙放行 8080–8099 |
| `DOWNLOAD_DIR` | `download/` | 拍摄结果目录 |
| `JPEG_QUALITY` | `95` | 存图质量 |
| `REQUEST_ADMIN` | `True` | 启动时申请管理员权限 |
| `HOTSPOT_ENSURE_ON` | `True` | 热点没开时自动打开 |
| `DEFAULT_VOLUME` | `0.8` | 初始音量 |
| `DUCK_VOLUME` | `0.25` | 展示期间 BGM 压低比例 |
| `FRAME_INTERVAL_MS` | `33` | 预览刷新间隔（约 30fps） |

BGM：把 `ogg / mp3 / wav / flac` 放进 `bgm/` 目录即启用列表循环（按文件名排序）。
`*.mp3` 等音频文件不入库，需要自己准备。

## 常见问题

**手机打不开页面 / 一直转圈** —— 基本是防火墙拦了入站。跑一次 `fix-firewall.bat`（管理员），
或确认程序启动时 UAC 点了「是」。

**手机点「开启摄像头」报 `could not start video source`** —— 上一个摄像头流没释放干净。
页面现在会先 stop 轨道、解绑 `video.srcObject`、等 150ms 再重开，失败还会退避重试 3 次。
仍然失败就刷新一次页面（页面左下角有版本号，能确认跑的是新页面）。

**画面卡住不动** —— 手机锁屏或浏览器切到后台了。手机摄像头会被系统挂起，保持页面在前台、屏幕常亮。

**换了网络/路由器后手机提示证书错误** —— 删掉 `certs/` 重启程序，会重新生成自签证书。

**热点名称/密码显示不对** —— 程序每次运行都现读当前 Windows 的热点，不缓存；读不到时会退化成
「名称/密码见 Windows 移动热点设置」。详细日志在 `logs/app.log`。

## 排障工具

```bat
probe.bat                 :: 只看链路，每秒打印 fps/res/bytes
probe.bat --duration 5
.venv\Scripts\python.exe dev_smoke_ui.py    :: 不接手机跑一遍界面并截图到 docs/
```

---

## 参考与致谢

- 热点读取与开关的思路参考了 [UknownPerson/HotspotApp](https://github.com/UknownPerson/HotspotApp)
- 手机端推流与页面服务基于 [phonesense](https://github.com/snappyxo/phonesense)
