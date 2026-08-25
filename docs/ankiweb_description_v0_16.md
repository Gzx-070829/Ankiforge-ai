# AnkiWeb draft — AnkiForge AI v0.16.0

AnkiForge AI is an **add-on, not a deck**. Install it in Anki Desktop with add-on code **1227582295**. It contains no pre-made cards; it helps turn your own source material into reviewable candidates.

v0.16.0 first decides what is worth remembering, then makes cards. Choose one of four learning goals, pick Core / Standard / Detailed depth, review the recommended source-grounded plan, and explicitly click Generate. Optional DeckStyle is default-off and uses only an aggregate from at most 20 notes in the selected deck. The experimental Knowledge Gap Preview is a session-only self-assessment, not objective measurement.

Card mode and learning goal stay visible in the Create panel. Additional generation settings now open in a compact dialog instead of expanding the main screen, keeping the Create → Review → Write workflow balanced on smaller displays.

Safety remains explicit: your API key is session-only. There are **no automatic Provider calls** and **no automatic writes**. Generated cards require **human review**, collection duplicate checking, a write summary, and **final confirmation**. The add-on **does not mutate old cards**, existing notes, decks, note types, or fields.

PDF remains fallback-only in the Core importer and is **not OCR**. A separately installed local backend may be selected for the current session; it is not bundled. Automatic and transport-level retry are not implemented in v0.16.0. After a partial failure, a user-confirmed failed-chunk-only retry can retry only failed chunks; it consumes the original run's remaining global call/card budget. **Cloze is not implemented** as a public generation mode. AI diagnostic grading, persistent mastery, RAG, and OCR are deferred.

## 中文

AnkiForge AI 是 **Anki 桌面端插件，不是牌组**。在“工具 → 插件 → 获取插件”中输入代码 **1227582295**。它不附带现成卡片，而是把你自己的材料变成可审核的候选卡。

v0.16.0 先决定什么值得记住，再制作卡片。你可以选择四种学习目标、Core / Standard / Detailed 深度，审核有来源依据的推荐计划，然后主动点击生成。API key 仅用于本次会话；插件不会自动调用 Provider，也不会自动写入。所有候选卡必须经过人工审核、collection 重复检查、写入摘要和最终确认；不会修改旧卡、旧 note、牌组、笔记类型或字段。

卡片模式和学习目标继续显示在创建区域；其余生成设置改为紧凑弹窗，不再把主界面向下撑开，在较小屏幕上也能保持清晰的 Create → Review → Write 工作流。

PDF 仍是 fallback，不是 OCR。自动或传输层 retry 未实现；部分生成失败后，用户可以明确确认只重试失败 chunk，且继续消耗原运行剩余的全局调用/卡片预算。Cloze、AI 诊断评分、持久化掌握度、RAG 和 OCR 均未实现。
