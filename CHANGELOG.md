# 更新日志

## v1.0.0 — 2026-12-14

首个公开版本：把安卓手机变成电脑摄像头，一键拍照并全屏展示。

### 能做什么

- **手机当摄像头**：手机浏览器打开 `https://<电脑IP>:8080/phone` 就能推流，不用装 App、不用数据线
- **电脑端操作**：全屏实时预览、拍摄、全屏置顶展示照片、空格/ Esc 快捷键、左旋/右旋/复位
- **音频联动**：快门音效独立通道；照片展示期间 BGM 自动压低，关窗恢复；BGM 列表循环
- **热点管理**：启动时检查并自动打开 Windows 移动热点，界面直接显示热点名称与密码
- **一次 UAC**：双击 exe 就自动提权并放行防火墙，不需要先跑 .bat 再重启
- **手机端可调**：摄像头下拉选择（前摄/后摄 + 浏览器给出的设备名）、4K / 2.7K / 1080P / 720P、30 / 25 / 20 fps、画质低/中/高

### 下载

| 文件 | 大小 | SHA-256 |
|------|------|---------|
| `snap-and-show-v1.0.0-win64.zip` | 42.1 MB | `1da2f70ab3cc41bf6e9f5b28d6e457b6849535416bab12eac205ac5f7aea36e1` |

解压后约 107 MB，目录结构：

```text
snap-and-show.exe     双击启动
assets\               快门音效（可替换）
bgm\                  背景音乐（自己放 mp3/flac 进来自动循环）
_internal\            Python 运行时 + 手机端页面，勿删
使用说明.txt
```

### 快速开始

1. 解压到任意目录（路径不要有中文以外的特殊符号也可以，但避免放在只读目录）
2. 双击 `snap-and-show.exe`，Windows 提示「未知发布者」时点「更多信息 → 仍要运行」，UAC 点「是」
3. 界面会显示连接二维码与热点名称/密码；手机连上该热点后扫码
4. 手机页面先过自签证书提示（高级 → 继续前往），点「连接」，再点「开启摄像头」

### 系统要求

- Windows 10 / 11 x64（本版本在 Win11 上验证）
- 手机端：Android Chrome 或 iOS Safari，需支持 `getUserMedia`
- 电脑网卡需支持「移动热点」（Windows 设置里能开就行）

### 已知限制

- **未做代码签名**：首次运行 SmartScreen 会提示「未知发布者」，属正常现象
- **热点名称/密码**依赖 WinRT 的 NetworkOperatorTetheringManager；个别系统或权限受限时会退化为
  「见 Windows 移动热点设置」，不影响使用
- **手机必须保持亮屏、浏览器前台**，切后台或锁屏浏览器会暂停摄像头，画面会停住
- **分辨率以手机实际返回为准**：4K 需要手机与浏览器都支持，拿不到时浏览器会自动降级
- 首次访问手机页面会有自签证书警告，属预期

### 技术栈

Python 3.12 · Tkinter · Pillow · pygame · phonesense · winsdk · PyInstaller（onedir）

### 致谢

- [phonesense](https://github.com/rajB789/phonesense) 提供手机浏览器推流与本地 HTTPS 服务
- 热点管理思路参考 [UknownPerson/HotspotApp](https://github.com/UknownPerson/HotspotApp)
