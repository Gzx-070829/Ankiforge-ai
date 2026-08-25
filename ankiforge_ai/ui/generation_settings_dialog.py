"""Compact session-only generation settings dialog."""

from aqt.qt import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    Qt,
    QVBoxLayout,
)

from .product_i18n import DEFAULT_PRODUCT_LANGUAGE, product_text
from .style_tokens import BUTTON_HEIGHT, SPACING_LG, SPACING_MD


class GenerationSettingsDialog(QDialog):
    """Host advanced generation controls without expanding the main screen."""

    def __init__(
        self,
        content_widget,
        parent=None,
        language=DEFAULT_PRODUCT_LANGUAGE,
    ):
        super().__init__(parent)
        self.language = language
        self.setObjectName("GenerationSettingsDialog")
        self.setModal(True)
        self.setMinimumWidth(460)
        self.setMaximumWidth(560)
        self.setMaximumHeight(680)
        self.resize(520, 620)
        self._configure_window()
        self._build_ui(content_widget)
        self._apply_copy()

    def t(self, key):
        return product_text(self.language, key)

    def _configure_window(self):
        window_type = getattr(Qt, "WindowType", Qt)
        self.setWindowFlags(
            window_type.Dialog
            | window_type.WindowTitleHint
            | window_type.WindowCloseButtonHint
        )

    def _build_ui(self, content_widget):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(
            SPACING_LG,
            SPACING_LG,
            SPACING_LG,
            SPACING_LG,
        )

        self.surface = QFrame()
        self.surface.setObjectName("GenerationSettingsSurface")
        layout = QVBoxLayout(self.surface)
        layout.setContentsMargins(
            SPACING_LG,
            SPACING_LG,
            SPACING_LG,
            SPACING_LG,
        )
        layout.setSpacing(SPACING_MD)
        outer.addWidget(self.surface)

        self.title_label = QLabel()
        self.title_label.setObjectName("GenerationSettingsTitle")
        layout.addWidget(self.title_label)

        self.help_label = QLabel()
        self.help_label.setProperty("role", "muted")
        self.help_label.setWordWrap(True)
        layout.addWidget(self.help_label)

        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("GenerationSettingsScroll")
        self.scroll_area.setWidgetResizable(True)
        frame_shape = getattr(QFrame, "Shape", QFrame)
        no_frame = getattr(frame_shape, "NoFrame", 0)
        self.scroll_area.setFrameShape(no_frame)
        self.scroll_area.setWidget(content_widget)
        layout.addWidget(self.scroll_area, 1)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.done_btn = QPushButton()
        self.done_btn.setProperty("role", "dialogPrimary")
        self.done_btn.setMinimumHeight(BUTTON_HEIGHT)
        self.done_btn.clicked.connect(self.accept)
        buttons.addWidget(self.done_btn)
        layout.addLayout(buttons)

    def set_language(self, language):
        if language == self.language:
            return
        self.language = language
        self._apply_copy()

    def _apply_copy(self):
        title = self.t("generation_settings_title")
        self.setWindowTitle(title)
        self.title_label.setText(title)
        self.help_label.setText(self.t("generation_settings_help"))
        self.done_btn.setText(self.t("done"))

    def open(self):
        """Open the same modal instance so session selections remain intact."""

        return self.exec()


__all__ = ["GenerationSettingsDialog"]
