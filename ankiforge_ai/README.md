# AnkiForge AI · 桌面插件

本目录是 Anki 桌面插件。安装 `dist/ankiforge_ai.ankiaddon` 后重启 Anki。首次使用参阅仓库中的 [中文指南](../docs/getting_started.md)。

- **工具 → AnkiForge AI** 可粘贴材料，直接选择 **自己写一张**。也可以导入文档，在 AI 设置中配置服务，主动生成后选择普通牌组，点击 **保存草稿并预览**。
- **工具 → AnkiForge AI · 草稿与 Agent** 可重开历史任务、保存偏好、启用或断开本机连接。外部 Agent 使用单独的 `dist/ankiforge-skills.zip` 和 Python 3.9+。已生成的卡片无需另配模型。
- 审核时请对照摘录检查正反面，保存修改后再确认。未经确认不会写入 Anki。写入后可在浏览器查看本机结果。
- API key 仅限本次工作台使用。已保存的草稿、摘录、图片和回执保存在当前用户配置，详情见[隐私说明](../docs/ai_settings_and_privacy.md)。关闭任务窗口不等于断开连接。

## 历史开发资料

[早期管线记录](../docs/pipeline_v0_5_summary.md)和[服务调用检查](../docs/dev_real_provider_smoke.md)仅供开发参考。后者为 dev-only 工具，会向模型服务发送指定文本，不会写入 Anki。旧版 mock、手动字段映射与自动套用模板的说明不适用于当前入口。
