# macOS 移植指南

> 这是给贡献者的移植路线，**目前没有完成或验证 macOS 版**。现有发行程序仅在 Windows 11 和一台 Aura Studio 5 上测试过。

## 可复用的部分

- `main.py` 的 PySide6 页面、`art.py` 动画和 `presets.py` 本地配置结构可以作为起点，但字体、窗口尺寸、滚动和系统配色需要在 macOS 上实测。
- `transport.py` 的 AA 帧构造、响应解析和能力校验可以作为协议参考；它目前同时包含 Windows 设备发现，不能直接在 Mac 上运行。
- `mcp_server.py` 的工具接口可复用，连接建立应交给平台适配层。
- `profiles.py` 的琉璃 5 PID 和 GATT UUID 只适用于已验证型号；不要把它们推广为所有 Harman Kardon 产品的通用协议。

## 需要实现的 macOS 适配

1. 从 `transport.py` 拆出平台设备发现接口。`probe.py` 的 `Get-PnpDevice`、`powershell` 和 Windows PnP 实例 ID 必须替换；不能在 macOS 上调用这条路径。
2. 使用 Bleak 的 CoreBluetooth 后端扫描并保留当次得到的 `BLEDevice`；核对 FDDF 广播、目标产品 ID 和用户确认的设备身份，再连接确认服务与特征。macOS 的 `BLEDevice.address` 是系统标识符，不是 Windows 的蓝牙 MAC，不能照搬 `paired_classic_address()` 或假设可用固定地址。多台相同型号存在时，需要可理解的设备选择与持久化策略；身份不能可靠区分时不要发写命令。[Bleak CoreBluetooth 文档](https://bleak.readthedocs.io/en/latest/backends/macos.html)
3. 在 Mac 上确认服务数据是否完整可见、随机地址变化、主动扫描、连接/断开、通知、最大写入长度和并发控制。若广播中携带稳定身份字段，仍需确认它与用户所选音响的绑定，不应仅凭名称或型号写入。
4. 为应用的 `Info.plist` 配置 `NSBluetoothAlwaysUsageDescription` 并测试系统蓝牙授权和拒绝后的提示。[Apple 蓝牙隐私说明](https://developer.apple.com/documentation/bundleresources/protected-resources)
5. 避免 GUI 与 MCP 同时独占同一 BLE 控制连接；可选择共享受控会话或明确的断开/交接。MCP 的 stdio 必须保持协议输出干净，日志写入 stderr。

## 本地环境

建议在真实 Mac 上使用 Python 3.11+ 和虚拟环境，并安装 `pyside6-essentials`、`bleak`，MCP 功能额外安装 `mcp>=1.12,<2`。以下只用于准备依赖，**当前源码尚不能直接在 macOS 完整连接音响**：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install pyside6-essentials bleak 'mcp>=1.12,<2'
```

## 验收建议

- 在拥有者授权的真实设备上，记录具体机型、固件和 macOS / 蓝牙适配器版本；先做发现、连接和只读状态查询。
- 对亮度、灯效、EQ 与待机分别备份原值，做小幅可逆修改，等待设备回读确认，在 `finally` 中恢复并再次验证。不要把 GATT 写入成功当成设备状态已改变。
- 验证多个灯效来回切换：音响可能只报告部分模式的数据，已有模式信息不能因此消失。
- 验证窗口缩放、暗色模式、Retina、多语言和键盘操作；比较状态刷新及动态模拟，不把动画称为真实灯光采集或音频分析。
- 最后在 macOS 上构建 `.app`，验证蓝牙隐私提示、依赖、签名与分发流程。Qt 官方提供 [`pyside6-deploy`](https://doc.qt.io/qtforpython-6/deployment/deployment-pyside6-deploy.html)；打包结果必须在目标系统独立测试。

贡献其他型号时，请从 [设备适配 Skill](../skills/harman-speaker-adapter/SKILL.md) 开始，并区分模型专属发现、协议和已验证的能力。
