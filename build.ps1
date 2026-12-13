# 打包成 onedir 绿色版：dist\snap-and-show\ + dist\snap-and-show-v<ver>-win64.zip
#
# 用法：build.bat（或 powershell -ExecutionPolicy Bypass -File build.ps1）

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

function Fail($msg) {
    Write-Host "[ERROR] $msg" -ForegroundColor Red
    exit 1
}

$py = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
    Fail '.venv 不存在，先执行：py -3.12 -m venv .venv && .venv\Scripts\python.exe -m pip install -r requirements.txt'
}

& $py -c "import PyInstaller" 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host '[INFO] 安装 PyInstaller ...'
    & $py -m pip install pyinstaller
    if ($LASTEXITCODE -ne 0) { Fail 'pip install pyinstaller 失败' }
}

$ver = (& $py -c "import config;print(config.APP_VERSION)").Trim()
Write-Host "[INFO] 构建 snap-and-show v$ver ..."

Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue

& $py -m PyInstaller --noconfirm --clean snap-and-show.spec
if ($LASTEXITCODE -ne 0) { Fail 'PyInstaller 打包失败' }

$out = Join-Path $root 'dist\snap-and-show'
Write-Host '[INFO] 布置 assets\ 与 bgm\ ...'
Copy-Item -Recurse -Force (Join-Path $root 'assets') $out
New-Item -ItemType Directory -Force (Join-Path $out 'bgm') | Out-Null
if (Test-Path (Join-Path $root 'bgm\.gitkeep')) {
    Copy-Item (Join-Path $root 'bgm\.gitkeep') (Join-Path $out 'bgm')
}

$note = @(
    '手机摄像头拍照工具（Snap & Show）',
    '',
    '1) 双击 snap-and-show.exe 启动；第一次会弹 UAC，点「是」放行防火墙。',
    '2) 手机连上电脑热点（热点名 / 密码显示在程序窗口的二维码上方）。',
    '3) 手机浏览器打开窗口里的地址，过一次证书提示，点「连接」→「开启摄像头」。',
    '4) 电脑上点「拍摄」，照片存到 download\ 目录。',
    '',
    'assets\   音效文件（可替换 shutter.wav）',
    'bgm\      背景音乐，放 ogg/mp3/wav/flac 进去就会循环播放',
    'download\ 拍摄结果（首次运行自动创建）',
    'certs\    自签证书（首次运行自动创建，删掉会自动重生成）',
    'logs\     运行日志，出问题先看这里（首次运行自动创建）',
    '_internal\ 程序运行文件，不要删除或改名',
    '',
    '整个文件夹可以直接复制到别的电脑用，不需要安装 Python。'
)
Set-Content -Path (Join-Path $out '使用说明.txt') -Value $note -Encoding UTF8

$zip = Join-Path $root "dist\snap-and-show-v$ver-win64.zip"
Write-Host '[INFO] 压缩 ...'
Compress-Archive -Path (Join-Path $out '*') -DestinationPath $zip -Force

$sizeMb = [math]::Round((Get-ChildItem $out -Recurse -File | Measure-Object Length -Sum).Sum / 1MB, 1)
Write-Host ''
Write-Host "[DONE] 目录 $out  ($sizeMb MB)" -ForegroundColor Green
Write-Host "[DONE] 压缩包 $zip" -ForegroundColor Green
