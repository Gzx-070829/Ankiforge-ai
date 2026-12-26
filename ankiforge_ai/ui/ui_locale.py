"""AnkiForge desktop chrome only. Never translate card text, input or model output."""
from __future__ import annotations

_language: str | None = None


def resolve_language(choice: str, system_locale: str | None = None) -> str:
    """All Chinese locales use simplified Chinese. Unsupported locales use English."""
    if choice in ("zh", "en"):
        return choice
    if system_locale is None:
        try:
            from PyQt6.QtCore import QLocale
            system_locale = QLocale.system().name()
        except (ImportError, RuntimeError):
            system_locale = ""
    return "zh" if system_locale.lower().replace("-", "_").split("_")[0] == "zh" else "en"


def activate_language(choice: str) -> str:
    global _language
    _language = resolve_language(choice)
    return _language


def current_language() -> str:
    # Review or connection can be the first window opened after startup.
    if _language is None:
        from .workbench_preferences_adapter import WorkbenchPreferencesAdapter
        return activate_language(WorkbenchPreferencesAdapter().load().ui_language)
    return _language


def ui(zh: str, en: str) -> str:
    return (en if current_language() == "en" else zh) or zh or en


def language_menu(menu, window):
    sub = menu.addMenu(ui("界面语言 / Language", "Language / 界面语言"))
    for choice, label in (
        ("zh", "简体中文"),
        ("en", "English"),
        ("system", ui("跟随系统（非中文用英语）", "System (English unless Chinese)")),
    ):
        action = sub.addAction(label)
        action.setCheckable(True)
        action.setChecked(window.language_choice == choice)
        action.triggered.connect(lambda _checked, value=choice: window.toggle_language(value))


# Exact messages from agent exceptions. This lookup is only for the Problem boundary.
_PROBLEMS = {
    "接续目标或问法已变化。请保留文字，回到 Anki 重新核对课程与牌组。":
        "The target or instructions changed. Keep your text and check the course and deck in Anki again.",
    "接续牌组已变化，请回到 Anki 重新核对。":
        "The target deck changed. Check it again in Anki.",
    "本批未能合并为一次撤销。先核对逐项结果，再查看 Anki 撤销菜单。":
        "This batch could not be grouped into a single undo. Check each result, then check Anki’s Undo menu.",
    "请求已过期、已用于创建草稿或授权已变化。请查看原草稿，或重新选中笔记。":
        "Request expired, already used or permissions changed. Check the original draft or reselect notes.",
    "本次出题要求或授权已变化。保留现稿，先重新获取本次要求，对照差异再决定是否重做。":
        "Requirements or access changed. Keep the draft and compare the latest requirements before regenerating.",
    "这门课的授权或默认牌组已变化。请在 Anki 核对课程和材料，按本次需要重新交接。":
        "Course permissions or default deck changed. Check the course and material in Anki before sharing again.",
    "请重新选择改过的题。": "Reselect an edited question.",
    "请先保存对这道题的问答修改。": "Save the changes to this question and answer first.",
    "原学习库已关闭。": "The original collection has closed.",
    "连接已关闭。": "The connection has closed.",
    "连接已变化。": "The connection changed.",
    "任务范围已变，请重新核对。": "The task scope changed. Review it again.",
    "连接或牌组权限已变化，请核对原任务。": "Connection or deck access changed. Check the original task.",
    "正在处理另一请求，请稍后用原编号查询。": "Another request is running. Check the same ID later.",
    "请回到原学习库，核对最新版的草稿。": "Return to the original collection and check the latest draft.",
    "请回原学习库继续编辑。": "Return to the original collection to continue editing.",
    "学习库已变化，请回原学习库核对。": "The collection changed. Check the original collection.",
    "学习库已变化，禁止跨库继续。": "Return to the original collection to continue.",
    "偏好最多 500 字。": "Limit preferences to 500 characters.",
    "补充说明最多 500 字。": "Limit additional instructions to 500 characters.",
    "请明确是否允许本次连接发现请求。": "Choose whether this connection can discover the request.",
    "未能分配短码，请重新交接。": "Could not assign a short code. Share again.",
    "交接已变更或失效，请在 Anki 重新选择。": "The request changed or expired. Select it again in Anki.",
    "请先在“草稿与 Agent”中允许本次连接查询这个普通牌组。":
        "First allow this connection to search the selected deck under Access.",
    "请在草稿与 Agent 窗口允许本次连接读取目标牌组，或改用 Anki 编辑器。":
        "Allow access to the target deck under Access, or use the Anki editor.",
    "任务不存在或已清理。清理过的编号不能复用。": "Task missing or cleared. Cleared IDs cannot be reused.",
    "目标牌组或模板已变化，需重新选择目标并预览。": "Deck or template changed. Select a target and preview again.",
    "任务已更新或结束，请查询最新状态。": "The task changed or ended. Check its current status.",
    "当前任务已变化。": "The current task changed.",
    "请刷新任务后清理。": "Refresh the task before clearing it.",
    "任务已经处理，请刷新结果。": "Task already processed. Refresh the results.",
    "没有需要添加的笔记。": "No notes to add.",
    "内容、目标或重复状态有变化，请重新查看任务。": "Content, target or duplicates changed. Review the task again.",
    "笔记内容、标签、媒体或卡片已变化。请重新查询并核对差异，不会覆盖现有修改。":
        "The note, tags, media or cards changed. Reload and compare. Existing edits will be kept.",
    "草稿已变化，请先核对本版。": "Draft changed. Check this version first.",
    "交接内容已变化，请刷新后核对本次分享。": "Sharing details changed. Refresh and review this request.",
    "请确认本次是否附带偏好和方法。": "Choose whether to include preferences and methods this time.",
    "本课已暂停。请重新启用或选择通用偏好。": "Course paused. Enable it or choose general preferences.",
    "本版已更换题图，无法打开原证据。": "The question image has changed. The original is unavailable.",
    "请先返回原学习库核对最新草稿。": "Return to the original collection and check the latest draft.",
    "检测到重复，已取消选择，请重新核对。": "Duplicate detected and deselected. Review your choices.",
    "重复状态已变化，请核对草稿后重新修改。": "Duplicates changed. Check the draft before editing again.",
    "连接或牌组权限已变化，请核对原任务。": "The connection or deck access changed. Check the original task.",
    "连接或牌组权限已变化，已停止写入。请核对本批结果，不要重复提交。":
        "The connection or deck access changed. Saving stopped. Check the receipt before taking any further action.",
    "学习库或权限已变化，已停止写入。请核对本批结果，不要重复提交。":
        "The collection or access changed. Saving stopped. Check the receipt before taking any further action.",
    "有一份副本尚未确认，请刷新后重试。": "One copy is not confirmed yet. Refresh and retry.",
    "这份草稿已变化，请重新打开。": "Draft changed. Reopen it.",
    "请重新打开可用草稿。": "Reopen an available draft.",
    "未找到这道题。": "Question not found.",
    "本次预览卡片或图片太多，请拆成较小批次。": "Too many cards or images to preview. Split into smaller batches.",
    "修订请求已失效或已有新版本，请重新打开草稿核对。": "Request expired or superseded. Reopen the draft.",
    "选中项修订请求已变更或过期。请回到本版审核重新选择。":
        "Revision request changed or expired. Reselect notes in this version.",
    "勾选范围或授权已变。请核对当前题目后重新选择。": "Selection or access changed. Review and reselect.",
    "请先核对本次选择的试学标记。": "Check the selected trial marks first.",
    "请在当前草稿勾选需要修改的条目。": "Select notes to edit in the current draft.",
    "请选择现有的普通牌组。": "Choose an existing standard deck.",
    "请核对随卡图片的图证区域。": "Check the evidence regions on the attached image.",
    "图片文件名冲突，请检查媒体。": "Image filename conflict. Check your media.",
    "换题交接已结束或权限已变化。请回到原学习库重新交接。":
        "Practice request ended or access changed. Share again from the original collection.",
    "原题、题图或模板已变化。请回到原题核对后重新发起。":
        "Original question, image or template changed. Check the original and try again.",
    "这道题有未保存的修改或勾选。请先保存并核对，再换一道。":
        "Save and check your edits or selections before trying another question.",
    "当前仅支持单向问答和学习卡，不改变反向、填空或遮挡结构。":
        "Only Basic and Study Card notes support variations. Reverse, cloze and mask structures stay unchanged.",
    "本次课程方法或授权已变化。请重新核对后分享。": "Course methods or access changed. Review before sharing.",
    "请先撤回现有交接，或重新选择原题。": "Withdraw the current request or select the original again.",
    "请分别确认图片、方法与发现范围。": "Confirm access to images, methods and discovery separately.",
    "本课方法未获授权。请先核对课程绑定或项目交接，也可仅分享题目。":
        "Course methods are not authorized. Check the course link or project access, or share just the question.",
    "原任务已清理。请选择“另存独立副本”，旧编号不会复用。":
        "The old project was removed. Choose Save an independent copy to use a new ID.",
    "这份待办已存入其他课程。可另存独立副本，原任务和共享状态不变。":
        "This note is in another course. Save an independent copy to keep that project and its sharing unchanged.",
    "原任务仍在共享。可先撤回共享，或另存独立副本。":
        "The original project is shared. Stop sharing it first or save an independent copy.",
    "原任务已暂停。请先恢复或另存独立副本。":
        "The original project is paused. Resume it or save an independent copy.",
    "请选择本机的手机待办 JSON（UTF-8，最多 64 KiB），仅含版本、学科、目标和纯文字。":
        "Choose a local UTF-8 phone note (JSON, up to 64 KiB) with only the format, subject, goal and plain text.",
    "请移除链接、媒体和标记。比较符两侧留空格，或写成“小于”“大于”。":
        'Remove links, media and markup. Put spaces around comparison signs or write "less than" or "greater than".',
    "课程已停用或已变化。请重新选择课程。": "Course disabled or changed. Choose a course again.",
    "目标任务或共享状态已变化。请刷新后重新核对。":
        "The project or its sharing changed. Refresh and review it again.",
    "已有同名任务，请改用追加。": "A project with this name exists. Choose Append instead.",
    "内容可能含本机路径、接口或凭证，请删除后重试。":
        "Remove local paths, endpoints or credentials and try again.",
    "请在本机预裁或缩小副本（例如 3000 × 2000），每边最多 8192 像素，总计最多 800 万像素。":
        "Crop or resize a copy locally (e.g. 3000 × 2000). Maximum 8192 pixels per side and 8 megapixels total.",
    "仅支持完整的 PNG 或 JPEG 静态图片。请在本机将 HEIC、WebP 等导出为 PNG 或 JPEG，不能只改扩展名。":
        "Use a still PNG or JPEG. Export HEIC, WebP or other formats locally as PNG or JPEG. "
        "Renaming the extension will not convert the image.",
    "请框选题图，保留必要的坐标、单位和图例。":
        "Select part of the image, keeping axes, units and legend.",
    "单张图片不能超过 4 MiB，请在本机预裁或缩小副本。":
        "Crop or resize a copy locally to 4 MiB or less.",
    "无损转为 PNG 后超过 4 MiB。请裁出重点区域，保留标注和细线。":
        "The converted PNG exceeds 4 MiB. Crop locally, preserving labels and fine lines.",
    "请先处理或撤回正在等待的局部修订。": "Resolve or withdraw the pending revision first.",
    "请选择本次练习结果。": "Choose the outcome of this exercise.",
    "这次练习已变化，请刷新后继续。": "This exercise changed. Refresh to continue.",
    "计划已变化或暂停。请先核对任务进度。": "The plan changed or paused. Check task progress first.",
    "学习计划已更新，请先查看最新进度。保留原有草稿，只继续未完成的部分。":
        "Study plan updated. Check progress and continue unfinished work only. Existing drafts are kept.",
}


def problem_text(message: str) -> str:
    return _PROBLEMS.get(message, message) if current_language() == "en" else message


_STUDY_STATES = {
    "pending": "To draft", "failed": "Retry", "draft": "Awaiting review", "done": "Saved",
    "visit": "Revisit source", "explain": "Explanation only", "skip": "Skip",
    "partial": "Partially complete", "uncertain": "Verify", "cancelled": "Cancelled",
    "writing": "Check write status", "excluded": "Excluded",
}


def study_state(state: str, default=None) -> str:
    from ..agent.study_plan import STATES
    fallback = default if default is not None else state
    return ui(STATES.get(state, fallback), _STUDY_STATES.get(state, fallback))


_SCOPE_LABELS = {
    "原位修订": "Revise in place", "排除": "Exclude", "题面重复": "Duplicate prompt",
    "新增": "New", "原位更新": "Update in place", "已排除": "Excluded", "已覆盖": "Covered",
    "重复跳过": "Duplicate skipped", "待确认": "Pending", "冲突": "Conflict", "结构变化": "Structure changed",
}


def scope_label(reason: str) -> str:
    """Display only. Keep the omission identifiers used for counting and filtering."""
    return ui(reason, _SCOPE_LABELS.get(reason, reason))


_MARK_LABELS = {
    "题意不清": "Unclear", "能猜对": "Guessable", "理由没懂": "Reasoning",
    "太长": "Too long", "已经会了": "Already know", "自定义意见": "Other",
}


def mark_label(reason: str) -> str:
    return ui(reason, _MARK_LABELS.get(reason, reason))


_PREFERENCES = {
    "field": {"front": "Front", "back": "Back", "extra": "Extra"},
    "feedback": {"题意不清": "Unclear", "答案太长": "Answer too long", "条件遗漏": "Missing condition",
                 "依据过时": "Outdated evidence", "难度不合适": "Difficulty", "其他": "Other"},
    "method_field": {"scope": "Scope", "instructions": "Instructions", "avoid": "Before", "example": "After",
                     "source": "Source", "check": "Check", "exceptions": "Exceptions", "inputs": "Inputs"},
    "task_option": {"purpose": "Goal", "direction": "Focus", "topic": "Keyword"},
    "method": {"concept": "Concepts", "formula": "Math and engineering",
               "language": "Language", "visual": "Images and charts"},
    "level": {"beginner": "Beginner", "familiar": "Familiar", "advanced": "Advanced"},
    "direction": {"recognition": "Recognition", "recall": "Active recall",
                  "application": "Application", "expression": "Expression"},
    "detail": {"short": "Brief", "standard": "Standard", "detailed": "Detailed"},
    "scope": {"course": "Course", "global": "General", "once": "Trial"},
    "purpose": {"exam": "Exam prep", "understand": "Learn basics"},
    "evidence": {"quote": "Quote", "summary": "Summary", "derived": "Derivation",
                 "uncertain": "Unverified", "image": "Image"},
    "origin": {"project": "Matches project section", "agent": "Matches assistant source",
               "workbench": "Matches workspace material", "editor": "User-provided excerpt",
               "excerpt": "Workspace excerpt", "image": "Original image linked"},
}


def preference_label(key, value, fallback):
    """Translate enum captions by stable code. Free text has no entry here."""
    return ui(fallback, _PREFERENCES.get(key, {}).get(value, fallback))


# Only captions created by the review UI go through this table. In particular
# never search and replace the finished card, the quote, or user feedback.
_REVIEW = {
    "题面": "Question", "答案": "Answer", "补充": "Extra", "选入本批": "Include",
    "图片、图注或关联来源": "Image, caption or source", "图片": "Image", "图片说明": "Caption",
    "来源": "Source", "反向卡": "Reverse card", "正向卡": "Forward card", "遮挡框": "Masks",
    "正向": "Forward", "反向": "Reverse", "遮挡 ": "Mask ", "挖空 c": "Cloze c",
    "已更新": "Updated", "已写入": "Added", "已跳过": "Skipped", "失败": "Failed", "未尝试": "Not attempted",
    "待核对": "Verify", "未写入": "Unsaved", "当前一致": "Matches now", "之后有修改": "Edited since",
    "图片缺失或已变化": "Image missing or changed", "之后已删除或撤销": "Deleted or undone",
    "原笔记已不存在": "Original note replaced", "卡片或类型有变化": "Cards or type changed",
    "已移动牌组": "Deck changed", "已移除追踪标签": "Tracking tag removed", "当前内容未核实": "Not verified",
    "先行作答": "Independent answer", "依据位置": "Source location", "理由": "Reason",
    "最小修改": "Suggested edit", "未覆盖": "Not checked", "Agent 声明的范围": "Scope reported by the assistant",
    "同一会话": "Same chat", "另一上下文": "Separate context", "建议保留": "Keep",
    "建议修改": "Revise", "不确定": "Uncertain", "可选调整": "Optional", "事实或计算": "Fact or calculation",
    "条件遗漏": "Missing condition", "依据不足": "Unsupported", "引用缺失": "Missing citation",
    "答非所问": "Off topic", "目标偏离": "Goal mismatch", "记忆负担": "Too much to recall",
    "可选润色": "Optional polish", "无法判断": "Unknown", "内容重复": "Duplicate", "前后不一致": "Inconsistent",
    "全文": "Full text", "摘录": "Excerpt", "无原文": "No source", "查看原图与依据": "Show image and source",
    "请核对": "Check", "相关原文": "Relevant source", "仅摘录，未读全文": "Excerpt only",
    "未查文字": "Text not checked", "未声明": "Unspecified", "实际声明范围": "Reported scope",
    "改动": "Changes", "请重新核对": "Check again", "未能核实": "Unverified",
    "Agent 提醒": "Assistant note", "建议": "Suggestion", "本地提示": "Local check",
    "原题材料": "Original material", "依据": "Evidence", "清晰度": "Clarity", "目标": "Goal",
    "文字线索": "Text cues", "请复核": "Review", "缺依据": "Missing source", "未触发提示": "No flag",
    "未检查": "Unchecked",
}


def review_label(caption):
    return ui(caption, _REVIEW.get(caption, caption)) if caption else caption
