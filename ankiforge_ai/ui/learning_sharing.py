"""A local, plain-text preview. Never put preferences on the clipboard."""
from aqt.qt import QCheckBox, QDialog, QPlainTextEdit, QVBoxLayout

from .course_surface import prepare
from .learning_widgets import button, label, row
from .ui_locale import ui

_LANGUAGES = {
    "zh": ("中文", "Chinese"), "en": ("英语", "English"), "ja": ("日语", "Japanese"),
    "ko": ("韩语", "Korean"), "fr": ("法语", "French"), "de": ("德语", "German"),
    "es": ("西班牙语", "Spanish"), "pt": ("葡萄牙语", "Portuguese"), "it": ("意大利语", "Italian"),
    "ru": ("俄语", "Russian"), "ar": ("阿拉伯语", "Arabic"),
}


def fields(project):
    info = project["guidance"]
    prefs = info["preferences"]
    lines = []
    labels = (
        ("notes", "备注", "Notes"), ("exclude", "排除", "Exclusions"),
        ("known", "已掌握", "Already familiar"), ("focus", "重点", "Focus"),
        ("language", "语言习惯", "Language preferences"), ("visual", "图像习惯", "Image preferences"),
        ("level", "基础", "Level"), ("direction", "方向", "Direction"), ("detail", "详略", "Detail"),
        ("topic", "关键词", "Topic"), ("purpose", "目的", "Purpose"),
    )
    values = {**project, **prefs, **info["choices"]}
    for key, zh, en in labels:
        if values.get(key):
            lines.append(ui(zh, en) + "  ·  " + values[key])
    codes = prefs.get("languages", {})
    for role, zh, en in (("source", "原文", "Source"), ("question", "问题", "Question"),
                         ("answer", "作答", "Answer"), ("check", "自查", "Self-check")):
        if role in codes:
            code = codes[role]
            title = ui(*_LANGUAGES[code]) if code in _LANGUAGES else ""
            lines.append(ui(zh, en) + "  ·  " + title + "  " + code.upper())
    if info.get("needs"):
        lines.append(ui("助手补充方向或主题后，可能匹配更多已启用的方法。",
                        "Other enabled methods may match once the assistant supplies a topic or direction."))
    for method in info["methods"]:
        lines.append(method["name"] + "  ·  " + method["version"] + "\n" + method["instructions"])
    return "\n\n".join(lines) or ui("没有附加偏好或方法。", "No preferences or methods to attach.")


class SharingPreview(QDialog):
    def __init__(self, parent, project):
        super().__init__(parent)
        prepare(self)
        self.setWindowTitle(ui("核对本次分享", "Review sharing"))
        self.resize(490, 535)
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 18, 22, 18)
        box.setSpacing(12)
        selected = [s for s in project["sections"] if s["selected"]]
        n, images = len(selected), sum(bool(s.get("has_image")) for s in selected)
        course = project["guidance"].get("course_name") or ui("未指定课程", "No course selected")
        box.addWidget(label(course, "title"))
        scope = ui(f"所选 {n} 节", f"{n} selected section" + ("s" if n != 1 else ""))
        if images:
            scope += ui(f"（含 {images} 张整图）", f" with {images} full image" + ("s" if images != 1 else ""))
        box.addWidget(label(ui(f"助手可读取{scope}、目标、计划和相关批次，可能转交模型。",
                               f"Your assistant may send {scope}, the goal, plan and related batches to a model."), "scope"))
        if project.get("legacy_preferences"):
            box.addWidget(label(ui("旧任务的偏好来源不明，默认不附带。",
                                   "Older settings have an unclear origin. They’re left out by default."),
                                "warning"))
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setProperty("af", "material")
        self.text.setAccessibleName(ui("目标和本次分享范围", "Goal and sharing scope"))
        self.goal = ui("始终附带的目标", "Always shared") + "\n" + project["goal"]
        self.optional = fields(project)
        box.addWidget(self.text, 1)
        self.omit = QCheckBox(ui("仅本次不附带偏好和方法", "Omit settings this time"))
        self.omit.setChecked(bool(project.get("legacy_preferences") or project.get("guidance_omitted")))
        box.addWidget(self.omit)
        box.addWidget(label(ui("此选择只影响本次交接。已连接的助手仍可单独读取通用偏好。",
                               "Connected assistants can still read general preferences separately."), "scope"))
        self.confirm = button("", self.accept, "primary")
        self.omit.toggled.connect(self._action)
        self._action(self.omit.isChecked())
        box.addLayout(row(button(ui("取消", "Cancel"), self.reject, "quiet"), None, self.confirm))
        self.omit.setFocus()

    def _action(self, omit):
        scope = ui("以下内容本次省略", "Left out this time") if omit else ui("本次一并附带", "Also shared")
        self.text.setPlainText(self.goal + "\n\n" + scope + "\n" + self.optional)
        self.confirm.setText(ui("不附带并交接", "Omit and share") if omit else
                             ui("附带并交接", "Include and share"))
