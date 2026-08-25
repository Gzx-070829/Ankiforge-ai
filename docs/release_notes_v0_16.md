# AnkiForge AI v0.16.0 Release Notes / 发布说明

v0.16.0 changes the order of work: AnkiForge first decides what is worth remembering, then makes cards. Users can choose or override four bilingual Learning Goals and use Core, Standard, or Detailed depth under one hard cap.

## Honest implementation status

- **Fully implemented:** goal/depth planning, semantic coverage, ten safe families, and guarded shortcuts.
- **Implemented with limitations:** selected-deck-only 20-note aggregate-only DeckStyle. It is default-off and never mutates the collection.
- **Experimental:** local session-only Knowledge Gap Preview based on user self-assessment. It is not objective measurement and is not persisted.
- **Deferred from v0.16:** AI diagnostic grading, persistent mastery, RAG, OCR, and Cloze. Automatic and transport-level retry are not implemented. A user-confirmed failed-chunk-only retry is implemented for partial failures; it stays inside the original generation run and consumes the original run's remaining global call/card budget.

The ten safe families are concept, definition, exam, quick review, compare/contrast, process steps, formula/rule, mistake/trap, code understanding, and table relationship. All remain source-grounded; style changes detail targets, not facts or source identity.

## Safety boundaries

AnkiForge AI is an add-on, not a deck. API keys remain session-only. There are no automatic Provider calls or automatic writes: Generate is explicit, every output is a candidate for human review, collection duplicate checking remains a hard gate, and final confirmation is required. Existing cards, notes, decks, note types, and fields are not mutated. PDF remains a local fallback boundary and is not OCR.

插件代码仍为 **1227582295**。所有写入都保留人工审核、重复检查、写入摘要与最终确认；PDF 不是内置解析或 OCR。
