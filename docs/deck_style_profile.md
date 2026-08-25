# DeckStyleProfile (v0.16.0)

DeckStyle is **default-off** and implemented with limitations. After explicit opt-in, it reads only the **selected deck**, examines a **maximum 20** notes, and produces an **aggregate-only** style summary. It does not include complete card bodies, raw note text, note IDs, deck paths, or credentials in the generation context.

The summary may suggest concise or detailed answer targets. It does not choose facts and cannot change knowledge point IDs or source chunks. DeckStyle does not mutate notes, cards, decks, note types, or fields. If the exact selected-deck read fails or Anki access is unavailable, generation safely falls back to no DeckStyle profile.

DeckStyle 默认关闭且为有限实现。只有用户明确选择后，才对所选牌组最多 20 条 note 做聚合统计；不传递完整卡片正文，也不修改任何旧数据。读取失败时安全回退为不使用 DeckStyle。
