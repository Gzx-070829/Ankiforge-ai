"""Product-grade main window for the Create → Review → Write workflow."""

from aqt import mw
from aqt.qt import (
    QByteArray,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QTimer,
    Qt,
    QVBoxLayout,
    QWidget,
)

from ..pipeline.provider_preview import ReadOnlyProviderPreview
from ..workbench.preferences import WorkbenchPreferences
from .learning_page import LearningPage
from .learning_theme import dark_mode, qt_style
from .product_i18n import DEFAULT_PRODUCT_LANGUAGE, product_text
from .product_styles import PRODUCT_DARK_STYLESHEET
from .reading import brand
from .style_tokens import SPACING_SM, SPACING_XL
from .window_experience import (
    capture_window_state,
    configure_workbench_window,
    focus_when_ready,
    restore_window_geometry,
)
from .window_state_adapter import WindowStateAdapter
from .workbench_preferences_adapter import WorkbenchPreferencesAdapter


class MainDialog(QDialog):
    """The only public workbench surface; legacy debug tools are not mounted."""

    def __init__(
        self,
        parent=None,
        provider_preview=None,
        preferences_adapter=None,
        window_state_adapter=None,
    ):
        super().__init__(parent)
        self._preferences_adapter = (
            preferences_adapter
            if preferences_adapter is not None
            else WorkbenchPreferencesAdapter()
        )
        if not isinstance(
            self._preferences_adapter,
            WorkbenchPreferencesAdapter,
        ):
            raise TypeError(
                "preferences_adapter must be WorkbenchPreferencesAdapter"
            )
        self._preferences = self._preferences_adapter.load()
        self._window_state_adapter = (
            window_state_adapter
            if window_state_adapter is not None
            else WindowStateAdapter()
        )
        if not isinstance(self._window_state_adapter, WindowStateAdapter):
            raise TypeError(
                "window_state_adapter must be WindowStateAdapter"
            )
        self.ui_language = self._preferences.ui_language
        self.ui_language = self._preferences_adapter.activate_language(self.ui_language)
        self.setObjectName("AnkiForgeMainDialog")
        configure_workbench_window(self, Qt)
        self.setStyleSheet(qt_style(dark_mode()))
        if provider_preview is not None and not isinstance(
            provider_preview,
            ReadOnlyProviderPreview,
        ):
            raise ValueError(
                "provider_preview must be ReadOnlyProviderPreview or None."
            )
        self._provider_preview = provider_preview
        self._session_torn_down = False
        self.setWindowTitle(self.t("title"))
        self.resize(1112, 752)
        self.setMinimumSize(360, 440)
        self._build_ui()
        self._restore_window_state()
        focus_when_ready(
            QTimer,
            self.learning.goal,
        )

    def t(self, key, **values):
        return product_text(self.ui_language, key, **values)

    def _build_ui(self):
        from PyQt6.QtWidgets import QLayout
        layout = QVBoxLayout(self)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.classic_header = QWidget()
        header_row = QHBoxLayout(self.classic_header)
        header_row.setContentsMargins(0, 0, 0, 0)
        self.brand = brand()
        self.title_label = QLabel("AnkiForge")
        self.title_label.setObjectName("ProductTitle")
        self.title_label.setProperty("af", "brand")
        self.title_label.setToolTip(self.t("subtitle"))
        self.agent_status_label = QLabel()
        self.agent_status_label.setObjectName("AiStatusChip")
        self.ai_status_label = QLabel()
        self.ai_status_label.setObjectName("AiStatusChip")
        self.ai_settings_btn = QPushButton(self.t("workbench_settings"))
        self.ai_settings_btn.setObjectName("AiSettingsButton")
        self.ai_settings_btn.clicked.connect(self._open_ai_settings)
        self.help_btn = QPushButton(self.t("help"))
        self.help_btn.setObjectName("HelpButton")
        self.help_btn.clicked.connect(self._open_help)
        self.language_toggle_btn = QPushButton(self.t("language_toggle"))
        self.language_toggle_btn.setObjectName("LanguageToggle")
        self.language_toggle_btn.setFixedSize(96, 35)
        self.language_toggle_btn.setFlat(True)
        self.language_toggle_btn.clicked.connect(self.toggle_language)

        header_row.setSpacing(10)
        header_row.addWidget(self.brand)
        header_row.addWidget(self.title_label)
        header_row.addStretch()
        from .agent_controller import active, open_tasks
        self.preferences_btn = QPushButton("学习偏好" if self.ui_language == "zh" else "Preferences")
        self.preferences_btn.clicked.connect(lambda: self.learning.preferences())
        self.return_btn = QPushButton("返回学习任务" if self.ui_language == "zh" else "Learning tasks")
        self.return_btn.clicked.connect(lambda: self.show_learning())
        header_row.addWidget(self.return_btn)
        header_row.addWidget(self.preferences_btn)
        self.tasks_btn = QPushButton("连接与设置" if self.ui_language == "zh" else "Connection")
        self.tasks_btn.clicked.connect(open_tasks)
        for action in (self.tasks_btn, self.preferences_btn, self.language_toggle_btn):
            action.setProperty("af", "quiet")
        header_row.addWidget(self.tasks_btn)
        header_row.addWidget(self.ai_settings_btn)
        header_row.addWidget(self.help_btn)
        header_row.addWidget(self.language_toggle_btn)
        header_row.setAlignment(
            self.language_toggle_btn,
            Qt.AlignmentFlag.AlignVCenter,
        )
        layout.addWidget(self.classic_header)

        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        self.learning = LearningPage(self, active(), self.ui_language)
        self.pages.addWidget(self.learning)
        self.classic = QWidget()
        self.pages.addWidget(self.classic)
        classic_body = QVBoxLayout(self.classic)
        classic_body.setContentsMargins(0, 0, 0, 0)
        status_row = QHBoxLayout()
        status_row.addWidget(self.agent_status_label)
        status_row.addWidget(self.ai_status_label)
        self.subtitle_label = QLabel()
        self.subtitle_label.setTextFormat(Qt.TextFormat.PlainText)
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setObjectName("ProductSubtitle")
        status_row.addWidget(self.subtitle_label, 1)
        classic_body.addLayout(status_row)

        self._classic_panel = None
        self._set_mode(False)
        self.refresh_agent_status()

    @property
    def card_maker_panel(self):
        """Build the classic authoring tools once, on first use in this profile."""
        if self._classic_panel is None:
            from .card_maker_panel import CardMakerPanel

            panel = CardMakerPanel(
                parent=self.classic,
                collection=getattr(mw, "col", None),
                language=self.ui_language,
                preferences=self._preferences,
                preferences_changed=self._save_preferences,
            )
            row = QHBoxLayout()
            row.addStretch()
            row.addWidget(panel, 1)
            row.addStretch()
            self.classic.layout().addLayout(row, 1)
            self._classic_panel = panel
            self._refresh_ai_status()
        return self._classic_panel

    def _set_mode(self, classic):
        self.classic_header.setVisible(classic)
        self.layout().setContentsMargins(*((24, 18, 24, 16) if classic else (0, 0, 0, 0)))
        self.pages.setCurrentWidget(self.classic if classic else self.learning)
        style = PRODUCT_DARK_STYLESHEET if classic else qt_style(dark_mode())
        if self.styleSheet() != style:
            self.setStyleSheet(style)
        for w in (self.ai_settings_btn, self.help_btn, self.return_btn):
            w.setVisible(classic)
        self.preferences_btn.setVisible(not classic)
        for w in (self.tasks_btn, self.preferences_btn, self.return_btn, self.language_toggle_btn):
            w.setAutoDefault(False)
        self.brand.setVisible(not classic)
        self.title_label.setVisible(self.width() >= (875 if classic else 585))

    def show_classic(self):
        panel = self.card_maker_panel
        self._set_mode(True)
        panel.material_input.setFocus()

    def show_learning(self, project=None):
        self._set_mode(False)
        if project:
            self.learning.open_project(project)
        else:
            self.learning.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "subtitle_label"):
            self.title_label.setVisible(self.width() >= (875 if self.pages.currentWidget() is self.classic else 585))

    @property
    def language_choice(self):
        return self._preferences.ui_language

    def toggle_language(self, choice=None):
        # QPushButton.clicked supplies a bool. Menu actions supply a stable code.
        if choice not in ("zh", "en", "system"):
            choice = "en" if self.ui_language == "zh" else "zh"
        self.ui_language = self._preferences_adapter.activate_language(choice)
        try:
            latest = self._preferences_adapter.load(strict=True)
        except (OSError, ValueError, TypeError, RecursionError):
            # A language change must not replace unreadable output settings with defaults.
            self._preferences = self._preferences.with_updates(ui_language=choice)
            saved = False
        else:
            self._preferences = latest.with_updates(ui_language=choice)
            saved = self._save_preferences(self._preferences)
        self.setWindowTitle(self.t("title"))
        self.title_label.setToolTip(self.t("subtitle"))
        self.language_toggle_btn.setText(self.t("language_toggle"))
        self.ai_settings_btn.setText(self.t("workbench_settings"))
        self.tasks_btn.setText("连接与设置" if self.ui_language == "zh" else "Connection")
        self.preferences_btn.setText("学习偏好" if self.ui_language == "zh" else "Preferences")
        self.return_btn.setText("返回学习任务" if self.ui_language == "zh" else "Learning tasks")
        self.learning.set_language(self.ui_language)
        self.help_btn.setText(self.t("help"))
        if self._classic_panel is not None:
            self.card_maker_panel.set_language(self.ui_language, choice=choice)
        if saved is False:
            from aqt.utils import showWarning
            showWarning("本次语言已切换，但无法保存。重启后可能恢复原语言。"
                        if self.ui_language == "zh" else
                        "The language changed for now but could not be saved. It may reset on restart.",
                        parent=self)
        self.refresh_agent_status()
        self._refresh_ai_status()

    def _save_preferences(self, preferences):
        if not isinstance(preferences, WorkbenchPreferences):
            raise TypeError("preferences must be WorkbenchPreferences")
        try:
            self._preferences_adapter.save(preferences)
        except (OSError, ValueError):
            return False
        self._preferences = preferences
        return True

    def _open_ai_settings(self):
        from .ai_settings_dialog import AiSettingsDialog

        dialog = AiSettingsDialog(
            parent=self,
            language=self.ui_language,
            settings=self.card_maker_panel.ai_runtime_settings(),
            confirmed_endpoint_keys=(
                self.card_maker_panel.confirmed_endpoint_keys()
            ),
            preferred_provider_name=self._preferences.provider_name,
            preferred_model_name=self._preferences.model_name,
        )
        accepted = (
            QDialog.DialogCode.Accepted
            if hasattr(QDialog, "DialogCode")
            else QDialog.Accepted
        )
        settings = None
        confirmation_key = None
        try:
            if dialog.exec() == accepted:
                settings = dialog.runtime_settings()
                confirmation_key = dialog.endpoint_confirmation_key()
        finally:
            dialog.clear_sensitive_data()
            dialog.deleteLater()
        if settings is None:
            return
        self.card_maker_panel.set_ai_runtime_settings(
            settings,
            confirmed_endpoint_key=confirmation_key,
        )
        self._refresh_ai_status()

    def _open_help(self):
        from .help_dialog import HelpDialog

        dialog = HelpDialog(parent=self, language=self.ui_language)
        dialog.exec()
        if dialog.use_example_requested:
            self.show_classic()
            self.card_maker_panel._use_example_material()

    def _set_status(self, label, text, enabled, hint):
        label.setText(text)
        label.setToolTip(hint)
        label.setProperty("configured", enabled)
        label.style().unpolish(label)
        label.style().polish(label)

    def refresh_agent_status(self):
        from .agent_controller import agent_connection_enabled
        enabled = agent_connection_enabled()
        if hasattr(self, "learning"):
            self.learning.connection_status()
            self.learning.updated()
        self._set_status(self.agent_status_label, self.t("agent_on" if enabled else "agent_off"),
                         enabled, self.t("agent_hint"))

    def _refresh_ai_status(self):
        if self._classic_panel is None:
            return
        settings = self.card_maker_panel.ai_runtime_settings()
        self.subtitle_label.setText(
            self.t("provider_send", provider=settings.provider_name) if settings else self.t("no_key")
        )
        self._set_status(self.ai_status_label, self.t("provider_ready" if settings else "provider_off"),
                         settings is not None, self.t("help_provider"))

    def _teardown_session(self):
        if self._session_torn_down:
            return
        self._session_torn_down = True
        self.learning.stop()
        self._save_window_state()
        if self._classic_panel is not None:
            self._classic_panel.discard_session()

    def _restore_window_state(self):
        try:
            state = self._window_state_adapter.load()
            restore_window_geometry(
                self,
                state,
                QByteArray,
                Qt.WindowType,
            )
        except (OSError, TypeError, ValueError, RuntimeError):
            return

    def _save_window_state(self):
        try:
            self._window_state_adapter.save(capture_window_state(self))
        except (OSError, TypeError, ValueError, RuntimeError):
            return

    def _can_close(self):
        if self._session_torn_down:
            return True
        if not self.learning.flush():
            self._set_mode(False)
            return False
        if self._classic_panel is None:
            return True
        from .card_maker_panel import ask_discard
        reason = self._classic_panel.unsaved_reason()
        if not reason:
            return True
        ask_discard(self, self.ui_language, reason, self._discard_and_close)
        return False

    def close_for_profile(self):
        """Anki's collection shutdown must never wait for a workbench prompt."""
        if getattr(self, "_discard_prompt", None):
            self._discard_prompt.reject()
        self._discard_and_close()

    def _discard_and_close(self):
        self._teardown_session()
        super().reject()

    def reject(self):
        if self._can_close():
            self._teardown_session()
            super().reject()

    def closeEvent(self, event):
        if not self._can_close():
            event.ignore()
            return
        self._teardown_session()
        super().closeEvent(event)
