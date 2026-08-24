# Knowledge planning (v0.16.0)

AnkiForge first decides what is worth remembering, then makes cards. The deterministic local planner applies the selected Learning Goal and Content Depth, balances sections, keeps source chunk references, removes repeated points, and selects one of ten safe template families. Core, Standard, and Detailed are monotonic eligibility layers under the same card hard cap.

Planning, routing, semantic coverage, and the optional Knowledge Gap adjustment are local and make zero Provider calls. A later user-triggered generation stage remains within the chosen call budget and must not add out-of-source content. Planning and coverage are review aids, not guarantees that every fact is complete or correct. DeckStyle can change a prompt's answer-detail target only; it cannot change facts, point IDs, or source chunks.
