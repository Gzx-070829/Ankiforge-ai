"""Theme for learning, batch and settings chrome. No Anki card selectors."""
from __future__ import annotations

from pathlib import Path

from .style_tokens import SPACING_SM, CONTROL_RADIUS


def colors(dark: bool) -> dict:
    # Values shared by native Qt widgets and the local reading WebView.
    if dark:
        return {
            "bg": "#111A1E", "sheet": "#192429", "panel": "#142025", "input": "#142025", "hover": "#25353B",
            "side": "#0F171C", "bar": "#253339", "text": "#F6F2E9", "muted": "#C0CCCE",
            "border": "#30343B", "field": "#454A52", "accent": "#FFBC90",
            "soft": "#3C2B23", "primary": "#F5F2E8", "primary-hover": "#FFE1C6",
            "primary-text": "#1C201F", "ink": "#F5F2E8", "ink-text": "#1C201F", "ink-hover": "#FFE1C6",
            "warn": "#FFBC90", "warn-bg": "#3C2B23", "good": "#8EDACE", "good-bg": "#1C302F",
            "danger": "#FFAEA1", "dim": "#A1A7B0",
        }
    return {
        "bg": "#F9F8F3", "sheet": "#FFFEFA", "panel": "#F9F8F3", "input": "#FFFFFF", "hover": "#ECEBE5",
        "side": "#FFFEFA", "bar": "#F1EFE8", "text": "#222C2A", "muted": "#5D645F",
        "border": "#E2E1D9", "field": "#D2D6CD", "accent": "#A23C19", "soft": "#F5E6DB",
        "primary": "#252C29", "primary-hover": "#39443F", "primary-text": "#FFFEFA",
        "ink": "#252C29", "ink-text": "#FFFEFA", "ink-hover": "#39443F",
        "warn": "#8C3A1D", "warn-bg": "#FCF0E5", "good": "#066962", "good-bg": "#EDF5EF",
        "danger": "#A23124", "dim": "#6F716A",
    }


def host_dark():
    try:
        from aqt.theme import theme_manager
        return bool(theme_manager.night_mode)
    except (ImportError, AttributeError):
        return False


def dark_mode():
    try:
        from .studio_appearance import is_dark
        return is_dark()
    except ImportError:
        return host_dark()


def html_style(dark: bool) -> str:
    parts = [f"--af-{k}:{c}" for k, c in colors(dark).items()]
    parts += ['--af-font:"Segoe UI","Microsoft YaHei",system-ui,sans-serif',
              f'--af-gap:{SPACING_SM}px', f'--af-radius:{CONTROL_RADIUS}px']
    return ":root{" + ";".join(parts) + "}"


def qt_style(dark: bool) -> str:
    """Applied only to a Forge-owned dialog or panel, never to QApplication."""
    p = colors(dark)
    p["down"] = Path(__file__).with_name("down-dark.svg" if dark else "down.svg").as_posix().replace('"', '%22')
    for key in ("tick", "some"):
        p[key] = Path(__file__).with_name(key + ".svg").as_posix().replace('"', '%22')
    return """
QDialog, QWidget[af="surface"] { background: %(bg)s; color: %(text)s; }
QWidget { color: %(text)s; font-family: "Segoe UI","Microsoft YaHei","Microsoft YaHei UI","PingFang SC","Noto Sans CJK SC",sans-serif; font-size: 14px; selection-background-color: %(soft)s; selection-color: %(text)s; }
QLabel { background: transparent; border: 0; padding: 0; }
QLabel[af="title"] { font-size: 23px; font-weight: 700; }
QLabel[af="heading"] { font-size: 17px; font-weight: 650; }
QLabel[af="muted"] { color: %(muted)s; font-size: 13px; }
QLabel[af="accent"] { color: %(accent)s; font-weight: 600; }
QLabel[af="warning"] { padding: 9px; min-height: 24px; border-radius: 6px; color: %(warn)s; background: %(warn-bg)s; }
QLabel[af="good"] { color: %(good)s; background: %(good-bg)s; padding: 7px; border-radius: 6px; }
QFrame[af="panel"] { background: %(panel)s; border: 0; border-radius: 0; }
QLabel[af="hero"] { font-size: 26px; font-weight: 700; }
QLabel[af="brand"] { font-size: 19px; font-weight: 700; }
QLabel[af="lead"] { font-size: 16px; }
QLabel[af="folio"] { font-family: "Georgia","Noto Serif SC","Source Han Serif SC","Songti SC","STZhongsong","SimSun",serif;
                     font-size: 21px; font-weight: 700; }
QLabel[af="byline"] { font-size: 14px; font-weight: 600; color: %(good)s; }
QLabel[af="noteLine"] { font-size: 15px; color: %(muted)s; }
QLabel[af="nextPreview"] { font-size: 16px; color: %(text)s; background: %(good-bg)s;
                           border-left: 3px solid %(good)s; padding: 13px 16px; }
QLabel[af="eyebrow"] { color: %(accent)s; font-size: 13px; font-weight: 650; }
QLabel[af="positive"] { color: %(good)s; font-size: 13px; font-weight: 600; }
QFrame[af="rail"] { background: %(side)s; border: none; border-right: 1px solid %(border)s;
                     border-top-left-radius:13px; border-bottom-left-radius:13px; }
QFrame[af="aside"] { background: %(side)s; border-left: 1px solid %(border)s;
                     border-top-right-radius:13px; border-bottom-right-radius:13px; }
QLabel[af="quote"] { font-size: 18px; padding: 2px 8px 2px 15px; border-left: 3px solid %(good)s; }
QFrame[af="file"] { background: %(side)s; border-radius: 10px; border: 1px solid %(border)s; }
QFrame[af="paper"] { background: %(panel)s; border: none; border-radius: 13px; }
QFrame[af="studySheet"] { background: %(sheet)s; border:1px solid %(border)s; border-radius:17px; }
QFrame[af="modes"] { background: %(bar)s; border: none; border-radius: 10px; }
QFrame[af="hairline"] { border: 0; background: %(border)s; max-height: 1px; min-height: 1px; }
QPushButton, QToolButton {
  background: %(panel)s; color: %(text)s; border: 1px solid %(border)s;
  padding: 5px 12px; min-height: 23px; border-radius: 9px;
}
QPushButton:hover, QToolButton:hover { background: %(hover)s; }
QPushButton[af="lineAction"] { background: transparent; border: 1px solid %(field)s; padding: 5px 12px;
                               min-height: 28px; border-radius: 8px; font-weight: 600; }
QPushButton[af="lineAction"]:hover { color: %(good)s; background: %(good-bg)s; }
QPushButton[af="lineAction"]:focus { border: 2px solid %(accent)s; padding: 4px 11px; }
QPushButton[af="ghost"] { color: %(accent)s; border-color: transparent; background: transparent; }
QPushButton[af="ghost"]:hover, QPushButton:checked { color: %(accent)s; background: %(soft)s; }
QPushButton[af="quiet"] { background: transparent; border: 1px solid transparent; color: %(muted)s; padding: 5px 8px; }
QPushButton[af="quiet"]:hover { background: %(hover)s; color: %(text)s; }
QPushButton[af="mode"] { background: transparent; color: %(muted)s; border: 1px solid transparent;
                          padding: 4px 12px; min-height: 24px; }
QPushButton[af="mode"]:hover { color: %(text)s; background: %(hover)s; }
QPushButton[af="mode"]:checked { background: %(panel)s; color: %(text)s; font-weight: 600; }
QPushButton[af="ink"] { background: %(ink)s; color: %(ink-text)s; border: 1px solid %(ink)s;
                        border-radius: 9px; padding: 7px 16px; min-height: 25px; font-weight: 600; }
QPushButton[af="ink"]:hover { background: %(ink-hover)s; }
QPushButton[af="primary"] { background: %(primary)s; color: %(primary-text)s;
  border: 1px solid %(primary)s; font-weight: 600; min-height: 26px; }
QPushButton[af="primary"]:hover { background: %(primary-hover)s; }
QPushButton:disabled, QPushButton[af="quiet"]:disabled, QPushButton[af="ink"]:disabled, QPushButton[af="primary"]:disabled { color: %(muted)s; border-color: %(border)s; background: %(hover)s; }
QPlainTextEdit, QTextEdit, QLineEdit, QSpinBox, QComboBox, QListWidget, QTableWidget, QTreeWidget {
  background-color: %(input)s; color: %(text)s; border: 1px solid %(field)s; border-radius: 9px; padding: 6px;
}
QLineEdit, QSpinBox, QComboBox { min-height: 22px; }
QComboBox { padding-left: 9px; padding-right: 28px; }
QComboBox::drop-down { border: none; width: 27px; }
QComboBox::down-arrow { image: url("%(down)s"); width: 16px; height: 16px; }
QPlainTextEdit, QTextEdit { padding: 10px; }
QLineEdit[af="goal"] { font-size: 16px; padding: 10px 12px; min-height: 27px; }
QPlainTextEdit[af="material"] { font-size: 16px; padding: 14px; }
QPlainTextEdit[af="response"] { font-size: 17px; padding: 8px 12px; border-radius: 10px;
    background: %(input)s; border: 1px solid %(field)s; }
QPlainTextEdit[af="response"]:read-only { color: %(text)s; background: %(bar)s; border-color: %(border)s; }
QPlainTextEdit[af="response"]:focus { border-color: %(accent)s; }
QPlainTextEdit[af="wording"], QPlainTextEdit[af="compare"] {
    color: %(text)s; font-size:17px; background:%(side)s; padding:8px 12px;
    border:1px solid transparent; border-radius:9px; }
QPlainTextEdit[af="wording"]:focus, QPlainTextEdit[af="compare"]:focus {
    border:1px solid %(accent)s; background:%(input)s; }
QPlainTextEdit[af="compare"] { font-size:18px; padding:14px; }
QTextEdit[af="chapter"] { background: transparent; border: 0; padding: 0; }
QComboBox QAbstractItemView, QMenu { background: %(panel)s; color: %(text)s; }
QMenu::item { padding: 7px 16px; }
QMenu::item:selected, QListWidget::item:selected, QTreeWidget::item:selected, QTableWidget::item:selected {
  color: %(accent)s; background-color: %(soft)s;
}
QListWidget::item, QTreeWidget::item { padding: 7px 6px; border-radius: 5px; }
QListWidget[af="index"] { border: none; border-radius: 0; background: transparent; padding: 0px; outline: none; }
QListWidget[af="index"]::item { padding: 11px 9px; border-radius: 8px; }
QListWidget[af="index"]::item:selected { background: %(soft)s; color: %(accent)s; }
QListWidget[af="index"]::item:disabled { color: %(muted)s; }
QListWidget[af="index"]:focus { border: 1px solid %(good)s; }
QProgressBar[af="thin"] { background: %(bar)s; border: none; border-radius: 2px; min-height: 4px; max-height: 4px; }
QProgressBar[af="thin"]::chunk { background: %(good)s; border-radius: 2px; }
QListWidget::item:hover:!selected, QTreeWidget::item:hover:!selected { background: %(hover)s; }
QTabWidget::pane { top: 0px; border: 1px solid %(border)s; background: %(panel)s; border-radius: 8px; }
QTabWidget::tab-bar { alignment: left; left: 6px; }
QTabBar::tab { color: %(muted)s; background: %(bg)s; padding: 8px 13px; border: 0; border-bottom: 2px solid transparent; }
QTabBar::tab:hover { color: %(text)s; background: %(hover)s; }
QTabBar::tab:selected { color: %(accent)s; border-bottom-color: %(accent)s; }
QPushButton:focus, QPushButton[af="quiet"]:focus, QPushButton[af="mode"]:focus, QPushButton[af="ink"]:focus, QPushButton[af="ghost"]:focus, QToolButton:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus,
QListWidget:focus, QPlainTextEdit:focus, QTreeWidget:focus, QTableWidget:focus { border: 1px solid %(accent)s; }
QPushButton[af="primary"]:focus { border: 2px solid %(text)s; padding: 4px 11px; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { width: 10px; background: transparent; }
QScrollBar::handle:vertical { background: %(border)s; border-radius: 4px; min-height: 22px; margin: 1px; }
QScrollBar::handle:vertical:hover { background: %(muted)s; }
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical { height: 0; border: none; }
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical { background: none; }
QHeaderView::section { background: %(hover)s; color: %(muted)s; padding: 6px; border: none; }
QListWidget::indicator:unchecked, QCheckBox::indicator:unchecked { border: 1px solid %(muted)s; border-radius: 3px; background: %(input)s; }
QListWidget::indicator, QCheckBox::indicator { width: 15px; height: 15px; }
QListWidget::indicator:checked, QCheckBox::indicator:checked { image: url("%(tick)s"); background: transparent; border: none; }
QCheckBox::indicator:indeterminate { image: url("%(some)s"); background: transparent; border:none; }
QFrame[af="composer"] { background: %(input)s; border:1px solid %(field)s; border-radius:16px; }
QFrame[af="practiceBar"] { background:%(good-bg)s; border:0; border-radius:11px; }
QPushButton[af="practice"] { background:transparent; color:%(good)s; font-weight:600; border:0; }
QPushButton[af="practice"]:hover { color:%(accent)s; }
QPlainTextEdit[af="command"], QPlainTextEdit[af="command"]:focus { font-size:17px; padding:2px 1px;
    background:transparent; border:0; placeholder-text-color:%(dim)s; }
QScrollArea#StudioHome { background:%(bg)s; border:0; }
QFrame[af="studioRail"] { background: %(side)s; border: none; border-right: 1px solid %(border)s; }
QLabel[af="railCaption"] { color: %(dim)s; font-weight: 650; font-size: 11px; padding: 6px 7px; }
QPushButton[af="railItem"], QPushButton[af="logo"] { background: transparent; color: %(muted)s; text-align: left;
    padding: 0 14px; font-size: 15px; border: 1px solid transparent; border-radius: 10px; }
QPushButton[af="railItem"] { min-height: 40px; max-height: 40px; }
QPushButton[af="railItem"][small="true"] { min-height: 34px; max-height: 34px; }
QPushButton[af="logo"] { font: 600 21px "Georgia","Cambria",serif; color: %(text)s; padding: 0 5px; min-height: 48px; }
QPushButton[af="railItem"][compact="true"], QPushButton[af="logo"][compact="true"] { padding: 0; text-align: center; }
QPushButton[af="railItem"]:hover { color: %(text)s; background: %(hover)s; }
QPushButton[af="railItem"]:checked { background: %(soft)s; color: %(accent)s; font-weight: 600; }
QPushButton[af="railItem"]:focus, QPushButton[af="logo"]:focus { border-color: %(accent)s; }
QPushButton[afIcon="true"] { padding: 0px; min-height: 34px; max-height: 34px; }
QPushButton[afIcon="true"]:checked { background: %(hover)s; }
QLabel[af="amount"] { font-size: 26px; color:%(good)s; font-weight: 650; }
QFrame[af="divider"] { background:%(border)s; border:0; }
QListWidget[af="checklist"], QListWidget[af="checklist"]:focus {
  border:0; border-top:1px solid %(border)s; border-radius:0; background:transparent; padding:0; outline:none;
}
QListWidget[af="checklist"]::item { padding:0; margin:0; border:0; }
QLabel[af="section"] { font-size: 21px; font-weight: 700; }
QPushButton[af="breadcrumb"] { background:transparent; color:%(muted)s; padding:1px 2px;
    border:1px solid transparent; font:600 19px "Georgia","Cambria",serif; }
QPushButton[af="breadcrumb"]:focus { border-color:%(accent)s; }
QPushButton[af="breadcrumb"]:hover { color:%(accent)s; }
QLabel[af="crumb"] { color:%(dim)s; font:20px "Segoe UI"; padding:0 7px; }
QProgressBar[af="progress"] { background:%(border)s; border:0; min-height:2px; max-height:2px; }
QProgressBar[af="progress"]::chunk { background:%(accent)s; }
QLabel[af="pageTitle"] { font: 700 30px "Noto Serif SC","Source Han Serif SC","Songti SC","STZhongsong","SimSun",serif; }
QLabel[af="wordmark"] { font: 600 24px "Georgia","Cambria",serif; }
QPushButton:pressed, QToolButton:pressed { background: %(soft)s; color: %(accent)s; }
QPushButton[af="tint"] { background: %(soft)s; border: 1px solid transparent; color: %(accent)s;
    font-size: 15px; font-weight: 600; padding: 7px 16px; border-radius: 10px; }
QPushButton[af="tint"]:hover, QPushButton[af="tint"]:focus { border-color: %(accent)s; }
QPushButton[af="tint"]:disabled { background: %(hover)s; color: %(muted)s; }
QToolTip { background-color: %(panel)s; color: %(text)s; border: 1px solid %(border)s; padding: 4px; }
""" % p
