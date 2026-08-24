# Future Roadmap

Roadmap 表示方向，不是当前功能承诺。所有涉及文件、Anki 数据、联网或凭证的能力都必须重新做威胁建模、测试和人工验收。

当前代码版本为 `v0.16.0`：已实现 goal/depth planning、semantic coverage、十种安全模板族与受保护的审核快捷键；DeckStyle 是默认关闭、所选牌组最多 20 条 note 的聚合功能；Knowledge Gap Preview 是实验性的会话内用户自评，不是客观测量。它不会改变公开的 Create → Review → Write 流程。AI diagnostic grading、persistent mastery、RAG、OCR、自动 retry 和 Cloze 均延期；Endpoint 防护是风险分类与逐会话确认，不是完整 SSRF 证明。

## v1.0 — 稳定与反馈

- 收集真实用户反馈并修正高频 workflow 问题；
- 扩大多学科 fixtures 和 regression tests；
- 稳定 AnkiWeb/手动安装与升级路径；
- 无严重 UI bug、无写入事故；
- 完整双语用户文档和排错材料。
- 评估使用 Anki `QueryOp` / `CollectionOp` 承载 duplicate scan + write sequence；必须保持最终查重与写入顺序、Undo/变更通知和版本兼容，不能改用普通后台线程。
- 完成 workbench 兼容桥迁移后，再按引用清单删除 legacy alias；不得用一次性大重写替换已经通过验收的写入门禁。
- 用脱敏真实反馈扩充版本化质量 fixture；来源证据和近重复提示始终只能辅助人工审核，不能演变为“事实正确”或“语义相同”的自动结论。

## v1.1 — 安全增强

- 经过真实 Anki 验收的 Cloze 安全支持；
- 更强字段映射建议与兼容性解释；
- 更清晰的 pre/post-write report；
- 由脱敏用户反馈驱动的质量规则。

Full undo deferred，除非能够证明只处理当前批次、检测用户后续编辑、执行二次确认并逐项报告失败；绝不按 tag/deck 删除历史卡。

## v1.2 — 主动输入体验

- 更完整但不执行任意字段的 Markdown frontmatter；
- 更好的 Obsidian 单文件体验，仍不扫描 vault；
- 仅用户主动点击的 clipboard enhance，不监听历史；
- 更丰富的本地示例材料。

## v2.0 — 可选本地扩展

- 可选 local OCR；
- 可选 local PDF parser；
- advanced templates；
- local model support。

这些能力需要独立依赖、资源和隐私设计，not part of v0.13。

## v3.0 — 另行设计的可能性

- possible cloud services；
- 多端同步；
- 协作；
- 商业化。

Cloud services、账号、远端存储和支付都不是当前插件的隐含路线。任何 v3.0 工作都需要明确同意、数据生命周期设计和新的安全边界。

## 当前明确 deferred

完整 Undo、AI diagnostic grading、persistent mastery、RAG、自动 retry、Cloze、OCR、PDF parser、Obsidian vault 扫描、后台 clipboard 监听、账号、云数据库、协作和商业化全部不属于 v0.16 实现。

高级 HTML/Markdown 卡片渲染同样延期。当前 writer 将生成和编辑后的字段视为纯文本，只转义 HTML 一次并安全保留换行。未来如增加富文本模式，必须单独设计 allowlist/parser、查重语义、迁移行为并通过真实 Anki 安全验收。
