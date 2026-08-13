# AnkiForge AI v0.16.0 — Learning Intent & Quality Completion Design

**Status:** Proposed for implementation review  
**Date:** 2026-08-13  
**Base:** `main` at `301c7cbecc1735ac0dfaa4912038d51fbc56a2fb`  
**Candidate branch:** `v0.16.0-pr28-learning-intent-quality-completion`

## 1. Product outcome

v0.16 completes the quality loop introduced by the document and intelligence work without turning AnkiForge AI into a chat product or learning operating system. A user should be able to express why they are making cards, control how deeply the material is covered, optionally adapt the output to a selected deck's aggregate style, identify a few likely knowledge gaps, and review the result quickly from the keyboard.

The primary workflow remains:

```text
Material → Learning intent → Plan → Optional gap preview → Generate → Review → Confirm write
```

The main screen stays visually restrained. The common path adds one compact intent row; advanced controls and optional diagnostics stay collapsed or behind deliberate actions.

## 2. Scope boundaries

### Included in v0.16

- A pure-Python learning-intent model with four goals.
- Independent content-depth and card-count controls.
- Goal-aware, depth-aware knowledge planning with explicit priorities and coverage states.
- Complete routing across ten supported non-cloze card families.
- Opt-in, bounded, read-only deck-style sampling that exposes only aggregates to generation.
- A lightweight, session-only Knowledge Gap Preview based on locally generated diagnostic prompts and user self-assessment.
- Review keyboard navigation and actions with strict focus guards.
- Deterministic benchmarks for goal/depth/priority/template alignment.
- Version, documentation, release-draft, package, and manual-acceptance updates.

### Explicitly excluded

- Chat, tutoring conversations, or a persistent learning workspace.
- OCR, additional import formats, or a new document-processing stack.
- Cloze as a public card mode.
- Persistent API keys, credentials, deck samples, gap status, or learning profiles.
- Editing, rescheduling, retagging, or otherwise mutating existing Anki notes/cards.
- Collection writes from ordinary background threads.
- Provider retry behavior.
- Automatic Anki writes or removal of the existing write confirmation.
- A large UI redesign or a new UI framework.

## 3. Research conclusions that shape the design

Implementation will add `docs/research/github_ai_flashcard_lessons.md`, with a source-linked matrix covering current projects and libraries. The decisions below are already fixed for this design.

| Source | Lesson adopted | Pattern intentionally avoided |
| --- | --- | --- |
| `raine/anki-llm` | Preview, selection, resumable mental model, explicit cost and rollback communication | Broad mutation of existing collections as the default workflow |
| `book2anki` | Depth controls, chapter-aware chunks, consolidation, source-grounded deduplication | Treating a large external conversion pipeline as the add-on runtime |
| `2anki` | Clear import boundaries and compatibility discipline | A client/server architecture for a local Anki add-on |
| `Ankisstant` | Knowledge-gap prompts and review-before-add | Persisting API keys or rescheduling existing cards |
| `open-cognition` | Feynman-style self-assessment and explicit approval | Open-ended chat as the primary product surface |
| `Cortex` | Visible provider setup and an inspectable generation workflow | Treating provider compatibility and local endpoint setup as effortless |
| `PromtEngineer/Anki_FlashCard_Generator` | A small script can prove demand quickly | A monolithic prompt/script architecture and fragile parsing as a production foundation |
| `Docling` | Rich structure is useful when dependency cost is acceptable | Bundling heavy model/runtime dependencies or claiming OCR/PDF fidelity |
| `MarkItDown` | Lightweight conversion and graceful fallbacks | Treating weak PDF structure as reliable semantic extraction |
| `Chonkie` | Chunk boundaries should preserve local meaning | Adding embedding/RAG dependencies for a bounded card generator |
| Pandoc | External conversion can be documented as an optional bridge | Shipping or managing a separate converter inside the add-on |

The public research document will use the columns `Project`, `Active`, `Main Workflow`, `Proven Strength`, `User Pain`, `Borrow`, and `Do Not Copy`. It will separately summarize common successful patterns, common failure patterns, and an AnkiForge decision ledger in which every conclusion is labeled `Adopt`, `Adapt`, `Reject`, or `Defer` with a reason. It will separate project activity, reusable product lessons, license/security observations, and rejected patterns, and will not claim that another project's implementation is copied.

## 4. Architecture

The feature follows the existing “pure core plus thin Anki adapter” rule.

```text
UI selections
    ↓
LearningIntent (pure value object)
    ↓
DocumentAnalysis → KnowledgePlanner → KnowledgePlan
                                      ↓
                         optional gap self-assessment
                                      ↓
                       bounded planner adjustment
                                      ↓
                   template routing + provider request
                                      ↓
                     candidates + coverage accounting
                                      ↓
                   review decisions → confirmed write

Selected Anki deck ──read-only, bounded adapter──→ aggregate DeckStyleProfile
```

No pure intelligence module imports `aqt`, `anki`, Qt, or collection objects. The Anki-facing sampler produces in-memory samples, hands them to a pure summarizer, and discards the raw samples before generation begins.

## 5. Learning-intent domain model

Add `ankiforge_ai/intelligence/learning_intent.py` with immutable, validated value objects.

### 5.1 Enums

```python
class LearningGoal(str, Enum):
    CORE_UNDERSTANDING = "core_understanding"
    SYSTEMATIC_LEARNING = "systematic_learning"
    EXAM_REVIEW = "exam_review"
    DEEP_UNDERSTANDING = "deep_understanding"

class ContentDepth(str, Enum):
    CORE = "core"
    STANDARD = "standard"
    DETAILED = "detailed"

class KnowledgePointPriority(str, Enum):
    ESSENTIAL = "essential"
    IMPORTANT = "important"
    OPTIONAL = "optional"

class CoverageStatus(str, Enum):
    PLANNED = "planned"
    GENERATED = "generated"
    COVERED = "covered"
    PARTIALLY_COVERED = "partially_covered"
    MISSING = "missing"
    DISCARDED = "discarded"
    BLOCKED = "blocked"
```

These enum values are serialization values and never appear as untranslated UI copy.

### 5.2 Card-count preference

`CardCountPreference` contains:

- `preferred_min`: lower edge of the desired range.
- `preferred_max`: upper edge of the desired range.
- `hard_max`: absolute generation cap.

Validation requires `0 < preferred_min <= preferred_max <= hard_max <= 30`. Before material analysis, the neutral fallback is a 4–8-card preferred range with an 8-card hard cap. After analysis, the planner recommends a new range from eligible grounded points and information density. The UI shows that recommendation and one simple upper-budget control; it does not expose scoring formulas. The existing fixed 3/5/8 mapping is removed from planner semantics.

### 5.3 Learning intent

`LearningIntent` contains:

- `goal: LearningGoal`
- `depth: ContentDepth`
- `card_count: CardCountPreference`

Default intent:

- goal: `CORE_UNDERSTANDING`
- depth: `STANDARD`
- count: the neutral 4–8 fallback until material analysis supplies a recommendation

This preserves a simple first run while making the three concepts independent. Changing the card count never silently changes content depth, and changing depth never silently raises the hard card cap.

### 5.4 Recommendation

`LearningGoalRecommendation` contains a goal, a stable reason code, and a confidence band (`low`, `medium`, `high`). The document analyzer recommends but never auto-locks a goal. Deterministic rules use already available signals:

- definitions/explanatory prose → core understanding
- many headings and broad topic coverage → systematic learning
- explicit questions, objectives, summaries, or exam language → exam review
- causal chains, comparisons, formulas, or dense argumentation → deep understanding

The user can always override the recommendation before generation.

Learning goal is a real planning input, not prompt decoration. A pure `LearningIntentRecommendation` also returns a recommended content depth and card-count range. The card-count range is derived from the number and density of grounded candidate points, goal weights, and requested depth—not page count or character count alone. Examples such as 10–16 for systematic/standard or 18–30 for exam/detailed are possible outputs, not hard-coded guarantees.

Goal behavior is carried through the complete quality loop:

- planner scoring and priority assignment
- template-family weighting
- expected answer-detail policy
- priority-specific coverage target
- recommended content depth and card-count range
- deterministic and provider critic expectations

For example, exam review prefers precise retrieval, definitions, formula/rule applications, contrasts, and traps; deep understanding expects mechanisms, assumptions, limitations, and relationships without rewarding long answers for their own sake.

## 6. Knowledge-plan semantic upgrade

### 6.1 Knowledge point

`KnowledgePointPlan` becomes the canonical planning unit and contains at least:

- `knowledge_point_id`
- `title`
- `point_type`
- `priority: KnowledgePointPriority`
- `learning_goal: LearningGoal`
- `coverage_status: CoverageStatus`
- `desired_card_count`
- `section_id`
- `source_chunk_ids`
- `source_locations`
- `recommended_template_id`
- `rationale_internal`
- `optional_detail`
- `reason_code`
- `confidence`

For compatibility, a read-only `point_id` property returns `knowledge_point_id`. Input deserialization accepts legacy `point_id`, and maps legacy priorities `high`, `medium`, and `low` to `essential`, `important`, and `optional` at the boundary. New internal objects and serialized v0.16 snapshots use the new names only.

`optional_detail` is a short, source-grounded planning hint, not a provider chain-of-thought field. `reason_code` is stable and user-safe. `rationale_internal` is a bounded code-oriented explanation with `repr=False`; it contains no material dump and is excluded from provider payloads, user UI, logs, and persisted snapshots.

### 6.2 Knowledge plan

`KnowledgePlan` additionally carries:

- `learning_intent`
- priority totals
- desired-card total
- a deterministic planning version

The plan remains immutable. Adjustments such as gap feedback return a new plan rather than mutating the original.

### 6.3 Selection algorithm

The local planner assigns each source-grounded candidate a deterministic score composed of:

- structural prominence: heading, summary, definition, emphasized list, or table relation
- learning signal: concept, causal relation, process, comparison, rule, example, mistake trap
- cross-section repetition without duplicating the same fact
- source-order balance so early sections do not consume the entire budget
- low-value penalties for navigation, boilerplate, fragments, and unsupported claims
- learning-goal weights

Goal-specific emphasis:

- **Core understanding:** concepts, definitions, causal relationships, and discriminating contrasts.
- **Systematic learning:** representative coverage across sections and processes.
- **Exam review:** retrievable facts, rules, formulas, traps, and contrasts.
- **Deep understanding:** mechanisms, multi-step reasoning, boundary conditions, and relationships.

Priority is assigned before count limiting:

- `ESSENTIAL`: central to the selected goal and directly grounded.
- `IMPORTANT`: materially improves coverage or discrimination.
- `OPTIONAL`: useful detail or illustration whose omission does not break the core model.

Depth then determines eligibility:

- `CORE`: essential points only.
- `STANDARD`: essential plus important points.
- `DETAILED`: essential, important, and bounded optional points.

Finally, card count applies as a soft target plus hard cap. It may reduce the number of eligible points but cannot reclassify a point or broaden the selected depth. Essential points are distributed first; when there are more essential points than the cap, stable source balance and score decide the subset and coverage reports the omitted essentials as missing.

### 6.4 Desired card counts

Each point receives a desired count of 1 by default. A bounded value of 2 is allowed only for a clearly multi-part process, comparison, formula plus application, or a deep-understanding point with two distinct retrieval targets. No point may request more than 2 cards. The plan total is reconciled against `CardCountPreference.hard_max` before any provider call.

## 7. Template routing completion

The router supports exactly these public families:

1. `concept`
2. `definition`
3. `compare_contrast`
4. `process_steps`
5. `formula_rule`
6. `exam`
7. `quick_review`
8. `code_understanding`
9. `mistake_trap`
10. `table_relationship`

Routing order is deterministic:

1. source-grounded point type and block evidence
2. explicit learning-goal preference
3. content depth
4. aggregate deck-style hints
5. stable fallback to `concept`

Learning goal and deck style are soft preferences; they cannot turn a definition into an unsupported formula or invent a table relationship. Cloze remains unavailable in the selector, router, provider schema, and release claims.

## 8. Coverage and review accounting

Add a pure coverage report that counts planned, generated, kept, discarded, blocked, and missing points by priority. Candidate cards carry their originating `knowledge_point_id`. Review actions update coverage without preventing user choice:

- at least one kept card for a point → `COVERED`
- some generated cards kept and some discarded → `PARTIALLY_COVERED`
- all generated cards deliberately discarded → `DISCARDED`
- eligible point with no valid result → `MISSING`
- policy or validation rejection → `BLOCKED`

The UI may warn that an essential point is uncovered, but it never forces the user to keep a card or generates an extra card without explicit action. Coverage calculations are deterministic and do not require an AI call.

The report also evaluates section balance and goal alignment using categorical findings and point counts. It may say “8/8 core points covered” or “2 important points still have no candidate,” but it never invents a percentage quality score.

## 9. DeckStyleProfile: bounded real sampling

### 9.1 Opt-in behavior

Deck-style adaptation is off by default. The user selects a target deck and explicitly enables “Match this deck's style.” If no deck is selected or the collection is unavailable, the control explains the limitation and generation proceeds with the neutral profile.

### 9.2 Collection boundary

An Anki-facing adapter performs a bounded read on Anki's permitted collection/UI execution context. It does not call `run_in_background` with a collection object and performs no write operation.

The query contract is:

- selected deck only, without descendant decks unless Anki's selected deck semantics already include them
- at most 20 note samples
- deterministic ID ordering
- only note field names/values needed for length/layout statistics, note type/template names, and tags
- no media reads
- no whole-collection scan
- no persistence

If the Anki API returns card IDs first, the adapter deduplicates note IDs before the 20-note limit. Raw field text exists only in a local in-memory list during summarization and is cleared immediately afterward.

### 9.3 Aggregate profile

The existing pure summarizer produces only:

- sample count
- field-name pattern
- front/back median lengths and bounded length ranges
- bullet and simple-HTML ratios
- common layout and question-style patterns
- common non-sensitive tags
- preferred template-family hints
- answer-density and language-tendency bands

The provider payload includes only those aggregates. It never includes an old question, answer, full field body, note ID, card ID, deck path, or personal tag list beyond bounded normalized common-tag hints. Provider prompt text explicitly labels the profile as a style preference, not source material.

### 9.4 Failure handling

Permission/API/version/query errors return a structured `DeckStyleSamplingResult` with a safe user message and a neutral profile. They do not block generation, fall back to a broader scan, or expose exception bodies containing collection content.

## 10. Knowledge Gap Preview

### 10.1 Product behavior

Knowledge Gap Preview is optional and skippable. It appears after a plan is available and before card generation. v0.16 uses local, deterministic questions plus user self-assessment; it performs zero additional provider calls.

This choice keeps the feature lightweight, avoids pretending that an AI grader can prove mastery, and respects the existing call budget. AI-based diagnostic grading is not part of v0.16.

### 10.2 Model

```python
class KnowledgeStatus(str, Enum):
    UNKNOWN = "unknown"
    MASTERED = "mastered"
    UNCERTAIN = "uncertain"
    NEEDS_REVIEW = "needs_review"
```

`DiagnosticQuestion` contains a question ID, knowledge-point ID, prompt, and optional source-location label. The dialog may hold a user's short answer only in widget memory so the user can reflect before self-marking; the answer is never placed in `GenerationRun`, logs, config, errors, or a persisted model. `KnowledgeGapAssessment` contains only the session-level statuses selected by the user.

### 10.3 Question generation

- select up to five essential points, defaulting to three when available
- use stable question stems derived from point type and title
- include no generated answer and no raw provider content
- skip points whose title cannot produce a meaningful prompt
- never exceed the existing plan or introduce a new fact

Example stems include “How would you explain …?”, “What distinguishes … from its nearest alternative?”, and “What happens at each major step of …?”.

### 10.4 Planner adjustment

The assessment returns a new plan:

- `NEEDS_REVIEW`: keep or promote the point to essential and allocate it first.
- `UNCERTAIN`: keep its priority and prefer it within the same band.
- `MASTERED`: lower it by one priority band; the user can still include it.
- `UNKNOWN`: leave it unchanged.

Feedback cannot increase a point beyond the card cap, create unsupported points, delete source references, or modify Anki. The gap state is discarded when the dialog/session closes.

## 11. Generation lifecycle and snapshots

`GenerationRun.settings_snapshot` records safe, frozen values:

- learning goal
- content depth
- card-count range and cap
- intelligence level
- output language and answer-length settings
- aggregate deck-style profile, if enabled
- knowledge-gap statuses keyed by opaque knowledge-point IDs

It never records an API key, authorization header, raw old card body, Anki note/card ID, or deck sample. Existing request IDs, stale-callback protection, provider cancellation behavior, and write confirmation remain unchanged.

The local self-assessment adds no call budget. Planner, generation, critic, repair, and supplement calls all consume the existing single `GenerationRun.call_count` / `MAX_AI_CALLS_PER_RUN` budget; no feature owns a private allowance. Planner supplement/repair behavior stays within the current bounded call policy. Provider retries remain unimplemented by design.

The recommended-plan summary estimates the complete run budget, including planner, generation, critic, repair, and supplement calls permitted by the chosen intelligence mode. Since the v0.16 diagnostic is local, it explicitly reports zero additional AI calls. The estimate is a call range, not a fabricated currency amount, and every actual call continues to consume the single `GenerationRun` budget.

## 12. UI design

### 12.1 Compact intent controls

The Create area adds one compact “Learning intent” row before generation:

- goal selector, always visible
- a short recommendation label that can be ignored
- depth and card-count controls inside the existing collapsed generation settings

The UI does not present four oversized cards. Chinese copy is natural and English copy is concise:

| Value | Chinese | English |
| --- | --- | --- |
| core understanding | 快速掌握核心 | Core Understanding |
| systematic learning | 系统学习 | Systematic Learning |
| exam review | 考试复习 | Exam Review |
| deep understanding | 深度理解 | Deep Understanding |
| core depth | 核心 | Core |
| standard depth | 标准覆盖 | Standard |
| detailed depth | 详细覆盖 | Detailed |

Card mode remains visible as the core generation choice. Provider/model/API-key controls remain in the existing settings dialog and are not made denser.

### 12.2 Deck-style control

The optional deck-style toggle lives in generation settings and references the currently selected target deck. Its collapsed summary shows only “Off,” “Ready · N samples,” or a short safe failure message. It never displays old card content.

### 12.3 Recommended plan summary

Before generation, a compact summary presents the selected goal, depth, counts of core and important points, expected candidate-card range, and estimated AI-call range. When applicable it also says that deck style is ready or that mastered points were de-prioritized. It uses user language such as “核心知识点,” never enum output such as `priority=essential`.

### 12.4 Gap preview

A small pre-generation dialog lists three to five questions when enough essential points exist, each with an optional short-answer field and three explicit self-assessment choices plus unchanged/skip. Primary actions are “Use my answers” and “Skip and generate.” The dialog makes clear that answers are not saved and no AI call occurs. If fewer than three meaningful essential points exist, it shows the available questions rather than inventing filler.

### 12.5 Review keyboard workflow

Add a small controller/event filter scoped to the review workbench:

- `K`: keep current card
- `D`: discard current card
- `E`: edit current card
- `↑` / `↓`: previous/next card

Shortcuts are disabled whenever focus is inside a line edit, text edit, plain-text edit, combo box, spin box, an edit dialog, or any widget marked as text-entry. `E` opens the existing editor and does not trigger again while it is open. Navigation keeps the selected card visible. A discoverable shortcut hint appears in the review section and help dialog.

### 12.6 Errors and accessibility

New errors use stable structured codes for invalid intent, invalid count range, deck-style read failure, empty diagnostic set, and invalid coverage transition. Focus order follows the visual flow, buttons retain accessible text, and both themes use existing warm-orange design tokens rather than one-off color rules.

## 13. Test and benchmark strategy

Implementation follows test-driven development: every behavior begins with a failing focused test, then the minimum production change, followed by refactoring while green.

### 13.1 Pure unit tests

- enum/value validation and serialization
- legacy point/priorities compatibility boundaries
- analyzer recommendations
- independent depth and count behavior
- goal-specific planner ordering
- essential-first cap behavior and missing coverage
- ten-family template routing
- gap question limit and plan adjustment
- coverage transitions after keep/discard/edit
- deck-style aggregation and payload privacy
- generation snapshot redaction

### 13.2 Anki/Qt boundary tests

- fake collection proves selected-deck-only reads and the 20-note cap
- failure returns a neutral profile without a broader query
- raw samples are not retained by the adapter/profile/run
- shortcut actions fire only in review scope
- text-entry focus suppresses every shortcut
- dialog/session cleanup preserves current API-key session-only behavior

### 13.3 Deterministic quality benchmark

Add a versioned learning-intent benchmark alongside the existing benchmark rather than breaking its v1 fixture schema. Sanitized fixtures cover:

- Python, SQL, Pandas, NumPy, and code-understanding material
- MNE/EEG and machine-learning material
- mathematics, formulas, and rules
- biology
- history
- English vocabulary
- process and comparison material
- tables
- PPT-like teaching material
- mixed Chinese/English material
- long structured material

Each fixture defines acceptable knowledge-point families, required priority anchors, permitted templates, coverage ranges, and bounded card-count ranges for multiple goal/depth combinations. Assertions compare semantic labels and stable source links, never exact AI wording. The benchmark uses local planning and deterministic mock candidates only; it does not call a provider.

## 14. Documentation and release assets

Implementation updates:

- `README.md` and `README.en.md`
- `docs/v0_16_learning_intent_quality.md`
- `docs/learning_goals.md`
- `docs/content_depth.md`
- `docs/knowledge_planning.md`
- `docs/deck_style_profile.md`
- `docs/knowledge_gap_preview.md`
- `docs/review_keyboard_workflow.md`
- `docs/ai_cost_and_call_budget.md`
- `docs/manual_anki_acceptance.md`
- `docs/future_roadmap.md`
- `docs/release_notes_v0_16.md`
- `docs/ankiweb_description_v0_16.md`
- the new GitHub/open-source research matrix
- package/version consistency checks
- twelve clearly labeled UI screenshots or mocks: Chinese Create with goal, depth, recommended plan, deck-style opt-in, deck-style summary, gap entry, diagnostic question, gap result, review shortcuts, review priority indicator, English Create, and English Review

The public wording states:

- Learning intent guides selection; it does not guarantee educational outcomes.
- Content depth and card count are independent.
- Deck style is optional, reads at most 20 notes from the selected deck, and sends only aggregate style hints.
- Knowledge Gap Preview is local self-assessment, session-only, and not an AI mastery score.
- PDF support remains fallback guidance, not OCR.
- API keys remain session-only and unsaved.

Version metadata is unified at `0.16.0` only after implementation and verification are complete.

Manual Anki acceptance covers all four goals, analyzer recommendation override, visible plan differences between goals, Core/Standard/Detailed selection with the same hard card cap, independent card-budget changes, DeckStyle default-off and selected-deck-only behavior, sampling failure fallback, gap skip/use and plan adjustment, all five review shortcuts and text-focus guards, source display, duplicate hard gate, final confirmation, safe field writes, close-during-generation, and stale-callback suppression. Mock screenshots are labeled `Mock`; real/manual-acceptance captures are labeled separately.

## 15. Safety invariants

The following are release-blocking invariants:

- no API key, token, password, bearer value, cookie, or authorization header is persisted or logged
- no `config.json`, backup, Anki collection, package export, or user data enters the add-on archive
- no screenshots, research fixtures, raw deck samples, diagnostic answers, Docling/MarkItDown installations, Pandoc binary, models, or temporary files enter the add-on archive
- no new automatic provider call
- no new automatic Anki write
- all writes retain explicit user confirmation and existing write-safety checks
- no existing notes, cards, decks, or note types are modified
- deck sampling is bounded, read-only, session-only, and aggregate-only outside the sampler
- collection objects never enter ordinary worker threads
- gap feedback remains user-controlled and cannot manufacture source claims

## 16. Delivery and rollout status

### Fully delivered in the v0.16 candidate

- four learning goals and deterministic recommendations
- independent content depth and card count
- semantic priorities and coverage states
- goal/depth-aware deterministic planning
- ten supported template families
- opt-in bounded aggregate DeckStyleProfile sampling
- local self-assessment Knowledge Gap Preview
- guarded review keyboard workflow
- deterministic multi-domain benchmark
- bilingual docs, release draft, package, and manual acceptance

### Explicit v0.16 limitations

- deck style samples only the selected deck and at most 20 notes
- no raw old card examples are sent to the provider
- deck-style profiles are not persisted
- gap preview covers at most five planned essential points
- gap status is self-reported, session-only, and not a mastery model
- PDF remains best-effort text/fallback guidance and is not OCR

### Deferred beyond v0.16

- optional AI-assisted diagnostic scoring
- long-term mastery tracking or scheduling integration
- semantic embeddings/RAG
- user-editable template systems
- cloze generation
- persistent deck-style profiles or raw example prompting

## 17. Acceptance criteria

The release-candidate branch is ready for human review only when:

1. All new behavior has focused tests that were observed failing before implementation.
2. `python -m unittest discover` passes.
3. `python -m compileall .` passes.
4. `git diff --check` passes.
5. The deterministic learning-intent benchmark passes across every required domain.
6. Two package builds have identical SHA-256 values.
7. Package forbidden-file count is zero.
8. Secret and Anki-user-data audits find no real secret or user data.
9. Manual acceptance covers intent controls, depth/count independence, gap skip/use, deck-style opt-in/failure, shortcut focus guards, provider cancellation, review, duplicate checks, confirmation, and write summary.
10. The branch remains `v0.16.0-pr28-learning-intent-quality-completion`; it is not merged to `main`, published to AnkiWeb, tagged, or released without separate user approval.

Product acceptance additionally requires five observable comparisons:

1. Core Understanding and Exam Review produce meaningfully different priorities/templates for the same source.
2. Core, Standard, and Detailed select different knowledge sets even under the same hard card cap.
3. Marking a point mastered lowers redundant-card priority while remaining reversible in the current session.
4. Enabling DeckStyle changes bounded answer/style targets without weakening source grounding or the quality gate.
5. Reviewing a 20-card candidate set is materially faster with guarded keyboard actions and does not lose edits.
