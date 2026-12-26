"""Collection-scoped entry points. No review scheduling or collection writes."""

from .ui_locale import ui
from datetime import datetime

from aqt.qt import QMenu, QMessageBox, QPoint, Qt, sip


def neutral_reference(view):
    """No item title, source, handoff token or answer in the practice index."""
    stamp = datetime.fromtimestamp(view["updated"] / 1_000_000_000)
    return f'{stamp:%m/%d %H:%M} · {view["id"][-4:].upper()}'


def local_view(service, action, **kwargs):
    """Resolve only the implicated deck names, on the collection queue."""
    data = service.variation(action, **kwargs)
    if action == "delete":
        return data
    names = {}
    for entry in data if action == "list" else [data]:
        did = entry["deck_id"]
        if did not in names:
            deck = service.target.col.decks.get(did, default=False)
            names[did] = deck["name"] if deck else ui("原牌组已移除", "Original deck removed")
        entry["deck_name"] = names[did]
    return data


def confirm_delete(parent, view, action):
    dialog = QMessageBox(parent)
    dialog.setWindowTitle(ui("删除练习", "Delete practice"))
    dialog.setTextFormat(Qt.TextFormat.PlainText)
    dialog.setText(ui(f'删除「{view["deck_name"]}」的练习 {neutral_reference(view)}？',
        f"Delete practice {neutral_reference(view)} from “{view['deck_name']}”?"))
    dialog.setInformativeText(ui("请求和临时回稿将从本机删除。已留的草稿和正式卡片不受影响。",
        "The request and temporary response will be removed locally. Saved drafts and Anki cards stay unchanged."))
    remove = dialog.addButton(ui("删除", "Delete"), QMessageBox.ButtonRole.DestructiveRole)
    dialog.addButton(ui("保留", "Keep"), QMessageBox.ButtonRole.RejectRole)
    dialog.finished.connect(lambda *_: action() if dialog.clickedButton() == remove else None)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.open()


def show_history(controller, parent):
    from .variation_history import HistoryDialog
    history = getattr(controller, "_variation_history", None)
    if not history or sip.isdeleted(history):
        history = controller._variation_history = HistoryDialog(controller, parent)
        history.finished.connect(lambda *_: setattr(controller, "_variation_history", None))
    history.showNormal()
    history.raise_()
    history.activateWindow()
    history.refresh()


def refresh_history(controller):
    history = getattr(controller, "_variation_history", None)
    if history and not sip.isdeleted(history):
        history.refresh()


def _windows(controller):
    return vars(controller).setdefault("_variation_windows", {})


def shutdown_variations(controller):
    history = getattr(controller, "_variation_history", None)
    if history and not sip.isdeleted(history):
        history.reject()
    for window in list(_windows(controller).values()):
        if not sip.isdeleted(window):
            window.reject()
    _windows(controller).clear()


def refresh_variations(controller, ident=None):
    refresh_history(controller)
    for key, window in list(_windows(controller).items()):
        if (ident is None or ident == key) and not sip.isdeleted(window):
            window.refresh()


def _review(controller, action, success, failure, **kwargs):
    def done(view):
        success(view)
        controller.learning_changed()
        refresh_variations(controller)

    controller.run(lambda s: s.variation(action, **kwargs), done, failure)


def defer_review(controller, card_id, success, failure):
    _review(controller, "review", success, failure, card_id=int(card_id))


def undo_review(controller, variation_id, stamp, success, failure):
    _review(controller, "undo_review", success, failure, id=variation_id, stamp=stamp)


def start_variation(controller, parent, task, item):
    _open(controller, parent, "draft", shown=task, item_id=item["id"])


def resume_variation(controller, parent, variation_id):
    _open(controller, parent, "get", id=variation_id)


def _open(controller, parent, action, **kwargs):
    from .variation_dialog import VariationDialog

    def done(view):
        if action == "draft":
            controller.learning_changed()
        if sip.isdeleted(parent) or not parent.isVisible():
            return
        windows = _windows(controller)
        ident = view["id"]
        # In the isolated, fixed lesson we already know both alternatives.
        # Keep the two choices next to the current answer. No forms or grants.
        lesson = getattr(controller, "fixed_lesson", None)
        if action == "draft" and lesson and lesson.supports(view) and not windows.get(ident):
            anchor = parent.trial.variation
            menu = QMenu(parent)
            menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            menu.setAccessibleName(ui("选择离线练习", "Choose offline practice"))

            def choose(index):
                if not sip.isdeleted(parent) and not parent._closed:
                    controller.run(lambda s: lesson.open(s, ident, index), done)

            for n, title in enumerate((ui("只改一处", "One change"), ui("换个情境", "New context"))):
                menu.addAction(title, lambda _checked=False, i=n: choose(i))
            menu.popup(anchor.mapToGlobal(QPoint(0, -menu.sizeHint().height() - 5)))
            return
        window = windows.get(ident)
        if window is None or sip.isdeleted(window):
            window = VariationDialog(controller, parent, view)
            windows[ident] = window
            window.finished.connect(lambda *_: windows.pop(ident, None))
        else:
            # Never overwrite a typed response or replay a stale front.
            window.refresh()
        window.showNormal()
        window.raise_()
        window.activateWindow()

    if action == "draft":
        def failed(message):
            if not sip.isdeleted(parent) and not parent._busy:
                controller.review_failed(parent, kwargs["shown"], message)

        controller.run(lambda s: local_view(s, action, **kwargs), done, failed)
    else:
        controller.run(lambda s: local_view(s, action, **kwargs), done)
