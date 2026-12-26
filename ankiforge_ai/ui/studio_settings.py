"""Connection and separate, local permission controls for the desktop task window."""
from __future__ import annotations

from .ui_locale import ui
import json
import re
import sys

from aqt import appVersion
from aqt.qt import (QApplication, QComboBox, QFrame, QLineEdit, QListWidget, QPushButton,
                    QScrollArea, QTimer, QVBoxLayout, QWidget, Qt, sip)

from .learning_theme import colors, dark_mode, qt_style
from .learning_widgets import button, label, row
from .studio import icon, vector
from .studio_appearance import watch


def course_status(service):
    """Only report the current deck's saved quick-draft binding, not project access."""
    state = service.learning_library()
    current = state["deck_id"]
    link = next((b for b in state["bindings"] if b["deck_id"] == current), None)
    course = link and next((p for p in state["profiles"] if p["id"] == link["course"]), None)
    deck = next((d["name"] for d in state["decks"] if d["id"] == current), "")
    if not course:
        return ui("未绑定课程", "No linked course") if deck else ui("未选择普通牌组", "No standard deck selected"), deck
    status = (ui("已暂停", "Paused") if not link["enabled"] or not course["enabled"] else
              ui("已允许分享", "Sharing allowed") if link["share"] else ui("仅本机", "Local only"))
    return f'{course["name"]} · {status}', deck


def interpret(text, version):
    """Read an optional doctor result locally. Never use pasted values to grant access."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict) or type(data.get("connected")) is not bool:
        if isinstance(data, dict) and data.get("error") == "connection_failed":
            return ui("检查未连通。开启本机连接后，用同一系统账户重试。",
                "Connection failed. Enable the local connection and retry under the same operating system account.")
        return ui("请只粘贴 doctor 输出的完整 JSON。", "Paste only the full JSON output from doctor.")
    if not data["connected"]:
        return ui("检查未连通。开启本机连接后，用同一系统账户重试。",
            "Connection failed. Enable the local connection and retry under the same operating system account.")
    if data.get("version") != version:
        return ui("插件版本不一致。请确认打开的是这份 Anki，并使用同版技能包。",
            "Add-on version mismatch. Check the Anki installation and use a matching skill package.")
    if data.get("mcp_ready") is False:
        return ui("MCP 环境不兼容。可直接用 Python CLI 制卡，或按下方版本修复依赖。",
            "Incompatible MCP environment. Use the Python CLI or install the versions below in your external environment.")
    if data.get("mcp_ready") is True:
        return ui("检查通过，MCP 依赖可用。请让已有助手实际调用一次检查工具。",
            "MCP dependencies are ready. Ask your assistant to run a real tool check.")
    return ui("本次 CLI 检查通过，未检查 MCP 环境。", "CLI check passed. MCP environment was not checked.")


def theme(window):
    def apply(dark):
        p = colors(dark)
        window.setStyleSheet(qt_style(dark) + """
            QTabWidget::pane { border:0; }
            QTabWidget::tab-bar { left:0; }
            QTabBar::tab { padding:9px 12px; font-size:15px; }
            QScrollArea#connection, QScrollArea#connection > QWidget > QWidget { background:%(bg)s; }
            QPushButton[settingRow="true"] { text-align:left; font-size:16px; font-weight:600;
                background:transparent; color:%(text)s; border:1px solid transparent; padding:7px 2px; }
            QPushButton[settingRow="true"]:hover { background:%(side)s; }
            QPushButton[settingRow="true"]:focus { border-color:%(accent)s; }
            QLabel[settingValue="true"] { color:%(muted)s; font-size:15px; }
        """ % p)
        window.logo.setPixmap(vector("brand", p["text"], 28))
        window.access.refresh_icons()
        window.access.update_status()

    apply(dark_mode())
    watch(window, apply)


class ScopePicker(QComboBox):
    deck_name_role = Qt.ItemDataRole.UserRole + 1

    def __init__(self, toggle):
        super().__init__()
        self.toggle = toggle
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setAccessibleName(ui("允许本次连接查询的牌组", "Deck this connection can search"))

    def setFocus(self, *args):
        self.toggle.setChecked(True)
        super().setFocus(*args)

    def wheelEvent(self, event):
        event.ignore()


class Access(QScrollArea):
    def __init__(self, host, info):
        super().__init__()
        self.host, self.info = host, info
        self.local = getattr(host.owner, "fixed_lesson", None) is not None
        self.folds = []
        self.setObjectName("connection")
        self.setWidgetResizable(True)
        setup = QWidget()
        self.setWidget(setup)
        self.form = QVBoxLayout(setup)
        self.form.setContentsMargins(6, 20, 10, 16)
        self.form.setSpacing(8)
        self.title = label("", "hero")
        self.form.addWidget(self.title)
        host.activity = label("")
        host.activity.setProperty("settingValue", True)
        self.form.addWidget(host.activity)
        self.form.addSpacing(2)
        host.toggle = button("", host.connection)
        host.ask = button(ui("查看检查短句", "Check prompt"), host._setup)
        host.begin = button(ui("查看制卡短句", "First card prompt"), host._begin, "ink")
        self.actions = row(host.begin, host.ask, host.toggle, None)
        self.form.addLayout(self.actions)
        self.form.addSpacing(14)
        for title, content in () if self.local else (
                (ui("连接", "Connection"), ui("牌组名、模板、全局偏好与已知编号的任务",
                  "Deck names, note types, general preferences and tasks with known IDs")),
                (ui("课程", "Course"), ui("允许共享后才提供本课方法、备注和偏好",
                  "Methods, notes and preferences only for a shared course")),
                (ui("材料", "Material"), ui("依本次选择提供章节或随卡图",
                  "Only the sections or card image you choose"))):
            key = label(title, "lead", wrap=False)
            self.form.addLayout(row(key, (label(content), 1)))
        self.form.addSpacing(6)
        self.rule()
        host.settings = button(ui("课程与方法", "Course methods"), host._course_settings, "quiet")
        host.settings.setProperty("settingRow", True)
        self.course = label(ui("正在读取…", "Loading…"))
        self.course.setProperty("settingValue", True)
        self.course.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.form.addLayout(row(host.settings, (self.course, 1)))
        host.scope_summary = label("")
        host.scope_summary.setProperty("settingValue", True)
        host.scope_summary.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.revoke = button(ui("撤销", "Revoke"), lambda: host.scope.setCurrentIndex(0), "ghost")
        host.permission, scope = self.fold(ui("旧卡查询", "Search existing notes"), host.scope_summary, self.revoke)
        self.boundary = label()
        scope.addWidget(self.boundary)
        host.scope = ScopePicker(host.permission)
        host.scope.currentIndexChanged.connect(host._change_scope)
        scope.addWidget(host.scope)

        host.templates, styles = self.fold(ui("卡片模板", "Note types"), offline=True)
        host.models = QListWidget()
        host.models.setWordWrap(True)
        host.models.setMinimumHeight(112)
        host.models.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        styles.addWidget(host.models)
        host.create_study = button(ui("创建 AnkiForge 学习卡 3…", "Create AnkiForge Study Card 3…"), lambda: host._create_basic(study=True))
        host.create_study.setToolTip(ui("分开显示核心回答、推导与依据。现有模板与笔记不变。",
            "Show the answer, reasoning and evidence separately. Existing templates and notes stay unchanged."))
        host.create_model = button(ui("创建独立的 AnkiForge Basic…", "Create a separate AnkiForge Basic…"), host._create_basic)
        styles.addWidget(host.create_study)
        host.create_portable = button(ui("创建 AnkiForge 随身卡 8…", "Create Pocket Card 8…"),
                                      lambda: host._create_basic(study=True, study_version=8))
        host.create_portable.setToolTip(ui("分段看图，翻面后可回看原页。手机显示待实机确认，旧卡不变。",
            "Read wide figures in sections. Mobile display awaits device checks. Existing cards stay unchanged."))
        styles.addWidget(host.create_portable)
        styles.addWidget(host.create_model)
        host.diagnostics, diagnostic = self.fold(ui("连接诊断", "Connection diagnostics"))
        self.diagnostic = label("")
        diagnostic.addWidget(self.diagnostic)
        self.tools = label("")
        diagnostic.addWidget(self.tools)
        self._tools()
        self.copy = button(ui("复制脱敏诊断", "Copy redacted report"), self.copy_report)
        self.copy.setMinimumWidth(122)
        host.locate = button(ui("选择技能文件…", "Choose skill file…"), host._choose_skill, "quiet")
        diagnostic.addLayout(row(self.copy, host.locate, None))
        diagnostic.addWidget(label(ui("在技能包的 ankiforge/scripts 目录检查。每次检查都会产生一次工具访问。",
            "Run from ankiforge/scripts in the skill package. Each check counts as one tool request.")))
        python = "python3" if sys.platform == "darwin" else "python"
        for command in (f"{python} forge.py doctor", f"{python} forge.py doctor --mcp"):
            value = label(command)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            diagnostic.addWidget(value)
        self.input = QLineEdit()
        self.input.setMaxLength(4096)
        self.input.setPlaceholderText(ui("仅本机解读 doctor 结果", "Interpret doctor results locally"))
        self.input.setAccessibleName(ui("解读 doctor 输出，不改变授权", "Read doctor output without changing permissions"))
        check = button(ui("解读", "Interpret"), self.read_report)
        diagnostic.addLayout(row((self.input, 1), check))
        self.result = label("", "accent")
        self.result.hide()
        diagnostic.addWidget(self.result)
        diagnostic.addWidget(label(ui("CLI 需要 Python 3.9+。MCP 需要 Python 3.10+、mcp 1.30.0 和 jsonschema 4.26.0。"
                                   "请勿分享连接文件。",
            "CLI requires Python 3.9+. MCP requires Python 3.10+, mcp 1.30.0 and jsonschema 4.26.0. Keep the connection file private.")))
        self.rule()
        self.form.addStretch()

    def rule(self):
        line = QFrame()
        line.setProperty("af", "hairline")
        self.form.addWidget(line)

    def fold(self, title, summary=None, action=None, *, offline=False):
        if not self.local or offline:
            self.rule()
        toggle = QPushButton(title)
        toggle.setProperty("settingRow", True)
        toggle.setAutoDefault(False)
        toggle.setCheckable(True)
        self.folds.append(toggle)
        panel = QWidget()
        body = QVBoxLayout(panel)
        body.setContentsMargins(6, 2, 6, 12)
        body.setSpacing(10)

        def show(on):
            icon(toggle, "down" if on else "right", size=17)
            panel.setVisible(on)
            if on:
                QTimer.singleShot(0, lambda: self.ensureWidgetVisible(panel, 0, 6)
                                  if not sip.isdeleted(self) else None)

        toggle.toggled.connect(show)
        if summary is None:
            self.form.addWidget(toggle)
        else:
            self.form.addLayout(row(toggle, (summary, 1), action))
        self.form.addWidget(panel)
        panel.hide()
        return toggle, body

    def refresh_icons(self):
        icon(self.host.settings, "methods", size=17)
        for fold in self.folds:
            icon(fold, "down" if fold.isChecked() else "right", size=17)

    def show_course(self, status):
        text, deck = status
        self.course.setText(text)
        self.course.setToolTip(ui(f"快制卡 · {deck}\n{text}", f"Quick cards · {deck}\n{text}") if deck else text)

    def show_scope(self):
        host = self.host
        granted = bool(host.owner.allowed_deck)
        name = host.scope.currentData(host.scope.deck_name_role) or ""
        host.scope_summary.setText(ui("仅限 ", "Only ") + name if granted else ui("已撤销", "Revoked") if host.revoked else ui("未授权", "No access"))
        self.revoke.setVisible(granted)
        self.diagnostic.setText(self.report())

    def report(self):
        owner = self.host.owner
        phase = ui("工具已访问", "Tool accessed") if owner.bridge and owner.last_rpc else ui("等待访问", "Waiting") if owner.bridge else ui("未开启", "Off")
        version = str(self.info["version"])
        stamp = str(self.info.get("runtime_sha256", ""))
        identity = stamp[:10] if re.fullmatch("[0-9a-f]{64}", stamp) else ui("源码", "Source")
        access = ui("已允许", "Allowed") if owner.allowed_deck else ui("关闭", "Off")
        return (f"AnkiForge {version} · {identity}    Anki {appVersion}\n" +
                ui(f"本机连接 · {phase}    旧卡查询 · {access}",
                   f"Local connection · {phase}    Existing notes · {access}"))

    def copy_report(self):
        QApplication.clipboard().setText(self.report())
        self.copy.setText(ui("已复制，未发送", "Copied, not sent"))
        QTimer.singleShot(1800, lambda: self.copy.setText(ui("复制脱敏诊断", "Copy redacted report")) if not sip.isdeleted(self) else None)

    def read_report(self):
        text = self.input.text()
        self.result.setText(interpret(text, self.info["version"]))
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            data = None
        self._tools(data)
        self.input.clear()
        self.result.show()
        QTimer.singleShot(0, lambda: self.ensureWidgetVisible(self.result) if not sip.isdeleted(self) else None)

    def _tools(self, data=None):
        # A doctor report reflects the external interpreter at that moment.
        # A local ping is never evidence of registration in a client.
        ok = (isinstance(data, dict) and data.get("connected") is True and
              data.get("version") == self.info["version"])
        unknown, yes = ui("未核实", "Unknown"), ui("可用", "Ready")
        sdk = data.get("mcp_ready") if isinstance(data, dict) else None
        state = yes if sdk is True else ui("不匹配", "Mismatch") if sdk is False else unknown
        self.tools.setText(ui(f"Anki 已开启    CLI {yes if ok else unknown}    SDK {state}\n客户端登记 {unknown}",
                              f"Anki running    CLI {yes if ok else unknown}    SDK {state}\nClient registration {unknown}"))

    def unavailable(self):
        self.title.setText(ui("无法开启本机连接", "Cannot enable the local connection"))
        self.host.activity.setText(ui("检查系统账户的目录写入权限和本机端口，再重试。",
            "Check folder permissions for your account and the local port, then try again."))

    def update_status(self):
        host = self.host
        if self.local:
            self.title.setText(ui("离线练习", "Offline lesson"))
            host.indicator.setText(ui("○  仅限本机", "○  Local only"))
            host.activity.setText(ui("本次练习不连接助手。要接续聊天，请在独立测试环境安装插件与配套工具。",
                                     "To use your assistant, install the add-on and tools in a separate test environment."))
            for control in (host.toggle, host.ask, host.begin, host.diagnostics, host.permission, host.scope_summary):
                control.hide()
                control.setEnabled(False)
            self.show_scope()
            return
        listening = bool(host.owner.bridge)
        seen = listening and bool(host.owner.last_rpc)
        p = colors(dark_mode())
        host.indicator.setText(ui("●  工具已访问", "●  Tool accessed") if seen else ui("●  本机已开启", "●  Local connection on") if listening else ui("○  本机未开启", "○  Local connection off"))
        host.indicator.setStyleSheet("color:" + p["good" if seen else "muted"])
        self.title.setText(ui("开始做一张卡", "Create your first card") if seen else ui("等待首次访问", "Waiting for first request") if listening else
                           ui("本机连接已断开", "Local connection closed") if host.disconnected else ui("接入已有助手", "Connect your assistant"))
        host.activity.setText(
            ui("把制卡短句和材料发给助手，收到草稿后即可试学。",
                "Send the first card prompt and material to your assistant. Try the draft when it arrives.") if seen else
            ui("把检查短句发给助手。若找不到工具，请在连接诊断中选择技能文件。",
                "Send the check prompt to your assistant. If it cannot find the tool, choose the skill file under Connection diagnostics.") if listening else
            ui("同一系统账户的程序可以连接。助手可能将你分享的内容发给模型，写入需你确认。",
               "Programs under your system account can connect. An assistant may send shared content to a model. You confirm writes."))
        host.toggle.setText(ui("断开", "Disconnect") if listening else ui("重新开启", "Reconnect") if host.disconnected else ui("开启本机连接", "Enable local connection"))
        host.ask.setEnabled(listening)
        host.ask.setVisible(listening)
        host.begin.setEnabled(seen)
        host.begin.setVisible(seen)
        host.ask.setText(ui("重新检查", "Check again") if seen else ui("查看检查短句", "Check prompt"))
        host.toggle.setToolTip(ui("断开本机连接并撤销本次查询权限", "Disconnect and revoke this session’s search access") if listening else "")
        for control, role in ((host.toggle, "quiet" if listening else "ink"),
                              (host.ask, "quiet" if seen else "ink")):
            if control.property("af") != role:
                control.setProperty("af", role)
                control.style().unpolish(control)
                control.style().polish(control)
        host.scope.setEnabled(listening)
        self.boundary.setText(ui("按关键词查阅题面、答案和补充。不含子牌组，断开即撤销。",
            "Search prompts, answers and extras by keyword. Excludes subdecks. Disconnecting revokes access.") if listening
                              else ui("先开启本机连接，再选择允许查询的牌组。", "Enable the local connection, then choose a deck to allow searches."))
        if not listening:
            host.scope.setCurrentIndex(0)
            host.permission.setChecked(False)
        self.show_scope()
