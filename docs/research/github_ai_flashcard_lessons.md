# GitHub AI flashcard product lessons

Research date: 2026-08-13. This is a source-linked product-research record,
not an endorsement or a claim that the compared projects have equivalent
security, quality, or maintenance guarantees. “Risk/trade-off” entries and
AnkiForge choices are product inferences from the cited primary-source
descriptions.

## Decision matrix

| Project | Active | Main Workflow | Proven Strength | User Pain | Borrow | Do Not Copy |
| --- | --- | --- | --- | --- | --- | --- |
| [raine/anki-llm](https://github.com/raine/anki-llm) | Activity evidence: [commit, 2026-07-31](https://github.com/raine/anki-llm/commit/6cb58b102d62dabdd065342e03d37c09e694e750). | Bulk-process, generate, and improve cards with LLM/TTS, file workflows, deck updates, and review ([README](https://github.com/raine/anki-llm#readme)). | Reviewable workflow and human selection alongside generation. | Pain evidence: README-stated direct deck-update workflow ([README](https://github.com/raine/anki-llm#readme)); affecting existing cards is an AnkiForge safety trade-off, not user testimony. | Preview and user selection before creating cards. | Directly mutate existing cards or decks. |
| [a-sinkevich/book2anki](https://github.com/a-sinkevich/book2anki) | Activity evidence: [commit, 2026-07-06](https://github.com/a-sinkevich/book2anki/commit/9eb15d51b79a14f4e77b5b2d617b7591b7a1d722). | Convert EPUB/PDF, articles, and YouTube material to cards; supports vocabulary extraction and several LLM setups ([README](https://github.com/a-sinkevich/book2anki#readme)). | Broad source-to-card workflow. | Pain evidence: README requires provider-key storage in `~/.book2anki.env` ([README](https://github.com/a-sinkevich/book2anki#readme)); this is a concrete setup burden, not user testimony. | Broad import intent and source-aware generation. | Persist provider secrets or require complex provider/dependency setup. |
| [2anki/2anki.net](https://github.com/2anki/2anki.net) | Activity evidence: [commit, 2026-08-13](https://github.com/2anki/2anki.net/commit/d7474e09ae85a56d5cd7ed4395c9af3768c94e80). | Drop Notion, HTML, Markdown, and other material in; receive a clean `.apkg` ([README](https://github.com/2anki/2anki.net#readme)). | Low-friction, no-technical-skill import. | Pain evidence: README's output is an `.apkg` export ([README](https://github.com/2anki/2anki.net#readme)); AnkiForge inference: this is not an in-Anki review/write gate. | Simple intake and clear output. | Require uploads or use deck export as the review experience. |
| [PndaMan/cortex](https://github.com/PndaMan/cortex) | Activity evidence: [commit, 2026-08-05](https://github.com/PndaMan/cortex/commit/6d205c6b00f1a26660395a8789841aad462577ed). | Local-first study OS: Subjects → Topics → Sources; generate cheatsheets, flashcards, quizzes, audio, and more ([README](https://github.com/PndaMan/cortex#readme)). | Organized, local-first source grounding. | Pain evidence: README states a multi-surface study OS ([README](https://github.com/PndaMan/cortex#readme)); AnkiForge inference: that scope is a concrete adoption/maintenance burden for a simple add-on. | Lightweight learning intent and source organization. | A parallel desktop study platform or feature sprawl. |
| [FleggaBDog69/Ankisstant](https://github.com/FleggaBDog69/Ankisstant) | Activity evidence: [commit, 2026-08-01](https://github.com/FleggaBDog69/Ankisstant/commit/532814b71fb426161e695a8acc63e523e45da6a6). | Map missed QBank questions to cards, re-rate for tomorrow, log gaps, browse topics, and create cards in Anki ([README](https://github.com/FleggaBDog69/Ankisstant#readme)). | Explicit learning-gap guidance tied to the user's deck. | Pain evidence: README states re-rating cards for tomorrow ([README](https://github.com/FleggaBDog69/Ankisstant#readme)); changing a learner's schedule is a concrete workflow consequence, not user testimony. | Explicit learning-gap prompts and card-creation context. | Re-rate existing cards or claim objective mastery. |
| [PromtEngineer/Anki_FlashCard_Generator](https://github.com/PromtEngineer/Anki_FlashCard_Generator) | Activity evidence: [commit, 2023-06-17](https://github.com/PromtEngineer/Anki_FlashCard_Generator/commit/e2c4e0683ab4375f18e4325ad89e5eab6f4aeae3); no newer activity inferred. | Put PDFs in a folder, run one script, receive `flashcards.txt` ([README](https://github.com/PromtEngineer/Anki_FlashCard_Generator#readme)). | Deterministic input/output path. | Pain evidence: README limits intake to a PDF folder and output to `flashcards.txt` ([README](https://github.com/PromtEngineer/Anki_FlashCard_Generator#readme)); this is a stated format/workflow limitation, not user testimony. | Clear, deterministic handoff between input and draft output. | One giant prompt, blind batch writes, or PDF-only intake. |
| [docling-project/docling](https://github.com/docling-project/docling) | Activity evidence: [commit, 2026-08-11](https://github.com/docling-project/docling/commit/e00be1dd759d37bd3509b5a44feaeea4d332c1e8). | Advanced document conversion and understanding ([README](https://github.com/docling-project/docling#readme)). | Structured-document and intermediate-representation lessons. | Pain evidence: README documents optional model and conversion capabilities ([README](https://github.com/docling-project/docling#readme)); AnkiForge inference: their dependency footprint is an integration burden. | Preserve structured source context where available. | Bundle its model stack and optional dependency tree in the core add-on. |
| [microsoft/markitdown](https://github.com/microsoft/markitdown) | Activity evidence: [commit, 2026-07-29](https://github.com/microsoft/markitdown/commit/fd239d5d2be43d9b68329730206b9312c7d5a388). | Convert files to Markdown for LLM/text-analysis workflows ([README](https://github.com/microsoft/markitdown#readme)). | Useful normalization concept across file types. | Pain evidence: README warns I/O occurs with process privileges ([README](https://github.com/microsoft/markitdown#readme)); this is a stated operational risk, not user testimony. | Normalize supported text into a bounded intermediate representation. | Auto-install/bundle converters or permit unbounded I/O. |
| [feyninc/chonkie](https://github.com/feyninc/chonkie) | Activity evidence: [commit, 2026-07-07](https://github.com/feyninc/chonkie/commit/0a6baea1a42c9afe9b3bc31ecb37739e744bb1ec). | Chunking library/ecosystem with multiple strategies and integrations ([README](https://github.com/feyninc/chonkie#readme)). | Bounded semantic chunking ideas. | Pain evidence: README presents multiple strategies and integrations ([README](https://github.com/feyninc/chonkie#readme)); AnkiForge inference: selecting and carrying that ecosystem is a dependency burden. | Small, bounded chunks when source length requires them. | A RAG/chunking dependency ecosystem in v0.16. |

## Common successful patterns

- Keep a reviewable draft boundary: `anki-llm` demonstrates that generation and
  human selection can coexist before changes are made.
- Ground cards in material the learner supplied. Cortex's local-first sources
  and Book2Anki's source-to-card framing support this direction.
- Reduce friction with an understandable, deterministic intake/output path;
  2anki and the PDF-folder script each make the next action obvious.
- Treat source normalization and bounded chunks as implementation concepts, not
  a reason to ship a full document-processing platform.

## Common failure patterns

- Persistent provider keys and direct deck/scheduling mutations make a local
  add-on less safe to adopt or undo.
- A one-giant-prompt batch flow can conceal quality problems until after output;
  it needs a preview and explicit user write decision.
- Web uploads, heavyweight conversion stacks, RAG ecosystems, and a parallel
  study OS expand the trust and maintenance surface beyond this release.

## AnkiForge decisions

| Decision | Decision record |
| --- | --- |
| **Adopt** | A preview-first, human-selection gate and source grounding. Inference: these preserve learner control while using the demonstrated reviewable and source-organized workflows. |
| **Adapt** | Learning intent/gap framing, deck-style ideas, normalized source text, and bounded depth/chunking into a local Anki add-on. Inference: retain the useful interaction without reproducing a separate platform. |
| **Reject** | Persistent secrets, old-card or scheduling mutation, web-upload dependence, and one-giant-prompt blind writes. These conflict with a safe create-only workflow. |
| **Defer** | OCR/heavy document models, a RAG/chunking dependency ecosystem, chat-platform expansion, and external conversion binaries. These may be reconsidered only with a bounded integration design. |

## Supporting primary sources

- [Open Cognition](https://github.com/lfnovo/open-cognition) describes a local
  AI learning system spanning saved outputs, a knowledge graph, spaced
  repetition, and Feynman-style gap sessions. AnkiForge inference: borrow
  learner-owned intent/gap framing, not automatic capture or a persistent
  mastery model.
- [Pandoc](https://github.com/jgm/pandoc) describes universal markup
  conversion across many formats. AnkiForge inference: use the principle of a
  normalized intermediate representation, while deferring an external binary.

The matrix uses the official repository, release, and issue links above as the
minimum primary-source set. Activity wording intentionally records only that
the applicable public surface was checked on 2026-08-13; it does not infer
commit recency, release volume, or issue outcomes.
