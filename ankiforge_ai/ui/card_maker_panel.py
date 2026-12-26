"""Single-screen product panel for turning study material into Anki cards."""

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import weakref

from aqt import mw
from aqt.qt import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel as _QtLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QTextEdit,
    Qt,
    QVBoxLayout,
    QWidget,
)

from ..intelligence import (
    ContentDepth,
    CoverageStatus,
    DeckStyleProfile,
    GenerationStage,
    GenerationRunStatus,
    IntelligenceLevel,
    KnowledgeGapAssessment,
    KnowledgePointPriority,
    KnowledgeStatus,
    apply_knowledge_gap_assessment,
    assess_generation_coverage,
    build_deck_style_query,
    build_diagnostic_questions,
    learning_intent_from_settings,
    recommend_learning_intent,
)
from ..pipeline.ai_generation_limits import MAX_AI_MATERIAL_CHARS
from ..pipeline.generation_settings import (
    GenerationSettings,
    card_limit_for_settings,
    get_card_mode_profile,
    selectable_card_mode_profiles,
)
from ..pipeline.example_materials import (
    all_example_materials,
    get_example_material,
)
from ..pipeline.provider_endpoint_safety import (
    DEFAULT_OFFICIAL_PROVIDER_HOSTS,
    EndpointConfirmationSession,
    assess_provider_endpoint,
    endpoint_confirmation_key,
)
from ..pipeline.user_errors import get_user_error
from ..pipeline.write_traceability import SourceType
from ..workbench import (
    ReviewUseCases,
    WorkbenchPreferences,
    WorkbenchSessionStore,
)
from .beginner_ai_card_drafts import (
    BeginnerAIProviderRuntimeSettings,
    generation_error_message_key,
)
from .beginner_flow_models import (
    BeginnerAICardDraft,
    BeginnerAIGenerationState,
    BeginnerFlowSession,
    BeginnerReviewDecision,
)
from .file_drop_text_edit import FileDropTextEdit
from .document_capabilities_dialog import (
    DocumentCapabilitiesDialog,
    default_document_capabilities,
    probe_optional_backend_availability,
)
from .document_import_queue import (
    DocumentImportStatus,
    PrivatePathToken,
    add_import_paths,
    apply_import_completion,
    begin_import,
    create_import_queue,
    move_import_item,
    remove_import_item,
    retry_failed_imports,
)
from .document_import_error_presenter import (
    present_document_import_issue,
)
from .document_import_task_controller import (
    DocumentImportTaskController,
    build_bounded_import_material_preview,
    import_document_path_token,
)
from .document_intelligence_presenter import (
    complete_batch_call_bounds,
    present_auto_recommendation,
    present_batch_intelligence_estimate,
    present_document_summary,
    present_generation_progress,
    stage_label,
)
from .generation_task_controller import GenerationTaskController
from .generation_settings_dialog import GenerationSettingsDialog
from .intelligent_generation_task_controller import (
    IntelligentGenerationTaskController,
    failed_generation_retry_is_available,
)
from .knowledge_gap_dialog import (
    KnowledgeGapDialog,
    KnowledgeGapResultHolder,
)
from .learning_intent_presenter import present_learning_plan
from .learning_intent_selector import LearningIntentSelector
from .read_only_deck_style import ReadOnlyDeckStyleSampler
from .product_i18n import DEFAULT_PRODUCT_LANGUAGE, product_text
from .review_session_adapter import LegacyReviewSessionAdapter
from .review_shortcuts import ReviewShortcutController
from .source_location_presenter import present_source_location
from .universal_document_generation_adapter import (
    BoundedProviderGenerationAdapter,
    build_imported_generation_run,
    build_imported_knowledge_plan,
    drafts_from_generation_run,
)
from ..agent.workbench import LearningRequest, local_task_id, method_for
from ..agent.preferences import FREE_TEXT, task_options
from .workbench_drafts import WorkbenchDrafts, candidate_key, input_key
from .workbench_factory import compact_source, local_batch, local_decks, local_references, local_source
from .style_tokens import (
    BUTTON_HEIGHT,
    FORM_LABEL_WIDTH,
    INPUT_HEIGHT as CONTROL_HEIGHT,
    PRIMARY_BUTTON_HEIGHT,
    SECTION_PADDING,
    SPACING_LG,
    SPACING_MD,
    SPACING_SM,
    SPACING_XL as COLUMN_GAP,
    SPACING_XS,
)


def QLabel(text=""):
    label = _QtLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setText(text)
    return label


def ask_discard(parent, language, reason, discard):
    """Return to Qt while the user chooses, including during profile changes."""
    if getattr(parent, "_discard_prompt", None):
        parent._discard_prompt.raise_()
        return
    box = QMessageBox(parent)
    parent._discard_prompt = box
    box.setWindowTitle(product_text(language, "title"))
    box.setText(product_text(language, reason))
    buttons = QMessageBox.StandardButton
    box.setStandardButtons(buttons.Cancel | buttons.Discard)
    box.button(buttons.Cancel).setText(product_text(language, "keep_editing"))
    box.button(buttons.Discard).setText(product_text(language, "discard_edits"))
    box.setDefaultButton(buttons.Cancel)
    box.setEscapeButton(buttons.Cancel)

    def finished(result):
        parent._discard_prompt = None
        box.deleteLater()
        if result == buttons.Discard:
            discard()

    box.finished.connect(finished)
    box.open()


class CardMakerPanel(QWidget):
    """One disposable, single-screen card-making session."""

    def __init__(
        self,
        parent=None,
        collection=None,
        language=DEFAULT_PRODUCT_LANGUAGE,
        preferences=None,
        preferences_changed=None,
    ):
        super().__init__(parent)
        if preferences is None:
            preferences = WorkbenchPreferences.defaults().with_updates(
                ui_language=language
            )
        if not isinstance(preferences, WorkbenchPreferences):
            raise TypeError("preferences must be WorkbenchPreferences")
        if preferences_changed is not None and not callable(preferences_changed):
            raise TypeError("preferences_changed must be callable or None")
        self._preferences = preferences
        self._preferences_changed = preferences_changed
        self._applying_preferences = True
        from .ui_locale import resolve_language
        self.language = resolve_language(preferences.ui_language)
        self._generation_message = None
        self._target_message = None
        self._source_import_message = None
        self._source_import_warning_keys = ()
        self._applying_source_import = False
        self._document_queue_owns_material = False
        self._document_material_preview_truncated = False
        self._enabled_document_backend_ids = ()
        self._pandoc_executable = None
        self._document_import_queue = create_import_queue()
        self._pending_document_import_requests = []
        self._current_intelligence_estimate_view = None
        self._next_intelligence_request_id = 0
        self._active_provider_generation_adapter = None
        self._last_intelligence_run = None
        self._collection = collection
        self._deck_style_sampler = (
            ReadOnlyDeckStyleSampler(collection) if collection is not None else None
        )
        self._deck_style_profile = DeckStyleProfile()
        self._knowledge_gap_assessment = None
        self._knowledge_gap_adjustment = None
        self._review_context_by_candidate_id = {}
        self._review_coverage_report = None
        self._current_review_candidate_id = None
        self._review_editing = False
        self.session = BeginnerFlowSession()
        self.workbench_store = WorkbenchSessionStore.from_legacy(self.session)
        self.review_use_cases = ReviewUseCases(
            LegacyReviewSessionAdapter(self.session)
        )
        self.deck_options = ()
        self.card_button_groups = {}
        self._ai_runtime_settings = None
        self._endpoint_confirmations = EndpointConfirmationSession()
        self._generation_controller = GenerationTaskController(mw.taskman)
        self._intelligent_generation_controller = (
            IntelligentGenerationTaskController(mw.taskman)
        )
        self._document_import_controller = DocumentImportTaskController(mw.taskman)
        self._disposed = False
        self._learning_request = None
        self._card_images = {}
        self._manual_fields = {}

        self.setObjectName("CardMakerPanel")
        self.setMaximumWidth(1280)
        self._build_ui()
        self._review_shortcut_controller = ReviewShortcutController(
            self.cards_group,
            current_candidate=self._current_review_candidate,
            keep=lambda candidate_id: self._shortcut_set_decision(
                candidate_id, "keep"
            ),
            discard=lambda candidate_id: self._shortcut_set_decision(
                candidate_id, "discard"
            ),
            edit=self._edit_card,
            previous=self._select_previous_review_candidate,
            next=self._select_next_review_candidate,
            enabled=self._review_shortcuts_enabled,
            editing=lambda: self._review_editing,
        )
        self._apply_preferences_to_controls()
        self._applying_preferences = False
        self.session.set_generation_settings(
            self._current_generation_settings()
        )
        self.session.set_intelligence_level(
            self._current_intelligence_level()
        )
        self._update_card_mode_description()
        self._update_intelligence_estimate()
        self._read_anki_targets()
        self._render_cards()
        self._refresh_product_state()
        self._drafts = WorkbenchDrafts(self._input_key(""))

    def t(self, key, **values):
        return product_text(self.language, key, **values)

    def ai_runtime_settings(self):
        return self._ai_runtime_settings

    def confirmed_endpoint_keys(self):
        return self._endpoint_confirmations.keys

    def set_ai_runtime_settings(self, settings, confirmed_endpoint_key=None):
        if not isinstance(settings, BeginnerAIProviderRuntimeSettings):
            raise TypeError(
                "settings must be BeginnerAIProviderRuntimeSettings"
            )
        decision = assess_provider_endpoint(
            settings.base_url,
            official_hosts=DEFAULT_OFFICIAL_PROVIDER_HOSTS,
        )
        if decision.kind == "deny":
            raise ValueError("provider endpoint is denied")
        if decision.kind == "confirm":
            required_key = endpoint_confirmation_key(settings.base_url)
            if confirmed_endpoint_key is not None:
                if confirmed_endpoint_key != required_key:
                    raise ValueError("provider endpoint confirmation does not match")
                self._endpoint_confirmations.add_key(confirmed_endpoint_key)
            if not self._endpoint_confirmations.is_confirmed(settings.base_url):
                raise ValueError("provider endpoint requires confirmation")
        self._ai_runtime_settings = settings
        self._notify_preferences_changed()
        self.session.mark_ai_runtime_settings_changed()
        self._set_generation_message()
        self._after_upstream_change(render_material_count=False)

    def clear_ai_runtime_settings(self):
        self._ai_runtime_settings = None
        self.session.mark_ai_runtime_settings_changed()
        self._set_generation_message()
        self._after_upstream_change(render_material_count=False)

    def set_language(self, language, *, choice=None):
        # MainDialog already persisted the choice, including "system".
        if choice is not None:
            self._preferences = self._preferences.with_updates(ui_language=choice)
        if language == self.language:
            return
        product_text(language, "title")
        self.language = language
        self._retranslate_ui()
        if choice is None:
            self._notify_preferences_changed()

    def preference_snapshot(self):
        return self._preferences

    def _apply_preferences_to_controls(self):
        selections = (
            (self.card_mode_combo, self._preferences.card_mode),
            (self.card_count_combo, self._preferences.card_count),
            (self.answer_length_combo, self._preferences.answer_length),
            (self.output_language_combo, self._preferences.output_language),
            (
                self.intelligence_level_combo,
                self._preferences.intelligence_level,
            ),
        )
        for combo, value in selections:
            index = combo.findData(value)
            if index >= 0:
                combo.setCurrentIndex(index)

    def _current_preferences(self):
        runtime = self._ai_runtime_settings
        return self._preferences.with_updates(
            ui_language=self._preferences.ui_language if self._preferences.ui_language == "system" else self.language,
            provider_name=(
                runtime.provider_name
                if runtime is not None
                else self._preferences.provider_name
            ),
            model_name=(
                runtime.model
                if runtime is not None
                else self._preferences.model_name
            ),
            card_mode=self.card_mode_combo.currentData(),
            card_count=self.card_count_combo.currentData(),
            answer_length=self.answer_length_combo.currentData(),
            output_language=self.output_language_combo.currentData(),
            intelligence_level=self.intelligence_level_combo.currentData(),
        )

    def _notify_preferences_changed(self):
        if self._applying_preferences or self._disposed:
            return
        try:
            preferences = self._current_preferences()
        except ValueError:
            # A valid runtime model may be outside the deliberately narrow
            # persistence grammar. Keep it session-only instead of blocking use.
            return
        if preferences == self._preferences:
            return
        self._preferences = preferences
        if self._preferences_changed is not None:
            self._preferences_changed(preferences)

    def _retranslate_ui(self):
        self.lifetime_label.setText(self.t("workbench_lifetime"))
        self.material_title_label.setText(self.t("material_section"))
        self.material_help_label.setText(self.t("material_help"))
        self.material_input.setPlaceholderText(self.t("material_placeholder"))
        self.material_import_hint_label.setText(
            self.t("material_import_hint")
        )
        self.choose_file_btn.setText(self.t("choose_file"))
        self.example_btn.setText(self.t("use_example"))
        self.document_capabilities_btn.setText(
            self.t("document_capabilities")
        )
        self.retry_failed_imports_btn.setText(
            self.t("retry_failed_imports")
        )
        self.retry_failed_generation_btn.setText(
            self.t("retry_failed_generation")
        )
        self._render_document_queue()
        self._render_source_import_feedback()
        self._render_document_intelligence_overview()

        self.generation_title_label.setText(self.t("generation_settings"))
        self.create_panel_title.setText(self.t("create_cards_section"))
        self.card_mode_label.setText(self.t("card_mode"))
        self.learning_intent_selector.set_language(self.language)
        self.intelligence_level_label.setText(self.t("intelligence_level"))
        self._retranslate_generation_settings()
        self._local_labels()
        self._update_intelligence_estimate()

        self.cards_title_label.setText(self.t("cards_section"))
        self.review_panel_title.setText(self.t("cards_section"))
        self.empty_cards_title.setText(self.t("no_cards"))
        self.empty_cards_help.setText(self.t("no_cards_help"))
        self.review_required_label.setText(self._review_hint())
        self.review_shortcuts_label.setText(self.t("review_shortcuts_hint"))
        self.discard_blocking_btn.setText(self.t("discard_blocking"))
        self.keep_clean_btn.setText(self.t("keep_clean"))

        self.write_title_label.setText("审核草稿" if self.language == "zh" else "Review draft")
        self.deck_label.setText(self.t("deck"))
        if self._last_intelligence_run is not None:
            self._build_review_context_by_candidate_id(
                self._last_intelligence_run
            )
        self._render_cards()
        self._render_status_messages()
        self._refresh_product_state()

    def _retranslate_generation_settings(self):
        for index in range(self.card_mode_combo.count()):
            profile = get_card_mode_profile(self.card_mode_combo.itemData(index))
            self.card_mode_combo.setItemText(
                index,
                profile.display_name_zh
                if self.language == "zh"
                else profile.display_name_en,
            )
        for index, key in enumerate(
            (
                "intelligence_fast",
                "intelligence_standard",
                "intelligence_deep",
            )
        ):
            self.intelligence_level_combo.setItemText(index, self.t(key))
        for index, key in enumerate(
            (
                "content_depth_core",
                "content_depth_standard",
                "content_depth_detailed",
            )
        ):
            self.content_depth_combo.setItemText(index, self.t(key))
        for combo, keys in (
            (
                self.card_count_combo,
                (
                    "card_count_auto",
                    "card_count_fewer",
                    "card_count_balanced",
                    "card_count_more",
                ),
            ),
            (
                self.answer_length_combo,
                ("answer_length_short", "answer_length_medium"),
            ),
            (
                self.output_language_combo,
                (
                    "output_language_auto",
                    "output_language_zh",
                    "output_language_en",
                ),
            ),
        ):
            for index, key in enumerate(keys):
                combo.setItemText(index, self.t(key))
        self.card_count_label.setText(self.t("card_count"))
        self.content_depth_label.setText(self.t("content_depth"))
        self.answer_length_label.setText(self.t("answer_length"))
        self.output_language_label.setText(self.t("output_language"))
        self.deck_style_btn.setText(self.t("deck_style_action"))
        self.knowledge_gap_btn.setText(self.t("knowledge_gap_action"))
        self.generation_settings_dialog.set_language(self.language)
        self._render_deck_style_summary()
        self._toggle_plan_details(self.plan_detail_btn.isChecked())
        self._update_card_mode_description()

    def _set_generation_message(self, key=None, **values):
        self._generation_message = (key, values) if key else None
        self._render_generation_message()

    @staticmethod
    def _set_status_role(label, role):
        """Refresh a label after changing its lightweight visual role."""

        if label.property("role") == role:
            return
        label.setProperty("role", role)
        label.style().unpolish(label)
        label.style().polish(label)
        label.update()

    def _render_generation_message(self):
        if self._generation_message is None:
            self.generation_status_label.clear()
            self.generation_status_label.setVisible(False)
            return
        key, values = self._generation_message
        message = self.t(key, **values)
        if key == "generation_failed":
            message += "\n" + self.t("model_failure_help")
        error_keys = {
            "generation_failed",
            "generation_endpoint_not_authorized",
            "generation_http_auth",
            "generation_http_not_found",
            "generation_http_timeout",
            "generation_http_rate_limit",
            "generation_http_unavailable",
            "material_too_long",
        }
        role = {
            "generation_requirements": "warning",
            "generation_success": "success",
        }.get(key, "error" if key in error_keys else "status")
        self._set_status_role(self.generation_status_label, role)
        self.generation_status_label.setText(message)
        self.generation_status_label.setVisible(True)

    def _set_target_message(self, key=None, **values):
        self._target_message = (key, values) if key else None
        if self._target_message is None:
            self.target_status_label.clear()
            self.target_status_label.setVisible(False)
            return
        key, values = self._target_message
        role = "error" if key.endswith("_failed") else "status"
        self._set_status_role(self.target_status_label, role)
        self.target_status_label.setText(self.t(key, **values))
        self.target_status_label.setVisible(True)

    def _render_status_messages(self):
        self._render_generation_message()
        if self._target_message is None:
            self.target_status_label.clear()
            self.target_status_label.setVisible(False)
        else:
            key, values = self._target_message
            role = "error" if key.endswith("_failed") else "status"
            self._set_status_role(self.target_status_label, role)
            self.target_status_label.setText(self.t(key, **values))
            self.target_status_label.setVisible(True)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        self.workflow_scroll = QScrollArea()
        self.workflow_scroll.setWidgetResizable(True)
        content = QWidget()
        columns = QHBoxLayout(content)
        columns.setContentsMargins(0, 0, 0, 0)
        self._columns = columns
        columns.setSpacing(COLUMN_GAP)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self._build_create_panel(), 1)

        right = QWidget()
        self._target_panel = right
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(self._build_review_panel(), 1)

        columns.addWidget(left, 45)
        columns.addWidget(right, 55)
        self.workflow_scroll.setWidget(content)
        root.addWidget(self.workflow_scroll, 1)

        self.section_jump = QPushButton()
        self._configure_secondary_button(self.section_jump)
        self.section_jump.setAutoDefault(False)
        self.section_jump.setVisible(False)
        self.section_jump.clicked.connect(self._jump_section)
        bar = self.workflow_scroll.verticalScrollBar()
        bar.valueChanged.connect(self._section_label)
        bar.rangeChanged.connect(self._section_label)

        # Keep the three actions reachable when document queues or instructions
        # make the two panels taller than the screen.
        root.addWidget(self.section_jump)
        self.lifetime_label = QLabel(self.t("workbench_lifetime"))
        self.lifetime_label.setProperty("role", "secondary")
        self.lifetime_label.setWordWrap(True)
        root.addWidget(self.lifetime_label)
        actions = QHBoxLayout()
        actions.setSpacing(SPACING_SM)
        actions.addWidget(self.generate_btn, 1)
        actions.addWidget(self.manual_btn, 1)
        actions.addWidget(self.write_btn, 1)
        root.addLayout(actions)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        from aqt.qt import QBoxLayout
        if hasattr(self, "_columns"):
            direction = QBoxLayout.Direction
            self._columns.setDirection(
                direction.TopToBottom if self.width() < 980 else direction.LeftToRight
            )
            if hasattr(self, "section_jump"):
                self.section_jump.setVisible(self.width() < 980)
                self._section_label()

    def _at_target(self):
        bar = self.workflow_scroll.verticalScrollBar()
        return bar.value() > 0 and bar.value() >= min(bar.maximum(), self._target_panel.y() - 48)

    def _section_label(self, *_):
        if vars(self).get("section_jump") is None:
            return
        zh = self.language == "zh"
        deck = self.deck_combo.currentText()
        short = deck if len(deck) <= 20 else "…" + deck[-19:]
        if self._at_target():
            text = "↑ 回到材料与目标" if zh else "↑ Material and goal"
        else:
            text = "↓ 牌组与候选卡" if zh else "↓ Deck and cards"
        self.section_jump.setText(f"{text}   ·   {short}" if short else text)
        self.section_jump.setToolTip(deck)

    def _jump_section(self):
        back = self._at_target()
        target = self.material_input if back else self.deck_combo
        target.setFocus()
        self.workflow_scroll.verticalScrollBar().setValue(0 if back else self._target_panel.y())
        self._section_label()

    def _make_panel(self, title_key, object_name):
        panel = QFrame()
        panel.setObjectName(object_name)
        panel.setProperty("workflowPanel", True)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(
            SECTION_PADDING,
            SECTION_PADDING,
            SECTION_PADDING,
            SECTION_PADDING,
        )
        layout.setSpacing(SPACING_LG)
        title = QLabel(self.t(title_key))
        title.setProperty("role", "panelTitle")
        layout.addWidget(title)
        return panel, title, layout

    def _build_create_panel(self):
        panel, self.create_panel_title, layout = self._make_panel(
            "create_cards_section",
            "CreatePanel",
        )
        layout.addWidget(self._build_material_section(), 1)
        layout.addWidget(self._build_generation_section())

        self.generate_btn = QPushButton(self.t("generate_cards"))
        self._configure_primary_button(self.generate_btn)
        self.generate_btn.setAutoDefault(False)
        self.generate_btn.clicked.connect(self._generate_or_setup)
        self.generation_status_label = QLabel()
        self.generation_status_label.setProperty("role", "status")
        self.generation_status_label.setWordWrap(True)
        self.generation_status_label.setVisible(False)
        layout.addWidget(self.generation_status_label)
        self.generation_progress_label = QLabel()
        self.generation_progress_label.setObjectName("StageProgress")
        self.generation_progress_label.setProperty("role", "muted")
        self.generation_progress_label.setWordWrap(True)
        self.generation_progress_label.setVisible(False)
        layout.addWidget(self.generation_progress_label)
        self.retry_failed_generation_btn = QPushButton(
            self.t("retry_failed_generation")
        )
        self._configure_secondary_button(self.retry_failed_generation_btn)
        self.retry_failed_generation_btn.clicked.connect(
            self._retry_failed_generation_chunks
        )
        self.retry_failed_generation_btn.setVisible(False)
        layout.addWidget(self.retry_failed_generation_btn)
        return panel

    def _build_review_panel(self):
        panel, self.review_panel_title, layout = self._make_panel(
            "cards_section",
            "ReviewPanel",
        )
        cards = self._build_cards_section(show_title=False)
        layout.addWidget(self._build_write_section())
        layout.addWidget(cards, 1)
        return panel

    def _make_section(self, title_key, *, elevated=False):
        section = QWidget()
        section.setProperty("productSection", True)
        section_layout = QVBoxLayout(section)
        section_layout.setContentsMargins(0, 0, 0, 0)
        section_layout.setSpacing(SPACING_SM)

        title = QLabel(self.t(title_key))
        title.setProperty("role", "sectionTitle")
        section_layout.addWidget(title)

        card = QFrame()
        card.setProperty("sectionCard", elevated)
        card.setProperty("sectionBody", not elevated)
        card_layout = QVBoxLayout(card)
        body_padding = SECTION_PADDING if elevated else 0
        card_layout.setContentsMargins(
            body_padding,
            body_padding,
            body_padding,
            body_padding,
        )
        card_layout.setSpacing(SPACING_MD)
        section_layout.addWidget(card, 1)
        return section, title, card, card_layout

    @staticmethod
    def _configure_form_layout(form):
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(SPACING_MD)
        form.setVerticalSpacing(SPACING_MD)
        row_policy = getattr(QFormLayout, "RowWrapPolicy", QFormLayout)
        growth_policy = getattr(
            QFormLayout,
            "FieldGrowthPolicy",
            QFormLayout,
        )
        form.setRowWrapPolicy(row_policy.DontWrapRows)
        form.setFieldGrowthPolicy(growth_policy.AllNonFixedFieldsGrow)

    @staticmethod
    def _make_form_label(text):
        label = QLabel(text)
        label.setProperty("role", "fieldLabel")
        label.setFixedWidth(FORM_LABEL_WIDTH)
        label.setWordWrap(False)
        label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        return label

    @staticmethod
    def _configure_form_control(widget):
        widget.setMinimumHeight(CONTROL_HEIGHT)
        return widget

    def _add_form_row(self, form, label, control):
        self._configure_form_control(control)
        label.setBuddy(control)
        form.addRow(label, control)

    @staticmethod
    def _configure_secondary_button(button):
        button.setProperty("role", "secondary")
        button.setMinimumHeight(BUTTON_HEIGHT)

    @staticmethod
    def _configure_primary_button(button):
        button.setProperty("role", "primary")
        button.setMinimumHeight(PRIMARY_BUTTON_HEIGHT)

    def _build_material_section(self):
        (
            self.material_group,
            self.material_title_label,
            self.material_card,
            layout,
        ) = self._make_section("material_section")
        self.material_help_label = QLabel(self.t("material_help"))
        self.material_help_label.setProperty("role", "secondary")
        self.material_help_label.setWordWrap(True)
        help_row = QHBoxLayout()
        help_row.addWidget(self.material_help_label, 1)
        self.material_count_label = QLabel(self.t("character_count", count=0))
        self.material_count_label.setProperty("role", "muted")
        help_row.addWidget(self.material_count_label)
        layout.addLayout(help_row)

        self.material_input = FileDropTextEdit(
            files_dropped=self._handle_dropped_files,
        )
        self.material_input.setAcceptRichText(False)
        self.material_input.setTabChangesFocus(True)
        self.material_input.setAccessibleName(self.t("material_section"))
        self.material_input.setObjectName("MaterialDropArea")
        self.material_input.setPlaceholderText(self.t("material_placeholder"))
        self.material_input.setMinimumHeight(138)
        self.material_input.textChanged.connect(self._on_material_changed)
        layout.addWidget(self.material_input, 1)

        self.material_import_row = QFrame()
        self.material_import_row.setObjectName("MaterialImportRow")
        import_row = QHBoxLayout(self.material_import_row)
        import_row.setContentsMargins(0, 0, 0, 0)
        import_row.setSpacing(SPACING_SM)
        self.material_import_hint_label = QLabel(
            self.t("material_import_hint")
        )
        self.material_import_hint_label.setProperty("role", "secondary")
        self.material_import_hint_label.setWordWrap(True)
        self.choose_file_btn = QPushButton(self.t("choose_file"))
        self._configure_secondary_button(self.choose_file_btn)
        self.choose_file_btn.clicked.connect(self._choose_source_file)
        import_row.addWidget(self.material_import_hint_label, 1)
        import_row.addWidget(self.choose_file_btn)
        layout.addWidget(self.material_import_row)

        self.document_queue_container = QWidget()
        self.document_queue_layout = QVBoxLayout(self.document_queue_container)
        self.document_queue_layout.setContentsMargins(0, 0, 0, 0)
        self.document_queue_layout.setSpacing(SPACING_XS)
        layout.addWidget(self.document_queue_container)

        self.document_summary_label = QLabel()
        self.document_summary_label.setProperty("role", "secondary")
        self.document_summary_label.setWordWrap(True)
        self.document_summary_label.setVisible(False)
        layout.addWidget(self.document_summary_label)
        self.auto_recommendation_label = QLabel()
        self.auto_recommendation_label.setProperty("role", "status")
        self.auto_recommendation_label.setWordWrap(True)
        self.auto_recommendation_label.setVisible(False)
        layout.addWidget(self.auto_recommendation_label)

        self.material_import_status_label = QLabel()
        self.material_import_status_label.setProperty("role", "status")
        self.material_import_status_label.setWordWrap(True)
        self.material_import_status_label.setVisible(False)
        layout.addWidget(self.material_import_status_label)
        self.material_import_warning_label = QLabel()
        self.material_import_warning_label.setProperty("role", "warning")
        self.material_import_warning_label.setWordWrap(True)
        self.material_import_warning_label.setVisible(False)
        layout.addWidget(self.material_import_warning_label)

        self.example_btn = QPushButton(self.t("use_example"))
        self._configure_secondary_button(self.example_btn)
        self.example_btn.clicked.connect(self._show_example_menu)
        self.document_capabilities_btn = QPushButton(
            self.t("document_capabilities")
        )
        self._configure_secondary_button(self.document_capabilities_btn)
        self.document_capabilities_btn.clicked.connect(
            self._show_document_capabilities
        )
        import_row.addWidget(self.example_btn)
        import_row.addWidget(self.document_capabilities_btn)
        self.retry_failed_imports_btn = QPushButton(
            self.t("retry_failed_imports")
        )
        self._configure_secondary_button(self.retry_failed_imports_btn)
        self.retry_failed_imports_btn.clicked.connect(
            self._retry_failed_document_imports
        )
        self.retry_failed_imports_btn.setVisible(False)
        layout.addWidget(self.retry_failed_imports_btn)
        self._render_document_queue()
        return self.material_group

    def _build_generation_section(self):
        (
            self.generation_group,
            self.generation_title_label,
            self.generation_card,
            layout,
        ) = self._make_section("generation_settings")

        mode_form = QFormLayout()
        self._configure_form_layout(mode_form)
        self.goal_input = QLineEdit()
        self.goal_input.setMaxLength(300)
        self.goal_input.textChanged.connect(self._refresh_goal_hint)
        self.goal_label = self._make_form_label("")
        self._add_form_row(mode_form, self.goal_label, self.goal_input)
        self.card_mode_label = self._make_form_label(self.t("card_mode"))
        self.card_mode_combo = QComboBox()
        for profile in selectable_card_mode_profiles():
            display_name = (
                profile.display_name_zh
                if self.language == "zh"
                else profile.display_name_en
            )
            self.card_mode_combo.addItem(display_name, profile.mode_id)
        self._add_form_row(
            mode_form,
            self.card_mode_label,
            self.card_mode_combo,
        )
        layout.addLayout(mode_form)

        self.card_mode_description_label = QLabel()
        self.card_mode_description_label.setProperty("role", "secondary")
        self.card_mode_description_label.setWordWrap(True)
        self.card_mode_description_label.setContentsMargins(
            FORM_LABEL_WIDTH + SPACING_MD,
            0,
            0,
            0,
        )
        layout.addWidget(self.card_mode_description_label)

        self.learning_intent_selector = LearningIntentSelector(
            self,
            language=self.language,
        )
        self.learning_intent_selector.prompt_label.setWordWrap(True)
        self.learning_intent_selector.prompt_label.setFixedWidth(FORM_LABEL_WIDTH)
        self.learning_intent_selector.prompt_label.setBuddy(self.learning_intent_selector.goal_combo)
        layout.addWidget(self.learning_intent_selector)

        self.generation_settings_btn = QPushButton(
            self.t("more_options")
        )
        self._configure_secondary_button(self.generation_settings_btn)
        self.generation_settings_btn.clicked.connect(
            self._open_generation_settings
        )
        settings_entry_row = QHBoxLayout()
        settings_entry_row.addWidget(self.generation_settings_btn)
        self.share_preferences = QPushButton()
        self.share_preferences.setCheckable(True)
        self._configure_secondary_button(self.share_preferences)
        settings_entry_row.addWidget(self.share_preferences)
        settings_entry_row.addStretch()
        layout.addLayout(settings_entry_row)

        self.generation_settings_container = QFrame()
        self.generation_settings_container.setObjectName(
            "GenerationSettingsContent"
        )
        advanced_layout = QVBoxLayout(self.generation_settings_container)
        advanced_layout.setContentsMargins(0, 0, 0, 0)
        advanced_layout.setSpacing(SPACING_SM)
        advanced_form = QFormLayout()
        self._configure_form_layout(advanced_form)
        self.intelligence_level_label = self._make_form_label(
            self.t("intelligence_level")
        )
        self.intelligence_level_combo = QComboBox()
        for level, key in (
            (IntelligenceLevel.FAST, "intelligence_fast"),
            (IntelligenceLevel.STANDARD, "intelligence_standard"),
            (IntelligenceLevel.DEEP, "intelligence_deep"),
        ):
            self.intelligence_level_combo.addItem(self.t(key), level.value)
        self.intelligence_level_combo.setCurrentIndex(1)
        self._add_form_row(
            advanced_form,
            self.intelligence_level_label,
            self.intelligence_level_combo,
        )
        self.content_depth_combo = QComboBox()
        for depth, key in (
            (ContentDepth.CORE, "content_depth_core"),
            (ContentDepth.STANDARD, "content_depth_standard"),
            (ContentDepth.DETAILED, "content_depth_detailed"),
        ):
            self.content_depth_combo.addItem(self.t(key), depth.value)
        self.content_depth_combo.setCurrentIndex(1)
        self.content_depth_label = self._make_form_label(
            self.t("content_depth")
        )
        self._add_form_row(
            advanced_form,
            self.content_depth_label,
            self.content_depth_combo,
        )
        self.card_count_combo = QComboBox()
        for value, key in (
            ("auto", "card_count_auto"),
            ("fewer", "card_count_fewer"),
            ("balanced", "card_count_balanced"),
            ("more", "card_count_more"),
        ):
            self.card_count_combo.addItem(self.t(key), value)
        self.card_count_combo.setCurrentIndex(2)
        self.card_count_label = self._make_form_label(self.t("card_count"))
        self._add_form_row(
            advanced_form,
            self.card_count_label,
            self.card_count_combo,
        )
        self.budget_label = self._make_form_label("")
        self.budget_combo = QComboBox()
        self.budget_combo.addItem("", None)
        for count in range(1, 31):
            self.budget_combo.addItem(str(count), count)
        self._add_form_row(advanced_form, self.budget_label, self.budget_combo)
        self.answer_length_combo = QComboBox()
        self.answer_length_combo.addItem(self.t("answer_length_short"), "short")
        self.answer_length_combo.addItem(self.t("answer_length_medium"), "medium")
        self.answer_length_label = self._make_form_label(
            self.t("answer_length")
        )
        self._add_form_row(
            advanced_form,
            self.answer_length_label,
            self.answer_length_combo,
        )
        self.output_language_combo = QComboBox()
        self.output_language_combo.addItem(self.t("output_language_auto"), "auto")
        self.output_language_combo.addItem(self.t("output_language_zh"), "zh")
        self.output_language_combo.addItem(self.t("output_language_en"), "en")
        self.output_language_label = self._make_form_label(
            self.t("output_language")
        )
        self._add_form_row(
            advanced_form,
            self.output_language_label,
            self.output_language_combo,
        )
        advanced_layout.addLayout(advanced_form)

        guidance_row = QHBoxLayout()
        self.deck_style_btn = QPushButton(self.t("deck_style_action"))
        self.deck_style_btn.setCheckable(True)
        self._configure_secondary_button(self.deck_style_btn)
        self.deck_style_btn.toggled.connect(self._on_deck_style_toggled)
        self.knowledge_gap_btn = QPushButton(self.t("knowledge_gap_action"))
        self.knowledge_gap_btn.setCheckable(True)
        self._configure_secondary_button(self.knowledge_gap_btn)
        self.knowledge_gap_btn.toggled.connect(
            self._on_knowledge_gap_toggled
        )
        guidance_row.addWidget(self.deck_style_btn)
        guidance_row.addWidget(self.knowledge_gap_btn)
        guidance_row.addStretch()
        advanced_layout.addLayout(guidance_row)
        self.deck_style_summary_label = QLabel(self.t("deck_style_off"))
        self.deck_style_summary_label.setProperty("role", "muted")
        self.deck_style_summary_label.setWordWrap(True)
        advanced_layout.addWidget(self.deck_style_summary_label)
        self.knowledge_gap_help_label = QLabel()
        self.knowledge_gap_help_label.setProperty("role", "muted")
        self.knowledge_gap_help_label.setWordWrap(True)
        advanced_layout.addWidget(self.knowledge_gap_help_label)

        self.intelligence_estimate_label = QLabel(
            self.t("intelligence_estimate_pending")
        )
        self.intelligence_estimate_label.setProperty("role", "status")
        self.intelligence_estimate_label.setWordWrap(True)
        advanced_layout.addWidget(self.intelligence_estimate_label)

        self.plan_detail_btn = QPushButton(self.t("plan_details"))
        self.plan_detail_btn.setProperty("role", "subtle")
        self.plan_detail_btn.setCheckable(True)
        self.plan_detail_btn.setFlat(True)
        self.plan_detail_btn.toggled.connect(self._toggle_plan_details)
        advanced_layout.addWidget(self.plan_detail_btn)
        self.plan_detail_container = QWidget()
        plan_detail_layout = QVBoxLayout(self.plan_detail_container)
        plan_detail_layout.setContentsMargins(
            FORM_LABEL_WIDTH + SPACING_MD,
            0,
            0,
            0,
        )
        self.plan_detail_label = QLabel()
        self.plan_detail_label.setProperty("role", "secondary")
        self.plan_detail_label.setWordWrap(True)
        plan_detail_layout.addWidget(self.plan_detail_label)
        self.plan_detail_container.setVisible(False)
        advanced_layout.addWidget(self.plan_detail_container)
        self.generation_settings_dialog = GenerationSettingsDialog(
            self.generation_settings_container,
            parent=self,
            language=self.language,
        )
        self.card_mode_combo.currentIndexChanged.connect(
            self._on_generation_settings_changed
        )
        self.learning_intent_selector.goal_combo.currentIndexChanged.connect(
            self._on_generation_settings_changed
        )
        self.intelligence_level_combo.currentIndexChanged.connect(
            self._on_intelligence_level_changed
        )
        self.card_count_combo.currentIndexChanged.connect(
            self._on_generation_settings_changed
        )
        self.budget_combo.currentIndexChanged.connect(lambda *_: self._update_intelligence_estimate())
        self.content_depth_combo.currentIndexChanged.connect(
            self._on_generation_settings_changed
        )
        self.answer_length_combo.currentIndexChanged.connect(
            self._on_generation_settings_changed
        )
        self.output_language_combo.currentIndexChanged.connect(
            self._on_generation_settings_changed
        )
        self._update_card_mode_description()
        self._update_intelligence_estimate()
        self._update_optional_guidance_availability()
        return self.generation_group

    def _build_cards_section(self, show_title=True):
        (
            self.cards_group,
            self.cards_title_label,
            self.cards_card,
            layout,
        ) = self._make_section("cards_section")
        self.cards_title_label.setVisible(show_title)
        self.review_required_label = QLabel(self._review_hint())
        self.review_required_label.setProperty("role", "secondary")
        self.review_required_label.setWordWrap(True)
        self.review_required_label.setVisible(False)
        layout.addWidget(self.review_required_label)
        self.review_shortcuts_label = QLabel(self.t("review_shortcuts_hint"))
        self.review_shortcuts_label.setWordWrap(True)
        self.review_shortcuts_label.setProperty("role", "muted")
        self.review_shortcuts_label.setVisible(False)
        layout.addWidget(self.review_shortcuts_label)
        self.review_coverage_label = QLabel()
        self.review_coverage_label.setProperty("role", "status")
        self.review_coverage_label.setWordWrap(True)
        self.review_coverage_label.setVisible(False)
        layout.addWidget(self.review_coverage_label)
        self.review_stats_label = QLabel()
        self.review_stats_label.setProperty("role", "muted")
        self.review_stats_label.setWordWrap(True)
        self.review_stats_label.setVisible(False)
        layout.addWidget(self.review_stats_label)
        quality_row = QHBoxLayout()
        self.quality_summary_label = QLabel()
        self.quality_summary_label.setProperty("role", "status")
        self.quality_summary_label.setWordWrap(True)
        self.quality_summary_label.setVisible(False)
        self.discard_blocking_btn = QPushButton(self.t("discard_blocking"))
        self.discard_blocking_btn.setProperty("role", "secondary")
        self.discard_blocking_btn.setVisible(False)
        self.discard_blocking_btn.clicked.connect(
            self._discard_blocking_cards
        )
        self.keep_clean_btn = QPushButton(self.t("keep_clean"))
        self.keep_clean_btn.setProperty("role", "secondary")
        self.keep_clean_btn.setVisible(False)
        self.keep_clean_btn.clicked.connect(self._keep_clean_cards)
        quality_row.addWidget(self.quality_summary_label, 1)
        quality_row.addWidget(self.keep_clean_btn)
        quality_row.addWidget(self.discard_blocking_btn)
        layout.addLayout(quality_row)
        self.cards_empty_widget = QWidget()
        self.cards_empty_widget.setObjectName("CardsEmptyState")
        self.cards_empty_widget.setMinimumHeight(150)
        empty_layout = QVBoxLayout(self.cards_empty_widget)
        empty_layout.setContentsMargins(24, 28, 24, 28)
        self.empty_cards_title = QLabel(self.t("no_cards"))
        self.empty_cards_title.setObjectName("EmptyStateTitle")
        self.empty_cards_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_cards_help = QLabel(self.t("no_cards_help"))
        self.empty_cards_help.setWordWrap(True)
        self.empty_cards_title.setWordWrap(True)
        self.empty_cards_help.setObjectName("EmptyStateHelp")
        self.empty_cards_help.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addStretch()
        empty_layout.addWidget(self.empty_cards_title)
        empty_layout.addSpacing(SPACING_SM)
        empty_layout.addWidget(self.empty_cards_help)
        empty_layout.addStretch()
        layout.addWidget(self.cards_empty_widget, 1)

        self.cards_scroll = QScrollArea()
        self.cards_scroll.setWidgetResizable(True)
        self.cards_scroll.setMinimumHeight(190)
        self.cards_container = QWidget()
        self.cards_container.setObjectName("CardsList")
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_scroll.setWidget(self.cards_container)
        self.cards_scroll.setVisible(False)
        layout.addWidget(self.cards_scroll)
        return self.cards_group

    def _build_write_section(self):
        (
            self.write_group,
            self.write_title_label,
            self.write_card,
            layout,
        ) = self._make_section("write_section", elevated=True)
        self.write_title_label.setText("审核草稿" if self.language == "zh" else "Review draft")
        self.write_title_label.hide()
        self.write_card.setObjectName("WriteFooter")
        form = QFormLayout()
        self._configure_form_layout(form)

        self.deck_combo = QComboBox()
        self.deck_combo.currentIndexChanged.connect(self._on_deck_changed)
        self.deck_label = self._make_form_label(self.t("deck"))
        self._add_form_row(form, self.deck_label, self.deck_combo)
        self.model_combo = QComboBox()
        self.model_label = self._make_form_label("")
        self.model_combo.addItem("", None)
        self._add_form_row(form, self.model_label, self.model_combo)
        self._populate_models()

        layout.addLayout(form)
        self.reverse_btn = QPushButton()
        self.reverse_btn.setCheckable(True)
        self.reverse_btn.setVisible(False)
        self.model_combo.currentIndexChanged.connect(self._on_local_model_changed)
        layout.addWidget(self.reverse_btn)

        self.target_status_label = QLabel()
        self.target_status_label.setWordWrap(True)
        self.target_status_label.setProperty("role", "status")
        self.target_status_label.setVisible(False)
        layout.addWidget(self.target_status_label)

        self.batch_combo = QComboBox()
        layout.addWidget(self.batch_combo)
        self.manual_btn = QPushButton()
        self._configure_secondary_button(self.manual_btn)
        self.manual_btn.clicked.connect(self._manual_preview)
        self._local_labels()
        self.write_btn = QPushButton()
        self._configure_primary_button(self.write_btn)
        self.write_btn.clicked.connect(self._save_preview)
        return self.write_group

    def _populate_models(self):
        from .agent_controller import local_models
        for model in local_models():
            if model["kind"] in ("basic", "reverse", "optional_reverse", "cloze", "occlusion"):
                self.model_combo.addItem(model["name"], model)

    def _on_local_model_changed(self, _index):
        model = self.model_combo.currentData() or {}
        self.reverse_btn.setChecked(False)
        self.reverse_btn.setVisible(model.get("kind") == "optional_reverse")
        self._manual_label()

    def refresh_local_models(self):
        """Keep the current selection, draft and reverse switch on template creation."""
        combo = self.model_combo
        selected = (combo.currentData() or {}).get("id")
        blocked = combo.blockSignals(True)
        try:
            for i in reversed(range(1, combo.count())):
                combo.removeItem(i)
            self._populate_models()
            current = next((i for i in range(1, combo.count())
                            if combo.itemData(i)["id"] == selected), 0)
            combo.setCurrentIndex(current)
        finally:
            combo.blockSignals(blocked)
        if selected and not current:
            self._on_local_model_changed(0)

    def _manual_label(self):
        zh = self.language == "zh"
        kind = (self.model_combo.currentData() or {}).get("kind")
        self.manual_btn.setText({
            "occlusion": "画遮挡框并预览" if zh else "Draw image masks",
            "cloze": "写填空并预览" if zh else "Write a cloze",
        }.get(kind, "自己写卡并预览" if zh else "Write a card"))

    def _local_labels(self):
        zh = self.language == "zh"
        self._section_label()
        self.goal_label.setText("本次目标" if zh else "This goal")
        self.reverse_btn.setText("同时生成反向卡" if zh else "Also create reverse cards")
        self.budget_label.setText("本批上限" if zh else "Batch limit")
        self.budget_combo.setItemText(0, "沿用偏好或数量设置" if zh else "Use default")
        self.budget_combo.setToolTip("粘贴材料最多 10 张，导入文档最多 30 张。" if zh else
                                     "Up to 10 for pasted text, 30 for imported documents.")
        self.goal_input.setPlaceholderText("例如：练习判断公式何时适用" if zh else "e.g. When does this rule apply?")
        self.share_preferences.setText("附上个人偏好文字" if zh else "Share notes once")
        self.generation_settings_btn.setText("更多选项" if zh else "Options")
        self.share_preferences.setToolTip(
            "生成会发送材料、目标和结构化选项。仅本次附发已掌握内容、难点和图文语言偏好。"
            if zh else "Generation sends material, goal and choices. Include known topics, focus and language notes once."
        )
        self.model_label.setText("笔记类型" if zh else "Note type")
        self.model_combo.setItemText(0, "自动选择问答模板" if zh else "Automatic Basic")
        self._manual_label()
        self.manual_btn.setToolTip("在本机写卡、附图和预览，无需配置 AI。" if zh else "No API key required.")
        self.material_input.setAccessibleName(self.t("material_section"))

    def _choose_source_file(self):
        paths, _selected_filter = QFileDialog.getOpenFileNames(
            self,
            self.t("choose_file"),
            "",
            self.t("source_file_filter"),
        )
        if not paths:
            return
        self._enqueue_document_paths(paths)

    def _handle_dropped_files(self, paths):
        if not paths:
            return
        self._enqueue_document_paths(paths)

    def _enqueue_document_paths(self, paths):
        tokens = []
        for selected in tuple(paths):
            path = Path(selected)
            try:
                byte_size = path.stat().st_size
            except OSError:
                self._set_source_import_error("generic")
                continue
            tokens.append(
                PrivatePathToken.from_path(path, byte_size=byte_size)
            )
        if not tokens:
            return
        try:
            self._document_import_queue = add_import_paths(
                self._document_import_queue,
                tokens,
            )
        except ValueError as exc:
            code = str(exc)
            key = f"document_queue_error_{code}"
            if key not in {"document_queue_error_too_many_files", "document_queue_error_batch_too_large"}:
                key = "document_queue_error_file_unavailable"
            self._source_import_message = (key, {})
            self._render_source_import_feedback()
            return
        self._invalidate_generation_for_document_queue_change()
        self._sync_material_from_document_queue()
        self._begin_queued_document_imports()
        self._render_document_queue()
        self._render_cards()
        self._refresh_product_state()

    def _begin_queued_document_imports(self):
        for index, row in enumerate(self._document_import_queue.safe_rows):
            if row.status is not DocumentImportStatus.QUEUED:
                continue
            self._document_import_queue, request = begin_import(
                self._document_import_queue,
                index,
            )
            self._pending_document_import_requests.append(request)
        self._dispatch_next_document_import()

    def _dispatch_next_document_import(self):
        if (
            self._disposed
            or self._document_import_controller.running
            or not self._pending_document_import_requests
        ):
            return
        request = self._pending_document_import_requests.pop(0)
        enabled_backend_ids = tuple(self._enabled_document_backend_ids)
        pandoc_executable = self._pandoc_executable
        panel_reference = weakref.ref(self)

        def handle_completion(completion):
            panel = panel_reference()
            if panel is None or panel._disposed:
                return
            panel._handle_document_import_completion(completion)

        def import_selected_document(path_token):
            return import_document_path_token(
                path_token,
                enabled_backend_ids=enabled_backend_ids,
                pandoc_executable=pandoc_executable,
            )

        self._document_import_controller.submit(
            request=request,
            importer_callback=import_selected_document,
            on_complete=handle_completion,
        )

    def _handle_document_import_completion(self, completion):
        if self._disposed or self.session.closed:
            return
        previous_queue = self._document_import_queue
        self._document_import_queue = apply_import_completion(
            previous_queue,
            completion,
        )
        if self._document_import_queue is not previous_queue:
            self._invalidate_generation_for_document_queue_change()
        self._sync_material_from_document_queue()
        self._render_source_import_feedback()
        self._render_document_queue()
        self._update_intelligence_estimate()
        self._refresh_product_state()
        self._dispatch_next_document_import()

    def _sync_material_from_document_queue(self):
        results = self._document_import_queue.successful_results
        if results:
            preview = build_bounded_import_material_preview(
                results,
                max_chars=MAX_AI_MATERIAL_CHARS,
            )
            material = preview.text
            self._document_material_preview_truncated = preview.truncated
            self._applying_source_import = True
            self.material_input.blockSignals(True)
            try:
                self.material_input.setPlainText(material)
            finally:
                self.material_input.blockSignals(False)
                self._applying_source_import = False
            self._document_queue_owns_material = True
            self.session.update_material(material)
            self.session.set_source_type(SourceType.UNKNOWN)
            selected_level = self._current_intelligence_level()
            estimates = tuple(
                next(
                    estimate
                    for estimate in result.estimates
                    if estimate.level is selected_level
                )
                for result in results
                if result.estimates
            )
            self.session.record_document_intelligence_artifacts(
                parsed_documents=tuple(result.document for result in results),
                analyses=tuple(
                    result.analysis
                    for result in results
                    if result.analysis is not None
                ),
                chunks=tuple(
                    chunk
                    for result in results
                    for chunk in result.chunks
                ),
                estimate=(
                    present_batch_intelligence_estimate(
                        estimates,
                        language=self.language,
                        card_limit=card_limit_for_settings(
                            self._document_generation_settings()
                        ),
                    )
                    if estimates
                    else None
                ),
            )
            self._source_import_message = (
                "document_imported_batch",
                {"count": len(results)},
            )
            self._source_import_warning_keys = tuple(
                warning
                for row in self._document_import_queue.safe_rows
                for warning in row.warnings
                if row.status is DocumentImportStatus.WARNING
            )
            if preview.truncated:
                self._source_import_warning_keys = (
                    *self._source_import_warning_keys,
                    "material_preview_truncated",
                )
            self._render_document_intelligence_overview()
            return
        if not self._document_queue_owns_material:
            return
        material = ""
        self._applying_source_import = True
        self.material_input.blockSignals(True)
        try:
            self.material_input.setPlainText(material)
        finally:
            self.material_input.blockSignals(False)
            self._applying_source_import = False
        self._document_queue_owns_material = False
        self._document_material_preview_truncated = False
        self.session.update_material(material)
        self.session.set_source_type(SourceType.UNKNOWN)
        self._source_import_message = None
        self._source_import_warning_keys = ()
        self._render_document_intelligence_overview()

    def _retry_failed_document_imports(self):
        self._document_import_queue, requests = retry_failed_imports(
            self._document_import_queue
        )
        self._pending_document_import_requests.extend(requests)
        self._render_document_queue()
        self._dispatch_next_document_import()

    def _render_document_intelligence_overview(self):
        results = tuple(
            result
            for result in self._document_import_queue.successful_results
            if result.analysis is not None
        )
        if not results:
            self.document_summary_label.clear()
            self.document_summary_label.setVisible(False)
            self.auto_recommendation_label.clear()
            self.auto_recommendation_label.setVisible(False)
            return
        summaries = tuple(
            present_document_summary(
                result.document,
                result.analysis,
                language=self.language,
            )
            for result in results
        )
        self.document_summary_label.setText(
            "\n".join(
                f"{view.title}: {view.detail}"
                for view in summaries
            )
        )
        self.document_summary_label.setVisible(True)
        recommendations = tuple(
            present_auto_recommendation(
                result.analysis,
                language=self.language,
            )
            for result in results
        )
        recommended_modes = tuple(
            dict.fromkeys(
                mode
                for view in recommendations
                for mode in view.modes
            )
        )
        self.auto_recommendation_label.setText(
            f"{recommendations[0].label}: {' · '.join(recommended_modes)}"
        )
        self.auto_recommendation_label.setVisible(bool(recommended_modes))

    def _render_document_queue(self):
        self._clear_layout(self.document_queue_layout)
        rows = self._document_import_queue.safe_rows
        self.document_queue_container.setVisible(bool(rows))
        if not rows:
            self.retry_failed_imports_btn.setVisible(False)
            return
        for index, row in enumerate(rows):
            row_widget = QWidget()
            row_widget.setObjectName("DocumentQueueRow")
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(
                SPACING_SM,
                SPACING_XS,
                SPACING_SM,
                SPACING_XS,
            )
            status = self.t(f"document_queue_status_{row.status.value}")
            label = QLabel(
                self.t(
                    "document_queue_row",
                    filename=row.filename,
                    status=status,
                    type=row.file_type or "—",
                    importer=row.importer or "—",
                    sections=row.section_count,
                    blocks=row.block_count,
                    chars=row.char_count,
                )
            )
            if row.warnings:
                issue_text = "\n".join(
                    present_document_import_issue(
                        code,
                        language=self.language,
                    ).display_text
                    for code in row.warnings
                )
                label.setText(f"{label.text()}\n{issue_text}")
            label.setWordWrap(True)
            row_layout.addWidget(label, 1)

            up = QPushButton("↑")
            up.setToolTip(self.t("move_document_up"))
            up.setEnabled(index > 0)
            up.clicked.connect(
                lambda _checked=False, current=index: self._move_document_queue_item(
                    current - 1,
                    current,
                )
            )
            down = QPushButton("↓")
            down.setToolTip(self.t("move_document_down"))
            down.setEnabled(index + 1 < len(rows))
            down.clicked.connect(
                lambda _checked=False, current=index: self._move_document_queue_item(
                    current + 1,
                    current,
                )
            )

            remove = QPushButton(self.t("remove_document"))
            remove.clicked.connect(
                lambda _checked=False, current=index: self._remove_document_queue_item(
                    current
                )
            )
            row_layout.addWidget(up)
            row_layout.addWidget(down)
            row_layout.addWidget(remove)
            self.document_queue_layout.addWidget(row_widget)
        self.retry_failed_imports_btn.setVisible(
            any(row.status is DocumentImportStatus.FAILURE for row in rows)
        )

    def _move_document_queue_item(self, destination, current):
        self._document_import_queue = move_import_item(
            self._document_import_queue,
            current,
            destination,
        )
        self._invalidate_generation_for_document_queue_change()
        self._sync_material_from_document_queue()
        self._render_document_queue()
        self._update_intelligence_estimate()

    def _remove_document_queue_item(self, current):
        self._document_import_queue = remove_import_item(
            self._document_import_queue,
            current,
        )
        self._invalidate_generation_for_document_queue_change()
        self._sync_material_from_document_queue()
        self._render_document_queue()
        self._update_intelligence_estimate()

    def _show_document_capabilities(self):
        availability = probe_optional_backend_availability(
            pandoc_executable=self._pandoc_executable,
        )
        dialog = DocumentCapabilitiesDialog(
            default_document_capabilities(),
            language=self.language,
            backend_availability=availability,
            enabled_backend_ids=self._enabled_document_backend_ids,
            pandoc_executable=self._pandoc_executable,
            parent=self,
        )
        dialog.exec()
        self._enabled_document_backend_ids = dialog.selected_backend_ids()
        self._pandoc_executable = dialog.pandoc_executable()

    def _invalidate_generation_for_document_queue_change(self):
        self.session.mark_document_queue_changed()
        self._intelligent_generation_controller.invalidate()
        self._active_provider_generation_adapter = None
        self._last_intelligence_run = None
        self._knowledge_gap_assessment = None
        self._knowledge_gap_adjustment = None
        self.retry_failed_generation_btn.setVisible(False)
        self._clear_generated_state()

    def _set_source_import_error(self, error_code, *, warning_keys=()):
        key = f"source_import_error_{error_code}"
        try:
            self.t(key)
        except KeyError:
            key = "source_import_error_generic"
        self._source_import_message = (key, {})
        self._source_import_warning_keys = tuple(warning_keys)
        self._render_source_import_feedback()

    def _clear_source_import_feedback(self):
        self._source_import_message = None
        self._source_import_warning_keys = ()
        self._render_source_import_feedback()

    def _render_source_import_feedback(self):
        if self._source_import_message is None:
            self._set_status_role(self.material_import_status_label, "status")
            self.material_import_status_label.clear()
            self.material_import_status_label.setVisible(False)
        else:
            key, values = self._source_import_message
            role = "error" if "source_import_error_" in key else "success"
            self._set_status_role(self.material_import_status_label, role)
            self.material_import_status_label.setText(self.t(key, **values))
            self.material_import_status_label.setVisible(True)
        warnings = [
            present_document_import_issue(
                code,
                language=self.language,
            ).display_text
            for code in self._source_import_warning_keys
        ]
        self._set_status_role(self.material_import_warning_label, "warning")
        self.material_import_warning_label.setText("\n".join(warnings))
        self.material_import_warning_label.setVisible(bool(warnings))

    def _show_example_menu(self):
        menu = QMenu(self)
        for example in all_example_materials():
            title = example.title_zh if self.language == "zh" else example.title_en
            action = menu.addAction(title)
            action.triggered.connect(
                lambda _checked=False, example_id=example.example_id: self._use_example_material(
                    example_id
                )
            )
        menu.exec(self.example_btn.mapToGlobal(self.example_btn.rect().bottomLeft()))

    def _use_example_material(self, example_id="zh_concept"):
        example = get_example_material(example_id)
        self._document_import_controller.invalidate()
        self._pending_document_import_requests.clear()
        self._document_import_queue = create_import_queue()
        self._document_queue_owns_material = False
        self.session.mark_document_queue_changed()
        self._render_document_queue()
        self._update_intelligence_estimate()
        self.session.set_source_type(SourceType.PASTE)
        self.session.update_material(example.material_text)
        self.material_input.blockSignals(True)
        self.material_input.setPlainText(self.session.material_text)
        self.material_input.blockSignals(False)
        mode_index = self.card_mode_combo.findData(example.recommended_mode)
        if mode_index >= 0:
            self.card_mode_combo.setCurrentIndex(mode_index)
        self._clear_source_import_feedback()
        self._set_generation_message()
        self._after_upstream_change()

    def _on_material_changed(self):
        # A failed save must remain editable while the user fixes the source.
        if not self._manual_fields or self._drafts.saved.get("manual") == self._manual_key():
            self._manual_fields = {}
        material_text = self.material_input.toPlainText()
        if not self._applying_source_import:
            if self._document_import_queue.safe_rows:
                self._document_import_controller.invalidate()
                self._pending_document_import_requests.clear()
                self._document_import_queue = create_import_queue()
                self._document_queue_owns_material = False
                self.session.mark_document_queue_changed()
                self._render_document_queue()
                self._update_intelligence_estimate()
            self.session.set_source_type(SourceType.PASTE)
        self.session.update_material(material_text)
        if not self._applying_source_import:
            self._clear_source_import_feedback()
        self._set_generation_message()
        self._after_upstream_change()

    def _open_generation_settings(self):
        return self.generation_settings_dialog.open()

    def _toggle_plan_details(self, expanded):
        self.plan_detail_container.setVisible(expanded)
        self.plan_detail_btn.setText(
            self.t("plan_details_collapse")
            if expanded
            else self.t("plan_details")
        )

    def _current_intelligence_level(self):
        return IntelligenceLevel(
            self.intelligence_level_combo.currentData() or "standard"
        )

    def _on_intelligence_level_changed(self, *unused):
        if self._applying_preferences:
            return
        self.session.set_intelligence_level(
            self._current_intelligence_level()
        )
        self._set_generation_message()
        self._after_upstream_change(render_material_count=False)
        self._update_intelligence_estimate()
        self._notify_preferences_changed()

    def _document_generation_settings(self):
        return self._request_for_goal().limit(self._current_generation_settings())

    def _update_intelligence_estimate(self, *, settings=None):
        level = self._current_intelligence_level()
        has_documents = bool(
            self._document_import_queue.successful_results
        )
        self.intelligence_level_combo.setEnabled(has_documents)
        self.plan_detail_btn.setEnabled(has_documents)
        self._update_optional_guidance_availability()
        estimates = tuple(
            next(
                (
                    estimate
                    for estimate in result.estimates
                    if estimate.level is level
                ),
                None,
            )
            for result in self._document_import_queue.successful_results
        )
        estimates = tuple(item for item in estimates if item is not None)
        if not estimates:
            self._current_intelligence_estimate_view = None
            message_key = (
                "paste_generation_behavior"
                if self.session.material_text.strip()
                and not self._document_import_queue.safe_rows
                else "intelligence_estimate_pending"
            )
            self.intelligence_estimate_label.setText(
                self.t(message_key)
            )
            self.plan_detail_label.setText(
                self.t(message_key)
                if message_key == "paste_generation_behavior"
                else ""
            )
            self.learning_intent_selector.set_recommendation(None)
            return
        settings = settings or self._document_generation_settings()
        view = present_batch_intelligence_estimate(
            estimates,
            language=self.language,
            card_limit=card_limit_for_settings(settings),
        )
        self._current_intelligence_estimate_view = view
        self.intelligence_estimate_label.setText(
            f"{view.level_label} · {view.call_range} · {view.detail}"
        )
        self.plan_detail_label.setText(view.confirmation_text)
        first = self._document_import_queue.successful_results[0]
        try:
            recommendation = recommend_learning_intent(
                first.document,
                first.analysis,
                depth=ContentDepth(
                    self.content_depth_combo.currentData() or "standard"
                ),
            )
        except (TypeError, ValueError):
            recommendation = None
        self.learning_intent_selector.set_recommendation(recommendation)
        self._update_learning_plan_preview(settings)

    def _confirm_intelligence_generation(self, estimate_view):
        level = self._current_intelligence_level()
        if level is IntelligenceLevel.FAST:
            return True
        level_label = self.t(
            "intelligence_standard"
            if level is IntelligenceLevel.STANDARD
            else "intelligence_deep"
        )
        estimate = (
            (
                f"{estimate_view.call_range} · {estimate_view.detail}\n"
                f"{estimate_view.confirmation_text}"
            )
            if estimate_view is not None
            else self.t("intelligence_estimate_pending")
        )
        buttons = getattr(QMessageBox, "StandardButton", QMessageBox)
        choice = QMessageBox.question(
            self,
            self.t("intelligence_confirmation_title"),
            self.t(
                "intelligence_confirmation_body",
                level=level_label,
                estimate=estimate,
            ),
            buttons.Yes | buttons.No,
            buttons.No,
        )
        return choice == buttons.Yes

    def _update_optional_guidance_availability(self):
        if not hasattr(self, "knowledge_gap_btn"):
            return
        has_documents = bool(self._document_import_queue.successful_results)
        self.knowledge_gap_btn.setEnabled(has_documents)
        if not has_documents and self.knowledge_gap_btn.isChecked():
            self.knowledge_gap_btn.blockSignals(True)
            self.knowledge_gap_btn.setChecked(False)
            self.knowledge_gap_btn.blockSignals(False)
        if not has_documents:
            self._knowledge_gap_assessment = None
            self._knowledge_gap_adjustment = None
        self.knowledge_gap_help_label.setText(
            "" if has_documents else self.t("knowledge_gap_paste_disabled")
        )
        has_valid_target_deck = (
            hasattr(self, "deck_combo")
            and self._collection is not None
            and self._selected_deck() is not None
        )
        self.deck_style_btn.setEnabled(has_valid_target_deck)

    def _on_knowledge_gap_toggled(self, _checked):
        if self._applying_preferences:
            return
        self._knowledge_gap_assessment = None
        self._knowledge_gap_adjustment = None
        self.session.invalidate_document_intelligence_artifacts(
            "knowledge_gap_changed"
        )
        self._after_upstream_change(render_material_count=False)
        self._update_learning_plan_preview()

    def _on_deck_style_toggled(self, enabled):
        if self._applying_preferences:
            return
        if not enabled:
            self._deck_style_profile = DeckStyleProfile()
            self.session.invalidate_document_intelligence_artifacts(
                "deck_style_changed"
            )
            self._render_deck_style_summary()
            self._after_upstream_change(render_material_count=False)
            return
        deck = self._selected_deck()
        if deck is None or self._deck_style_sampler is None:
            self._reset_deck_style("deck_style_unavailable")
            return
        try:
            query = build_deck_style_query(
                enabled=True,
                selected_deck_id=deck.id,
                selected_deck_label=deck.name,
                enable_real_sampling=True,
            )
            result = self._deck_style_sampler.sample(query)
        except (TypeError, ValueError):
            self._reset_deck_style("deck_style_sample_failed")
            return
        if not result.success:
            code = (
                "deck_style_unavailable"
                if result.message_code == "deck_style_sample_unavailable"
                else "deck_style_sample_failed"
            )
            self._reset_deck_style(code)
            return
        self._deck_style_profile = result.profile
        self.session.invalidate_document_intelligence_artifacts(
            "deck_style_changed"
        )
        self._render_deck_style_summary()
        self._after_upstream_change(render_material_count=False)
        self._update_learning_plan_preview()

    def _reset_deck_style(self, error_code=None):
        self._deck_style_profile = DeckStyleProfile()
        if hasattr(self, "deck_style_btn"):
            self.deck_style_btn.blockSignals(True)
            self.deck_style_btn.setChecked(False)
            self.deck_style_btn.blockSignals(False)
        self._render_deck_style_summary(error_code)

    def _render_deck_style_summary(self, error_code=None):
        if not hasattr(self, "deck_style_summary_label"):
            return
        if error_code is not None:
            error = get_user_error(error_code, self.language)
            self.deck_style_summary_label.setText(
                f"{error.message} {error.suggested_action}"
            )
            return
        self.deck_style_summary_label.setText(
            self.t(
                "deck_style_ready"
                if self._deck_style_profile.enabled
                else "deck_style_off"
            )
        )

    def _update_learning_plan_preview(self, settings=None):
        results = self._document_import_queue.successful_results
        if not results:
            return
        try:
            if settings is None:
                settings = (self._document_generation_settings() if vars(self).get("budget_combo") is not None
                            else self._current_generation_settings())
            intent = learning_intent_from_settings(settings)
            plan = build_imported_knowledge_plan(
                results,
                learning_intent=intent,
            )
            level = self._current_intelligence_level()
            estimates = tuple(
                next(
                    estimate for estimate in result.estimates
                    if estimate.level is level
                )
                for result in results
            )
            call_min, call_max = complete_batch_call_bounds(estimates)
            estimate = SimpleNamespace(
                estimated_card_min=sum(
                    item.estimated_card_min for item in estimates
                ),
                estimated_card_max=sum(
                    item.estimated_card_max for item in estimates
                ),
                estimated_call_min=call_min,
                estimated_call_max=call_max,
            )
            gap_adjustment = self._knowledge_gap_adjustment
            if (
                gap_adjustment is not None
                and gap_adjustment.original_plan != plan
            ):
                self._knowledge_gap_assessment = None
                self._knowledge_gap_adjustment = None
                gap_adjustment = None
            view = present_learning_plan(
                plan,
                estimate,
                language=self.language,
                deck_style_profile=self._deck_style_profile,
                gap_adjustment=gap_adjustment,
            )
        except (StopIteration, TypeError, ValueError):
            return
        summary = self.t(
            "learning_plan_summary",
            goal=view.goal_label,
            depth=view.depth_label,
            essential=view.essential_count,
            important=view.important_count,
            cards=view.candidate_range,
            calls=view.call_range,
            style=view.deck_style_summary,
            gap=view.gap_summary,
        )
        confirmation = (
            self._current_intelligence_estimate_view.confirmation_text
            if self._current_intelligence_estimate_view is not None
            else ""
        )
        self.plan_detail_label.setText(
            f"{summary}\n{confirmation}" if confirmation else summary
        )

    def _current_generation_settings(self):
        count_settings = GenerationSettings(
            card_count=self.card_count_combo.currentData(),
        )
        return GenerationSettings(
            card_mode=self.card_mode_combo.currentData(),
            card_count=self.card_count_combo.currentData(),
            answer_length=self.answer_length_combo.currentData(),
            language=self.output_language_combo.currentData(),
            learning_goal=self.learning_intent_selector.selected_goal().value,
            content_depth=self.content_depth_combo.currentData(),
            preferred_card_min=count_settings.preferred_card_min,
            preferred_card_max=count_settings.preferred_card_max,
            card_hard_max=count_settings.card_hard_max,
        )

    def _update_card_mode_description(self):
        mode_id = self.card_mode_combo.currentData() or "concept"
        profile = get_card_mode_profile(mode_id)
        self.card_mode_description_label.setText(
            profile.description_zh
            if self.language == "zh"
            else profile.description_en
        )

    def _on_generation_settings_changed(self, *unused):
        if self._applying_preferences:
            return
        self._knowledge_gap_assessment = None
        self._knowledge_gap_adjustment = None
        self._update_card_mode_description()
        self.session.set_generation_settings(
            self._current_generation_settings()
        )
        self.session.invalidate_document_intelligence_artifacts(
            "generation_settings_changed"
        )
        self._set_generation_message()
        self._after_upstream_change(render_material_count=False)
        self._update_intelligence_estimate()
        self._notify_preferences_changed()

    def _ai_settings_are_ready(self):
        return bool(
            self.session.material_text.strip()
            and self._ai_runtime_settings is not None
        )

    def _document_imports_pending(self):
        return bool(
            self._document_import_queue.imports_pending
            or self._pending_document_import_requests
            or self._document_import_controller.running
        )

    def _generate_or_setup(self):
        if self._ai_runtime_settings is None:
            self.window()._open_ai_settings()
            return
        self._generate_cards()

    def _generate_cards(self):
        if (
            self._generation_controller.running
            or self._intelligent_generation_controller.running
        ):
            return
        if self._document_imports_pending():
            self._set_generation_message("document_import_in_progress")
            self._refresh_product_state()
            return
        if not self._ai_settings_are_ready():
            self._set_generation_message("generation_requirements")
            return
        request = self._request_for_goal()
        material_text = self.session.material_text
        if len(material_text) > MAX_AI_MATERIAL_CHARS:
            self._set_generation_message("material_too_long")
            self._refresh_product_state()
            return

        generation_settings = self._current_generation_settings()
        generation_settings = request.limit(
            generation_settings, capacity=30 if self._document_queue_owns_material else 10
        )
        if request.preferences.get("budget"):
            request = replace(request, preferences={
                **request.preferences, "budget": generation_settings.card_hard_max,
            })
        settings = replace(self._ai_runtime_settings, learning_request=request)
        deck_style_profile = self._deck_style_profile
        has_document_results = bool(
            self._document_import_queue.successful_results
        )
        prepared_run = None
        if has_document_results:
            self._update_intelligence_estimate(settings=generation_settings)
            prepared_run = self._prepare_intelligent_generation_run(
                generation_settings,
                deck_style_profile=deck_style_profile,
            )
            if prepared_run is None:
                self._refresh_product_state()
                return
        if has_document_results and not self._confirm_intelligence_generation(
            self._current_intelligence_estimate_view
        ):
            return
        self.session.set_generation_settings(generation_settings)
        self._learning_request = request
        self._last_intelligence_run = None
        self.retry_failed_generation_btn.setVisible(False)
        self.share_preferences.setChecked(False)
        self.session.begin_ai_candidate_generation()
        self._clear_generated_state()
        self._render_cards()
        self.generate_btn.setText(self.t("generation_running"))
        self.generate_btn.setEnabled(False)
        self._set_generation_message("generation_running")
        self.generation_progress_label.setText(
            self.t(
                "document_run_in_progress"
                if has_document_results
                else "generation_running"
            )
        )
        self.generation_progress_label.setVisible(True)
        confirmation_key = (
            endpoint_confirmation_key(settings.base_url)
            if self._endpoint_confirmations.is_confirmed(settings.base_url)
            else None
        )
        if has_document_results:
            self._start_intelligent_generation(
                settings,
                generation_settings,
                confirmation_key,
                run_snapshot=prepared_run,
                deck_style_profile=deck_style_profile,
            )
            self._refresh_product_state()
            return
        panel_reference = weakref.ref(self)

        def handle_completion(completion):
            panel = panel_reference()
            if panel is None or panel._disposed:
                return
            panel._handle_generation_completion(completion)

        self._generation_controller.submit(
            material_text=material_text,
            runtime_settings=settings,
            generation_settings=generation_settings,
            deck_style_profile=deck_style_profile,
            endpoint_confirmation_key=confirmation_key,
            on_complete=handle_completion,
        )
        self._refresh_product_state()

    def _start_intelligent_generation(
        self,
        settings,
        generation_settings,
        confirmation_key,
        *,
        run_snapshot=None,
        deck_style_profile=DeckStyleProfile(),
    ):
        run = run_snapshot
        if run is None:
            try:
                run = build_imported_generation_run(
                    self._document_import_queue.successful_results,
                    generation_settings=generation_settings,
                    level=self._current_intelligence_level(),
                    request_id=self._next_intelligence_request_id + 1,
                    learning_intent=learning_intent_from_settings(generation_settings),
                    deck_style_profile=deck_style_profile,
                )
            except (TypeError, ValueError):
                self._set_generation_message("document_batch_too_complex")
                return
        self._next_intelligence_request_id = run.request_id
        adapter = BoundedProviderGenerationAdapter(
            runtime_settings=settings,
            generation_settings=generation_settings,
            endpoint_confirmation_key=confirmation_key,
            deck_style_profile=deck_style_profile,
        )
        self._active_provider_generation_adapter = adapter
        panel_reference = weakref.ref(self)

        def handle_completion(completion):
            panel = panel_reference()
            if panel is None or panel._disposed:
                return
            panel._handle_intelligent_generation_completion(completion)

        def handle_progress(progress):
            panel = panel_reference()
            if panel is None or panel._disposed:
                return
            panel._handle_intelligent_generation_progress(progress)

        self._intelligent_generation_controller.submit(
            run_snapshot=run,
            generator_callback=adapter,
            planner_callback=adapter.planner_callback,
            critic_callback=adapter.critic_callback,
            repair_callback=adapter.repair_callback,
            supplement_callback=adapter.supplement_callback,
            on_progress=handle_progress,
            on_complete=handle_completion,
        )

    def _prepare_intelligent_generation_run(
        self,
        generation_settings,
        *,
        deck_style_profile,
    ):
        try:
            learning_intent = learning_intent_from_settings(
                generation_settings
            )
            original_plan = build_imported_knowledge_plan(
                self._document_import_queue.successful_results,
                learning_intent=learning_intent,
            )
        except (TypeError, ValueError):
            self._set_generation_message("document_batch_too_complex")
            return None

        assessment = None
        adjusted_plan = original_plan
        self._knowledge_gap_assessment = None
        self._knowledge_gap_adjustment = None
        if self.knowledge_gap_btn.isChecked():
            try:
                questions = build_diagnostic_questions(
                    original_plan,
                    max_questions=5,
                )
                if not 1 <= len(questions) <= 5:
                    raise ValueError("knowledge_gap_unavailable")
                gap_result_holder = KnowledgeGapResultHolder()
                dialog = KnowledgeGapDialog(
                    questions,
                    language=self.language,
                    parent=self,
                    outcome_holder=gap_result_holder,
                )
                dialog.exec()
                gap_outcome = gap_result_holder.outcome
                assessment = KnowledgeGapAssessment.for_plan(
                    original_plan,
                    gap_outcome.assessment.statuses,
                )
                adjustment = apply_knowledge_gap_assessment(
                    original_plan,
                    assessment,
                    include_mastered=gap_outcome.include_mastered,
                )
                adjusted_plan = adjustment.adjusted_plan
                self._knowledge_gap_assessment = assessment
                self._knowledge_gap_adjustment = adjustment
            except Exception:
                assessment = None
                adjusted_plan = original_plan
                self._knowledge_gap_assessment = None
                self._knowledge_gap_adjustment = None
                issue = get_user_error(
                    "knowledge_gap_unavailable",
                    self.language,
                )
                self.knowledge_gap_help_label.setText(
                    f"{issue.message} {issue.suggested_action}"
                )

        self._update_learning_plan_preview()

        try:
            return build_imported_generation_run(
                self._document_import_queue.successful_results,
                generation_settings=generation_settings,
                level=self._current_intelligence_level(),
                request_id=self._next_intelligence_request_id + 1,
                learning_intent=learning_intent,
                plan_override=adjusted_plan,
                deck_style_profile=deck_style_profile,
                gap_assessment=assessment,
            )
        except (TypeError, ValueError):
            self._set_generation_message("document_batch_too_complex")
            return None

    def _handle_intelligent_generation_completion(self, completion, *, retry_of=None):
        if self._disposed or self.session.closed:
            return
        run = completion.run
        if retry_of is not None and (
            self._last_intelligence_run is not retry_of
            or run.request_id != retry_of.request_id
            or run.run_id != retry_of.run_id
            or run.settings_snapshot != retry_of.settings_snapshot
            or run.call_budget.level != retry_of.call_budget.level
            or run.call_budget.reservations[:retry_of.call_budget.call_count] != retry_of.call_budget.reservations
        ):
            return
        self._last_intelligence_run = run
        results = self._document_import_queue.successful_results
        self.session.record_document_intelligence_artifacts(
            parsed_documents=tuple(result.document for result in results),
            analyses=tuple(
                result.analysis
                for result in results
                if result.analysis is not None
            ),
            chunks=tuple(
                chunk
                for result in results
                for chunk in result.chunks
            ),
            estimate=self._current_intelligence_estimate_view,
            run=run,
        )
        drafts = drafts_from_generation_run(run)
        plan_points = getattr(run.plan, "points", ())
        successful_zero_card_run = (
            completion.error_code is None
            and run.stage is GenerationStage.COMPLETED
            and run.status is GenerationRunStatus.COMPLETED
            and not run.cards
            and bool(plan_points)
            and all(
                type(point.desired_card_count) is int
                and point.desired_card_count == 0
                for point in plan_points
            )
        )
        if retry_of is not None:
            previous = drafts_from_generation_run(retry_of)
            if drafts and completion.error_code is None:
                self.session.apply_ai_candidate_card_drafts(drafts, retry_previous=previous)
            self._build_review_context_by_candidate_id(run)
            if completion.error_code is not None or len(drafts) <= len(previous):
                self._set_generation_message("generation_failed")
            else:
                self._set_generation_message("generation_success", count=self.session.candidate_count)
            self._render_cards()
        elif successful_zero_card_run:
            self.session.complete_ai_candidate_generation_without_cards()
            self._review_context_by_candidate_id = {}
            self._set_generation_message("knowledge_gap_no_cards_requested")
            self._render_cards()
        elif completion.error_code is not None or not drafts:
            self.session.record_ai_card_draft_error(
                BeginnerAIGenerationState.PROVIDER_ERROR,
                completion.error_code or "empty_cards",
            )
            self._set_generation_message("generation_failed")
        else:
            self.session.apply_ai_candidate_card_drafts(drafts)
            self._build_review_context_by_candidate_id(run)
            self._set_generation_message(
                "generation_success",
                count=len(self.session.candidate_card_previews),
            )
            self._render_cards()
        self.generation_progress_label.setText(
            stage_label(run.stage, language=self.language)
        )
        self.generation_progress_label.setVisible(True)
        retry_available = failed_generation_retry_is_available(run)
        self.retry_failed_generation_btn.setVisible(retry_available)
        self.retry_failed_generation_btn.setEnabled(retry_available)
        self._refresh_product_state()

    def _handle_intelligent_generation_progress(self, progress):
        if self._disposed or self.session.closed:
            return
        run = progress.run
        label = stage_label(run.stage, language=self.language)
        if progress.total_groups:
            detail = self.t(
                "generation_group_progress",
                completed=progress.completed_groups,
                total=progress.total_groups,
            )
            label = f"{label} · {detail}"
        elif run.stage in {
            GenerationStage.REVIEWING,
            GenerationStage.REPAIRING,
            GenerationStage.CHECKING_COVERAGE,
            GenerationStage.DEDUPLICATING,
        }:
            detail = present_generation_progress(
                run,
                language=self.language,
            ).progress_text
            label = f"{label} · {detail}"
        self.generation_progress_label.setText(label)
        self.generation_progress_label.setVisible(True)

    def _retry_failed_generation_chunks(self):
        run = self._last_intelligence_run
        adapter = self._active_provider_generation_adapter
        if (
            run is None
            or adapter is None
            or run.request_id != self._next_intelligence_request_id
            or run.settings_snapshot.get("generation_settings") != adapter.generation_settings.to_safe_dict()
            or self._intelligent_generation_controller.running
            or not failed_generation_retry_is_available(run)
        ):
            self.retry_failed_generation_btn.setVisible(False)
            self.retry_failed_generation_btn.setEnabled(False)
            return
        if not self._confirm_failed_generation_retry(run):
            return
        if self._disposed or self._last_intelligence_run is not run:
            return
        # Keep the original goal, structured settings, endpoint and budget.
        # Only a fresh opt-in may add the current profile's personal notes.
        request = adapter.runtime_settings.learning_request
        if request is not None:
            share = self.share_preferences.isChecked()
            prefs = task_options(request.preferences)
            if share:
                current = self._request_for_goal().preferences
                prefs.update({k: current[k] for k in FREE_TEXT if k in current})
            request = replace(request, preferences=prefs, share_text=share)
            adapter = replace(adapter, runtime_settings=replace(
                adapter.runtime_settings, learning_request=request
            ))
        self.retry_failed_generation_btn.setVisible(False)
        self.generation_progress_label.setText(
            self.t("document_run_in_progress")
        )
        panel_reference = weakref.ref(self)

        def handle_completion(completion):
            panel = panel_reference()
            if panel is None or panel._disposed:
                return
            panel._handle_intelligent_generation_completion(completion, retry_of=run)

        def handle_progress(progress):
            panel = panel_reference()
            if panel is None or panel._disposed:
                return
            panel._handle_intelligent_generation_progress(progress)

        submitted = self._intelligent_generation_controller.retry_failed(
            run_snapshot=run,
            retry_generator_callback=adapter,
            on_progress=handle_progress,
            on_complete=handle_completion,
        )
        if submitted is None:
            self.retry_failed_generation_btn.setVisible(False)
            self.retry_failed_generation_btn.setEnabled(False)
        else:
            self.share_preferences.setChecked(False)
        self._refresh_product_state()

    def _confirm_failed_generation_retry(self, run):
        remaining_cards = max(
            0,
            run.settings_snapshot["generation_settings"]["card_hard_max"] - len(run.cards),
        )
        calls = min(
            len(run.failed_chunk_ids),
            run.call_budget.remaining_calls,
        )
        if self.share_preferences.isChecked():
            notice = "本次会附上当前个人偏好文字。" if self.language == "zh" else "This retry includes your current personal notes."
        else:
            notice = "本次不会附上个人偏好文字。" if self.language == "zh" else "This retry excludes personal notes."
        buttons = getattr(QMessageBox, "StandardButton", QMessageBox)
        choice = QMessageBox.question(
            self,
            self.t("retry_generation_confirmation_title"),
            self.t(
                "retry_generation_confirmation_body",
                calls=calls,
                cards=remaining_cards,
            ) + "\n" + notice,
            buttons.Yes | buttons.No,
            buttons.No,
        )
        return choice == buttons.Yes

    def _handle_generation_completion(self, completion):
        if self._disposed or self.session.closed:
            return
        result = completion.result
        if result is None:
            self.session.record_ai_card_draft_error(
                BeginnerAIGenerationState.PROVIDER_ERROR,
                completion.error_code or "background_task_failed",
            )
            self._set_generation_message("generation_failed")
            self.generation_progress_label.setText(
                stage_label(GenerationStage.FAILED, language=self.language)
            )
            self._refresh_product_state()
            return
        if not result.success:
            self.session.record_ai_card_draft_error(
                result.state,
                result.error_code.value,
            )
            self._set_generation_message(generation_error_message_key(result))
            self.generation_progress_label.setText(
                stage_label(GenerationStage.FAILED, language=self.language)
            )
            self._refresh_product_state()
            return

        self.session.apply_ai_candidate_card_drafts(result.drafts)
        self._review_context_by_candidate_id = {}
        self._review_coverage_report = None
        self.generation_progress_label.setText(
            stage_label(GenerationStage.COMPLETED, language=self.language)
        )
        self._set_generation_message(
            "generation_success",
            count=len(self.session.candidate_card_previews),
        )
        self._render_cards()
        self._refresh_product_state()

    def _render_cards(self):
        self._clear_layout(self.cards_layout)
        self.card_button_groups = {}
        self._card_widgets_by_candidate_id = {}
        cards = self.session.candidate_card_previews
        if not cards:
            self.review_required_label.setVisible(False)
            self.review_shortcuts_label.setVisible(False)
            self.review_coverage_label.setVisible(False)
            self.review_stats_label.setVisible(False)
            self.quality_summary_label.setVisible(False)
            self.discard_blocking_btn.setVisible(False)
            self.keep_clean_btn.setVisible(False)
            self.cards_empty_widget.setVisible(True)
            self.cards_scroll.setVisible(False)
            return
        self.cards_empty_widget.setVisible(False)
        self.cards_scroll.setVisible(True)
        self._refresh_goal_hint()
        self.review_required_label.setVisible(True)
        self.review_shortcuts_label.setVisible(True)
        qualities = tuple(
            self.session.quality_for_candidate(card.id) for card in cards
        )
        blocking = sum(item.status == "blocked" for item in qualities)
        warnings = sum(item.status == "review" for item in qualities)
        good = len(qualities) - blocking - warnings
        workbench = self.review_use_cases.snapshot()
        stats = workbench.stats
        self.review_stats_label.setText(
            self.t(
                "review_stats",
                total=stats.total_count,
                pending=stats.pending_count,
                kept=stats.kept_count,
                discarded=stats.discarded_count,
                warnings=stats.warning_count,
                blocking=stats.blocking_count,
            )
        )
        self.review_stats_label.setVisible(True)
        self._set_status_role(
            self.quality_summary_label,
            "error" if blocking else "warning" if warnings else "success",
        )
        self.quality_summary_label.setText(
            self.t(
                "quality_summary",
                good=good,
                warnings=warnings,
                blocking=blocking,
            )
        )
        self.quality_summary_label.setVisible(True)
        self.discard_blocking_btn.setVisible(bool(blocking))
        self.keep_clean_btn.setVisible(bool(good))
        candidate_number_by_id = {
            card.id: index for index, card in enumerate(cards, start=1)
        }

        for index, card in enumerate(cards, start=1):
            quality = self.session.quality_for_candidate(card.id)
            card_group = QGroupBox(self.t("card_number", number=index))
            card_group.setProperty("cardItem", True)
            card_layout = QVBoxLayout(card_group)
            front = QLabel(f"{self.t('front')}:\n{card.front_preview}")
            back = QLabel(f"{self.t('back')}:\n{card.back_preview}")
            front.setWordWrap(True)
            back.setWordWrap(True)
            card_layout.addWidget(front)
            card_layout.addWidget(back)
            if self._card_images.get(card.id):
                card_layout.addWidget(QLabel("已附图 · 编辑可更换" if self.language == "zh" else "Image attached · edit to change"))

            review_context = self._review_context_by_candidate_id.get(card.id)
            if review_context is not None:
                priority_label = QLabel(review_context["priority"])
                priority_label.setProperty("role", "status")
                card_layout.addWidget(priority_label)
                if review_context.get("gap_status") in {
                    KnowledgeStatus.UNCERTAIN.value,
                    KnowledgeStatus.NEEDS_REVIEW.value,
                }:
                    gap_hint = QLabel(self.t("knowledge_gap_uncertain_hint"))
                    gap_hint.setProperty("role", "warning")
                    gap_hint.setWordWrap(True)
                    card_layout.addWidget(gap_hint)

            quality_label = QLabel(
                self.t(f"quality_status_{quality.status}")
            )
            self._set_status_role(
                quality_label,
                {
                    "ready": "success",
                    "review": "warning",
                    "blocked": "error",
                }[quality.status],
            )
            quality_label.setWordWrap(True)
            card_layout.addWidget(quality_label)
            if quality.issues:
                warning_lines = []
                for issue in quality.issues[:3]:
                    evidence = ""
                    if issue.related_candidate_id is not None:
                        paired_number = candidate_number_by_id.get(
                            issue.related_candidate_id,
                            "?",
                        )
                        evidence = " " + self.t(
                            f"quality_duplicate_reason_{issue.evidence_code}",
                            number=paired_number,
                        )
                    warning_lines.append(
                        f"• {issue.user_message(self.language)}{evidence} — "
                        f"{issue.suggestion(self.language)}"
                    )
                quality_detail = QLabel("\n".join(warning_lines))
                quality_detail.setProperty("role", "secondary")
                quality_detail.setWordWrap(True)
                card_layout.addWidget(quality_detail)

            source_view = present_source_location(
                card.source_span or card.source_location,
                card.source_excerpt,
                language=self.language,
            )
            source_btn = QPushButton(source_view.chip)
            source_btn.setObjectName("SourceChip")
            source_btn.setProperty("role", "subtle")
            source_btn.setCheckable(True)
            source_btn.setFlat(True)
            source_btn.setToolTip(source_view.action_label)
            source_label = QLabel(source_view.snippet)
            source_label.setWordWrap(True)
            source_label.setVisible(False)
            source_btn.toggled.connect(source_label.setVisible)
            card_layout.addWidget(source_btn)
            card_layout.addWidget(source_label)

            actions = QHBoxLayout()
            group = QButtonGroup(card_group)
            keep_btn = QRadioButton(self.t("keep"))
            discard_btn = QRadioButton(self.t("discard"))
            edit_btn = QPushButton(self.t("edit"))
            edit_btn.setProperty("role", "secondary")
            copy_btn = QPushButton(self.t("copy"))
            copy_btn.setProperty("role", "secondary")
            restore_btn = QPushButton(self.t("restore"))
            restore_btn.setProperty("role", "secondary")
            review_card = workbench.card(card.id)
            restore_btn.setEnabled(
                (review_card.front, review_card.back, review_card.source)
                != (
                    review_card.original_front,
                    review_card.original_back,
                    review_card.original_source,
                )
            )
            current = self.session.candidate_review_decisions.get(card.id)
            keep_btn.setChecked(current is BeginnerReviewDecision.LOOKS_GOOD)
            keep_btn.setEnabled(not quality.is_blocking)
            discard_btn.setChecked(
                current is BeginnerReviewDecision.SKIP_FOR_NOW
            )
            keep_btn.toggled.connect(
                lambda checked, card_id=card.id: self._set_card_decision(
                    card_id,
                    "keep",
                    checked,
                )
            )
            discard_btn.toggled.connect(
                lambda checked, card_id=card.id: self._set_card_decision(
                    card_id,
                    "discard",
                    checked,
                )
            )
            edit_btn.clicked.connect(
                lambda _checked=False, card_id=card.id: self._edit_card(card_id)
            )
            copy_btn.clicked.connect(
                lambda _checked=False, card_id=card.id: self._copy_card(card_id)
            )
            restore_btn.clicked.connect(
                lambda _checked=False, card_id=card.id: self._restore_card(card_id)
            )
            group.addButton(keep_btn)
            group.addButton(discard_btn)
            decisions = QHBoxLayout()
            decisions.addWidget(keep_btn)
            decisions.addWidget(discard_btn)
            decisions.addStretch()
            card_layout.addLayout(decisions)
            actions.addWidget(edit_btn)
            actions.addWidget(copy_btn)
            actions.addWidget(restore_btn)
            actions.addStretch()
            card_layout.addLayout(actions)
            self.card_button_groups[card.id] = group
            self._card_widgets_by_candidate_id[card.id] = card_group
            self.cards_layout.addWidget(card_group)
        self.cards_layout.addStretch()
        if self._current_review_candidate_id not in {
            card.id for card in cards
        }:
            self._current_review_candidate_id = cards[0].id
        self._select_review_candidate(self._current_review_candidate_id)
        self._update_review_coverage()

    def _build_review_context_by_candidate_id(self, run):
        plan = run.plan
        if plan is None:
            self._review_context_by_candidate_id = {}
            return
        point_by_id = {point.point_id: point for point in plan.points}
        gap_statuses = dict(
            run.settings_snapshot.get("gap_status_by_point_id", {})
        )
        contexts = {}
        for card in self.session.candidate_card_previews:
            point = point_by_id.get(card.knowledge_point_id)
            if point is None:
                continue
            contexts[card.id] = {
                "priority": self.t(f"priority_{point.priority.value}"),
                "point_id": point.point_id,
                "section_id": point.section_id,
                "gap_status": gap_statuses.get(point.point_id),
            }
        self._review_context_by_candidate_id = contexts

    def _update_review_coverage(self):
        run = self._last_intelligence_run
        contexts = self._review_context_by_candidate_id
        if run is None or run.plan is None or not contexts:
            self._review_coverage_report = None
            self.review_coverage_label.setVisible(False)
            return
        cards = tuple(
            {
                "candidate_id": card.id,
                "point_id": contexts[card.id]["point_id"],
                "section_id": contexts[card.id]["section_id"],
            }
            for card in self.session.candidate_card_previews
            if card.id in contexts
        )
        decisions = {
            candidate_id: (
                "keep"
                if decision is BeginnerReviewDecision.LOOKS_GOOD
                else "discard"
                if decision is BeginnerReviewDecision.SKIP_FOR_NOW
                else None
            )
            for candidate_id, decision in (
                self.session.candidate_review_decisions.items()
            )
            if candidate_id in contexts
        }
        blocked = tuple(
            card.id
            for card in self.session.candidate_card_previews
            if card.id in contexts
            and self.session.quality_for_candidate(card.id).is_blocking
        )
        try:
            coverage_points = (
                *run.plan.points,
                *run.plan.omitted_essential_points,
            )
            report = assess_generation_coverage(
                coverage_points,
                cards,
                section_ids=tuple(
                    dict.fromkeys(point.section_id for point in coverage_points)
                ),
                max_cards=run.plan.learning_intent.card_count.hard_max,
                review_decisions=decisions,
                blocked_candidate_ids=blocked,
            )
        except (TypeError, ValueError):
            self._review_coverage_report = None
            self.review_coverage_label.setVisible(False)
            return
        self._review_coverage_report = report
        kept = sum(
            result.status in {
                CoverageStatus.COVERED,
                CoverageStatus.PARTIALLY_COVERED,
            }
            for result in report.point_results
        )
        uncovered_essential = tuple(
            result
            for result in report.point_results
            if result.priority is KnowledgePointPriority.ESSENTIAL
            and result.status in {
                CoverageStatus.MISSING,
                CoverageStatus.DISCARDED,
                CoverageStatus.BLOCKED,
            }
        )
        single_discarded = (
            len(cards) == 1
            and decisions.get(cards[0]["candidate_id"]) == "discard"
        )
        uncovered_count = max(
            len(uncovered_essential),
            1 if single_discarded else 0,
        )
        summary = self.t(
            "review_coverage_summary",
            kept=kept,
            uncovered=uncovered_count,
        )
        if uncovered_essential or single_discarded:
            summary += "\n" + self.t("review_coverage_uncovered")
        self._set_status_role(
            self.review_coverage_label,
            "warning" if uncovered_essential or single_discarded else "status",
        )
        self.review_coverage_label.setText(summary)
        self.review_coverage_label.setVisible(True)

    def _current_review_candidate(self):
        candidate_id = self._current_review_candidate_id
        return next(
            (
                card for card in self.session.candidate_card_previews
                if card.id == candidate_id
            ),
            None,
        )

    def _review_shortcuts_enabled(self):
        return bool(
            not self._disposed
            and self.session.candidate_card_previews
            and not self._generation_controller.running
            and not self._intelligent_generation_controller.running
        )

    def _shortcut_set_decision(self, candidate_id, decision):
        if decision == "keep" and self.session.quality_for_candidate(
            candidate_id
        ).is_blocking:
            return
        self._set_card_decision(candidate_id, decision, True)
        self._render_cards()

    def _select_review_candidate(self, candidate_id):
        if candidate_id not in self._card_widgets_by_candidate_id:
            return
        self._current_review_candidate_id = candidate_id
        for current_id, widget in self._card_widgets_by_candidate_id.items():
            widget.setProperty("selected", current_id == candidate_id)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        self.cards_scroll.ensureWidgetVisible(
            self._card_widgets_by_candidate_id[candidate_id]
        )

    def _select_previous_review_candidate(self, candidate_id):
        self._move_review_candidate(candidate_id, -1)

    def _select_next_review_candidate(self, candidate_id):
        self._move_review_candidate(candidate_id, 1)

    def _move_review_candidate(self, candidate_id, offset):
        candidate_ids = tuple(
            card.id for card in self.session.candidate_card_previews
            if card.id in self._card_widgets_by_candidate_id
        )
        if not candidate_ids:
            return
        try:
            current_index = candidate_ids.index(candidate_id)
        except ValueError:
            current_index = 0
        target_index = max(
            0,
            min(len(candidate_ids) - 1, current_index + offset),
        )
        self._select_review_candidate(candidate_ids[target_index])

    def _discard_blocking_cards(self):
        discarded = self.review_use_cases.discard_blocking()
        if discarded:
            self._render_cards()
            self._refresh_product_state()

    def _keep_clean_cards(self):
        kept = self.review_use_cases.keep_clean()
        if kept:
            self._render_cards()
            self._refresh_product_state()

    def _copy_card(self, card_id):
        source_context = self._review_context_by_candidate_id.get(card_id)
        copied_id = self.session.copy_candidate(card_id)
        if card_id in self._card_images:
            self._card_images[copied_id] = dict(self._card_images[card_id])
        if source_context is not None:
            self._review_context_by_candidate_id[copied_id] = dict(
                source_context
            )
        self._render_cards()
        self._refresh_product_state()

    def _restore_card(self, card_id):
        self.review_use_cases.restore_content(card_id)
        self._render_cards()
        self._refresh_product_state()

    def _set_card_decision(self, card_id, decision, checked):
        if not checked:
            return
        self._select_review_candidate(card_id)
        self.review_use_cases.set_decision(card_id, decision)
        self._update_review_coverage()
        self._refresh_product_state()

    def _edit_card(self, card_id):
        self._select_review_candidate(card_id)
        card = next(
            item
            for item in self.session.candidate_card_previews
            if item.id == card_id
        )
        dialog = CardEditDialog(
            card.front_preview,
            card.back_preview,
            self.language,
            self,
            image=self._card_images.get(card_id),
        )
        self._review_editing = True
        try:
            if not dialog.exec() or self._disposed:
                return
            front, back = dialog.values()
            self.review_use_cases.replace_content(card_id, front, back)
            self._card_images[card_id] = dialog.image_fields()
            self._render_cards()
            self._update_review_coverage()
            self._refresh_product_state()
        finally:
            dialog.deleteLater()
            self._review_editing = False

    def _review_hint(self):
        request = vars(self).get("_learning_request")
        if request and self.goal_input.text().strip() and self.goal_input.text().strip() != request.goal:
            return (f"本批仍按「{request.goal}」保存。若要更换目标，请先保存现有编辑，再重新生成。"
                    if self.language == "zh" else f"Current goal: {request.goal}. Save edits before generating for another goal.")
        if self.language == "zh":
            return "保存后在「草稿与 Agent」继续审核。原样再开会保留审核编辑，改动后另存一批。待核实的来源默认不选。"
        return "Reopen in Drafts & Agent. Unchanged batches keep review edits. Changes create a new batch. Uncertain sources start unchecked."

    def _refresh_goal_hint(self, *_):
        self.review_required_label.setText(self._review_hint())

    def _read_anki_targets(self):
        self.session.clear_anki_target_selection()
        self.deck_combo.blockSignals(True)
        self.deck_combo.clear()
        try:
            self.deck_options, current = local_decks(self._collection)
            for deck in self.deck_options:
                self.deck_combo.addItem(deck.name, deck.id)
            self.deck_combo.setCurrentIndex(max(0, self.deck_combo.findData(current)))
        except Exception:
            self.deck_combo.clear()
        finally:
            self.deck_combo.blockSignals(False)
        self._set_target_message(None if self.deck_combo.count() else "target_read_failed")
        self._on_deck_changed(self.deck_combo.currentIndex())

    def _on_deck_changed(self, _index):
        self._section_label()
        had_deck_style = self._deck_style_profile.enabled
        self._reset_deck_style()
        deck = self._selected_deck()
        if deck is None:
            self.session.clear_anki_deck_selection()
        else:
            self.session.select_anki_deck(deck.id, deck.name)
        self._update_optional_guidance_availability()
        if had_deck_style:
            self.session.invalidate_document_intelligence_artifacts(
                "deck_style_target_changed"
            )
            self._after_upstream_change(render_material_count=False)

    def _request_for_goal(self):
        goal_input = vars(self).get("goal_input")
        custom = goal_input.text().strip() if goal_input else ""
        goal = custom or f"{self.learning_intent_selector.goal_combo.currentText()} · {self.card_mode_combo.currentText()}"
        method = method_for(self.card_mode_combo.currentData(), goal)
        if not goal_input:
            return LearningRequest(method, goal)
        from .agent_controller import local_preferences
        preferences = dict(local_preferences())
        budget = self.budget_combo.currentData()
        if budget:
            preferences["budget"] = budget
        return LearningRequest(method, goal, preferences, self.share_preferences.isChecked())

    def _preview_payload(self, source, items, original_size, request, model):
        if model.get("kind") == "optional_reverse" and self.reverse_btn.isChecked():
            for item in items:
                item["reverse"] = True
        payload = dict(source=source, goal=request.goal, method=request.method,
                       items=items, deck_id=self._selected_deck().id, model_id=model.get("id"),
                       origin="excerpt" if original_size > 100000 else "workbench",
                       preferences=task_options(request.preferences))
        return dict(payload, task_id=local_task_id(payload))

    def _local_material(self):
        docs = ([r.document for r in self._document_import_queue.successful_results]
                if self._document_queue_owns_material else [])
        return local_source(self.session.material_text, docs)

    def _input_key(self, source):
        model = self.model_combo.currentData() or {}
        return input_key(source, self.goal_input.text().strip(), self.deck_combo.currentData(),
                         model.get("id"), self.reverse_btn.isChecked(), self.budget_combo.currentData(),
                         self.learning_intent_selector.goal_combo.currentData())

    def _manual_key(self):
        return local_task_id(self._manual_fields)

    def _candidate_keys(self, cards, *, submitting=False):
        keys = {}
        for card in cards:
            decision = self.session.candidate_review_decisions.get(card.id)
            if submitting and decision is BeginnerReviewDecision.SKIP_FOR_NOW:
                continue
            keys["card:" + card.id] = candidate_key(
                card.front_preview, card.back_preview, card.source_excerpt,
                decision, self._card_images.get(card.id, {}),
            )
        return keys

    def unsaved_reason(self):
        if getattr(self, "_saving_draft", False):
            return "saving_workbench"
        if (self._document_imports_pending() or self._generation_controller.running
                or self._intelligent_generation_controller.running):
            return "unsaved_workbench"
        source, _ = self._local_material()
        keys = self._candidate_keys(self.session.candidate_card_previews)
        if self._manual_fields:
            keys["manual"] = self._manual_key()
        if self._drafts.unsaved(self._input_key(source), keys):
            return "unsaved_workbench"
        return None

    def _manual_preview(self):
        from .agent_controller import review_local

        zh = self.language == "zh"
        if self._disposed or mw.col is not self._collection or not self._selected_deck():
            self._set_target_message("target_read_failed")
            return
        if self._document_imports_pending():
            self._set_generation_message("document_import_in_progress")
            return
        source, positions = self._local_material()
        model = self.model_combo.currentData() or {}
        cloze = model.get("kind") == "cloze"
        occlusion = model.get("kind") == "occlusion"
        saved = self._manual_fields
        dialog = CardEditDialog(saved.get("front", ""), saved.get("back", ""), self.language,
                                self, manual=True, cloze=cloze, image=saved, occlusion=occlusion,
                                needs_picture=not source.strip())
        try:
            if not dialog.exec() or self._disposed or mw.col is not self._collection:
                return
            front, back = dialog.values()
            image = dialog.image_fields()
        finally:
            dialog.deleteLater()
        self._manual_fields = dict(front=front, back=back, **image)
        card = SimpleNamespace(source_excerpt=source if len(source) <= 360 else "",
                               back_preview=back, source_span=None, source_location=None)
        if source.strip():
            refs = local_references(card, source, positions, self.language)
        else:
            source = ""
            refs = [dict(kind="image", locator="随卡原图" if zh else "Attached image")]
        item = dict(id="c1", front=front, back=back, evidence=refs,
                    selected=all(ref["kind"] != "uncertain" for ref in refs),
                    **image)
        request = self._request_for_goal()
        if occlusion or not source:
            # _request_for_goal already applies the user's goal or their
            # selected intent. A cloze front can contain its own answers.
            request = replace(request, method="visual")
        payload = self._preview_payload(compact_source(source, [item]), [item], len(source), request, model)
        on_saved = self._drafts.on_saved(self._input_key(source), {"manual": self._manual_key()})
        review_local(self, on_saved=on_saved, **payload)

    def _save_preview(self):
        from .agent_controller import review_local

        if not self._selected_deck() or self._disposed or mw.col is not self._collection:
            self._set_target_message("target_read_failed")
            return
        model_combo = vars(self).get("model_combo")
        model = (model_combo.currentData() or {}) if model_combo else {}
        if model.get("kind") in ("cloze", "occlusion"):
            QMessageBox.information(self, "AnkiForge", "生成的问答请选问答模板。填空和图片遮挡请用下方手写入口。"
                                    if self.language == "zh" else "Select Basic for generated questions. Create clozes and masks manually.")
            return
        start = max(0, self.batch_combo.currentIndex()) * 30
        cards = self.session.candidate_card_previews[start:start + 30]
        source, positions = self._local_material()
        text, items = local_batch(self.session, cards, source, positions, self.language,
                                  images=vars(self).get("_card_images"))
        if not items:
            QMessageBox.information(self, "AnkiForge", "本批没有待审核卡片。" if self.language == "zh" else "No cards to review in this batch.")
            return
        request = vars(self).get("_learning_request") or self._request_for_goal()
        payload = self._preview_payload(text, items, len(source), request, model)
        saved = None
        if vars(self).get("_drafts"):
            custom = self.goal_input.text().strip()
            # Generated batches retain their original goal even if the user
            # has already entered a different goal for the next batch.
            inputs = None if custom and custom != request.goal else self._input_key(source)
            saved = self._drafts.on_saved(inputs, self._candidate_keys(cards, submitting=True))
        review_local(self, on_saved=saved, **payload)

    def _after_upstream_change(self, render_material_count=True):
        self._generation_controller.invalidate()
        self._intelligent_generation_controller.invalidate()
        self._last_intelligence_run = None
        self._active_provider_generation_adapter = None
        self._knowledge_gap_assessment = None
        self._knowledge_gap_adjustment = None
        self._review_context_by_candidate_id = {}
        self._review_coverage_report = None
        self._current_review_candidate_id = None
        if hasattr(self, "retry_failed_generation_btn"):
            self.retry_failed_generation_btn.setVisible(False)
        if hasattr(self, "generation_progress_label"):
            self.generation_progress_label.clear()
            self.generation_progress_label.setVisible(False)
        if render_material_count:
            self.material_count_label.setText(
                self.t(
                    "character_count",
                    count=self.session.material_char_count,
                )
            )
        self._clear_generated_state()
        self._render_cards()
        self._refresh_product_state()

    def _clear_generated_state(self):
        self._card_images = {}
        self._review_context_by_candidate_id = {}
        self._review_coverage_report = None
        self._current_review_candidate_id = None

    def _sync_workbench_state(self):
        active_request_id = (
            self._intelligent_generation_controller.current_request_id
            or self._generation_controller.current_request_id
        )
        return self.workbench_store.synchronize(
            self.session,
            active_request_id=active_request_id,
        )

    def _refresh_product_state(self):
        self._sync_workbench_state()
        count = self.session.material_char_count
        self.material_count_label.setText(
            self.t("character_count", count=count) if self.language == "zh" else f"{count} chars"
        )
        if (
            self._generation_controller.running
            or self._intelligent_generation_controller.running
        ):
            self.generate_btn.setText(self.t("generation_running"))
            self.generate_btn.setEnabled(False)
            self.generate_btn.setToolTip("")
        else:
            self.generate_btn.setText(
                self.t("regenerate_cards")
                if self.session.candidate_card_previews
                else self.t("generate_cards")
            )
            imports_pending = self._document_imports_pending()
            generation_ready = (
                self._ai_settings_are_ready()
                and not self._document_imports_pending()
            )
            setup = self._ai_runtime_settings is None and not imports_pending
            self.generate_btn.setEnabled(generation_ready or setup)
            generation_tooltip = (
                ""
                if generation_ready
                else (
                    self.t("document_import_in_progress")
                    if imports_pending
                    else self.t("generation_requirements")
                )
            )
            self.generate_btn.setToolTip(generation_tooltip)
            if setup:
                self.generate_btn.setText("设置内置生成…" if self.language == "zh" else "Set up built-in AI…")
                self.generate_btn.setToolTip("打开设置，不发送材料。" if self.language == "zh"
                                               else "Open settings without sending material.")
        count = len(self.session.candidate_card_previews)
        index = self.batch_combo.currentIndex()
        self.batch_combo.clear()
        for start in range(0, count, 30):
            self.batch_combo.addItem(f"{start + 1}–{min(start + 30, count)} / {count}")
        self.batch_combo.setVisible(count > 30)
        self.batch_combo.setCurrentIndex(min(max(index, 0), self.batch_combo.count() - 1))
        self.write_btn.setText("保存草稿并预览" if self.language == "zh" else "Save draft and preview")
        self.write_btn.setVisible(bool(count))
        self.write_btn.setEnabled(bool(count) and self._selected_deck() is not None)
        for button, primary in ((self.generate_btn, not count and self._ai_runtime_settings is not None),
                                (self.manual_btn, not count and self._ai_runtime_settings is None)):
            role = "primary" if primary else "secondary"
            if button.property("role") != role:
                button.setProperty("role", role)
                button.style().unpolish(button)
                button.style().polish(button)

    def _selected_deck(self):
        if not getattr(self, "deck_options", ()):
            return None
        selected_id = self.deck_combo.currentData()
        return next(
            (
                deck
                for deck in self.deck_options
                if deck.id == selected_id
            ),
            None,
        )

    def discard_session(self):
        self._disposed = True
        for editor in self.findChildren(CardEditDialog):
            if editor.isVisible():
                editor.done(0)
        self._drafts = None
        self._manual_fields = {}
        self._card_images = {}
        self._learning_request = None
        self._review_shortcut_controller.dispose()
        self._generation_controller.close()
        self._intelligent_generation_controller.close()
        self._document_import_controller.close()
        self._active_provider_generation_adapter = None
        self._last_intelligence_run = None
        self._review_context_by_candidate_id = {}
        self._review_coverage_report = None
        self._current_review_candidate_id = None
        self._deck_style_profile = DeckStyleProfile()
        self._knowledge_gap_assessment = None
        self._knowledge_gap_adjustment = None
        self._collection = None
        self._document_queue_owns_material = False
        self._pending_document_import_requests.clear()
        self._endpoint_confirmations.clear()
        self.material_input.blockSignals(True)
        self.material_input.clear()
        self.material_input.blockSignals(False)
        self.goal_input.clear()
        self._clear_source_import_feedback()
        self._ai_runtime_settings = None
        self._preferences_changed = None
        if not self.session.closed:
            self.session.close()
        self.workbench_store.close()
        self.deck_options = ()

    @staticmethod
    def _clear_layout(layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()


class CardEditDialog(QDialog):
    def __init__(self, front, back, language, parent=None, *, image=None, manual=False,
                 cloze=False, occlusion=False, needs_picture=False):
        super().__init__(parent)
        from .review_editor import Media

        self.language = language
        self._cloze = cloze
        self._occlusion = occlusion
        self._needs_picture = needs_picture
        zh = language == "zh"
        self.setWindowTitle(("自己写卡" if zh else "Write a card") if manual else product_text(language, "edit_card"))
        self.resize(680 if occlusion else 560, 740 if occlusion else 535)
        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        body = QVBoxLayout(content)
        form = QFormLayout()
        self.front_input = QTextEdit()
        self.back_input = QTextEdit()
        for edit, value, label in ((self.front_input, front, "front"), (self.back_input, back, "back")):
            edit.setAcceptRichText(False)
            edit.setTabChangesFocus(True)
            edit.setAccessibleName(product_text(language, label))
            edit.setMinimumHeight(68)
            edit.setMaximumHeight(125 if not occlusion else 80)
            edit.setPlainText(value)
        if cloze:
            self.front_input.setPlaceholderText("例如：一天有 {{c1::24}} 小时。" if zh else "A day has {{c1::24}} hours.")
        if occlusion:
            self.front_input.setPlaceholderText("例如：被遮住的刻度读数是多少？" if zh else "What is the hidden reading?")
        form.addRow(product_text(language, "front"), self.front_input)
        form.addRow(("补充（可空）" if zh else "Extra (optional)") if cloze else product_text(language, "back"), self.back_input)
        body.addLayout(form)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        self.media = Media(self._changed, self.feedback.setText)
        saved = image or {}
        self.media.show_item(dict(png=saved.get("image"), caption=saved.get("caption", ""),
                                  occlusions=saved.get("occlusions", []) if occlusion else []), True, occlusion)
        self.media.caption.setTabChangesFocus(True)
        self._original = self._editor_key()
        body.addWidget(self.media)
        body.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)
        layout.addWidget(self.feedback)
        if manual:
            self.feedback.setText("图片只在本机处理。保存后可在「草稿与 Agent」继续修改。" if zh else
                                  "Images stay on this device. Reopen saved drafts in Drafts & Agent.")
        if needs_picture:
            self.feedback.setText("未提供文字材料。请附一张原图作为依据，或返回工作台添加材料。" if zh else
                                  "Attach the source image, or go back and add study material.")
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_btn = QPushButton(product_text(language, "cancel"))
        cancel_btn.clicked.connect(self.reject)
        self.done_btn = QPushButton(("保存并预览" if zh else "Save and preview") if manual else product_text(language, "finish_edit"))
        self.done_btn.clicked.connect(self._finish)
        buttons.addWidget(cancel_btn)
        buttons.addWidget(self.done_btn)
        layout.addLayout(buttons)

    def _editor_key(self):
        return local_task_id(dict(front=self.front_input.toPlainText(), back=self.back_input.toPlainText(),
                                  image=self.media.value, caption=self.media.caption.toPlainText(),
                                  boxes=self.media.image.boxes))

    def reject(self):
        if self._editor_key() != self._original:
            ask_discard(self, self.language, "unsaved_card", super().reject)
        else:
            super().reject()

    def _changed(self, *_):
        self.feedback.clear()

    def _finish(self):
        front, back = self.values()
        zh = self.language == "zh"
        if not front or (not back and not self._cloze) or len(front) > 500 or len(back) > 1500:
            self.feedback.setText("请检查题面（1–500 字）和答案（最多 1500 字，填空可空）。" if zh
                                  else "Check front (1–500 characters) and back (up to 1500, optional for Cloze).")
            return
        if (self._needs_picture or self._occlusion) and not self.media.value:
            self.feedback.setText("请添加随卡图片。" if zh else "Attach a picture first.")
            return
        if self._occlusion and not self.media.image.boxes:
            self.feedback.setText("在图上拖出至少一个遮挡框。" if zh else "Draw at least one rectangle.")
            return
        if len(self.media.caption.toPlainText().strip()) > 240:
            self.feedback.setText("请把图注缩短至 240 字以内。" if zh else "Shorten the caption to 240 characters.")
            return
        self.accept()

    def image_fields(self):
        if not self.media.value:
            return {}
        result = dict(image=self.media.value, caption=self.media.caption.toPlainText().strip())
        if self._occlusion:
            result["occlusions"] = list(self.media.image.boxes)
        return result

    def values(self):
        return self.front_input.toPlainText().strip(), self.back_input.toPlainText().strip()
