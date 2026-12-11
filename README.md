# Aura Studio Companion

面向 Windows 的非官方 Harman Kardon Aura Studio 5（琉璃 5）控制应用。通过低功耗蓝牙读取和设置灯光、均衡器及待机时间，也可以通过本地 MCP 让 Codex 等客户端按用户指令控制音响。不需要安卓手机或音响账号。

> 独立项目，与 Harman Kardon、JBL 或其所有者没有关联。当前为预览版，macOS 尚未实现。

![AI 氛围工作室](docs/images/studio.png)

<details>
<summary>查看更多界面：均衡器与设备设置</summary>

![均衡器界面](docs/images/equalizer.png)

![设备设置界面](docs/images/settings.png)

</details>

截图为示例界面，显示的参数是演示数据。左侧动画根据音响设置模拟，不是音响实拍或音乐实时分析。

## 当前功能

| 功能 | 状态 |
| --- | --- |
| 按已配对音响身份发现、连接，读取实时灯光状态 | 已在一台 Aura Studio 5 和 Windows 11 上验证 |
| 灯光总开关、亮度、灯效、颜色、动态强度、灯光区域 | 已在同一台设备上逐项修改、读回并恢复原设置 |
| 七段均衡器读取和调节（−6 至 +6 dB） | 已在同一台设备上修改、读回并恢复原设置 |
| 本地多个 EQ 配置与流行、摇滚等推荐曲线 | 已验证保存、选择及应用逻辑；推荐曲线不是厂商官方预设 |
| 自动待机（从不、10 分钟、1 / 2 / 4 小时） | 已在同一台设备上逐项修改、读回并恢复原设置 |
| 本地 MCP：读取状态、调节灯光 / EQ / 待机 | 已用 MCP 客户端及一台实际音响验证读取、亮度修改和恢复 |
| AI 氛围工作室 | 音乐能量随动、屏幕取色、场景作品、每日计划；新功能仍需更多设备实测 |
| 桌面应用和 MCP 共用控制连接 | 桌面程序运行时通过本机认证桥接，自动控制与手动控制共享一个连接 |
| 固件更新、立体声及多机联动 | 尚未完成 |
| 其他型号和固件 | 尚未验证；不能假定兼容 |

验证过的是一台实际设备，并不代表所有 Windows 蓝牙适配器、音响固件或其他地区版本均已验证。本项目的目标是逐步实现手机 App 功能，目前还不是完整替代品。

## 普通用户初始化

1. 在 Windows“设置 → 蓝牙和设备”中正常配对并连接 Aura Studio 5。
2. 双击 `AuraStudioCompanion.exe`（源码工作区中位于 `dist/`）。首次启动若控制通道无法发现，请在手机上退出官方 App，然后短按一次音响蓝牙键，再在应用里点击“连接音响”。短按可能暂时影响播放；不要长按、重置音响或删除配对。
3. 连接后，灯光控制会读取音响当前状态。若发现控制通道失败，请确认音响通电、Windows 蓝牙打开并靠近电脑，然后重试。音响支持的功能与固件可能不同。
4. 点击“断开连接”或关闭窗口后，可回到手机 App 使用。不要同时用两个控制器反复修改设置。

均衡器支持 0.5 dB 步进；拖动后，点击“应用均衡器”才会发送到音响。“全部归零”只调整界面，点击应用后生效。应用会在连接期间定期读取灯光状态；左侧可拖动的立体音响预览依据模式、颜色、亮度和灯光区域模拟，内部火山形结构使用程序生成的三维网格。预览是视觉近似，**不是音响实拍或实物尺寸扫描**。

## AI 氛围工作室

连接音响后，点击左侧“AI 氛围工作室”：

1. **音乐随动**：选择电脑默认输出或麦克风，选择风格和亮度上限，再点击开启。声音只在本机内存中分析，不保存或上传。开启麦克风会拾取环境人声；手机直接播放到音响时，可选择麦克风。可显式保存、清除歌曲风格记忆。
2. **屏幕氛围**：主动开启后，本机定期提取主屏幕平均色，不保存或上传画面。设备不支持某种颜色时显示提示。
3. **灯光工坊**：选择或自定义模式、颜色和亮度，组合为多个步骤，保存、播放、导入或导出作品。文字推荐是离线关键词规则；可使用 Codex MCP 根据描述创作作品。
4. **场景与计划**：播放已保存作品或设置每日计划。应用须保持运行且音响已连接；计划和窗口设置保存在本机。手动调整灯光或 EQ 会停止正在运行的自动模式。

音乐分析目前使用音量能量和粗略频段比例进行慢速调度，并非精确踩拍、歌曲段落识别或语义情绪分析。作品是按步骤切换，**尚不保证渐变、封面配色或设备画面同步**。琉璃 5 各灯效的颜色能力不同，以设备返回结果为准；自动模式尚需更多真实音乐和设备验证。[详细说明](docs/AI-STUDIO.md)

推荐音效按钮会直接应用项目提供的自定义曲线。按“保存当前”可以把当前滑块配置命名保存到本机；从下拉框选择后点击“应用配置”。这些配置位于 `%LOCALAPPDATA%\AuraStudioCompanion\equalizer-presets.json`，不会上传。

不需要安装蓝牙驱动、管理员权限或联网账号。Windows 需要受支持的蓝牙适配器和 BLE。首次发现可能需要按音响蓝牙键。此版本只识别恰好一台名为 `Aura Studio 5` 的已配对设备；多台同名设备、Wi-Fi 版、非 Windows 11 的兼容性尚未验证。

## 从源码运行

依赖 Python 3.11+、PySide6 Essentials、Bleak、NumPy、SoundCard 和 Windows SDK。已安装 `uv` 时：

```powershell
uv run python main.py
```

`uv` 会使用 `pyproject.toml` 安装项目依赖。

构建 Windows 可执行文件：

```powershell
uv run --with pyinstaller python -m PyInstaller --noconfirm --clean --onefile --windowed --name AuraStudioCompanionAI --hidden-import winsdk.windows.media.control main.py
```

## 适配其他音响

从 [`skills/harman-speaker-adapter/SKILL.md`](skills/harman-speaker-adapter/SKILL.md) 开始，按其中的初始化、身份确认、协议调查和实机验证流程扩展。`profiles.py` 保存型号身份和 UUID，`transport.py` 保存琉璃 5 的命令与状态解析。只填写另一个产品的名称或 UUID 不会自动使其兼容；必须独立核实协议和能力，再把确认过的功能接入界面。Mac 贡献者请先阅读 [macOS 移植指南](docs/MACOS.md)。

在 Codex 中使用时，可将本仓库的 `skills/harman-speaker-adapter` 目录复制到当前用户的 `.codex/skills/` 下，并在新会话里调用 `$harman-speaker-adapter`。预览压缩包中的源码和 Skill 位于 `source/`。

如需检查连接，可在 PowerShell 中运行 `./AuraStudioCompanion.exe --diagnose ./diagnostic.json`；诊断只读取音响状态，输出不包含蓝牙地址。

## 用 AI 控制音响

本地 [MCP 服务](docs/MCP.md)可以查询状态、调整灯光和 EQ、创建灯光作品、控制自动模式或表示 Agent 状态。桌面应用连接时，MCP 通过本机桥接复用连接；应用未运行时，基础设备工具可直接连接。Codex 不会自动感知每个任务状态，需客户端明确调用相关工具。

## 项目结构

| 路径 | 用途 |
| --- | --- |
| `main.py` / `art.py` / `art3d.py` | PySide6 桌面界面和可旋转的程序化立体音响预览 |
| `design.py` | 桌面控件、矢量图标和自适应布局 |
| `transport.py` / `profiles.py` / `probe.py` | 设备身份、蓝牙连接及已验证的协议 |
| `presets.py` | EQ 推荐曲线和本地个人配置 |
| `mcp_server.py` | 本地 stdio MCP 服务 |
| `studio.py` / `music.py` / `scenes.py` | 工作室界面、本地声音分析和场景文件 |
| `bridge.py` / `control.py` | 本机连接共享和设备能力检查 |
| `skills/harman-speaker-adapter/` | 其他型号的研究与适配 Skill |
| `docs/` | 软件截图、MCP 和 macOS 移植文档 |

## 分享源码或应用

可分享源码和构建出的可执行文件；不要分享 `research/`、个人蓝牙地址、官方 App 安装包、抓包或任何账号数据。`research/` 是本机研究目录，不属于发行包。Windows 可执行文件未经过厂商签名，不代表官方发布。

本项目使用的 PySide6、Qt、Bleak 和 MCP SDK 各有独立许可；分发程序时请遵守相应依赖的许可要求。
