# Codex / MCP 本地控制

本项目包含本地 stdio MCP 服务，可让兼容 MCP 的客户端在你要求时查询或调整琉璃 5。它直接通过本机蓝牙访问音响，不需要音响账号、云服务或将设备信息上传到第三方。

## 功能

| 工具 | 用途 |
| --- | --- |
| `speaker_status` | 读取灯光、七段 EQ 和待机设置 |
| `set_lighting` | 修改开关、模式、亮度、颜色、动态强度或灯光区域 |
| `computer_volume_status` / `set_computer_volume` | 读取或设置 Windows 中 Aura Studio 5 输出端点的电脑音量与静音；不影响手机蓝牙放歌 |
| `set_equalizer` | 设置七段自定义 EQ（−6 至 +6 dB） |
| `apply_equalizer_preset` | 应用项目提供的流行、摇滚等建议曲线 |
| `set_auto_standby` | 修改已验证的自动待机选项 |
| `save_lighting_work` / `list_lighting_works` / `play_lighting_work` | 创建、查看、播放本机灯光作品 |
| `studio_status` / `set_automatic_mode` | 查看或按用户请求启动 / 停止音乐和屏幕氛围 |
| `show_agent_status` | 按明确传入的状态应用对应灯光；不会自行观察任务 |

设置工具要求设备回读确认后才返回成功。推荐曲线是项目建议，不是哈曼卡顿官方预设；EQ 修改会写入音响的自定义曲线。服务不提供固件更新、恢复出厂设置或任意蓝牙指令。

## 在 Windows 上配置 Codex

先安装 Python 3.11+ 和 [uv](https://docs.astral.sh/uv/)，正常配对音响并在源码目录找到 `mcp_server.py`。在 PowerShell 运行以下命令，将路径换成你的实际路径：

```powershell
codex mcp add aura-studio -- uv run --no-project --with bleak --with pycaw --with 'mcp>=1.12,<2' python 'C:\path\to\aura-studio-companion\mcp_server.py'
codex mcp get aura-studio
```

新建或重启 Codex 会话后，尝试“读取琉璃 5 当前灯光设置”或“把音响调成适合夜间阅读的暖色灯光”。需要时移除：`codex mcp remove aura-studio`。`uv` 第一次可能需要联网下载依赖。

桌面应用运行且已连接时，MCP 通过本机回环地址及随机令牌复用桌面的 BLE 连接；令牌保存在当前 Windows 用户的本地数据目录，退出时清除。应用未运行或尚未连接音响时，基础设备工具建立短时 BLE 会话。作品播放和自动模式需要应用运行并连接。请只信任能访问你本机用户数据的程序；手机 App 可能仍会占用设备控制连接。当前身份发现依赖 Windows PnP，macOS 移植见 [MACOS.md](MACOS.md)。

## 可以怎么用

- “给我一个适合听流行乐的音效，并把灯光调成明亮的粉色。”
- “现在想安静阅读，调低亮度，切换舒缓动态，自动待机改为一小时。”
- “读取当前设置，告诉我低频是否比高频高。”

这些操作由客户端根据用户请求决定。音乐随动可由用户主动启动以分析电脑声音或所选麦克风；屏幕氛围仅主动启动后读取画面；每日计划仅在应用运行时生效。本项目不上传音频或屏幕。连接的 AI 客户端如何处理它接收到的歌名、场景及聊天内容，取决于该客户端和模型服务。动画是基于设置的模拟效果，并非灯光实时采集。

MCP 标准与 Python SDK 参考：[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)、[Codex MCP 配置说明](https://developers.openai.com/learn/docs-mcp)。
