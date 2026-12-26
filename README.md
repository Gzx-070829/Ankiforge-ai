# AnkiForge AI

**先试答，再决定哪张卡值得留下。** 用自己的笔记、图片或一段对话做题。可以自己写一张，也可以让已有的 AI 助手起草。翻面后想验证理解，就换个情境再答一次。

[AnkiWeb · 1227582295](https://ankiweb.net/shared/info/1227582295)　·　[下载 0.26.1](https://github.com/Gzx-070829/Ankiforge-ai/releases/tag/v0.26.1)　·　[新手指南](docs/getting_started.md)　·　[English](README.en.md)

![桌面工作台，粘贴材料，自己写一张或试答例题](docs/assets/current/workbench.png)

## 第一次使用

1. 在 Anki 桌面端打开 **工具 → 插件 → 获取插件**，输入 `1227582295`，重启。已安装的用户选 **检查更新**。也可以[从文件安装](docs/installation_ankiweb.md)。两种来源只保留一份启用的插件。
2. 从 **工具 → AnkiForge AI** 打开工作台。选一个普通测试牌组，粘贴一句“采样频率是 200 Hz”，点 **自己写一张**，问“采样频率为 200 Hz，相邻采样点相隔多久？”。
3. 点 **保存并试答**。写下思路再翻面，看自己能否说明为什么是 5 毫秒。要改就回到编辑，要留就到 **写入清单** 核对牌组、重复项和新增数量，最后确认。

这是 Anki 桌面端插件，安装包不含共享牌组。自己写卡和试答无需密钥。升级前请[备份学习库、媒体与插件数据](docs/installation_ankiweb.md)。

## 用自己的方法出题

- **从上一段对话接着学**　解压 [Skills 1.9.0](dist/ankiforge-skills.zip)，按[接入说明](docs/getting_started.md#安装与接入)开启本机连接。告诉助手“按这门课的习惯做一张，先让我答”。用完断开。只需命令行时无需安装 [MCP](docs/mcp.md)。
- **改一次，以后沿用**　在审核中改好问题，点 **以后也这样问**。选择只试一次，或明确保存到这门课。下次在相同学习库和授权范围内继续，不依赖旧对话。
- **换一道**　翻面后选 **只改一处** 或 **换个情境**。临时练习独立于原卡和 Anki 评分。保留变式需要另行审核。正式复习时可选 **稍后再练**。
- **对照原文和原图**　[导入材料](docs/importing_materials.md)，试学后再看来源。随身卡 8 支持分段读图和公式自查。PDF 能力取决于宿主和页面内容，未内置 OCR。

| 先独立作答 | 翻面后核对 | 确认写入范围 |
| --- | --- | --- |
| ![问题](docs/assets/current/question.png) | ![答案](docs/assets/current/answer.png) | ![清单](docs/assets/current/selection.png) |

## 数据与复核

内置生成可选。主动调用时，材料会按[服务设置](docs/ai_settings_and_privacy.md)发送给所选服务，API key 仅在本次会话内使用。外部助手使用自己的服务和权限。草稿、课程与回执保存在本机，写入前需人工审核。启用旧卡修改时，请逐项[对照变化](docs/review_workbench.md)。[回执与撤销](docs/write_safety_and_traceability.md) · [隐私与清理](PRIVACY.md)

[出题模式](docs/card_modes_and_templates.md)包括 concept、definition、exam 和 quick_review。[质量筛查](docs/card_quality_system.md)的 ready、review、blocked 状态和[来源与偏好 preferences](docs/card_quality_and_source_evidence.md)只帮助定位问题。质量提示不能保证答案准确，使用者对最终卡片负责。

## 开发与维护

[按功能找代码](docs/maintenance.md) · [插件安装包](dist/ankiforge_ai.ankiaddon) · [本版变化和验证范围](docs/release_notes_v0_26.md) · [排错](docs/troubleshooting.md) · [参与开发](CONTRIBUTING.md) · [安全反馈](SECURITY.md)

```sh
python -B -X utf8 -m unittest discover
python -IB -X utf8 scripts/build_ankiaddon.py
```

开发构建会更新本地 `dist/`。从干净源码复核公开包，请按[重建步骤](docs/maintenance.md#重建与核验)检查源文件指纹与安装包摘要。
