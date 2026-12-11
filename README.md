# Aura Studio Companion

面向 Windows 的非官方 Harman Kardon Aura Studio 5（琉璃 5）控制应用。可以调灯光、七段均衡器和自动待机，也包含本地 AI 氛围工作室、MCP 控制入口与可旋转的程序化 3D 音响预览。

> 独立社区项目，与 Harman Kardon、JBL 或其所有者没有关联。当前是预览版；macOS 尚未实现。

![AI 氛围工作室](promo/screenshots/02-ai-atmosphere-studio.png)

## 界面截图

截图中的音响参数为演示数据，左侧 3D 预览是程序生成的视觉近似，不是音响实拍或实物尺寸扫描。

| 灯光与氛围 | 均衡器 |
| --- | --- |
| ![灯光控制](promo/screenshots/01-lighting-control.png) | ![声音均衡器](promo/screenshots/03-equalizer.png) |

![设备与设置](promo/screenshots/04-device-settings.png)

## 小红书与分享素材

- [产品介绍长图（1440 × 2560）](promo/xiaohongshu-overview.png)：包含功能、上手步骤和二次适配流程。
- [AI 氛围新功能概念图（1440 × 2240）](promo/ai-atmosphere-feature-concept.png)：明确区分当前能力与未来设计方向。
- [图标预览](assets/aura-studio-companion.png) · [SVG 源文件](assets/aura-studio-companion.svg) · [Windows ICO](assets/aura-studio-companion.ico)
- [四张软件界面截图](promo/screenshots/)
## 已实现功能

| 模块 | 功能 |
| --- | --- |
| 灯光控制 | 开关、亮度、六种灯效、颜色、动态强度、灯光区域 |
| 声音均衡 | 七段 EQ（125 Hz 至 8 kHz），0.5 dB 步进，本地保存多个配置 |
| 设备设置 | 读取和设置自动待机时间 |
| AI 氛围工作室 | 本机音乐能量随动、屏幕平均色氛围、灯光作品、每日计划 |
| MCP | 查询设备状态，按用户指令控制灯光、EQ、待机与作品 |
| 3D 预览 | 可拖动旋转的程序化琉璃 5 造型，按当前灯效状态模拟光影 |

音乐随动以音量能量和粗略频段比例慢速调度，不做精确踩拍或语义情绪识别。音频与屏幕色彩在本机处理，不上传。Codex 不会自动感知任务状态，需客户端明确调用 MCP 工具。

已在一台 Aura Studio 5 和 Windows 11 上验证。实际支持能力会受设备固件和蓝牙适配器影响。固件升级、立体声、多机联动和 macOS 控制尚未完成；本项目不是官方手机 App 的完整替代品。

## Windows 安装与快速开始

目标环境为 Windows 11 x64，需蓝牙 BLE。配对音响不需要安装额外驱动、管理员权限或 Harman Kardon 账号。

1. 在 Windows「设置 → 蓝牙和设备」里正常配对并连接 Aura Studio 5。
2. 运行 Aura Studio Companion 安装程序；安装为当前 Windows 用户，不需要管理员权限。安装完成后从「开始」菜单打开。
3. 在应用里点击「连接音响」。连接成功后，灯光页会读取设备当前状态。
4. 调好灯光或 EQ。EQ 滑块修改后需点「应用均衡器」才会写入音响。
5. 使用完成后关闭应用，再回到手机 App 控制音响。

如果首次发现不到 BLE 控制通道：先退出手机上的 Harman Kardon One，再短按一次音响蓝牙键并重试。短按可能暂时影响播放；不要长按、重置音响或删除已有配对。不要同时用两个控制器反复修改设备。

### 安装包与本地构建

仓库提供 NSIS 安装脚本和构建脚本。Windows 开发者在项目根目录运行：

~~~powershell
winget install --id NSIS.NSIS --exact --source winget
./scripts/build_windows.ps1
~~~

成功后，x64 安装包会生成在 `dist/AuraStudioCompanion-Setup-0.3.1-preview-x64.exe`。安装器创建开始菜单快捷方式，按当前用户安装，并保留用户 EQ 配置和场景文件。未经代码签名，Windows 可能提示发布者未知或显示 SmartScreen 提醒。若 GitHub Releases 页面已有预览版安装包，可从 [Releases](https://github.com/nacayu/aura-studio-companion-review/releases) 下载。

## 使用说明

- **灯光与氛围：** 选择海洋、极光、繁花、日出、壁炉或纯色；调整亮度、颜色、动态强度和灯光区域。某些灯效的颜色能力由音响固件决定。
- **声音与均衡器：** 拖动 7 个频段，点击「应用均衡器」。流行、摇滚、人声等是一键建议曲线，不是厂商官方预设。保存当前配置后，可在本机命名并再次应用。
- **设备与设置：** 可选从不、10 分钟、1 / 2 / 4 小时自动待机。
- **AI 氛围工作室：** 选择系统输出或麦克风做本机能量分析；也可以读取主屏幕平均色、创建并播放分步灯光作品、设置每日计划。声音和屏幕画面不会保存或上传。麦克风模式可能拾取环境人声。
- **Codex / MCP：** 按 [MCP 配置指南](docs/MCP.md)连接本地服务。桌面应用打开时通过本机桥接复用设备连接；应用未打开时，基础设备工具可单独连接。

完整的普通用户指南见 [docs/USER-GUIDE.md](docs/USER-GUIDE.md)。

## 开发与二次适配

### 运行源码

依赖 Python 3.11+、PySide6 Essentials、Bleak、NumPy、SoundCard 和 Windows SDK。安装 uv 后，在项目根目录运行：

~~~powershell
uv run python main.py
~~~

### 适配其他音响

1. 从 [$harman-speaker-adapter](skills/harman-speaker-adapter/SKILL.md) 开始，按流程确认设备身份、调查控制协议、初始化并验证每项能力。
2. 在 `profiles.py` 添加经实机确认的型号和服务身份。
3. 在 `transport.py` 实现连接、读写、状态解析和能力检查。
4. 将能力接入 `main.py`、`control.py` 与 `mcp_server.py`，保持桌面界面和 MCP 行为一致。
5. 对照现有 `tests/` 增加协议、状态解析和界面覆盖；用实际设备验证写入、读回并恢复原状态。

Mac 贡献者请看 [macOS 移植指南](docs/MACOS.md)。它是移植路线和验证清单，**不是现成的 Mac 应用**。AI 氛围工作室接口和本地 MCP 可从 [AI 工作室说明](docs/AI-STUDIO.md) 与 [MCP 指南](docs/MCP.md)了解。

### 构建结构

- `assets/aura-studio-companion.svg`：矢量图标源文件
- `assets/aura-studio-companion.ico`：Windows 多尺寸图标
- `scripts/build_windows.ps1`：生成 PyInstaller 程序和 NSIS 安装包
- `installer/aura-studio-companion.nsi`：用户级 Windows 安装器定义

## 隐私、授权与已知限制

诊断命令只读取设备状态，不输出蓝牙地址。EQ 配置、场景和窗口偏好保存在本机。自动灯效尚需更多音响与音乐场景验证。截图使用演示数据。

仓库目前**尚未选择开源许可证**。公开可查看不等于授权他人复制、修改、发布或商业再分发；有意二次开发或分发前请先联系作者确认授权。应用和安装包均未经过 Harman Kardon/JBL 授权，也没有厂商代码签名。
