# AI cost and call budget (v0.16.0)

Document importing, analysis, goal/depth planning, semantic coverage, Knowledge Gap self-assessment, local quality checks, and deduplication are local and use zero Provider calls. A configured Provider receives selected source material only after the user clicks Generate. DeckStyle uses a bounded local aggregate and does not add a Provider call.

The UI shows the selected plan's specific call count and the 12-call hard ceiling. Reservations occur before dispatch. Automatic and transport-level retry are not implemented in v0.16.0. After a partial generation failure, the UI may offer a user-confirmed failed-chunk-only retry; it remains inside the original generation run and consumes the original run's remaining global call/card budget. It receives no private or fresh allowance. Starting Generate again is a separate explicit action with a new run and confirmation boundary. Cloze, AI diagnostic grading, RAG, and OCR are also deferred.
