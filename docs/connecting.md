# 第一次连接 AnkiForge AI

已经能在 Agent 中调用 ankiforge 的用户，直接请它“检查当前 Anki 连接，告诉我是否能复核草稿，先别制卡”。若学习库正确、工具可用，就可以交给它材料和学习目标。**使用外部 Agent 无需配置插件内置 Provider 或第二份密钥。**

## 先查本机连接

1. 安装同版插件并重启 Anki，打开目标资料库。在 **工具 → AnkiForge AI · 草稿与 Agent** 启用本机 Agent 连接。只在需要时启用，用完断开。连接期间同一系统用户下的其他程序也可能访问已开放的数据。
2. 将可信的 Skills 包解压到固定位置，保持五个技能目录同级。在能看到 `scripts` 的 `ankiforge` 目录打开终端。也可以请能运行本地脚本的 Agent 代做检查。

```powershell
python scripts/forge.py doctor --mcp
```

| 结果 | 下一步 |
| --- | --- |
| `connected` 为真 | 本机客户端已经能向 Anki 查询能力。能运行脚本的 Agent 可以直接使用 [CLI](../skills/ankiforge/SKILL.md) |
| `connected` 为假 | 按 `hint` 提示检查当前资料库、连接开关和系统用户。若连接失效，请断开后重新启用 |
| `project_available` 为假 | 不能接手学习任务。先核对插件与 Skills 是否成套升级，再重启 Anki 和 Agent 会话 |
| `review_available` 为假 | 连接到了未声明复核功能的插件。要使用复核，请升级插件与 Skills，重启 Anki 并重新启用连接 |
| `mcp_ready` 为真 | 本机找到能加载配套 MCP 依赖的 Python。还需在客户端确认工具已经登记并能调用 |
| `mcp_ready` 为假 | 可用 CLI。已有独立环境时可在诊断和生成命令后附 `--mcp-python "解释器完整路径"`。确实需要 MCP 且没有合适环境时，再按[独立环境安装步骤](mcp.md)安装解压包清单中的依赖 |

仅查本机连接用 `python scripts/forge.py doctor`，需要 Python 3.9+。加上 `--mcp` 时会额外检查 MCP 所需的 Python 3.10+ 和依赖。两项都就绪才返回退出码 0。诊断只向 Anki 查询能力，不输出会话、连接令牌、学习库名或学习内容，也不测试客户端登录、模型额度或内置 Provider。

## 从打开任务到拿到回执

在 Anki 选择任务并核对范围，点 **交给已有 Agent**。把窗口里的说明交给 Agent。等待接手期间，插件不会代你发送材料。Agent 也能从对话新建学习任务，无需回填原文。收到读取结果只说明任务可读，直到有实际送审记录才会有可看的草稿。勾选修订的请求可在审核窗撤回，迟到的原请求会失效。

需要继续时，重新打开原任务。连接中断、资料或范围变动后先核对项目版本和授权。查已写入结果时同时看历史回执和当前状态。撤销只改变当前库中的结果。详见[学习任务接口](../skills/ankiforge/references/projects.md)。

## 只在需要 MCP 且尚未登记时生成配置

以下两种方式选一种。生成命令不连接 Anki，不安装依赖，不改客户端配置，不启动常驻服务。

* **Codex CLI** 用户运行 `python scripts/forge.py --config codex`。核对它输出的本机路径，愿意登记时再自行执行输出的整行 `codex mcp add` 命令。Windows 使用 PowerShell。
* **支持 mcpServers 的客户端** 用户运行 `python scripts/forge.py --config json`，核对后按客户端说明导入输出。

默认不开放图片目录。要转交图片，可在生成命令后加 `--images "本次授权的专用文件夹"`。配置输出包含本机路径，请勿公开分享。诊断和生成只检查已信任的环境，请在可信安装目录使用。指定 `--mcp-python` 时只检查该解释器。否则依次尝试环境变量 `FORGE_MCP_PYTHON` 指向的绝对路径、当前解释器和技能目录中已有的 `.mcp-env` 环境。

登记后重开客户端会话，请 Agent 调用 ankiforge 检查当前学习库。若仍看不到工具，检查客户端登记路径是否随升级或移动目录而失效。已有任务断线后先核实学习库，再让 Agent 用原任务编号查询进度，避免重复提交。最终写入仍需本人在 Anki 核对后批准。
