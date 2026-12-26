"""Give the user a short instruction, never automatic clipboard access."""
from .ui_locale import ui
from datetime import datetime

from aqt.qt import (QApplication, QDialog, QHBoxLayout, QLabel, QPlainTextEdit,
                    QPushButton, Qt, QTimer, QVBoxLayout)

from .course_surface import prepare


def short_prompt(handoff):
    action = {"project": ui("继续我在 Anki 开放的学习任务", "continue the study task I shared in Anki"), "selection": ui("只改我刚在 Anki 标的题", "revise only the questions I marked in Anki"),
              "feedback": ui("按我在 Anki 的反馈改原卡", "revise the original card using my Anki feedback"), "review": ui("复核我在 Anki 选的题，先独立作答", "review the questions I selected in Anki, first answering independently")}[handoff["kind"]]
    code = "" if handoff["discover"] else ui(f'（短码 {handoff["code"]}）', f" (code {handoff['code']})")
    return ui(f"请用 AnkiForge {action}{code}。", f"Use AnkiForge to {action}{code}.")


def deadline(handoff):
    stamp = datetime.fromisoformat(handoff["expires_at"]).astimezone()
    return ui(f'短码 {handoff["code"]}  ·  {stamp:%H:%M:%S} 到期',
        f"Code {handoff['code']}  ·  Expires {stamp:%H:%M:%S}")


class Instructions(QDialog):
    def __init__(self, parent, title, prompt, info, *, handoff=None):
        super().__init__(parent)
        self.setWindowTitle("AnkiForge AI · " + title)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        prepare(self)
        self.resize(565, 355)
        body = QVBoxLayout(self)
        body.setContentsMargins(26, 23, 26, 20)
        body.setSpacing(14)
        head = QLabel(title)
        head.setProperty("af", "title")
        body.addWidget(head)
        description = QLabel()
        description.setTextFormat(Qt.TextFormat.PlainText)
        description.setWordWrap(True)
        description.setText(info)
        body.addWidget(description)
        from .agent_controller import isolated_route
        route = isolated_route()
        self.short = short_prompt(handoff) if handoff else prompt
        if route:
            self.short += "\n\n" + route
            prompt += "\n\n" + route
            self.resize(602, 510)
        if handoff:
            request = QLabel(short_prompt(handoff) if route else self.short)
            request.setWordWrap(True)
            request.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            request.setProperty("af", "quote")
            body.addWidget(request)
            body.addWidget(QLabel(deadline(handoff)))
            access = ui("当前连接可发现此请求。", "Discoverable on the current connection. ") if handoff["discover"] else ui("仅凭短码接手。", "Requires the short code. ")
            hint = QLabel(access + ui("换版或断开连接后失效，关闭窗口不会撤回。",
                "Access expires on revision or disconnection. Closing this window does not revoke it."))
            hint.setWordWrap(True)
            body.addWidget(hint)
            body.addStretch()
        self.prompt = QPlainTextEdit()
        self.prompt.setPlainText(prompt)
        self.prompt.setReadOnly(True)
        self.prompt.setAccessibleName(ui("粘贴到已有 Agent 的指令", "Instructions for your assistant"))
        body.addWidget(self.prompt, 1)
        self.prompt.setVisible(not handoff or bool(route))
        if handoff and route:
            self.prompt.setPlainText(route)
            self.prompt.setAccessibleName(ui("将附上的独立工具路径", "Included tool paths"))
        self._full_prompt = prompt
        bar = QHBoxLayout()
        body.addLayout(bar)
        self.status = QLabel("" if handoff else ui("需发送给已接入的助手。", "Send to your connected assistant."))
        self.status.setProperty("af", "muted")
        self.status.setWordWrap(True)
        bar.addWidget(self.status, 1)
        if handoff:
            self.full = QPushButton(ui("复制完整指令", "Copy full instructions"))
            self.full.setProperty("af", "quiet")
            self.full.clicked.connect(lambda: self._copy(full=True))
            bar.addWidget(self.full)
            self.expiry = QTimer(self)
            self.expiry.setTimerType(Qt.TimerType.PreciseTimer)
            self.expiry.setSingleShot(True)
            self.expiry.timeout.connect(self._expired)
            remaining = datetime.fromisoformat(handoff["expires_at"]).timestamp() - datetime.now().timestamp()
            self.expiry.start(max(0, int(remaining * 1000)))
        done = QPushButton(ui("关闭", "Close"))
        done.clicked.connect(self.accept)
        bar.addWidget(done)
        self.copy = QPushButton(ui("复制短句", "Copy prompt") if handoff else ui("复制指令", "Copy instructions"))
        self.copy.setProperty("af", "primary")
        self.copy.clicked.connect(self._copy)
        bar.addWidget(self.copy)

    def _expired(self):
        self.copy.setEnabled(False)
        self.full.setEnabled(False)
        self.status.setText(ui("已到期，请重新交接。", "Expired. Share again."))

    def _copy(self, _checked=False, *, full=False):
        QApplication.clipboard().setText(self._full_prompt if full else self.short)
        self.status.setText(ui("已复制，未发送", "Copied, not sent"))


def project_prompt(p):
    return (ui(f'请用 AnkiForge 继续学习任务 {p["id"]} 第 {p["version"]} 版。查 capabilities 和 project 的 status，版本不符即停。'
            "按本次交接提供的目标、范围、要求与实际卡数上限做下一批，不补取未附带的偏好。按节读取原文，图证要取原图，"
            "先核对并按需改进未完成的计划，保留已送审和我手改的内容。"
            "用 project 的 draft 提交并说明轻量检查范围，在 Anki 打开审核，等我确认。",
        f"Use AnkiForge to resume project {p['id']} version {p['version']}. Check capabilities and project status. Stop if the version differs. Use the goal, scope, settings and card limit in this handoff. Do not fetch omitted preferences. Read sources by section and retrieve original images for visual evidence. Check and improve unfinished plans as needed. Preserve submitted drafts and my edits. Submit via project draft, describe the scope of the basic checks, open review in Anki and wait for my confirmation."))


def batch_prompt(task):
    return (ui(f'请用 AnkiForge 读取草稿 {task["id"]} 的勾选项修订要求（project 的 selection，'
            f'version={task["version"]}）。指令过期或版本不符就停止，不要自行切换版本。'
            "按这次要求提交 revise，带回 selection 和当前版本，只改所选项的题面或核心答案，"
            "保留手写补充、来源、图片和卡数。没有依据的改动请注明待判断。修改后复查并在 Anki 打开。",
        f"Use AnkiForge to read the selected revision request for draft {task['id']} via project selection, version={task['version']}. Stop on expiry or version mismatch. Do not switch versions. Submit revise with the selection and current version. Change only the selected prompts or core answers. Preserve personal notes, sources, images and card counts. Flag unsupported changes, recheck and open in Anki."))
