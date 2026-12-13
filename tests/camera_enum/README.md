# 摄像头枚举测试（phonesense 链路）

验证问题：**手机浏览器在 phonesense 这套 HTTPS 页面里，到底能枚举出几个摄像头？**

先说结论性的前提：phonesense 自己**不做**摄像头枚举 —— 它只是收手机浏览器推来的 JPEG 帧。
真正的枚举发生在手机浏览器里，靠的是 `navigator.mediaDevices.enumerateDevices()`，能拿到多少
完全由浏览器 + 系统决定。所以这个测试台测的是「你这台手机的浏览器在 HTTPS 下暴露了几个
videoinput，以及每个能不能真的出画面」，这正是 phonesense 能用的上限。

## 跑起来

```bat
run.bat
:: 或
.venv\Scripts\python.exe tests\camera_enum\server.py --port 8090
```

终端会打印手机要打开的地址，例如 `https://192.168.137.1:8090/`。
手机浏览器打开 → 首次要点「高级 → 继续前往」跳过自签证书 → 点「开始检测」。

> 端口 8090 在已有的防火墙放行范围（8080–8099）内，一般不用再加规则；
> 换了端口后浏览器会重新问一次证书。

## 它会做什么

1. 申请一次摄像头权限（`getUserMedia`，因为没权限时 `label` 是空的）；
2. `enumerateDevices()` 列出所有 `videoinput`；
3. **逐个** `getUserMedia({video:{deviceId:{exact:id}}})` 打开，读：
   - `track.getSettings()`：真实分辨率、帧率、`facingMode`
   - `track.getCapabilities()`：`zoom` / `focusMode` / `torch` / `facingMode` 等能力
   - 抓一帧缩略图，确认这个 id 真能出画面（不是个空壳）
4. 把结果 POST 回电脑，终端打印汇总，并写入 `report.json` / `report.jsonl`。

整个过程是串行的、每个设备用完立刻 `stop()` 并解绑，和主程序里的「先停后开」一致。

## 怎么读结果

- **videoinput 数量** = 浏览器愿意暴露的摄像头数。
- **label** 是判断物理镜头的关键，Android 上常见：
  - `camera2 0, facing back` / `camera2 1, facing front` → 一前一后
  - 多摄手机可能有 `camera2 2, facing back` 之类，但**很多机型的超广角/长焦根本不暴露**，
    只给主摄；iPhone 一般也只暴露 2 个。
- `facingMode` 有 `environment` / `user` 就能用主程序现有的前后摄切换；
  如果某个设备 `facingMode` 缺失，主程序就切不到它。
- 同一个 `groupId` 的两个设备通常属于同一颗物理摄像头（不同逻辑流）。

## 预期与边界

- 大多数手机：**2 个**（后置 + 前置）。少数机型 3 个以上。
- 能枚举到 ≠ 能同时用：同时开两路往往失败，所以本测试是串行的。
- 如果只显示 1 个，通常是浏览器省电策略或系统只给了默认摄像头；
  先确认没在别的 App/标签页里占着摄像头，再重开页面。

## 文件

| 文件 | 作用 |
|------|------|
| `server.py` | HTTPS 页面 + 收集上报（复用项目 `certs/` 自签证书） |
| `index.html` | 手机端：枚举 → 逐个打开 → 出缩略图与能力 → 上报 |
| `report.json` | 最近一次上报的完整 JSON（覆盖写） |
| `report.jsonl` | 每次上报追加一行，便于对比多次结果 |
