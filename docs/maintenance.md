# 从功能找到源码

[运行和安装](installation_ankiweb.md) · [桌面核对](manual_anki_acceptance.md) · [当前版本](release_notes_v0_26.md) · [参与开发](../CONTRIBUTING.md)

## 入口与职责

| 想改什么 | 从哪里看 |
| --- | --- |
| Anki 启动、菜单与版本 | [插件入口](../ankiforge_ai/__init__.py) 和 [清单](../ankiforge_ai/manifest.json) |
| 首页、制卡和设置 | [工作台](../ankiforge_ai/ui/studio.py) 负责导航，[首页](../ankiforge_ai/ui/studio_home.py)、[写一张](../ankiforge_ai/ui/write_one.py)、[设置](../ankiforge_ai/ui/studio_settings.py) 各管一页 |
| 试学、编辑、冲突与清单 | [试学](../ankiforge_ai/ui/studio_review.py)、[编辑](../ankiforge_ai/ui/studio_edit.py)、[冲突](../ankiforge_ai/ui/studio_conflict.py)、[写入清单](../ankiforge_ai/ui/write_list.py) |
| 课程、要求与变式 | [学习项目](../ankiforge_ai/agent/projects.py)、[个人方法](../ankiforge_ai/agent/personal.py)、[优先级](../ankiforge_ai/agent/preferences.py)、[换一道](../ankiforge_ai/agent/variations.py) |
| 材料与图片 | [导入](../ankiforge_ai/importers)、[文档](../ankiforge_ai/document)、[手机待办](../ankiforge_ai/agent/mobile_capture.py)、[遮挡](../ankiforge_ai/agent/occlusion.py) |
| 助手连接与草稿 | [桌面控制器](../ankiforge_ai/ui/agent_controller.py)、[本机传输](../ankiforge_ai/agent/transport.py)、[请求服务](../ankiforge_ai/agent/service.py)、[交接](../ankiforge_ai/agent/handoffs.py) |
| 既有笔记、重复与写入 | [学习库适配](../ankiforge_ai/agent/collection.py)、[增量比较](../ankiforge_ai/agent/incremental.py)、[模板识别](../ankiforge_ai/agent/templates.py) |
| 笔记类型与卡面 | [卡面目录](../ankiforge_ai/agent/card_faces) 统一登记格式，[已发布样式核对](../tests/cards/test_saved_templates.py) 固定旧卡的字段、正反面与 CSS |
| 内置生成与旧工作流 | [生成管线](../ankiforge_ai/pipeline)、[工作台状态](../ankiforge_ai/workbench)、[AI 适配器](../ankiforge_ai/ai) |
| Skills、CLI 与 MCP | [起点](../skills/ankiforge/SKILL.md)、[命令行](../skills/ankiforge/scripts/forge.py)、[MCP](../skills/ankiforge/scripts/forge_mcp.py) |
| 独立体验与发行 | [启动器](../scripts/trial)、[分发文件](../scripts/release)、[实机检查](../scripts/checks)、[历史格式复验](../scripts/compat) |

## 命名和兼容

- 新模块按职责命名。`studio_home.py` 负责首页，`mobile_capture.py` 处理手机摘录。版本变化写入发行说明。尽量让同一功能在下个版本仍能从原位置找到。
- `learning_1.py` 至 `learning_3.py` 和 `pocket_4.py` 至 `pocket_8.py` 的数字对应学习库里已保存的笔记类型。第一版名称没有数字后缀。新增设计另立编号，在 `LAYOUTS` 注册。不能只凭同名或同一份 CSS 判断某个个人模板可被接管。
- `ankiforge_ai`、AnkiWeb 编号 `1227582295`、既有字段、配置键、数据库名、CLI 参数、协议操作名和已导出的媒体名有外部使用者。更名需要迁移方案和旧版读取验证。
- 测试按领域放在 [tests](../tests) 下。桌面插件与隔离启动器分开构建。公开源码不需要原作者的体验库、原始评测日志或任何账号。

## 重建与核验

在包含 `ankiforge_ai` 和 `dist` 的仓库根目录运行。建议用 CPython 3.13。基础检查无须 Anki、网络或 AI 密钥。

```sh
python -IB -X utf8 scripts/build_ankiaddon.py --check
python -B -s -X utf8 -m unittest discover
python -IB -X utf8 scripts/build_ankiaddon.py
python -IB -X utf8 scripts/build_ankiaddon.py --check
```

第一步只读核对已提交的两个归档、每个成员、[运行源码标记](../dist/runtime-source.json) 与 [SHA-256](../dist/SHA256SUMS.txt)。第三步会重建本地归档。源码包中没有 `.git` 也能核对。不同的 zlib 版本可能影响压缩字节，若最后一步失败，请保留原文件并检查差异，避免直接重写摘要。

需要 MCP 回归时，在独立虚拟环境安装 [固定依赖](../skills/ankiforge/scripts/mcp-requirements.txt)，再执行下列命令。基础发现可跳过可选 SDK，Inspector 仍需另配客户端。

```sh
python -IB -X utf8 scripts/check_mcp_env.py --require
python -B -s -X utf8 -m unittest tests.agent.test_agent_mcp
```

### 维护者冻结新版本

1. 同步入口、清单、包版本检查、说明与配套工具版本。若改 CLI，核对 [Mac 诊断](../scripts/release/mac_diagnostics.py) 的指纹。先提交运行代码和 Skills。
2. 用 `python -IB -X utf8 scripts/build_ankiaddon.py --freeze` 记录运行代码所在提交，生成插件、Skills、源码标记和校验表。再用 `--check` 核对。普通开发使用无参数构建，不覆盖发行指纹。
3. 在新临时目录复验，再提交 `dist` 和文档。发布提交可以晚于安装包里的源码提交。可用 `git diff <源码提交> HEAD -- ankiforge_ai` 检查两者运行代码是否一致。
4. 标签、下载附件和原 AnkiWeb 条目使用同一份插件。归档不包含配置、用户数据、密钥、日志或日常学习库。检查是否有真实路径和私人材料，再发布。

### 从旧公开版验证更新

在已获取旧提交的本地 Git 仓库准备一个**全新的空目录** `build`（PowerShell 下使用 `New-Item -ItemType Directory -Path build`）。下面用 Python 保存旧包字节，避免终端编码损坏二进制。Windows 上先正常退出 Anki。使用与已安装 Anki 的 `app_packages` 匹配的 64 位独立 Python，或在已有匹配 `aqt` 的隔离环境省略 `--packages`。

```powershell
python -c "from pathlib import Path; import subprocess; Path('build/previous.ankiaddon').open('xb').write(subprocess.check_output(['git','show','1bea886e49f1a634818f4fec07864053413edc50:dist/ankiforge_ai.ankiaddon']))"
python -IB -X utf8 scripts/checks/check_ankiweb_upgrade.py build/previous.ankiaddon build/upgrade --packages "$env:ProgramFiles/Anki/app_packages"
```

[升级检查](../scripts/checks/check_ankiweb_upgrade.py) 限定旧包指纹，使用数字编号和 Anki 的安装器。进程使用临时数据目录，核对旧笔记与调度、草稿、手写、翻面、写入和撤销。它不会到个人目录查找旧包。

## 隔离体验版

```sh
python -IB -X utf8 scripts/build_trial.py build/AnkiForge-Trial.zip
python -IB -X utf8 scripts/build_trial.py build/AnkiForge-Trial.zip --check
```

构建前先创建 `build` 目录，输出文件须为新文件。Windows 入口要求 Anki 26.11 与独立的 64 位 CPython 3.13。主入口、三个备用入口和 [Mac 检查](trial/mac.txt) 都来自当前源码。默认包含手机摘录页。可选 `--sample` 只接受已经冻结的六卡合成样本，核对含样本的压缩包时 `--check` 会直接读取包内副本。新导出的 Anki 牌组包含时间信息，不能用任意同名文件替代原样本。

解压到新位置后，可用 [入口核对](../scripts/checks/check_windows_entry.py) 验证四个入口，用 [流程核对](../scripts/checks/check_trial_session.py) 检查 `e2e`、`course` 和 `cli`。在专用 Windows 测试桌面运行。只用合成材料和空白库，关闭其他 Anki，保留每次新建的输出目录用于排查。勿将其提交到仓库。
