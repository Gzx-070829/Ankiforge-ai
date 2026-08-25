# v0.16 Learning Intent Quality / 学习意图与质量

AnkiForge AI v0.16.0 first decides what is worth remembering, then makes cards. / AnkiForge AI v0.16.0 先决定什么值得记住，再制作卡片。

The user chooses or overrides one of four learning goals and one of three content depths. The local planner selects source-grounded knowledge points under the same hard cap, assigns each point to one of ten safe template families, and checks semantic coverage before write review. Style preferences may change answer detail, but they do not change facts, point IDs, or source chunks.

用户可以选择或覆盖四种学习目标之一，并选择三档内容深度之一。本地规划器在相同硬上限内选择有来源依据的知识点，为每个点路由到十种安全模板族之一，并在写入审核前检查语义覆盖。风格偏好可以调整答案详略，但不能改变事实、知识点 ID 或来源片段。

## Honest status / 如实状态

- Fully implemented / 完整实现：goal/depth planning, semantic coverage, ten safe families, and guarded shortcuts.
- Implemented with limitations / 有限制实现：selected-deck-only DeckStyle, maximum 20 notes, aggregate-only.
- Experimental / 实验性：local, session-only Knowledge Gap Preview based on user self-assessment. It is not objective measurement.
- Deferred from v0.16 / v0.16 延期：AI diagnostic grading, persistent mastery, RAG, OCR, Cloze, and automatic retry.

All generated cards remain candidates. Human review, duplicate checking, write preview, and final confirmation remain required. / 所有生成结果仍是候选卡，必须经过人工审核、重复检查、写入预览和最终确认。
