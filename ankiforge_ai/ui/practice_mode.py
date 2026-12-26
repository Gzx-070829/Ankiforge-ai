"""Project-local practice choices. Never resolves or transmits a rule from the UI."""
from __future__ import annotations

from .ui_locale import preference_label, problem_text, ui
from aqt.qt import QCheckBox, QDialog, QLineEdit, QScrollArea, QVBoxLayout, QWidget

from ..agent.guidance import PURPOSES
from .learning_library import _CHOICES
from .course_surface import prepare
from .learning_widgets import button, combo, label, row, short

_SCOPE = {"course": "本课", "global": "全局", "once": "试用"}
_NAMES = {"purpose": "练习目的", "direction": "方向", "topic": "关键词"}


def _scope(code):
    return preference_label("scope", code, _SCOPE.get(code, ""))


def purposes():
    picker = combo(ui("练习目的（可选）", "Practice goal (optional)"), [("", ui("沿用默认", "Default")), *((k, _name("purpose", k)) for k in PURPOSES)])
    picker.setMinimumWidth(108)
    picker.setToolTip(ui("可跳过。考前速练突出得分步骤，从头理解会解释符号和直觉。",
        "Optional. Exam prep prioritizes scoring steps. Learning basics explains notation and intuition."))
    return picker


def _name(key, value):
    if key == "purpose" and value in PURPOSES:
        return preference_label(key, value, PURPOSES[value][0])
    fallback = _CHOICES.get(key, {}).get(value, value or ui("沿用默认", "Default"))
    return preference_label(key, value, fallback)


def summary(project):
    if project.get("guidance_notice"):
        return problem_text(project["guidance_notice"])
    info = project.get("guidance", {})
    parts = [short(info.get("course_name") or (ui("课程偏好", "Course preferences") if project.get("course") else ui("通用偏好", "General preferences")), 16)]
    if info.get("deck_name") and info["deck_name"] != info.get("course_name"):
        parts.append(ui("牌组 ", "Deck ") + short(info["deck_name"], 14))
    if info.get("changed"):
        parts.insert(0, ui("要求有变化，旧稿已保留", "Requirements changed. Earlier drafts are preserved."))
    purpose = info.get("choices", {}).get("purpose")
    if purpose:
        parts.append(_name("purpose", purpose))
    if info.get("active"):
        parts.append(ui(f'沿用 {len(info["active"])} 条方法', f"Reuse {len(info['active'])} methods"))
    if info.get("needs"):
        parts.append(ui("待按题意匹配", "Match when question is known"))
    languages = info.get("languages", {})
    roles = (("source", "材料", "Source"), ("question", "题", "Q"), ("answer", "答", "A"), ("check", "自查", "Check"))
    if languages:
        parts.append("  ".join(ui(zh, en) + " " + languages[k].upper() for k, zh, en in roles if k in languages))
    return " · ".join(parts)


def differences(info):
    if not info.get("changed"):
        return ""
    def versions(rows):
        return {r["id"]: r for r in rows}
    old, now = versions(info.get("previous", [])), versions(info.get("active", []))
    changes = []
    for ident in dict.fromkeys([*old, *now]):
        a, b = old.get(ident), now.get(ident)
        if a != b:
            def display(item):
                return f'{_scope(item.get("scope"))} {item["version"]}' if item else ui("未使用", "Unused")
            changes.append(f'{(b or a)["name"]}　{display(a)} → {display(b)}')
    for key, title in _NAMES.items():
        title = preference_label("task_option", key, title)
        a = info.get("previous_choices", {}).get(key)
        b = info.get("choices", {}).get(key)
        if a != b:
            changes.append(f"{title}　{_name(key, a)} → {_name(key, b)}")
    return "\n".join(changes) or ui("偏好、规则内容或授权有变化。请重新核对本次要求。", "Preferences, methods or access changed. Review current requirements.")


class PracticeDialog(QDialog):
    def __init__(self, parent, project):
        super().__init__(parent)
        prepare(self)
        self.setWindowTitle(ui("本次方法", "Task methods"))
        self.resize(605, 600)
        info = project["guidance"]
        self.initial = info.get("choices", {})
        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 21, 25, 18)
        layout.setSpacing(14)
        layout.addWidget(label(info.get("course_name") or ui("本次方法", "Task methods"), "title"))
        scroller = QScrollArea()
        scroller.setWidgetResizable(True)
        surface = QWidget()
        surface.setProperty("af", "surface")
        body = QVBoxLayout(surface)
        body.setContentsMargins(0, 0, 8, 0)
        body.setSpacing(13)
        scroller.setWidget(surface)
        layout.addWidget(scroller, 1)
        self.diff = label(differences(info), "warning")
        self.diff.setVisible(bool(self.diff.text()))
        body.addWidget(self.diff)
        prefs = info.get("preferences", project.get("preferences", {}))
        options = [_name("method", project["method"]) if project.get("method") else ui("问答", "Basic")]
        options.extend(_name(k, prefs[k]) for k in _CHOICES if prefs.get(k))
        body.addWidget(label("   ·   ".join(dict.fromkeys(options)), "scope"))
        self.initial_deck = info.get("deck_id")
        self.deck = None
        if info.get("decks"):
            entries = [(d["id"], d["name"]) for d in info["decks"]]
            if self.initial_deck and not info.get("deck_name"):
                entries.insert(0, (self.initial_deck, ui("原牌组不可用，请重选", "Original deck unavailable. Choose another.")))
            self.deck = combo(ui("目标牌组", "Target deck"), [(None, ui("交接时再定", "Choose when sharing")), *entries])
            self.deck.setCurrentIndex(max(0, self.deck.findData(self.initial_deck)))
            self.deck.setToolTip(ui("只确定本任务的目标牌组，不更换课程、修改牌组说明或开放旧卡。",
                "Set this task’s deck only. Keeps the course, deck description and existing note access unchanged."))
            body.addLayout(row(label(ui("目标牌组", "Target deck"), "muted", wrap=False), (self.deck, 1)))
        elif info.get("deck_name"):
            body.addWidget(label(ui("目标牌组  ·  ", "Target deck · ") + info["deck_name"], "muted"))
        if info.get("needs"):
            pending = ui("、", ", ").join(preference_label("task_option", key, _NAMES.get(key, key)) for key in info["needs"])
            body.addWidget(label(ui(f"还可根据{pending}匹配方法。可在这里指定，或让助手根据已开放的材料补充。",
                f"Match methods by {pending}. Specify here or let your assistant use the material you shared."), "muted"))
        self.purpose = purposes()
        self.direction = combo(ui("本次方向", "Practice focus"), [("", ui("沿用方向", "Default focus")), *((k, _name("direction", k)) for k in _CHOICES["direction"])])
        self.topic = QLineEdit()
        self.topic.setAccessibleName(ui("本次关键词", "Keyword"))
        self.topic.setMaxLength(80)
        self.topic.setPlaceholderText(ui("可选，用一个关键词匹配本课方法", "Optional keyword for matching course methods"))
        self.hint = label("", "muted")
        self.purpose.currentIndexChanged.connect(self._hint)
        body.addLayout(row((self.purpose, 1), (self.direction, 1)))
        body.addWidget(self.hint)
        body.addWidget(self.topic)
        self.checks = {}
        records = {m["id"]: m for group in ("previous", "skipped", "active", "methods")
                   for m in info.get(group, ())}
        active = [m["id"] for m in info.get("active", ())]
        excluded = self.initial.get("omit", [])
        if active or excluded:
            body.addWidget(label(ui("本次方法", "Task methods"), "heading"))
        for ident in dict.fromkeys([*active, *excluded]):
            m = records.get(ident, {})
            name = short(m.get("name") or ident, 22)
            title = f'{name}　{m.get("version", "")}　{_scope(m.get("scope"))}'
            check = self.checks[ident] = QCheckBox(title.replace("&", "&&"))
            check.setToolTip(m.get("name") or ident)
            body.addWidget(check)
            if m.get("instructions"):
                note = label(m["instructions"], "methodText")
                note.setContentsMargins(23, 0, 0, 2)
                body.addWidget(note)
        body.addStretch()
        footer = ui("只重新匹配本次方法，已有草稿不变。", "Only rematch methods for this task. Existing drafts stay unchanged.")
        if project.get("shared"):
            footer += ui("当前共享将停止，需重新交接。", " Current sharing will stop. Share again to resume.")
        layout.addWidget(label(footer))
        self.reset = button(ui("恢复默认", "Reset"), lambda: self.load({}), "ghost")
        self.apply = button(ui("保存本次设置", "Save for task"), self.accept, "primary")
        self.apply.setEnabled(not project.get("paused"))
        layout.addLayout(row(self.reset, None, button(ui("关闭", "Close"), self.reject), self.apply))
        self.load(self.initial)

    def load(self, choices):
        for picker, key in ((self.purpose, "purpose"), (self.direction, "direction")):
            picker.setCurrentIndex(max(0, picker.findData(choices.get(key, ""))))
        self._hint()
        self.topic.setText(choices.get("topic", ""))
        for ident, check in self.checks.items():
            check.setChecked(ident not in choices.get("omit", ()))

    def _hint(self):
        purpose = self.purpose.currentData()
        hints = {
            "exam": "Practice conditions, common pitfalls and scoring steps. Keep units and assumptions.",
            "understand": "Explain the difficult step, notation and intuition. Test one changed condition.",
        }
        self.hint.setText(ui(PURPOSES[purpose][2], hints.get(purpose, "")) if purpose else "")
        self.hint.setVisible(bool(purpose))

    def choices(self):
        values = dict(purpose=self.purpose.currentData(), direction=self.direction.currentData(),
                      topic=self.topic.text().strip(), omit=sorted(k for k, w in self.checks.items() if not w.isChecked()))
        if self.initial.get("languages"):
            values["languages"] = dict(self.initial["languages"])
        return {k: v for k, v in values.items() if v}
