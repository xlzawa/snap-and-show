# 手机摄像头拍照展示工具

Win11 桌面程序：手机浏览器当摄像头，PC 全屏显示实时画面；按「拍摄」抓帧、
存图、弹出置顶展示窗并播放快门音；展示期间 BGM 自动压低，关窗恢复。

## 快速开始

```bat
run.bat
```

- **启动即申请管理员权限**：会弹一次 UAC，点「是」后程序以管理员身份重新打开
  （用 `pythonw.exe` 启动，不带黑色控制台窗口），原窗口自动退出。
- 提权后防火墙规则直接在本进程内写入，不再二次弹 UAC；规则已存在则静默跳过。
- 不想提权：`run.bat --no-elevate`（防火墙规则可能写不进去，顶栏会提示「防火墙未放行」）。
- 窗口启动即最大化，首屏是**连接二维码 + 地址**；手机连上并点 Start camera 后自动切成预览。
- 手机浏览器打开 `https://<电脑IP>:8080/phone`，先过自签名证书提示
  （「高级 → 继续前往」），再点 Connect、Start camera。

> 提权后没有控制台，运行日志写到 `logs/app.log`（2MB 轮转，保留 2 份）。

## 界面与操作

| 位置 | 内容 |
|------|------|
| 左侧栏 | 顶部一个小二维码（宽度即侧栏宽度，手机扫了直接进手机页）；下面是音量滑块（上端 100%、下端 0%），高约窗口高度的 20%、垂直居中 |
| 顶部 | 连接状态灯 + 分辨率 · **即时 fps** · 累计帧数 · 最近收帧时间 |
| 中间 | 实时预览（等比缩放、留黑边、不拉伸）或二维码引导：上方显示热点名称/密码，下方依次是「连接电脑热点后」「手机浏览器打开或扫码」和地址 |
| 左下 | **拍摄**；右侧紧邻 **左旋 / 右旋 / 复位**，预览与存图同步旋转 |
| 右下 | **退出展示**：关闭最上层的全屏照片窗（没有展示窗时为禁用态）；程序本身用窗口右上角 × 关闭 |

快捷键：`空格` 拍摄，`Esc` 关闭最上层展示窗。

> 旋转按 90° 递增，存下来的 JPEG 与展示窗里的照片都用旋转后的方向；「复位」回到 0°。

## 拍摄产物

- 目录：`download\`
- 文件名：`yyyy_mm_dd-hh_mm_ss_ms.jpg`，例如 `2026_12_13-19_43_10_219.jpg`
  （毫秒三位，同一秒连拍不覆盖）
- 质量：JPEG 95（`config.JPEG_QUALITY`）

## 文件

| 文件 | 作用 |
|------|------|
| `config.py` | 端口、目录、防火墙规则名、音频与界面参数 |
| `requirements.txt` | 依赖清单（phonesense、opencv-python、pillow、pygame、segno、winsdk） |
| `video_source.py` | phonesense 封装：启动服务、挑手机可达地址、取最新帧（同一帧不重复解码）、把静态目录指到 `web/` |
| `web/phone.html` | **手机端页面**（替代 phonesense 自带页）：无传感器、摄像头下拉选择（前摄/后摄 + 设备名）、分辨率 4K/2.7K/1080P/720P、帧率 30/25/20 |
| `web/dashboard.html` | phonesense 自带仪表盘，仅用于让 `/` 路由有内容（本程序不用） |
| `firewall.py` | 启动时检查并（必要时提权）放行防火墙；读注册表判断规则是否存在 |
| `hotspot.py` + `tools/hotspot.ps1` | 检测/开启 Windows 移动热点并读出名称与密码：主路径 `winsdk` 进程内调 `NetworkOperatorTetheringManager`，失败再用同名 Windows PowerShell 脚本兜底 |
| `audio.py` | 快门音效、音量、展示期压低音量；BGM 列表循环接口已预留 |
| `app.py` | 主界面、二维码首屏、预览、拍摄、全屏展示窗 |
| `probe.py` | 纯链路探针，排障用（不启动界面） |
| `dev_smoke_ui.py` | 开发自检：合成帧跑一遍界面并截图到 `docs/` |
| `fix-firewall.bat` / `firewall_allow.ps1` | 手动放行防火墙的备用手段（程序已自动做） |

## 启动顺序（为什么这样排）

1. **提权**：`IsUserAnAdmin()` 为假时用 `ShellExecuteW(..., "runas", pythonw.exe, ...)` 重启自己，
   原进程立即退出。整个程序只在这里弹一次 UAC；用户点「否」则降级为普通权限继续跑。
2. **防火墙**：已经是管理员就直接执行放行脚本，不再二次提权；规则已存在时静默跳过。
3. **音频**：`pygame.mixer` 初始化，加载 `assets\shutter.wav`；失败则静音运行，不阻塞。
4. **摄像头服务**：phonesense 绑定 `0.0.0.0:8080`。
5. **界面**：先出二维码，收到第一帧后切预览；断连自动回到二维码。
6. **热点**（后台线程，不挡界面）：检测 Windows 移动热点；没开就尝试打开，并把
   名称/密码显示在二维码上方。

> 提权后的进程没有控制台，所以 `sys.stdout/stderr` 为 `None` 时会被替换成 `os.devnull`，
> 否则 `print()` 和 `logging.StreamHandler` 会直接抛异常。

## 电脑热点

手机要连电脑热点才能访问 `192.168.137.1`。程序启动时会在后台线程做三件事：

1. 直接调 WinRT（`winsdk`，思路同 [UknownPerson/HotspotApp](https://github.com/UknownPerson/HotspotApp)）：
   `NetworkInformation.get_internet_connection_profile()` → `NetworkOperatorTetheringManager`
   → `tethering_operational_state` 读状态、`get_current_access_point_configuration()`
   读热点名（SSID）和密码（passphrase）。
2. 没开就 `start_tethering_async()` 打开（**不需要管理员**）；没配置过热点且
   `config` 里填了兜底名称/密码时，会先 `configure_access_point_async()` 再开。
3. 界面第三行显示：`热点 <当前热点名>　密码 <当前密码>`；读得到状态但名称为空，就退一步显示
   「热点已开启（名称/密码见 Windows 移动热点设置）」；确定没开就显示
   **「请打开电脑热点！」**；连状态都读不到则显示
   「无法读取热点状态（请确认 Windows 移动热点已开启）」。

**名称/密码是每次运行现读的，不写盘、不缓存**：程序没有把任何一台机器的 SSID/密码存进
`config`、注册表或文件，换一台电脑启动就读那台电脑的热点。启动时读一次；之后只要还没读到
（没开、或状态读到了但名称为空）就每 20 秒补读一次，读到之后每 10 分钟刷新一次，用户中途
在 Windows 设置里改了密码也会跟着变。

三级降级：`winsdk` 失败 → `tools\hotspot.ps1` 子进程（同样的 WinRT 调用）→
按网卡判断（有 `192.168.137.x` 地址就认为热点已开）。前两级都被拒时（受限沙箱、
AppContainer 会返回"拒绝访问"），名称/密码留空，界面提示去设置里看。

> `config.HOTSPOT_SSID_FALLBACK` / `HOTSPOT_PASSWORD_FALLBACK` 默认是空字符串，**正常别填**。
> 它的含义是"这台机器上写死一个显示值"，填了反而会盖掉实时读取的结果，只适合诊断用。

## 音频

- 快门音：`assets\shutter.wav`，走 `pygame.mixer.Sound`，独立通道，不会掐断 BGM。
- 展示期压低：`config.DUCK_VOLUME`（默认 0.25），多张图同时展示只压一次，全部关完再恢复。
- BGM：把 `ogg/mp3/wav/flac` 放进 `bgm\`，启动时按文件名排序即循环播放（当前已有 2 首）。
  列表播完自动回到第一首；展示窗打开期间整体压低，关闭后恢复。

## 手机端页面（`web/phone.html`）

phonesense 自带页面写死在 site-packages 里。我们不改它，而是在启动前把
`phonesense.server.WEB_DIR` 指向项目的 `web/`：该变量在处理每个请求时才读取，
所以换页不用改包，升级 phonesense 也不会丢。

页面相对原版的变化：

- **去掉全部传感器功能**：没有 Start sensors / Sensor Hz，也不上报陀螺仪、加速度、指南针、GPS。
- **分辨率**：4K / 2.7K / 1080P / 720P，默认 **1080P**。
- **帧率**：30 / 25 / 20，默认 **25**。
- **摄像头**：下拉列出浏览器枚举到的全部 `videoinput`，按名称里的 facing 标成
  `后摄 · camera2 0, facing back`；选中后用 `deviceId` 精确重开摄像头。
- **切参数即重启摄像头**：改分辨率/帧率/画质/镜头都走同一条路 —— 先 `stop()` 轨道、
  解绑 `video.srcObject`、等 150ms、再重新 `getUserMedia`。手机摄像头大多不支持直接换流，
  不这么做会报 `could not start video source`（`NotReadableError`）。
  - 只 `stop()` 不解绑 `srcObject`，摄像头在安卓上仍被占用，所以 `releaseVideo()` 必须调；
  - 打开失败会以 300/600ms 退避重试，最多 3 次，多数「被占用」是一次失败后自动恢复；
  - 重启期间按钮显示「重启中…」并禁用；期间又改了参数，本轮结束后自动再跑一次。
- **摄像头用下拉选择**：不再是「后摄/前摄」两个按钮，而是把
  `enumerateDevices()` 拿到的全部 `videoinput` 列出来，一项一条：
  `后摄 · camera2 0, facing back`、`前摄 · camera2 1, facing front`。
  前/后摄由 label 里的 `facing front` / `facing back` 判断（认不出标「未知」），
  名称直接沿用浏览器给的 label；选中的 `deviceId` 用 `{deviceId: {exact}}` 精确锁定。
  未授权时下拉只有「默认（后摄）」，走 `facingMode: environment`；授权后自动补齐并选中在用的那个。
  选择会记在 `localStorage`，下次打开还选同一个镜头。
- 页面底部状态与连接页都带**版本号**（当前 `v5`）。手机若还报旧文案，说明标签页跑的是旧页面，
  刷新一次再看版本号是否对上。
- 保留画质（低/中/高 = JPEG 0.4/0.6/0.85）、屏幕常亮、断线回连接页。
- 按钮和提示改成中文，底部新增一行状态，直接显示手机**实际**推流的 `宽×高 @ 帧率`。

几句实话：

- 分辨率用的是 `ideal` 约束，**能否真出 4K 取决于手机摄像头与浏览器**（不少机型上限是
  1080P/720P）。页面状态行显示的是实际生效的尺寸，以它为准。
- 4K 的 MJPEG 对 WiFi 和手机编码都是重负载；发不动时页面**丢帧而不积压**
  （`busy` 背压），所以实际帧率可能低于所选值 —— 这是设计行为，画面不会越拖越延迟。
- 觉得卡：把画质降到「低」，或分辨率降到 720P，这是唯一有效的降压手段。

## 首次运行：防火墙

程序启动时会自动检查端口规则 `snap-and-show HTTP 8080-8099`：

- 已存在 → 直接启动，不弹 UAC；
- 缺失 → 用 `Start-Process -Verb RunAs` 提权执行生成的放行脚本，只弹一次。

判断规则是否存在**不依赖** `Get-NetFirewallRule`（普通权限下会「拒绝访问」），
而是直接读注册表
`HKLM\SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules`。

如果 UAC 被拒，程序仍然能启动，只是顶栏会提示「防火墙未放行」，此时手机可能连不上，
可以手动跑 `fix-firewall.bat`。

## 已知注意事项

- 手机必须保持亮屏、浏览器在前台；切后台或锁屏，浏览器会暂停摄像头，画面停住。
- 手机要连在**电脑热点**上，本机 IP 应为 `192.168.137.1`；连着原 WiFi 时改用 WLAN 地址
  （探针的 Other addresses 会列出来）。
- 证书缓存在 `certs/`（不写 AppData），换网络/换 IP 后若手机提示证书错误，
  删掉 `certs/` 重启即可重新生成。
- 程序退出时停止 phonesense 服务并卸载 mixer，端口不会残留占用。

## 排障

```bat
probe.bat          :: 只看链路，每秒打印 fps/res/bytes
probe.bat --duration 5
.venv\Scripts\python.exe dev_smoke_ui.py    :: 不接手机跑界面并截图到 docs/
tests\camera_enum\run.bat                    :: 手机能枚举出几个摄像头（独立测试台）
```

## 子目录：摄像头枚举测试

`tests\camera_enum\` 是一个**独立实验台**（不影响主程序），用来回答「这台手机的浏览器到底
暴露了几个摄像头」。phonesense 本身不做枚举，枚举发生在手机浏览器里；这个测试台把
`enumerateDevices()` 的结果和每个设备能不能真出画面都测一遍，并回传 `report.json`。
详见 `tests\camera_enum\README.md`。
