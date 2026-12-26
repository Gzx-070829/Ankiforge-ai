"""Compact deck comparison in review and keep modes, never on a trial face."""
from __future__ import annotations

from .ui_locale import scope_label, ui
from collections import Counter
from html import escape

from aqt.qt import QHBoxLayout, QLabel, QMenu, QPushButton, Qt, QWidget

from PyQt6.QtWidgets import QBoxLayout

from .batch_logic import omission, waiting_for_edit


def _group(row):
    if row.get("conflict") and row["selected"]:
        return "冲突"
    reason = omission(row)
    if reason:
        return {"已排除": "排除", "重复跳过": "题面重复"}.get(reason, reason)
    return "原位修订" if row.get("edit_target") else "新增"


def new_count(items):
    return sum(i.get("preview_cards", 0) for i in items if _group(i) == "新增")


def summary(items):
    if not any(i.get("match") or i.get("edit_target") for i in items):
        return ""
    groups = Counter(_group(item) for item in items)
    counts = [ui(f"{name} {groups[name]} 条", f"{scope_label(name)} {groups[name]}") for name in
              ("新增", "原位修订", "已覆盖", "待确认", "题面重复", "排除", "冲突") if groups[name]]
    cards = new_count(items)
    return " · ".join(counts) + ui(f"　新卡 {cards} 张", f" · New cards {cards}")


def install(dialog, layout):
    bar = dialog.deck_comparison = QWidget()
    line = QBoxLayout(QBoxLayout.Direction.LeftToRight, bar)
    line.setContentsMargins(0, 0, 0, 0)
    bar.text = QLabel()
    bar.text.setTextFormat(Qt.TextFormat.PlainText)
    bar.text.setWordWrap(True)
    bar.text.setMinimumWidth(1)
    line.addWidget(bar.text, 1)
    bar.browse = QPushButton(ui("查看旧卡", "View original"))
    bar.browse.clicked.connect(lambda: dialog._call(dialog.on_browse, "nid:" + str(bar.nid)))
    bar.choice = QPushButton(ui("处理旧题", "Compare"))
    bar.reload = QPushButton(ui("重新读入此条", "Reload note"))
    bar.reload.setProperty("af", "primary")
    bar.reload.clicked.connect(lambda: dialog.check_again(recheck=True) if bar.reload_action == "retitle"
                               else dialog._call(dialog.on_save, [dict(id=bar.item_id, old_card=bar.reload_action)]))
    bar.exclude = QPushButton(ui("排除此题并继续", "Exclude and continue"))
    bar.exclude.clicked.connect(lambda: dialog._call(dialog.on_save, [dict(id=bar.item_id, selected=False)]))
    bar.finish = QPushButton(ui("本批无需写入", "Finish without writing"))
    bar.finish.setToolTip(ui("结束这批草稿，记录为已取消，不修改任何旧卡。", "End this draft batch as cancelled. Existing cards stay unchanged."))
    bar.finish.clicked.connect(lambda: dialog._call(dialog.on_cancel))
    tools = QHBoxLayout()
    tools.setSpacing(6)
    for control in (bar.browse, bar.choice, bar.reload, bar.exclude, bar.finish):
        control.setAutoDefault(False)
        tools.addWidget(control)
    line.addLayout(tools)
    layout.addWidget(bar)
    bar.hide()


def sync(dialog, dirty):
    bar = dialog.deck_comparison
    index = dialog.picker.currentIndex()
    on_list = dialog.mode == "keep" and dialog.detail.isHidden()
    if on_list and not dirty:
        conflicts = [n for n, i in enumerate(dialog.items)
                     if i["selected"] and i.get("conflict") and (i.get("match") or i.get("edit_target"))]
        if conflicts and index not in conflicts:
            index = conflicts[0]
    visible = (dialog.draft and not dialog._conflicts and dialog.mode in ("review", "keep")
               and not dialog.task.get("scope_closed") and 0 <= index < len(dialog.items)
               and (dialog.items[index].get("match") or dialog.items[index].get("edit_target")))
    if visible and on_list:
        visible = _group(dialog.items[index]) == "冲突" or all(_group(i) == "已覆盖" for i in dialog.items)
    bar.setVisible(bool(visible))
    if not visible:
        return
    row = dialog.items[index]
    edit = row.get("edit_target")
    match = row.get("match", {})
    bar.item_id = row["id"]
    bar.nid = match.get("note_id") or (edit or {}).get("id")
    compact = dialog.width() < 700
    bar.layout().setDirection(QBoxLayout.Direction.TopToBottom if compact else QBoxLayout.Direction.LeftToRight)
    bar.choice.setText(ui("选择", "Choose") if compact else ui("处理旧题", "Compare"))
    bar.finish.setText(ui("无需写入", "No writes") if compact else ui("本批无需写入", "Finish without writing"))
    bar.browse.setVisible(bool(bar.nid and not match.get("stale") and not (row.get("conflict") and (compact or on_list))))
    explanation = ""
    if match.get("stale"):
        explanation = ui("旧题已变化，请重新查询后比较。", "Original changed. Search again before comparing.")
    elif bar.nid:
        decision = ui("你已确认覆盖", "You confirmed this is covered") if match.get("manual") and _group(row) == "已覆盖" else scope_label(_group(row))
        title = match["front"] if match else edit["before"]["front"]
        reason = match.get("reason", "")
        if match.get("exact"):
            reason = ui("问答一致。", "Question and answer match. ") + reason
        explanation = ui(f"{decision} · 旧题「{title}」 {reason}", f"{decision} · Original “{title}” {reason}")
    if row.get("conflict"):
        explanation = (ui(f"第 {index+1} 条旧卡已变。重新读入只影响本条，冲突字段保留旧卡的最新内容。",
            f"Original note {index + 1} changed. Reload affects only this note. Conflicting fields retain the latest original content.")
                       if edit else ui(f'第 {index+1} 条 · {row["conflict"]}', f"Note {index + 1} · {row['conflict']}"))
    if row.get("_retitle"):
        explanation = ui(f"第 {index+1} 条与已有题目重名。请改题面或排除此题。",
                         f"Prompt {index+1} is taken. Rename it or exclude the note.")
    if dirty and not row.get("conflict"):
        bar.hide()
        return
    explanation = " ".join(explanation.split())
    limit = 41 if compact else 78
    short = explanation if len(explanation) <= limit else explanation[:limit - 1] + "…"
    bar.text.setText(short)
    bar.text.setToolTip("<p>" + escape(explanation).replace("\n", "<br>") + "</p>")
    enabled = not (dirty or dialog._busy or dialog._incoming or dialog._refresh_required or waiting_for_edit(dialog.task))
    bar.setEnabled(enabled)
    bar.finish.setVisible(all(_group(i) == "已覆盖" for i in dialog.items))
    actions = []
    bar.exclude.setVisible(bool(row.get("conflict") and row["selected"]))
    bar.reload.setVisible(bool(edit and row.get("conflict") or not edit and match.get("stale")))
    bar.reload_action = "reload" if edit else "refresh"
    bar.reload.setText(ui("重新核对此条", "Check original") if edit else ui("重新查旧题", "Search again"))
    bar.reload.setToolTip(ui("同一字段冲突时，保留旧卡的最新内容。", "Keep the latest original values in conflicting fields.") if edit else ui("只重新查这条旧题，候选仍待你选择。", "Look up this note only. You will choose the action."))
    if row.get("_retitle"):
        bar.reload_action = "retitle"
        bar.reload.setText(ui("重新查重", "Check again"))
        bar.reload.setToolTip(ui("重名解除后，核对差异再勾选。", "Once resolved, check the changes before selecting again."))
    if match and not edit and not match.get("stale"):
        if not match.get("updating"):
            actions.append((ui("目标相同，跳过此条", "Same goal · skip this note"), "covered"))
        if match.get("decision") != "pending":
            actions.append((ui("暂不决定", "Decide later"), "pending"))
        if not row.get("duplicate"):
            actions.append((ui("目标不同，保留旧题并新增", "Different goal · keep existing and add new"), "new"))
        if (not match.get("updating") and not dialog.task.get("project") and dialog.task.get("kind") == "basic"
                and row["front"] == match["front"] and not match.get("exact")
                and not row.get("png") and not row.get("extra")):
            actions.append((ui("同一题面，预览原位修改答案", "Same prompt · preview updating the answer in place"), "update"))
    bar.choice.setVisible(bool(actions))
    key = (row["id"], tuple(actions))
    if key != getattr(bar, "key", None):
        bar.key = key
        old = bar.choice.menu()
        menu = QMenu(bar.choice)
        for title, action in actions:
            patch = dict(id=row["id"], old_card=action)
            menu.addAction(title).triggered.connect(lambda checked=False, p=patch: dialog._call(dialog.on_save, [p]))
        bar.choice.setMenu(menu)
        if old:
            old.deleteLater()
