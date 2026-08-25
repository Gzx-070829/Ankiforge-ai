# Learning Intent & Quality Completion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make learning intent, content depth, knowledge value, optional deck style, session-level gap guidance, and guarded review shortcuts materially improve the existing Create → Review → Write workflow.

**Architecture:** Add immutable pure-Python intent, planning, coverage, and gap models under `ankiforge_ai/intelligence`; keep collection access in one bounded read-only Anki adapter and Qt behavior in small UI controllers. Extend the existing `GenerationSettings`, `GenerationRun`, provider adapter, review use cases, call budget, and write-safe workflow instead of creating parallel pipelines.

**Tech Stack:** Python 3 standard library, frozen dataclasses and enums, `unittest`, existing Anki/Qt adapter patterns, deterministic fake collections/providers, HTML mock preview assets, and the existing reproducible `.ankiaddon` builder.

## Global Constraints

- Work only in `v0.16.0-pr28-learning-intent-quality-completion`, based on `301c7cbecc1735ac0dfaa4912038d51fbc56a2fb`; target version is exactly `0.16.0`.
- Do not merge or push `main`, update AnkiWeb, create a tag, or create a GitHub Release.
- Do not start a real Provider, write a real Anki collection, modify old notes/cards/decks/note types, trigger sync, or access a collection from an ordinary worker thread.
- Preserve Create → Review → Write, async request IDs, immutable run snapshots, stale-callback suppression, duplicate hard gate, final confirmation hard gate, write replay protection, and safe field writes.
- API keys remain session-only. No key, token, password, bearer value, authorization header, cookie, raw deck sample, diagnostic answer, full material, or Anki user data may be persisted or logged.
- Knowledge Gap is session-level learning-gap guidance based on user self-assessment. It is not an objective ability, intelligence, mastery, medical, or psychological measurement and makes zero additional Provider calls in v0.16.
- `LearningGoal × ContentDepth` behavior tests must prove different local Planner selections under the same hard card cap; prompt-only differences do not satisfy the feature.
- DeckStyle is opt-in, selected-deck-only, read-only, at most 20 notes, session-only, and aggregate-only outside the sampler. It may affect style targets and template preference, never facts; source grounding and local quality rules remain authoritative.
- Coverage must distinguish planning, generation, and post-review state. If the user discards the only card for a point, final coverage is `DISCARDED`, not `COVERED`.
- Review shortcuts live in an independent controller/event-filter. They must be suppressed for `QTextEdit`, `QPlainTextEdit`, `QLineEdit`, editable `QComboBox`, spin boxes, the edit dialog, and widgets marked as text entry.
- `MAX_AI_CALLS_PER_RUN = 12`; no private diagnostic budget, hidden call, automatic retry, or Cloze exposure.
- Core runtime remains standard-library-first. Do not bundle or auto-install Docling, MarkItDown, Pandoc, Chonkie, OCR/model dependencies, or a new UI framework.
- Every behavioral task follows RED → GREEN → REFACTOR. Run focused tests and `git diff --check` before its commit.
- No task may add a broad `CardMakerPanel` rewrite. New intent, gap, deck-style, and shortcut responsibilities go into focused modules.

## File and responsibility map

| Area | Files | Responsibility |
| --- | --- | --- |
| Research | `docs/research/github_ai_flashcard_lessons.md` | Source-linked product/architecture lessons and Adopt/Adapt/Reject/Defer ledger |
| Intent core | `ankiforge_ai/intelligence/learning_intent.py`, `intent_recommender.py` | Immutable goals/depth/count model, local recommendation, answer/critic expectations |
| Settings boundary | `ankiforge_ai/pipeline/generation_settings.py` | Backward-compatible UI preset normalization into explicit safe count range and intent strings |
| Planning | `ankiforge_ai/intelligence/planning/models.py`, `local_planner.py`, `llm_planner.py` | Knowledge-value scoring, semantic priorities, depth eligibility, compatible planner parsing |
| Routing and coverage | `template_router.py`, `coverage.py`, `run_context.py`, `generation_run.py` | Ten-family routing, planned/generated/reviewed coverage, redacted run context |
| Deck style | `intelligence/deck_style.py`, `ui/read_only_deck_style.py` | Pure aggregate statistics and the only bounded Anki collection reader |
| Gap guidance | `intelligence/knowledge_gap.py`, `ui/knowledge_gap_dialog.py` | Local diagnostic prompts, user-owned session status, bounded plan adjustment |
| UI integration | `ui/learning_intent_selector.py`, `learning_intent_presenter.py`, `review_shortcuts.py`, `card_maker_panel.py` | Compact controls, recommended plan, optional features, keyboard workflow |
| Provider integration | `pipeline/prompt_profile.py`, `ui/beginner_ai_card_drafts.py`, `generation_task_controller.py`, `universal_document_generation_adapter.py` | Frozen intent/style context on both paste and imported-document generation paths |
| Evaluation/release | `eval/learning_intent_benchmark.py`, v0.16 docs/assets/tests | Deterministic alignment benchmark, bilingual docs, version, screenshots, package contract |

## Planned commit train

1. `Document proven AI flashcard product lessons`
2. `Add learning goals and independent content depth`
3. `Upgrade planner priority and selection semantics`
4. `Complete template routing coverage and run context`
5. `Enable opt-in read-only deck style profiling`
6. `Add session-level knowledge gap guidance`
7. `Add intent-aware UI and guarded review shortcuts`
8. `Expand quality benchmarks docs and v0.16 release assets`

---

### Task 1: Commit the GitHub AI flashcard research decision matrix

**Files:**
- Create: `docs/research/github_ai_flashcard_lessons.md`
- Create: `tests/test_v016_research_contract.py`

**Interfaces:**
- Consumes official repository README, Issues, Releases, changelog, architecture, and tests for the projects named in the specification.
- Produces a public matrix with the exact columns `Project`, `Active`, `Main Workflow`, `Proven Strength`, `User Pain`, `Borrow`, and `Do Not Copy`.
- Produces explicit `Adopt`, `Adapt`, `Reject`, and `Defer` decisions used by later documentation; no runtime code consumes this file.

- [ ] **Step 1: Write the failing research-contract test**

  Create `tests/test_v016_research_contract.py` with literal checks rather than a permissive word-count test:

  ```python
  import unittest
  from pathlib import Path

  ROOT = Path(__file__).resolve().parents[1]


  class V016ResearchContractTests(unittest.TestCase):
      def test_matrix_projects_sources_and_decisions_are_explicit(self):
          path = ROOT / "docs" / "research" / "github_ai_flashcard_lessons.md"
          text = path.read_text(encoding="utf-8")
          normalized = text.casefold()
          self.assertIn(
              "| project | active | main workflow | proven strength | user pain | borrow | do not copy |",
              normalized,
          )
          for project in (
              "raine/anki-llm",
              "a-sinkevich/book2anki",
              "2anki/2anki.net",
              "cortex",
              "ankisstant",
              "promtengineer/anki_flashcard_generator",
              "docling",
              "markitdown",
              "chonkie",
          ):
              self.assertIn(project, normalized)
          for heading in (
              "common successful patterns",
              "common failure patterns",
              "ankiforge decisions",
          ):
              self.assertIn(heading, normalized)
          for decision in ("adopt", "adapt", "reject", "defer"):
              self.assertIn(f"**{decision}**", normalized)
          self.assertGreaterEqual(normalized.count("https://github.com/"), 12)


  if __name__ == "__main__":
      unittest.main()
  ```

- [ ] **Step 2: Run the test and verify RED**

  Run:

  ```powershell
  python -m unittest tests.test_v016_research_contract
  ```

  Expected: error because `docs/research/github_ai_flashcard_lessons.md` does not exist.

- [ ] **Step 3: Write the source-linked research asset**

  Use these verified primary links as the minimum source set:

  ```text
  https://github.com/raine/anki-llm
  https://github.com/raine/anki-llm/releases
  https://github.com/a-sinkevich/book2anki
  https://github.com/a-sinkevich/book2anki/releases
  https://github.com/2anki/2anki.net
  https://github.com/2anki/2anki.net/releases
  https://github.com/PndaMan/cortex
  https://github.com/PndaMan/cortex/issues
  https://github.com/FleggaBDog69/Ankisstant
  https://github.com/PromtEngineer/Anki_FlashCard_Generator
  https://github.com/docling-project/docling
  https://github.com/docling-project/docling/issues
  https://github.com/microsoft/markitdown
  https://github.com/microsoft/markitdown/issues
  https://github.com/feyninc/chonkie
  https://github.com/lfnovo/open-cognition
  https://github.com/jgm/pandoc
  ```

  Record dated activity evidence, workflow, proven strength, concrete user pain, what AnkiForge borrows, and what it rejects. The decision ledger must explicitly adopt preview/human selection/source grounding, adapt depth/chunking/deck-style ideas to a local add-on, reject persistent secrets/old-card mutation/one-giant-prompt designs, and defer OCR/RAG/chat-platform expansion.

- [ ] **Step 4: Verify GREEN and document integrity**

  Run:

  ```powershell
  python -m unittest tests.test_v016_research_contract
  git diff --check
  ```

  Expected: one passing test and no whitespace errors.

- [ ] **Step 5: Commit Task 1**

  ```powershell
  git add docs/research/github_ai_flashcard_lessons.md tests/test_v016_research_contract.py
  git commit -m "Document proven AI flashcard product lessons"
  ```

---

### Task 2: Add immutable learning intent, independent count range, and local recommendation

**Files:**
- Create: `ankiforge_ai/intelligence/learning_intent.py`
- Create: `ankiforge_ai/intelligence/intent_recommender.py`
- Modify: `ankiforge_ai/intelligence/__init__.py`
- Modify: `ankiforge_ai/pipeline/generation_settings.py`
- Modify: `tests/test_generation_settings.py`
- Create: `tests/test_learning_intent_v016.py`

**Interfaces:**
- Produces `LearningGoal`, `ContentDepth`, `KnowledgePointPriority`, `CoverageStatus`, `CardCountPreference`, `LearningIntent`, and `LearningIntentRecommendation`.
- `CardCountPreference.to_safe_dict()` returns the three integer bounds; `LearningIntent.to_safe_dict()` returns goal/depth values and that count mapping.
- Produces `learning_intent_from_settings(settings: object) -> LearningIntent` without importing the pipeline module at module import time.
- Produces `recommend_learning_intent(document: DocumentIR, analysis: DocumentAnalysis | None = None, *, depth: ContentDepth = ContentDepth.STANDARD) -> LearningIntentRecommendation`.
- Produces `answer_detail_for_intent(intent: LearningIntent) -> str` and `critic_expectations_for_intent(intent: LearningIntent) -> tuple[str, ...]`.
- Extends `GenerationSettings` with safe string/count fields while preserving existing `card_count` preset deserialization for current preferences.

- [ ] **Step 1: Write failing model and serialization tests**

  Create tests that use these exact public objects and invariants:

  ```python
  import unittest
  from dataclasses import FrozenInstanceError

  from ankiforge_ai.intelligence.learning_intent import (
      CardCountPreference,
      ContentDepth,
      CoverageStatus,
      KnowledgePointPriority,
      LearningGoal,
      LearningIntent,
  )


  class LearningIntentModelTests(unittest.TestCase):
      def test_defaults_are_small_safe_and_independent(self):
          intent = LearningIntent()
          self.assertIs(intent.goal, LearningGoal.CORE_UNDERSTANDING)
          self.assertIs(intent.depth, ContentDepth.STANDARD)
          self.assertEqual(
              intent.card_count,
              CardCountPreference(preferred_min=4, preferred_max=8, hard_max=8),
          )
          with self.assertRaises(FrozenInstanceError):
              intent.depth = ContentDepth.DETAILED

      def test_count_range_and_enum_values_are_validated(self):
          self.assertEqual(
              tuple(item.value for item in KnowledgePointPriority),
              ("essential", "important", "optional"),
          )
          self.assertEqual(
              tuple(item.value for item in CoverageStatus),
              (
                  "planned",
                  "generated",
                  "covered",
                  "partially_covered",
                  "missing",
                  "discarded",
                  "blocked",
              ),
          )
          for values in ((0, 4, 8), (5, 4, 8), (4, 9, 8), (4, 8, 31)):
              with self.subTest(values=values):
                  with self.assertRaises(ValueError):
                      CardCountPreference(*values)
  ```

  Add settings tests asserting `card_count="balanced"` normalizes to 4–8/8, `fewer` to 3–5/5, `more` to 8–16/16, and `content_depth` changes do not change the normalized count range.

- [ ] **Step 2: Run focused tests and verify RED**

  ```powershell
  python -m unittest tests.test_learning_intent_v016 tests.test_generation_settings
  ```

  Expected: import failure for `learning_intent` and missing v0.16 fields.

- [ ] **Step 3: Implement the immutable intent model**

  Implement these exact type shapes in `learning_intent.py`:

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


  @dataclass(frozen=True, repr=False)
  class CardCountPreference:
      preferred_min: int = 4
      preferred_max: int = 8
      hard_max: int = 8


  @dataclass(frozen=True, repr=False)
  class LearningIntent:
      goal: LearningGoal = LearningGoal.CORE_UNDERSTANDING
      depth: ContentDepth = ContentDepth.STANDARD
      card_count: CardCountPreference = field(default_factory=CardCountPreference)


  @dataclass(frozen=True, repr=False)
  class LearningIntentRecommendation:
      intent: LearningIntent
      reason_code: str
      confidence: str
  ```

  Validate `0 < preferred_min <= preferred_max <= hard_max <= 30`, normalize enum inputs, require confidence in `low/medium/high`, use safe bounded reason codes, and ensure every `repr` contains only enum/count metadata.

- [ ] **Step 4: Normalize `GenerationSettings` without introducing a second count meaning**

  Keep `card_count` only as a backward-compatible candidate-budget preset. Add normalized fields:

  ```python
  learning_goal: str = "core_understanding"
  content_depth: str = "standard"
  preferred_card_min: int | None = None
  preferred_card_max: int | None = None
  card_hard_max: int | None = None
  ```

  In `__post_init__`, require either all three explicit count values or none. When none, populate them with `object.__setattr__` from this exact table:

  ```python
  _CARD_COUNT_RANGES = {
      "auto": (4, 8, 8),
      "fewer": (3, 5, 5),
      "balanced": (4, 8, 8),
      "more": (8, 16, 16),
  }
  ```

  `card_limit_for_settings()` returns `card_hard_max`. `to_safe_dict()` returns the four existing safe choices plus `learning_goal`, `content_depth`, `preferred_card_min`, `preferred_card_max`, and `card_hard_max`; it never accepts arbitrary nested data.

- [ ] **Step 5: Write failing deterministic recommendation tests**

  Build four small `DocumentIR` fixtures: explanatory concepts, multi-section syllabus, definitions/formulas with “exam” language, and mechanism/why/comparison text. Assert literal recommendations and that calling the recommender does not import or invoke Provider code:

  ```python
  cases = (
      (core_document, LearningGoal.CORE_UNDERSTANDING),
      (systematic_document, LearningGoal.SYSTEMATIC_LEARNING),
      (exam_document, LearningGoal.EXAM_REVIEW),
      (deep_document, LearningGoal.DEEP_UNDERSTANDING),
  )
  for document, expected in cases:
      with self.subTest(goal=expected.value):
          self.assertIs(recommend_learning_intent(document).intent.goal, expected)
  ```

- [ ] **Step 6: Implement the local recommender and quality expectations**

  Use bounded local regex/signals with this precedence:

  ```text
  explicit exam/objective/question cues plus definitions/formulas → exam_review
  mechanism/why/causal/assumption cues plus comparisons/processes → deep_understanding
  at least three sections or broad heading/list coverage → systematic_learning
  otherwise → core_understanding
  ```

  Compute card range from `estimated_knowledge_points × depth factor × goal factor`, using depth factors `0.45/0.75/1.00` and goal factors `0.75/1.00/1.15/0.90`; clamp to 1–30 and set the preferred minimum to `ceil(preferred_max * 0.7)`. Page count and raw character count must not directly determine the result.

  `answer_detail_for_intent()` returns one of `concise_core`, `balanced`, `precise_recall`, or `mechanism_focused`. `critic_expectations_for_intent()` returns bounded reason-code-like rules and always includes `source_grounded` and `atomic`.

- [ ] **Step 7: Verify Task 2 GREEN**

  ```powershell
  python -m unittest tests.test_learning_intent_v016 tests.test_generation_settings tests.test_document_analyzer
  git diff --check
  ```

  Expected: all focused tests pass; changing depth with identical count values leaves the count object identical.

- [ ] **Step 8: Commit Task 2**

  ```powershell
  git add ankiforge_ai/intelligence/learning_intent.py ankiforge_ai/intelligence/intent_recommender.py ankiforge_ai/intelligence/__init__.py ankiforge_ai/pipeline/generation_settings.py tests/test_learning_intent_v016.py tests/test_generation_settings.py
  git commit -m "Add learning goals and independent content depth"
  ```

---

### Task 3: Upgrade knowledge-point models and make Planner selection goal/depth aware

**Files:**
- Modify: `ankiforge_ai/intelligence/planning/models.py`
- Modify: `ankiforge_ai/intelligence/planning/local_planner.py`
- Modify: `ankiforge_ai/intelligence/planning/llm_planner.py`
- Modify: `ankiforge_ai/intelligence/planning/__init__.py`
- Modify: `ankiforge_ai/intelligence/__init__.py`
- Modify: `ankiforge_ai/ui/universal_document_generation_adapter.py`
- Modify: `tests/test_knowledge_planner_v014.py`
- Create: `tests/test_knowledge_planner_v016.py`

**Interfaces:**
- `KnowledgePointPlan` canonical fields become `knowledge_point_id`, `learning_goal`, `priority`, `recommended_template_id`, `rationale_internal`, `coverage_status`, `desired_card_count`, `optional_detail`, `confidence`, and `reason_code`, plus existing title/type/source fields.
- Read-only compatibility properties expose `point_id`, `recommended_template`, and `rationale`; new constructors and serialization use canonical names.
- `KnowledgePlan` gains `learning_intent: LearningIntent` and `planning_version: str = "v0.16"`.
- `build_local_knowledge_plan(..., *, learning_intent: LearningIntent | None = None, max_points: int | None = None) -> KnowledgePlan` performs local semantic selection before applying the hard count cap.
- `build_imported_knowledge_plan(results, *, learning_intent: LearningIntent) -> KnowledgePlan` becomes the shared batch-plan helper used by UI preview and run creation.

- [ ] **Step 1: Write failing canonical-model tests**

  Add tests that instantiate the exact v0.16 fields, assert tuple freezing and safe repr, and reject source dumps, invalid priorities/statuses, `desired_card_count` outside 0–2, confidence outside 0–1, and non-grounded references:

  ```python
  point = KnowledgePointPlan(
      knowledge_point_id="point-0123456789abcdef",
      title="Why normalization prevents update anomalies",
      point_type="concept",
      learning_goal=LearningGoal.DEEP_UNDERSTANDING,
      priority=KnowledgePointPriority.ESSENTIAL,
      section_id="normalization",
      source_chunk_ids=("chunk-0123456789abcdef",),
      source_locations=(location,),
      recommended_template_id="concept",
      rationale_internal="goal.deep.mechanism",
      coverage_status=CoverageStatus.PLANNED,
      desired_card_count=1,
      optional_detail="Boundary conditions",
      confidence=0.9,
      reason_code="mechanism_signal",
  )
  self.assertEqual(point.point_id, point.knowledge_point_id)
  self.assertNotIn(point.title, repr(point))
  self.assertNotIn(point.rationale_internal, repr(point))
  ```

- [ ] **Step 2: Run model tests and verify RED**

  ```powershell
  python -m unittest tests.test_knowledge_planner_v016 tests.test_knowledge_planner_v014
  ```

  Expected: new constructor fields are missing and old priority assertions fail.

- [ ] **Step 3: Implement canonical models and compatibility boundaries**

  Replace the old string allowlist with enums. Map legacy input only at parser/deserialization boundaries:

  ```python
  _LEGACY_PRIORITY = {
      "high": KnowledgePointPriority.ESSENTIAL,
      "medium": KnowledgePointPriority.IMPORTANT,
      "low": KnowledgePointPriority.OPTIONAL,
  }
  _LEGACY_TEMPLATE = {"exam_answer": "exam"}
  ```

  Supported canonical template IDs are exactly:

  ```python
  SUPPORTED_TEMPLATES = frozenset(
      {
          "concept",
          "definition",
          "compare_contrast",
          "process_steps",
          "formula_rule",
          "exam",
          "quick_review",
          "code_understanding",
          "mistake_trap",
          "table_relationship",
      }
  )
  ```

  Keep `rationale_internal` at 240 characters with `repr=False`; do not include it in provider payloads, UI strings, logs, or safe run snapshots.

- [ ] **Step 4: Write the failing 4 × 3 behavior matrix**

  Build one mixed fixture with explicit definition, mechanism/why, comparison, ordered process, formula, exam objective, common mistake, code, table relationship, reusable example, and administrative boilerplate. Use one constant `CardCountPreference(8, 12, 12)` for all 12 runs:

  ```python
  matrix = {
      goal: {
          depth: build_local_knowledge_plan(
              document,
              chunks,
              analysis,
              learning_intent=LearningIntent(goal, depth, fixed_count),
          )
          for depth in ContentDepth
      }
      for goal in LearningGoal
  }
  for goal in LearningGoal:
      core_ids = {point.point_id for point in matrix[goal][ContentDepth.CORE].points}
      standard_ids = {point.point_id for point in matrix[goal][ContentDepth.STANDARD].points}
      detailed_ids = {point.point_id for point in matrix[goal][ContentDepth.DETAILED].points}
      self.assertLess(core_ids, standard_ids)
      self.assertLess(standard_ids, detailed_ids)
  self.assertNotEqual(
      tuple(point.point_id for point in matrix[LearningGoal.CORE_UNDERSTANDING][ContentDepth.STANDARD].points),
      tuple(point.point_id for point in matrix[LearningGoal.EXAM_REVIEW][ContentDepth.STANDARD].points),
  )
  ```

  Add literal semantic assertions: Exam Review ranks formula/trap/precise definition as essential; Deep Understanding ranks mechanism/comparison as essential; Core Understanding excludes administrative/trivia candidates; Systematic Learning covers every substantive section before adding a second point from a section.

- [ ] **Step 5: Verify matrix RED**

  ```powershell
  python -m unittest tests.test_knowledge_planner_v016.KnowledgePlannerBehaviorMatrixTests
  ```

  Expected: all goals/depths currently return the same high/medium round-robin plan.

- [ ] **Step 6: Implement deterministic candidate scoring and selection**

  Generate candidates from existing chunks, filter boilerplate/acknowledgements/repeated headings first, and score each candidate using:

  ```python
  _GOAL_TYPE_WEIGHT = {
      LearningGoal.CORE_UNDERSTANDING: {
          "concept": 7, "definition": 6, "comparison": 6, "process": 3,
          "formula": 3, "code": 3, "table": 3, "mistake": 1, "exam": 1, "fact": 0,
      },
      LearningGoal.SYSTEMATIC_LEARNING: {
          "concept": 5, "definition": 5, "comparison": 4, "process": 5,
          "formula": 4, "code": 4, "table": 4, "mistake": 3, "exam": 3, "fact": 2,
      },
      LearningGoal.EXAM_REVIEW: {
          "concept": 3, "definition": 6, "comparison": 6, "process": 4,
          "formula": 7, "code": 4, "table": 5, "mistake": 7, "exam": 7, "fact": 5,
      },
      LearningGoal.DEEP_UNDERSTANDING: {
          "concept": 7, "definition": 3, "comparison": 7, "process": 6,
          "formula": 5, "code": 5, "table": 5, "mistake": 4, "exam": 2, "fact": 0,
      },
  }
  ```

  Add `+4` for explicit learning objective, `+3` for heading prominence, `+2` for grounded repetition, `+2` for first substantive point in a section, and `-10` for boilerplate. Assign `ESSENTIAL` at score ≥ 8 or explicit objective, `IMPORTANT` at score ≥ 5, otherwise `OPTIONAL`. Core selects essential; Standard selects essential+important; Detailed selects all three bands. Order by priority, descending score, section-balance round, source sequence, then stable point ID. Apply `hard_max` only after eligibility/order; record eligible essentials omitted by the cap for later coverage.

- [ ] **Step 7: Update LLM parsing and batch-plan creation**

  `parse_llm_knowledge_plan()` accepts either the exact legacy field set or the canonical v0.16 set, normalizes it, enforces source grounding locally, and falls back to a current local plan with the same `LearningIntent`. It must never let model output add a source chunk or raise priority beyond locally eligible depth.

  Extract `build_imported_knowledge_plan()` from the current batch logic in `build_imported_generation_run()`. Prefix batch section IDs as today, preserve each point's intent/priority/status, and use this helper from run construction instead of duplicating the plan merge.

- [ ] **Step 8: Verify existing and new Planner behavior**

  ```powershell
  python -m unittest tests.test_knowledge_planner_v014 tests.test_knowledge_planner_v016 tests.test_generation_run_v014 tests.test_document_intelligence_benchmark
  git diff --check
  ```

  Expected: legacy payloads normalize safely, the 12-case matrix passes with one fixed hard cap, and all points remain source-grounded.

- [ ] **Step 9: Commit Task 3**

  ```powershell
  git add ankiforge_ai/intelligence/planning ankiforge_ai/intelligence/__init__.py ankiforge_ai/ui/universal_document_generation_adapter.py tests/test_knowledge_planner_v014.py tests/test_knowledge_planner_v016.py
  git commit -m "Upgrade planner priority and selection semantics"
  ```

---

### Task 4: Complete routing, three-stage coverage, and safe run context

**Files:**
- Create: `ankiforge_ai/intelligence/run_context.py`
- Modify: `ankiforge_ai/intelligence/template_router.py`
- Modify: `ankiforge_ai/intelligence/coverage.py`
- Modify: `ankiforge_ai/intelligence/planning/coverage.py`
- Modify: `ankiforge_ai/intelligence/generation_run.py`
- Modify: `ankiforge_ai/intelligence/critic.py`
- Modify: `ankiforge_ai/intelligence/estimates.py`
- Modify: `ankiforge_ai/intelligence/__init__.py`
- Modify: `ankiforge_ai/pipeline/prompt_profile.py`
- Modify: `ankiforge_ai/workbench/generation_lifecycle.py`
- Modify: `ankiforge_ai/ui/universal_document_generation_adapter.py`
- Modify: `tests/test_template_router_v014.py`
- Modify: `tests/test_coverage_dedup_v014.py`
- Modify: `tests/test_generation_run_v014.py`
- Create: `tests/test_template_router_v016.py`
- Create: `tests/test_coverage_semantics_v016.py`
- Create: `tests/test_run_context_v016.py`

**Interfaces:**
- `route_template(..., learning_intent: LearningIntent | None = None, style_hints: tuple[str, ...] = ()) -> TemplateRoute` returns one of the ten canonical public families.
- Produces immutable `PointCoverageResult` and `PriorityCoverageSummary` inside the existing `CoverageReport`.
- `assess_generation_coverage(..., review_decisions: Mapping[str, str | None] | None = None, blocked_candidate_ids=()) -> CoverageReport` distinguishes generated from reviewed outcome.
- `CoverageReport.point(knowledge_point_id: str) -> PointCoverageResult` and `covered_point_ids: tuple[str, ...]` expose stable lookup/output; the compatibility property `missing_high_priority_point_ids` maps missing essentials for the existing lifecycle.
- `build_safe_run_settings_snapshot(*, generation_settings: Mapping[str, object], learning_intent: LearningIntent, intelligence_level: IntelligenceLevel, document_count: int, deck_style_payload: Mapping[str, object] | None = None, gap_status_by_point_id: Mapping[str, str] | None = None) -> dict[str, object]` is the only v0.16 run-context constructor.
- At Task 4, imported-run signature becomes `build_imported_generation_run(results, *, generation_settings: GenerationSettings, level: IntelligenceLevel | str, request_id: int, learning_intent: LearningIntent, plan_override: KnowledgePlan | None = None) -> GenerationRun`; a plan override is validated against the selected batch before snapshotting. Task 5 adds the existing `DeckStyleProfile` parameter and Task 6 adds the newly defined `KnowledgeGapAssessment` parameter.

- [ ] **Step 1: Write failing ten-family and intent-routing tests**

  Assert exact canonical IDs and source-first precedence:

  ```python
  expected = {
      "concept", "definition", "compare_contrast", "process_steps",
      "formula_rule", "exam", "quick_review", "code_understanding",
      "mistake_trap", "table_relationship",
  }
  self.assertEqual(
      {route_template(analysis, requested_mode=mode).template_id for mode in expected},
      expected,
  )
  formula = route_template(
      analysis,
      point_type="formula",
      learning_intent=deep_intent,
      style_hints=("quick_review",),
  )
  self.assertEqual(formula.template_id, "formula_rule")
  self.assertIn("grounded_in_source_chunks", formula.source_constraints)
  ```

  Add tests showing Exam Review resolves otherwise ambiguous definition/comparison/trap candidates toward exam-compatible families and Deep Understanding resolves ambiguous concept/process candidates toward mechanism-oriented families, without overriding formula/code/table evidence.

- [ ] **Step 2: Verify routing RED and implement canonical routing**

  ```powershell
  python -m unittest tests.test_template_router_v016 tests.test_template_router_v014 tests.test_card_templates_v4
  ```

  Replace `exam_answer`, code→concept, and table→compare aliases in new output. Keep legacy input normalization only. Routing precedence is source block/point type, goal preference, depth, aggregate style hint, then concept fallback. Keep `cloze_candidate` non-selectable and map transcript summary to a grounded concept family without claiming it is an eleventh public family.

- [ ] **Step 3: Write failing planned/generated/reviewed coverage tests**

  Use two essential points and one important point with stable candidate IDs. Assert these literal transitions:

  ```python
  generated = assess_generation_coverage(
      points,
      cards,
      section_ids=("alpha", "beta"),
      max_cards=8,
  )
  self.assertIs(generated.point("point-0000000000000001").status, CoverageStatus.GENERATED)

  reviewed = assess_generation_coverage(
      points,
      cards,
      section_ids=("alpha", "beta"),
      max_cards=8,
      review_decisions={"card-one": "discard", "card-two": "keep"},
  )
  self.assertIs(reviewed.point("point-0000000000000001").status, CoverageStatus.DISCARDED)
  self.assertNotIn(
      "point-0000000000000001",
      reviewed.covered_point_ids,
  )
  ```

  Also assert desired count 2 with one kept card is `PARTIALLY_COVERED`, zero generated cards is `MISSING`, a locally blocked only candidate is `BLOCKED`, and priority summaries report planned/generated/kept/discarded/missing counts without percentages.

- [ ] **Step 4: Implement three-stage coverage and compatibility properties**

  Add:

  ```python
  @dataclass(frozen=True, repr=False)
  class PointCoverageResult:
      knowledge_point_id: str
      priority: KnowledgePointPriority
      desired_card_count: int
      generated_count: int
      kept_count: int
      discarded_count: int
      status: CoverageStatus


  @dataclass(frozen=True, repr=False)
  class PriorityCoverageSummary:
      priority: KnowledgePointPriority
      planned: int
      generated: int
      reviewed_kept: int
      reviewed_discarded: int
      missing: int
  ```

  `CoverageReport.missing_high_priority_point_ids` remains a read-only compatibility property returning missing `ESSENTIAL` IDs so the existing one-supplement lifecycle stays bounded. Review decisions are optional; absent decisions stop at `GENERATED` and cannot claim final coverage.

- [ ] **Step 5: Write failing safe-snapshot tests**

  Build a snapshot with intent, aggregate style, and gap statuses. Assert enum/count values survive, all nested collections freeze, and the following markers are absent from `repr(snapshot)` and serialized values: `api_key`, `authorization`, `bearer`, `password`, a fake old-card body, a diagnostic answer, note IDs, and card IDs. Assert unknown settings keys are ignored or rejected rather than copied.

- [ ] **Step 6: Implement `run_context.py` and wire the existing run**

  Whitelist only:

  ```python
  _GENERATION_SETTING_KEYS = frozenset(
      {
          "card_mode", "card_count", "answer_length", "language",
          "learning_goal", "content_depth", "preferred_card_min",
          "preferred_card_max", "card_hard_max",
      }
  )
  ```

  Store `learning_intent.to_safe_dict()`, intelligence level, document count, aggregate `deck_style`, and a sorted mapping of safe point ID → status. Never accept raw diagnostic answers or arbitrary deck mappings. Update `build_imported_generation_run()` to call this constructor; keep `_freeze_snapshot` as a second immutable boundary.

- [ ] **Step 7: Carry intent into prompts, critic, estimates, and lifecycle**

  `PromptProfile` gains `learning_goal`, `content_depth`, `answer_detail`, and `critic_expectations`. The provider planner/generator/critic payload includes safe intent fields and canonical priority/template IDs. The local critic keeps source grounding authoritative and adds goal-specific categorical checks without numeric scores. `estimate_generation()` clamps its card range to the `CardCountPreference`; all planner/generator/critic/repair/supplement reservations continue using one `CallBudget`.

- [ ] **Step 8: Verify Task 4 GREEN**

  ```powershell
  python -m unittest tests.test_template_router_v014 tests.test_template_router_v016 tests.test_coverage_dedup_v014 tests.test_coverage_semantics_v016 tests.test_generation_run_v014 tests.test_run_context_v016 tests.test_critic_repair_v014 tests.test_intelligence_estimates tests.test_intelligence_call_budget tests.test_generation_lifecycle
  git diff --check
  ```

  Expected: all ten families work; source evidence wins over goal/style; unique-card discard is not covered; call budget remains capped at 12.

- [ ] **Step 9: Commit Task 4**

  ```powershell
  git add ankiforge_ai/intelligence ankiforge_ai/pipeline/prompt_profile.py ankiforge_ai/workbench/generation_lifecycle.py ankiforge_ai/ui/universal_document_generation_adapter.py tests/test_template_router_v014.py tests/test_template_router_v016.py tests/test_coverage_dedup_v014.py tests/test_coverage_semantics_v016.py tests/test_generation_run_v014.py tests/test_run_context_v016.py
  git commit -m "Complete template routing coverage and run context"
  ```

---

### Task 5: Enable opt-in bounded read-only DeckStyleProfile

**Files:**
- Modify: `ankiforge_ai/intelligence/deck_style.py`
- Create: `ankiforge_ai/ui/read_only_deck_style.py`
- Modify: `ankiforge_ai/intelligence/__init__.py`
- Modify: `ankiforge_ai/pipeline/prompt_profile.py`
- Modify: `ankiforge_ai/ui/beginner_ai_card_drafts.py`
- Modify: `ankiforge_ai/ui/generation_task_controller.py`
- Modify: `ankiforge_ai/ui/universal_document_generation_adapter.py`
- Modify: `tests/test_deck_style_profile.py`
- Create: `tests/test_read_only_deck_style_v016.py`
- Create: `tests/test_deck_style_prompt_v016.py`

**Interfaces:**
- `REAL_DECK_STYLE_SAMPLING_ENABLED` becomes `True`, but `DeckStyleQuery.enabled` remains `False` by default.
- Produces `DeckStyleSamplingState`, `DeckStyleSamplingResult`, and `ReadOnlyDeckStyleSampler.sample(query: DeckStyleQuery) -> DeckStyleSamplingResult`.
- Extends `DeckStyleProfile` with median lengths, question-style patterns, answer-density band, and language-tendency band; `to_provider_payload()` remains aggregate-only.
- Both paste and imported-document generation accept an optional immutable `DeckStyleProfile`; disabled/failed sampling passes `DeckStyleProfile()`.

- [ ] **Step 1: Write failing fake-collection boundary tests**

  Use a fake collection that records every method call and raises on mutation/sync methods. The expected read path is exactly one selected-deck query plus at most 20 `get_note` calls:

  ```python
  result = ReadOnlyDeckStyleSampler(collection).sample(
      build_deck_style_query(
          enabled=True,
          selected_deck_id=123,
          selected_deck_label="Biology",
          max_notes=20,
          enable_real_sampling=True,
      )
  )
  self.assertEqual(collection.searches, ("did:123",))
  self.assertEqual(len(collection.note_ids_read), 20)
  self.assertTrue(all(note_id in collection.selected_deck_note_ids for note_id in collection.note_ids_read))
  self.assertEqual(collection.mutations, ())
  ```

  Add failures for missing deck, zero valid notes, query exception, and a hostile collection returning more than 20 IDs. Assert safe failure messages contain no note text and never trigger a broader search.

- [ ] **Step 2: Verify collection-boundary RED**

  ```powershell
  python -m unittest tests.test_read_only_deck_style_v016 tests.test_deck_style_profile
  ```

  Expected: real sampling is rejected and the Anki adapter is missing.

- [ ] **Step 3: Implement selected-deck-only sampling**

  On the current Anki/UI collection context, call `collection.find_notes(f"did:{deck_id}")`, sort/deduplicate integer note IDs, slice to 20 before `get_note`, and convert each valid note to this ephemeral shape:

  ```python
  {
      "fields": {field_name: note[field_name] for field_name in field_names},
      "front_field": field_names[0],
      "back_field": field_names[1],
      "tags": tuple(note.tags),
      "template_hint": note_type_name,
  }
  ```

  Skip notes with fewer than two usable fields. Pass the list directly to `summarize_deck_style()`, clear the list in `finally`, and retain only the returned profile. The adapter exposes no mutation/sync method and catches exceptions into `DeckStyleSamplingResult(state=ERROR, profile=DeckStyleProfile(), message_code="deck_style_sample_failed")`.

  Use these exact result fields so UI and tests share one contract:

  ```python
  @dataclass(frozen=True, repr=False)
  class DeckStyleSamplingResult:
      state: DeckStyleSamplingState
      profile: DeckStyleProfile
      message_code: str

      @property
      def success(self) -> bool:
          return self.state is DeckStyleSamplingState.SUCCESS
  ```

- [ ] **Step 4: Extend pure aggregate statistics**

  Add integer median front/back lengths, bounded min/max ranges, normalized question styles (`direct_question`, `term_prompt`, `completion_prompt`), answer density (`concise`, `balanced`, `detailed`), and language tendency (`zh`, `en`, `mixed`, `unknown`). Do not store sample values, note IDs, card IDs, deck paths, or raw tags beyond bounded normalized common-tag labels.

- [ ] **Step 5: Write failing prompt-privacy/style-only tests**

  Inject concise and detailed profiles into fake Provider payload builders. Assert concise changes only answer/style guidance, detailed allows richer bounded guidance, and both retain the same source evidence and `source_grounded` quality rule. Assert `PRIVATE OLD FRONT` and `PRIVATE OLD BACK` never occur in payload, run snapshot, `repr`, error, or logs.

- [ ] **Step 6: Thread the profile through existing generation paths**

  Add optional `deck_style_profile: DeckStyleProfile = DeckStyleProfile()` parameters to `build_prompt_profile`, beginner payload creation, `GenerationTaskController.submit`, `BoundedProviderGenerationAdapter`, and `build_imported_generation_run`. Pass only `profile.to_provider_payload()` into `build_safe_run_settings_snapshot()` and provider JSON. Label it `style_preference_not_source`; preserve source evidence and local critic precedence. A profile may change answer length target, bullet preference, question shape, or a compatible template tie-break, but never point title, source chunk, fact, or grounding threshold.

- [ ] **Step 7: Verify Task 5 GREEN**

  ```powershell
  python -m unittest tests.test_deck_style_profile tests.test_read_only_deck_style_v016 tests.test_deck_style_prompt_v016 tests.test_beginner_real_ai_card_draft_preview tests.test_generation_task_controller tests.test_generation_run_v014 tests.test_template_router_v016
  git diff --check
  ```

  Expected: sampling is default-off, exact-deck-only, capped at 20, aggregate-only, failure-soft, and factual/source output is unchanged.

- [ ] **Step 8: Commit Task 5**

  ```powershell
  git add ankiforge_ai/intelligence/deck_style.py ankiforge_ai/intelligence/__init__.py ankiforge_ai/ui/read_only_deck_style.py ankiforge_ai/pipeline/prompt_profile.py ankiforge_ai/ui/beginner_ai_card_drafts.py ankiforge_ai/ui/generation_task_controller.py ankiforge_ai/ui/universal_document_generation_adapter.py tests/test_deck_style_profile.py tests/test_read_only_deck_style_v016.py tests/test_deck_style_prompt_v016.py
  git commit -m "Enable opt-in read-only deck style profiling"
  ```

---

### Task 6: Add session-level Knowledge Gap guidance

**Files:**
- Create: `ankiforge_ai/intelligence/knowledge_gap.py`
- Modify: `ankiforge_ai/intelligence/__init__.py`
- Modify: `ankiforge_ai/intelligence/run_context.py`
- Modify: `ankiforge_ai/ui/universal_document_generation_adapter.py`
- Create: `tests/test_knowledge_gap_v016.py`

**Interfaces:**
- Produces `KnowledgeStatus`, `DiagnosticQuestion`, `KnowledgeGapAssessment`, and `KnowledgeGapAdjustment`.
- `build_diagnostic_questions(plan: KnowledgePlan, *, max_questions: int = 5) -> tuple[DiagnosticQuestion, ...]` uses at most five essential points and no Provider.
- `apply_knowledge_gap_assessment(plan: KnowledgePlan, assessment: KnowledgeGapAssessment, *, include_mastered: bool = False) -> KnowledgeGapAdjustment` returns a new plan and preserves the original.
- `knowledge_gap_status_payload(assessment) -> dict[str, str]` contains only safe point IDs and status values; no user answer exists in the model.
- Extends `build_imported_generation_run(..., gap_assessment: KnowledgeGapAssessment | None = None)` and forwards only `knowledge_gap_status_payload()` to the run-context whitelist.

- [ ] **Step 1: Write failing model, limit, and privacy tests**

  ```python
  questions = build_diagnostic_questions(plan, max_questions=5)
  self.assertLessEqual(len(questions), 5)
  self.assertTrue(all(question.knowledge_point_id in essential_ids for question in questions))
  self.assertFalse(hasattr(KnowledgeGapAssessment, "answers"))
  self.assertNotIn("ability", repr(KnowledgeGapAssessment(())))
  ```

  Assert prompts are bounded, source-grounded to the point title/type, contain no answer, and no call budget reservation is created.

  Define and test these exact immutable shapes:

  ```python
  @dataclass(frozen=True, repr=False)
  class DiagnosticQuestion:
      question_id: str
      knowledge_point_id: str
      prompt: str
      source_label: str = ""


  @dataclass(frozen=True, repr=False)
  class KnowledgeGapAssessment:
      statuses: tuple[tuple[str, KnowledgeStatus], ...] = ()


  @dataclass(frozen=True, repr=False)
  class KnowledgeGapAdjustment:
      original_plan: KnowledgePlan
      adjusted_plan: KnowledgePlan
      skipped_mastered_point_ids: tuple[str, ...]
      assessment: KnowledgeGapAssessment
  ```

- [ ] **Step 2: Write the failing five-point adjustment fixture**

  Use five points with statuses `mastered, mastered, uncertain, needs_review, needs_review`:

  ```python
  adjustment = apply_knowledge_gap_assessment(plan, assessment)
  by_id = {point.point_id: point for point in adjustment.adjusted_plan.points}
  self.assertIs(by_id[mastered_one].priority, KnowledgePointPriority.IMPORTANT)
  self.assertEqual(by_id[mastered_one].desired_card_count, 0)
  self.assertIs(by_id[uncertain].priority, original_by_id[uncertain].priority)
  self.assertIs(by_id[review_one].priority, KnowledgePointPriority.ESSENTIAL)
  self.assertLess(
      tuple(point.point_id for point in adjustment.adjusted_plan.points).index(review_one),
      tuple(point.point_id for point in adjustment.adjusted_plan.points).index(mastered_one),
  )
  self.assertEqual(plan, original_plan)
  self.assertLessEqual(sum(point.desired_card_count for point in adjustment.adjusted_plan.points), plan.learning_intent.card_count.hard_max)
  ```

- [ ] **Step 3: Verify RED**

  ```powershell
  python -m unittest tests.test_knowledge_gap_v016
  ```

  Expected: `knowledge_gap` module is missing.

- [ ] **Step 4: Implement local prompts and user-owned statuses**

  Implement:

  ```python
  class KnowledgeStatus(str, Enum):
      UNKNOWN = "unknown"
      MASTERED = "mastered"
      UNCERTAIN = "uncertain"
      NEEDS_REVIEW = "needs_review"
  ```

  Generate questions in essential-plan order using fixed type-aware stems; default to three when at least three are available, accept a caller maximum up to five, and return fewer rather than inventing filler. `KnowledgeGapAssessment` stores only `(knowledge_point_id, status)` pairs and a session ID; its repr contains counts only.

- [ ] **Step 5: Implement bounded plan adjustment**

  Apply exact rules: `NEEDS_REVIEW` promotes one band and sorts first within the band; `UNCERTAIN` retains its band and sorts ahead of unknown; `MASTERED` drops one band and sets `desired_card_count=0` when `include_mastered=False`; `UNKNOWN` is unchanged. When `include_mastered=True`, mastered points retain one desired card after the priority drop. Reconcile desired counts essential-first to the existing hard cap. Preserve source chunks, locations, title, and original plan object.

- [ ] **Step 6: Verify session-only/failure behavior**

  Add tests for skip/no assessment returning the original plan, invalid/unknown point IDs being rejected, empty question sets returning an empty safe result, and status payload containing no prompt/answer/material. Run:

  ```powershell
  python -m unittest tests.test_knowledge_gap_v016 tests.test_run_context_v016 tests.test_intelligence_call_budget
  git diff --check
  ```

  Expected: all tests pass and the run call count remains unchanged.

- [ ] **Step 7: Commit Task 6**

  ```powershell
  git add ankiforge_ai/intelligence/knowledge_gap.py ankiforge_ai/intelligence/run_context.py ankiforge_ai/intelligence/__init__.py ankiforge_ai/ui/universal_document_generation_adapter.py tests/test_knowledge_gap_v016.py
  git commit -m "Add session-level knowledge gap guidance"
  ```

---

### Task 7: Integrate compact intent UX, optional guidance, and guarded review shortcuts

**Files:**
- Create: `ankiforge_ai/ui/learning_intent_selector.py`
- Create: `ankiforge_ai/ui/learning_intent_presenter.py`
- Create: `ankiforge_ai/ui/knowledge_gap_dialog.py`
- Create: `ankiforge_ai/ui/review_shortcuts.py`
- Modify: `ankiforge_ai/ui/card_maker_panel.py`
- Modify: `ankiforge_ai/ui/product_i18n.py`
- Modify: `ankiforge_ai/ui/product_styles.py`
- Modify: `ankiforge_ai/ui/help_dialog.py`
- Modify: `ankiforge_ai/pipeline/user_errors.py`
- Modify: `ankiforge_ai/ui/universal_document_generation_adapter.py`
- Modify: `ankiforge_ai/ui/beginner_flow_models.py`
- Modify: `tests/test_product_i18n.py`
- Modify: `tests/test_single_screen_card_maker.py`
- Create: `tests/test_learning_intent_ui_v016.py`
- Create: `tests/test_review_shortcuts_v016.py`
- Create: `tests/test_v016_generation_integration.py`

**Interfaces:**
- `LearningIntentSelector.selected_goal() -> LearningGoal`, `set_recommendation(recommendation)`, and `set_language(language)` own only the always-visible goal control and recommendation copy.
- `present_learning_plan(plan, estimate, *, language, deck_style_profile, gap_adjustment) -> LearningPlanView` returns user-facing counts/ranges without enum/debug values.
- `KnowledgeGapDialog.assessment() -> KnowledgeGapAssessment` and `include_mastered() -> bool`; short-answer widgets are cleared on close and never returned.
- `ReviewShortcutPolicy.action_for(key_name: str, *, focus: object, active_modal: object | None, editing: bool, enabled: bool) -> str | None` is pure and injectable for focus-safety tests.
- `ReviewShortcutController` is an independent Qt event filter with callbacks for keep/discard/edit/previous/next and an injected current-candidate getter.

- [ ] **Step 1: Write failing bilingual UI contract tests**

  Assert both copy catalogs have identical keys and exact user-facing labels:

  ```python
  expected_zh = {
      "learning_goal_core": "快速掌握核心",
      "learning_goal_systematic": "系统学习",
      "learning_goal_exam": "考试复习",
      "learning_goal_deep": "深度理解",
      "content_depth_core": "核心",
      "content_depth_standard": "标准",
      "content_depth_detailed": "详细",
  }
  for key, value in expected_zh.items():
      self.assertEqual(PRODUCT_COPY["zh"][key], value)
  self.assertEqual(set(PRODUCT_COPY["zh"]), set(PRODUCT_COPY["en"]))
  ```

  AST/source tests require `LearningIntentSelector`, `KnowledgeGapDialog`, `ReadOnlyDeckStyleSampler`, and `ReviewShortcutController` imports in `CardMakerPanel`, while rejecting a second provider controller or direct `collection.add_note`/sync call.

- [ ] **Step 2: Implement compact intent and plan presentation modules**

  `LearningIntentSelector` uses one compact combo/segmented row asking “你希望怎样掌握这份材料？” and shows one short recommendation that never locks the choice. `ContentDepth` and candidate-card budget stay in the existing collapsed generation settings. `present_learning_plan()` reports goal, depth, essential/important counts, candidate range, complete call range, DeckStyle ready/off, and mastered de-prioritization using translated labels only.

  `LearningPlanView` is a frozen presentation value with exact fields `goal_label`, `depth_label`, `essential_count`, `important_count`, `candidate_range`, `call_range`, `deck_style_summary`, and `gap_summary`; its repr reports only counts and labels.

  Add only the structured user-error entries actually used by this surface: `learning_goal_invalid`, `content_depth_invalid`, `deck_style_unavailable`, `deck_style_sample_failed`, `knowledge_gap_unavailable`, and `review_shortcut_conflict`. Each has concise Chinese/English action copy and contains no raw exception, material, deck sample, or diagnostic answer.

- [ ] **Step 3: Write failing Knowledge Gap dialog lifecycle tests**

  Use AST and fake-widget tests to assert three-to-five bounded question rows, “Use my answers” and “Skip and generate,” user-editable status, no Provider import/callback, and clearing of every short-answer field in `closeEvent`/`reject`. The result object must contain statuses only.

- [ ] **Step 4: Implement the optional dialog**

  Parent it to `CardMakerPanel`, mark it delete-on-close, display “本次自评只用于当前制卡，不会保存，也不会测量你的客观能力,” and allow skip at all times. If there are no meaningful questions or dialog creation fails, set `knowledge_gap_unavailable` and continue with the original plan after user chooses direct generation.

- [ ] **Step 5: Write failing shortcut policy and event-filter tests**

  Test exact key/action mapping and focus safety with fake widget subclasses:

  ```python
  expected = {
      "K": "keep",
      "D": "discard",
      "E": "edit",
      "Up": "previous",
      "Down": "next",
  }
  for key, action in expected.items():
      self.assertEqual(policy.action_for(key, focus=PlainWidget()), action)
  for focus in (
      FakeQTextEdit(), FakeQPlainTextEdit(), FakeQLineEdit(),
      FakeEditableComboBox(), FakeSpinBox(), FakeDialog(), FakeEditorWidget(),
  ):
      with self.subTest(focus=type(focus).__name__):
          self.assertIsNone(policy.action_for("D", focus=focus))
  ```

  Also assert shortcuts do nothing with no candidates, outside the panel, during generation, during edit, or after panel disposal.

- [ ] **Step 6: Implement the independent controller/event-filter**

  `ReviewShortcutController(QObject)` installs on `QApplication.instance()` and receives the panel as scope. Its `eventFilter()` handles only `QEvent.Type.KeyPress`, confirms the focused widget belongs to the panel, passes `QApplication.activeModalWidget()` plus focus/editing/enabled state into `ReviewShortcutPolicy`, invokes one callback, accepts the event, and returns `True`. It otherwise returns `False`. `dispose()` removes the application filter and clears callbacks.

  Card tracking uses candidate IDs, not widget index. Previous/next clamps to existing candidates, sets a `selected` property on the current card group, and calls `cards_scroll.ensureWidgetVisible(widget)`. `E` wraps the existing edit dialog in `try/finally` so shortcuts remain disabled until it closes; cancelled edits do not save.

- [ ] **Step 7: Wire intent, DeckStyle, gap, and shortcuts into the existing panel**

  In `_build_generation_section()`:

  ```text
  visible: card mode → learning goal → short recommendation
  collapsed: intelligence → content depth → candidate budget → answer length → output language
             → DeckStyle opt-in/summary → Knowledge Gap opt-in → recommended plan
  ```

  Keep AI Provider/Model/API key in the existing settings dialog. On target deck change, disable and clear an existing DeckStyle profile; require the user to explicitly enable sampling again. Sampling executes synchronously on the permitted collection/UI context and only once per explicit enable action.

  `_current_generation_settings()` freezes goal, depth, and explicit recommended/budget count range. Imported-document generation builds one local plan, optionally opens Knowledge Gap, applies its adjustment, constructs the safe run snapshot, then starts the existing intelligent controller. Paste generation still receives goal/depth/style through the existing generation controller but disables plan-only Gap Preview with a short explanation. UI changes after submit cannot mutate the run snapshot.

  Concretely, call `build_imported_knowledge_plan()` first, pass its result to `build_diagnostic_questions()`, and pass either the original or adjusted plan as `plan_override` to `build_imported_generation_run()`. Pass only `knowledge_gap_status_payload()` into the run context; never pass short answers.

  After `_set_card_decision()` or edit, recompute/display review coverage from current decisions. Discarding the only card shows a gentle uncovered-core warning and does not block discard or trigger generation.

  On imported-run completion, build `_review_context_by_candidate_id` from the frozen run cards and plan: candidate ID → translated priority, point ID, and optional Gap status. `_render_cards()` shows only “核心”/“重要”/“补充” and the gentle “你在本次自评中对此不确定” hint; it never displays enum values, confidence numbers, critic scores, or diagnostic answers. Clear this map on new material, new generation, and `discard_session()`.

- [ ] **Step 8: Verify integration and regression tests**

  ```powershell
  python -m unittest tests.test_learning_intent_ui_v016 tests.test_review_shortcuts_v016 tests.test_v016_generation_integration tests.test_product_i18n tests.test_single_screen_card_maker tests.test_beginner_flow_models tests.test_async_card_generation tests.test_generation_task_controller tests.test_intelligent_generation_task_controller tests.test_generation_lifecycle tests.test_v1_core_review_workflow tests.test_beginner_read_only_duplicate_check tests.test_beginner_final_confirmation_preview tests.test_beginner_minimal_real_anki_write
  git diff --check
  ```

  Expected: no Provider/Anki call occurs in UI tests; goal/depth/style/gap are immutable after submit; focus guards prevent accidental discard; duplicate and final-confirm gates are unchanged.

- [ ] **Step 9: Commit Task 7**

  ```powershell
  git add ankiforge_ai/ui/learning_intent_selector.py ankiforge_ai/ui/learning_intent_presenter.py ankiforge_ai/ui/knowledge_gap_dialog.py ankiforge_ai/ui/review_shortcuts.py ankiforge_ai/ui/card_maker_panel.py ankiforge_ai/ui/product_i18n.py ankiforge_ai/ui/product_styles.py ankiforge_ai/ui/help_dialog.py ankiforge_ai/ui/universal_document_generation_adapter.py ankiforge_ai/ui/beginner_flow_models.py ankiforge_ai/pipeline/user_errors.py tests/test_product_i18n.py tests/test_single_screen_card_maker.py tests/test_learning_intent_ui_v016.py tests/test_review_shortcuts_v016.py tests/test_v016_generation_integration.py
  git commit -m "Add intent-aware UI and guarded review shortcuts"
  ```

---

### Task 8: Expand deterministic quality benchmarks, docs, assets, version, and packaging

**Files:**
- Create: `ankiforge_ai/eval/learning_intent_benchmark.py`
- Create: `tests/fixtures/intelligence/pandas_numpy.md`
- Create: `tests/fixtures/intelligence/machine_learning.md`
- Create: `tests/fixtures/intelligence/code_process_table_mixed.md`
- Create: `tests/test_learning_intent_benchmark.py`
- Create: `tests/test_v016_release_contract.py`
- Modify: `tests/test_build_ankiaddon.py`
- Modify: `tests/test_pr26_release_metadata_and_lifecycle.py`
- Modify: `tests/test_v015_release_candidate_contract.py`
- Modify: `ankiforge_ai/__init__.py`
- Modify: `ankiforge_ai/manifest.json`
- Modify: `README.md`
- Modify: `README.en.md`
- Create: `docs/v0_16_learning_intent_quality.md`
- Create: `docs/learning_goals.md`
- Create: `docs/content_depth.md`
- Modify: `docs/knowledge_planning.md`
- Modify: `docs/deck_style_profile.md`
- Create: `docs/knowledge_gap_preview.md`
- Create: `docs/review_keyboard_workflow.md`
- Create: `docs/ai_cost_and_call_budget.md`
- Modify: `docs/manual_anki_acceptance.md`
- Create: `docs/release_notes_v0_16.md`
- Create: `docs/ankiweb_description_v0_16.md`
- Modify: `docs/future_roadmap.md`
- Create: `docs/assets/ui_preview_v0_16.html`
- Create: `docs/assets/screenshots/v0_16/manifest.json`
- Create: 12 PNG files under `docs/assets/screenshots/v0_16/`

**Interfaces:**
- `evaluate_learning_intent_suite(fixtures_root: str | Path) -> dict[str, object]` is deterministic, local-only, and returns goal/depth alignment, essential coverage, optional overgeneration, source grounding, duplicate, atomicity, and template routing outcomes without exact generated prose.
- Release contract requires runtime `__version__`, manifest `version`, manifest `human_version`, README, release notes, and AnkiWeb draft to use `0.16.0`.
- Package remains runtime-only and excludes tests, eval fixtures, screenshots, research/docs, optional dependencies, config, secrets, backups, logs, and Anki data.

- [ ] **Step 1: Write failing benchmark tests with literal semantic outcomes**

  Use existing and new sanitized fixtures to cover Python, SQL, Pandas, NumPy, MNE/EEG, machine learning, mathematics, biology, history, English vocabulary, process, comparison, formulas, code, tables, PPT-like material, mixed Chinese/English, and long structured material. For at least four fixtures, evaluate all 12 `LearningGoal × ContentDepth` combinations with the same hard cap.

  Assert:

  ```python
  self.assertEqual(summary["metrics"]["network_calls"], 0)
  self.assertEqual(summary["metrics"]["provider_calls"], 0)
  self.assertEqual(summary["metrics"]["goal_matrix_cases"], 48)
  self.assertEqual(summary["metrics"]["depth_independence_failures"], ())
  self.assertEqual(summary["metrics"]["ungrounded_point_ids"], ())
  self.assertEqual(summary["metrics"]["deck_style_fact_changes"], 0)
  ```

  Literal fixture expectations include exam formula/trap recall, deep mechanism/relationship selection, monotonic depth sets under equal caps, bounded optional points, and the five-point Gap adjustment from Task 6. Deck-style benchmark compares concise/detailed prompt targets while asserting identical point IDs and source chunks.

- [ ] **Step 2: Verify benchmark RED and implement the local evaluator**

  ```powershell
  python -m unittest tests.test_learning_intent_benchmark
  ```

  Expected: benchmark module and three fixtures are missing. Implement with native importers, local analyzer/planner/router/coverage/gap, deterministic fake cards, and no network/Provider/Anki imports.

- [ ] **Step 3: Write failing release/docs/package contracts**

  Assert every required doc exists and contains plain-language guarantees. Assert exact version `0.16.0`; four bilingual goals; three depths; K/D/E/↑/↓; DeckStyle maximum 20 and aggregate-only; Gap is session-only self-assessment and not objective measurement; PDF is not OCR; retry and Cloze are not implemented; and package forbidden patterns include diagnostic answers/raw samples/screenshots/research fixtures.

  Update historical version tests so they do not force the current runtime back to `0.15.0`: `test_v015_release_candidate_contract.py` continues to validate that v0.15 documents describe v0.15, while `test_pr26_release_metadata_and_lifecycle.py` reads the current manifest version for runtime/package consistency. `test_v016_release_contract.py` alone owns the literal current-version assertion `0.16.0`.

- [ ] **Step 4: Update version and write all bilingual user/release documents**

  Explain in user language that AnkiForge first decides what is worth remembering, then makes cards. State exact implemented status:

  ```text
  Fully implemented: goal/depth planning, semantic coverage, ten safe families, guarded shortcuts.
  Implemented with limitations: selected-deck-only 20-note aggregate DeckStyle.
  Experimental: local session-only Knowledge Gap Preview.
  Deferred from v0.16: AI diagnostic grading, persistent mastery, RAG, OCR, Cloze.
  ```

  Release/AnkiWeb text must retain add-on code `1227582295`, add-on-not-deck wording, API-key session-only policy, review/confirmation, no automatic calls/writes, no old-card mutation, and PDF fallback wording.

  `docs/manual_anki_acceptance.md` receives literal sections for four-goal switching/recommendation override/plan difference, Core/Standard/Detailed under one cap, count changes without depth changes, DeckStyle default-off/exact deck/20-note cap/no mutation/failure fallback, Gap skip/three-to-five questions/plan influence/zero extra calls/failure fallback, K/D/E/↑/↓ and text/edit-dialog guards, plus existing source, close-during-generation, stale callback, duplicate hard gate, final confirmation, write summary, and safe write checks.

- [ ] **Step 5: Create the offline mock preview and 12 labeled screenshots**

  `docs/assets/ui_preview_v0_16.html` uses static fake material and no Provider/Anki data. It provides deterministic states for these exact 1440×900 files:

  ```text
  01_zh_create_learning_goal.png
  02_content_depth.png
  03_recommended_plan.png
  04_deck_style_opt_in.png
  05_deck_style_summary.png
  06_knowledge_gap_entry.png
  07_diagnostic_question.png
  08_knowledge_gap_result.png
  09_review_keyboard_hints.png
  10_review_priority_indicator.png
  11_en_create.png
  12_en_review.png
  ```

  Each frame visibly says `Mock UI preview — no live Anki, Provider, or collection`. Generate `manifest.json` with `offline_ui_preview_mock: true`, viewport, scenario, filename, and SHA-256 calculated from each PNG. Do not put credentials, old cards, user paths, or real diagnostics in assets.

- [ ] **Step 6: Verify focused benchmark/docs/version/package contracts**

  ```powershell
  python scripts/build_ankiaddon.py
  python -m unittest tests.test_learning_intent_benchmark tests.test_v016_release_contract tests.test_build_ankiaddon tests.test_v015_release_candidate_contract tests.test_pr26_release_metadata_and_lifecycle
  python -m compileall .
  git diff --check
  ```

  Expected: benchmark and all release contracts pass; no screenshot/eval/docs member is packaged.

- [ ] **Step 7: Commit Task 8**

  ```powershell
  git add ankiforge_ai/eval/learning_intent_benchmark.py ankiforge_ai/__init__.py ankiforge_ai/manifest.json tests/fixtures/intelligence tests/test_learning_intent_benchmark.py tests/test_v016_release_contract.py tests/test_build_ankiaddon.py tests/test_pr26_release_metadata_and_lifecycle.py tests/test_v015_release_candidate_contract.py README.md README.en.md docs
  git commit -m "Expand quality benchmarks docs and v0.16 release assets"
  ```

---

### Task 9: Run five review gates, full verification, reproducible package, and branch-only handoff

**Files:**
- Modify only files required to resolve confirmed Critical/Important review findings; every fix receives a focused failing regression test before production changes.
- Do not create a ninth feature commit unless a review fix is necessary; use one final `Address v0.16 release-candidate review findings` commit for that bounded fix wave.

**Interfaces:**
- Consumes all prior task outputs.
- Produces verified branch HEAD, exact test/package/audit results, and an optional branch-only push after the user-approved implementation run.
- Does not merge `main`, update AnkiWeb, tag, release, start a real Provider, or write Anki.

- [ ] **Step 1: Run product review**

  Use `superpowers:requesting-code-review` against base `301c7cbecc1735ac0dfaa4912038d51fbc56a2fb`. Check first-run comprehension, visible difference between goal/depth/count, option burden, skip paths, and 20-card keyboard efficiency. Reject developer enum/debug copy and control-console density.

- [ ] **Step 2: Run intelligence review**

  Prove from code and tests that goal/depth enter local Planner selection, not only prompts; count cap is applied after eligibility; coverage reflects review; source evidence precedes goal/style; ten families are truthful; Gap adjustment is bounded and user-owned.

- [ ] **Step 3: Run privacy and safety review**

  Trace DeckStyle from collection query to provider payload and confirm raw old-card content dies at summarization. Trace Gap fields and confirm answers are widget-only. Confirm session key handling, no auto call/retry/write, duplicate/final-confirm gates, no old-card mutation, no unsafe collection threading, and no secret-bearing repr/log/error.

- [ ] **Step 4: Run architecture review**

  Confirm pure modules import no Qt/Anki, `ReadOnlyDeckStyleSampler` is the only new collection reader, `ReviewShortcutController` owns the event filter, new dialog teardown is safe, and `CardMakerPanel` only orchestrates focused components. Resolve only confirmed Critical/Important findings with RED → GREEN tests.

- [ ] **Step 5: Run the complete automated suite from a clean state**

  ```powershell
  python -m unittest discover
  python -m compileall .
  git diff --check
  git status --short
  ```

  Record exact test count, failures, errors, skips, elapsed time, compile result, diff result, status, changed files, LOC, and number of new `test*.py` modules relative to the base.

- [ ] **Step 6: Build twice and compare SHA-256**

  ```powershell
  python scripts/build_ankiaddon.py
  Get-FileHash dist/ankiforge_ai.ankiaddon -Algorithm SHA256
  python scripts/build_ankiaddon.py
  Get-FileHash dist/ankiforge_ai.ankiaddon -Algorithm SHA256
  ```

  Record path, file count, byte size, both hashes, and equality. Open the ZIP member list and confirm forbidden count zero for config, backups, logs, `.env`, secrets, `.anki2`, `.apkg`, collection data, tests, fixtures, screenshots, research/docs, diagnostic answers, raw deck samples, optional dependencies, binaries, models, temp files, and caches.

- [ ] **Step 7: Perform final secret/user-data audit**

  ```powershell
  git ls-files | findstr /i "config.json backup addons21 .apkg .anki2 collection.anki2"
  git grep -n -i "sk-"
  git grep -n -i "password"
  git grep -n -i "authorization"
  git grep -n -i "bearer"
  ```

  Manually classify allowed variable names, fake test values, and documentation statements. Stop the handoff if a real secret, raw sampled card, diagnostic answer, backup, or Anki user file is present.

- [ ] **Step 8: Prepare manual Anki acceptance; do not perform unsafe automation**

  Report the final `.ankiaddon` path and recommend manual testing in a separate deck: four goals, three depths under the same cap, count-only changes, selected-deck-only style sampling, style failure fallback, gap skip/use/failure, K/D/E/↑/↓ focus guards, source/priority labels, close during generation, stale callback, duplicate hard gate, confirmation, safe write summary, and no old-card mutation.

- [ ] **Step 9: Push only the candidate branch when the approved implementation scope permits it**

  ```powershell
  git push public v0.16.0-pr28-learning-intent-quality-completion
  git status -sb
  git rev-parse public/main
  git log --oneline public/main..v0.16.0-pr28-learning-intent-quality-completion
  ```

  Confirm the pushed ref is only `public/v0.16.0-pr28-learning-intent-quality-completion`, `public/main` is unchanged, and no tag/Release/AnkiWeb action occurred.
