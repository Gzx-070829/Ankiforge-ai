# AnkiForge AI

**Try the question before you keep the card.** Start with a paragraph, a picture or a conversation. Write a question yourself or ask an assistant you already use. Flip, compare your reasoning and try a variation. You decide which notes enter your collection.

[AnkiWeb · 1227582295](https://ankiweb.net/shared/info/1227582295) · [Download 0.26.1](https://github.com/Gzx-070829/Ankiforge-ai/releases/tag/v0.26.1) · [简体中文](README.md)

![A local study workspace running in Anki](docs/assets/current/workbench.png)

## Start with a single question

1. This Anki Desktop add-on contains no shared decks. Choose **Tools → Add-ons → Get Add-ons**, enter `1227582295` and restart. For an existing AnkiWeb installation, use **Check for Updates**. If you install the [file](dist/ankiforge_ai.ankiaddon), keep only one copy enabled. Back up the collection, media and add-on data first.
2. Open **Tools → AnkiForge AI** with a normal test deck. Paste “The sample rate is 200 Hz.” Ask “At 200 Hz, how much time elapses between adjacent samples?” and choose **Save and try**. Explain why the answer is 5 ms before you flip.
3. Edit a draft, compare the original or ask for a variation. Check duplicate warnings, the destination and counts before writing. Every batch requires manual review and your confirmation. Anki keeps control of scheduling and grading.

## Bring your own assistant

Writing and trying a card works offline. For a connected assistant, extract [Skills 1.9.0, CLI and optional MCP](dist/ankiforge-skills.zip) into a trusted project. Enable the local connection only when needed. Share the intended material and disconnect afterwards. A rule you explicitly save to a course can guide future drafts in a new conversation with the same authorized scope.

Built-in AI generation is optional. Your API key is session-only. A request sends material to the provider you choose. External assistants have their own policies. Drafts, sources and receipts persist locally. PDF support depends on the host and the document. There is no built-in OCR.

Use the [quality indicators](docs/card_quality_system.md) ready, review and blocked alongside [source evidence and preferences](docs/card_quality_and_source_evidence.md). Quality feedback cannot guarantee accuracy. You are responsible for the final cards.

[Installation](docs/installation_ankiweb.md) · [First session](docs/getting_started.md) · [Privacy](PRIVACY.md) · [Reading the code](docs/maintenance.md) · [Validation limits](docs/release_notes_v0_26.md) · [Security](SECURITY.md)
