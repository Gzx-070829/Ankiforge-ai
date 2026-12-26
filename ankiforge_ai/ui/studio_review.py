"""Window navigation for study, editing and the write list. No write callbacks."""
from __future__ import annotations

from .ui_locale import ui
from aqt.qt import QHBoxLayout, QMenu, QTimer, Qt, QVBoxLayout, QWidget, sip
from PyQt6.QtWidgets import QLayout

from .learning_theme import dark_mode, html_style, qt_style
from .learning_widgets import button, label
from .reading import Modes
from .studio import StudioRail, icon, navigate_host, tool, watch


class ReviewHeader:
    def __init__(self, dialog):
        self.dialog = d = dialog
        shell = QHBoxLayout(d)
        shell.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        self.rail = StudioRail(d, self.navigate, "trial")
        shell.addWidget(self.rail)
        d.layout_box = layout = QVBoxLayout()
        shell.addLayout(layout, 1)
        layout.setContentsMargins(36, 22, 36, 24)
        layout.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(6)
        self.nav = tool("menu", ui("导航", "Navigation"), lambda: self.rail.popup(self.nav))
        self.home = button(ui("工作台", "Home"), lambda: self.navigate("home"), "quiet")
        self.chevron = label("›", "crumb", wrap=False)
        self.title = label("", "heading", wrap=False)
        for w in (self.nav, self.home, self.chevron, self.title):
            head.addWidget(w)
        head.addStretch()
        d.toggle = button(ui("目录", "Index"), d._arrange, "quiet")
        d.toggle.setCheckable(True)
        d.toggle.setAccessibleName(ui("切换目录和当前卡", "Switch between index and card"))
        head.addWidget(d.toggle)
        d.modes = Modes((("trial", ui("试学", "Try cards")), ("review", ui("核对与编辑", "Review and edit")),
                         ("edit", ui("选题修改", "Request edits")), ("keep", ui("写入清单", "Review list"))), d.set_mode)
        d.modes.setProperty("af", "links")
        d.modes.layout().setContentsMargins(0, 0, 0, 0)
        for w in d.modes.buttons.values():
            w.setProperty("af", "quiet")
        head.addWidget(d.modes)
        d.more = tool("more", ui("更多操作", "More options"), self.popup)
        self.menu = menu = QMenu(d.more)
        self.question = menu.addAction(ui("回看题目", "Review question"), self.return_question)
        self.alias = menu.addAction(ui("给这张取代号", "Name this card"), lambda: d.trial._rename())
        self.about = menu.addAction(ui("本批目标和范围", "Batch goal and scope"), self.batch)
        self.rules = menu.addAction(ui("本次出题要求", "Current instructions"), self.rules_view)
        self.help = menu.addAction(ui("键盘操作", "Keyboard shortcuts"), self.shortcuts)
        menu.addSeparator()
        self.try_again = menu.addAction(ui("回到试学", "Back to trial"), lambda: d.set_mode("trial"))
        self.inspect = menu.addAction(ui("核对与手动编辑", "Review and edit manually"), lambda: d.set_mode("review"))
        self.edit = menu.addAction(ui("请助手改这题", "Revise this note"), lambda: d.set_mode("edit", single=True))
        self.keep = menu.addAction(ui("写入清单", "Review list"), lambda: d.set_mode("keep"))
        self.assess = menu.addAction(ui("请助手复核", "Ask assistant to review"), d._share)
        menu.addSeparator()
        d.cancel_action = menu.addAction(ui("取消这批草稿…", "Cancel batch…"), d._confirm_cancel)
        self.clean_copy = menu.addAction(ui("清除本地记录…", "Clear local copy…"), d._clean)
        self.clean_copy.setVisible(False)
        head.addWidget(d.more)
        layout.addLayout(head)
        watch(d, self.appearance)

    def batch(self):
        from aqt.qt import QMessageBox
        d = self.dialog
        if d.mode == "trial" and not d.progress.back:
            return
        info = QMessageBox(d)
        info.setWindowTitle(ui("本批目标和范围", "Batch goal and scope"))
        info.setTextFormat(Qt.TextFormat.PlainText)
        info.setText("\n\n".join(filter(None, [
            d.heading.text(), d.task["deck"] + "  /  " + d.task["model"],
            d.task.get("goal", ""), d.summary.text()])))
        info.exec()

    def rules_view(self):
        d = self.dialog
        if d.draft and d.owner and (d.mode != "trial" or d.progress.back):
            from .remember import open_panel
            open_panel(d)

    def return_question(self):
        d = self.dialog
        if d.mode == "trial" and d.progress.back:
            d.trial.flip()

    def shortcuts(self):
        from aqt.qt import QMessageBox
        QMessageBox.information(self.dialog, ui("试学快捷键", "Trial shortcuts"),
            ui("空格　翻面或继续\n←　→　上一张、下一张\nR　标记修改\n\n输入试答时，快捷键暂停。",
                "Space　Flip or continue\n←　→　Previous or next card\nR　Mark for edits\n\nShortcuts pause while you type an answer."))

    def popup(self):
        d = self.dialog
        self.clean_copy.setVisible(not d.draft and d.task["state"] not in ("uncertain", "writing"))
        if not d.draft:
            from aqt.qt import QMenu
            menu = QMenu(d.more)
            menu.addAction(ui("查看本批详情", "Batch details"), self.batch)
            if self.clean_copy.isVisible() and not d._busy and not d._refresh_required:
                menu.addAction(self.clean_copy)
            menu.exec(d.more.mapToGlobal(d.more.rect().bottomRight()))
            menu.deleteLater()
            return
        trial = d.mode == "trial"
        self.question.setVisible(trial and d.progress.back)
        self.alias.setVisible(trial and d.progress.back)
        self.alias.setText(d.trial.rename.text())
        self.rules.setVisible(bool(d.owner and d.draft and not d.task.get("scope_closed")
                                   and (not trial or d.progress.back)))
        self.rules.setEnabled(not (d._changes() or d._incoming))
        self.about.setVisible(not trial or d.progress.back)
        self.help.setVisible(trial)
        self.try_again.setVisible(not trial and bool(d.progress.queue))
        self.inspect.setVisible(d.mode != "review")
        self.edit.setVisible(d.mode != "edit" and bool(d.on_request_batch))
        self.keep.setVisible(d.mode != "keep")
        self.assess.setVisible(d.mode == "review" and d._can_share(bool(d._changes())))
        for action in (self.try_again, self.inspect, self.edit, self.keep):
            action.setEnabled(d.modes.isEnabled())
        self.edit.setEnabled(bool(d.modes.isEnabled() and not d._changes() and not d._incoming))
        self.menu.exec(d.more.mapToGlobal(d.more.rect().bottomRight()))

    def navigate(self, key):
        d = self.dialog
        if d.draft and key in ("trial", "keep"):
            d.set_mode(key)
            return
        if key in ("home", "decks", "review"):
            d._checkpoint()
        navigate_host(key, d)

    def appearance(self, dark):
        d = self.dialog
        if d._closed:
            return
        d.setStyleSheet(qt_style(dark))
        if not hasattr(d, "task"):
            return
        if d._conflicts:
            from . import studio_conflict
            if d.conflict_words and not d.conflict_words.isHidden():
                d.conflict_words.set_dark(dark)
            else:
                studio_conflict.show(d, d.picker.currentIndex(), d._conflicts[0])
        d.trial.cover()
        d.web.eval('''(() => {
            const style=document.getElementById("forge-palette");
            if(style) style.textContent="%s";
            document.querySelectorAll(".af-studio-face").forEach(el =>
              el.classList.toggle("af-dark",%s));
        })()''' % (html_style(dark).replace('"', '\\"'), "true" if dark else "false"))
        d._arrange()

    def arrange(self):
        d = self.dialog
        w = d.width()
        self.rail.adapt()
        self.rail.select("keep" if not d.draft or d.mode == "keep" else "trial")
        self.rail.set_count(len(d.progress.queue) if d.draft and len(d.progress.queue)>1 else 0)
        self.nav.setVisible(self.rail.isHidden())
        narrow = w < 865
        self.home.setVisible(w >= 650 and self.rail.isHidden())
        self.chevron.setVisible(not self.home.isHidden())
        self.title.setText(ui("核对冲突", "Resolve conflicts") if d._conflicts else ui("写入结果", "Results") if not d.draft else {
            "trial": ui("试学", "Try cards"), "review": ui("核对与编辑", "Review and edit"), "edit": ui("选题修改", "Request edits"), "keep": ui("写入清单", "Review list")
        }[d.mode])
        if d.mode in ("trial", "keep") and d.draft and not d._conflicts:
            self.title.setVisible(self.rail.isHidden() and w > 580)
            self.chevron.setVisible(not self.home.isHidden() and not self.title.isHidden())
        else:
            self.title.show()
        controls = d.modes.buttons
        controls["trial"].hide()
        controls["keep"].hide()
        controls["edit"].setVisible(bool(d.on_request_batch and d.mode != "edit" and w > 580))
        controls["review"].setVisible(d.mode not in ("trial","review") and w > 450)
        controls["review"].setText(ui("编辑", "Edit") if narrow else ui("手动编辑", "Edit manually"))
        controls["edit"].setText(ui("请助手改", "Ask assistant") if narrow else ui("请助手修改", "Ask assistant to edit"))
        d.modes.select(d.mode)
        d.modes.setVisible(d.draft and not d._conflicts)
        d.more.setVisible(not d._conflicts)
        gutter = 13 if w < 520 else 22 if w < 775 else 32 if w < 1150 else 44
        top = 9 if w < 520 or d.height() < 620 else 24
        d.layout_box.setContentsMargins(gutter, top, gutter, top)
        d.layout_box.setSpacing(7 if w < 620 or d.height() < 640 else 12)
        return w - self.rail.width() - 2 * gutter
