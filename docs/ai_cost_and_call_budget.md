# AI cost and call budget (v0.16.0)

Document importing, analysis, goal/depth planning, semantic coverage, Knowledge Gap self-assessment, local quality checks, and deduplication are local and use zero Provider calls. A configured Provider receives selected source material only after the user clicks Generate. DeckStyle uses a bounded local aggregate and does not add a Provider call.

The UI shows the selected plan's specific call count and the 12-call hard ceiling. Reservations occur before dispatch. Automatic retry and failed-chunk retry are not implemented in v0.16.0; after a failure the user may start a new Generate request, which receives a new budget and confirmation boundary. Cloze, AI diagnostic grading, RAG, and OCR are also deferred.
