"""An isolated Windows lesson. Only smoke mode drives controls. No model or approval."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import traceback
import zipfile

if __package__:
    from .anki_desktop import Desktop, install, verify
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from anki_desktop import Desktop, install, verify

VERSION = "0.26.1"
SKILLS_VERSION = "1.9.0"

if __package__:
    from .sample_lesson import CARDS, COURSES, ENGLISH, IMAGE, PROB, MAIN, OPTIONS, Rehearsal, lesson, load_plots, checked_plots
else:
    from sample_lesson import CARDS, COURSES, ENGLISH, IMAGE, PROB, MAIN, OPTIONS, Rehearsal, lesson, load_plots, checked_plots

PROFILE = "12·26 临时体验"
TITLE = "AnkiForge AI  ·  12·26 临时库  ·  离线固定题  ·  退出后清除"


def seed_collection(col, base):
    from ankiforge_ai.agent import collection, templates
    if Path(col.path).resolve() != base / PROFILE / "collection.anki2" or col.note_count() or col.find_cards(""):
        raise RuntimeError("体验需要刚创建的空学习库。")
    decks = [col.decks.id(name) for name in COURSES]
    model = templates.create_basic(col, study=True, study_version=8)
    # One synthetic card, unrelated to approvals and trial progress.
    note = col.new_note(model)
    note.fields[:] = collection.fields(dict(schema=4, front="采样频率为 100 Hz，相邻采样点间隔多久？",
                                          back="10 毫秒。", extra="1 秒等于 1000 毫秒。1000 ÷ 100 = 10。"),
                                       plan=templates.analyze(model))
    col.add_note(note, decks[-1])
    col.decks.select(decks[-1])
    return decks, model["id"], note.card_ids()[0]


def seed_tasks(service, decks, model, plots):
    for key, deck in zip((ENGLISH, IMAGE, MAIN), decks, strict=True):
        result = lesson(service, key, deck, model, plots)
        if result["state"] != "draft" or result["preview_cards"] != 2 or result["problems"]:
            raise RuntimeError("固定草稿未能在空体验库还原。")
    assert not service.request(dict(op="capabilities"))["handoffs"]


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = p.add_mutually_exclusive_group(required=True)
    modes.add_argument("--interactive", action="store_true", help="手动体验，关闭临时 Anki 后清理")
    modes.add_argument("--smoke", action="store_true", help="离屏核对，只操作临时草稿")
    p.add_argument("--native-window", action="store_true", help="验收时使用真实 Windows 窗口及进程检查")
    p.add_argument("--development", action="store_true", help="仅供未冻结构建的离屏检查")
    for key in ("package", "skills"):
        p.add_argument("--" + key, type=Path, required=True)
    for key in ("addon-sha", "skills-sha"):
        p.add_argument("--" + key, required=True)
    p.add_argument("--out", type=Path, help="新建的离屏报告目录")
    args = p.parse_args(argv)
    if not __debug__ or args.smoke != bool(args.out) or (args.development and not args.smoke):
        p.error("须启用断言。--smoke 需要 --out 新目录。交互模式不可使用 --development 或 --out。")
    if args.native_window and not args.smoke:
        p.error("--native-window 仅供 --smoke 窗口核对。")
    for key in ("package", "skills", "out"):
        path = getattr(args, key)
        if path is not None:
            if str(path).replace("\\", "/").startswith("//"):
                p.error("请使用本机路径。")
            setattr(args, key, path.resolve())
    return args


def local_only(event, args):
    # Anki serves its own card media on loopback.
    if event in ("socket.bind", "socket.connect") and isinstance(args[1], tuple):
        if args[1][0] not in ("127.0.0.1", "::1", "localhost"):
            raise PermissionError("临时体验只允许访问本机。")
    if event == "socket.getaddrinfo" and args[0] not in ("127.0.0.1", "::1", "localhost", None):
        raise PermissionError("临时体验不使用外部服务。")


def verify_bundle(args):
    for path, expected in ((args.package, args.addon_sha), (args.skills, args.skills_sha)):
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected.lower():
            raise ValueError("交付包摘要不匹配，请核对插件和 Skills。")
    with zipfile.ZipFile(args.package) as z:
        marker = json.loads(z.read("build_info.json"))
        manifest = json.loads(z.read("manifest.json"))
    if (manifest.get("package") != "ankiforge_ai" or
            not re.fullmatch("[a-f0-9]{64}", str(marker.get("runtime_sha256")))):
        raise ValueError("插件标识或运行摘要不符合预期。")
    if not args.development and (manifest.get("version") != VERSION
            or manifest.get("human_version") != VERSION or marker.get("state") != "committed"
            or not re.fullmatch("[a-f0-9]{40}", str(marker.get("commit")))):
        raise ValueError(f"只接受已冻结的 {VERSION} AnkiForge 候选包。")
    with zipfile.ZipFile(args.skills) as z:
        required = {"ankiforge/SKILL.md", "ankiforge/scripts/forge.py", "ankiforge/scripts/forge_mcp.py",
                    "ankiforge/references/projects.md", "ankiforge/references/variation.md"}
        if not required.issubset(z.namelist()) or z.testzip():
            raise ValueError("缺少本版学习项目、CLI 或 MCP 文件。")
        for suffix in ("", "-concept", "-formula", "-language", "-visual"):
            name = "ankiforge" + suffix + "/SKILL.md"
            tag = SKILLS_VERSION
            if name not in z.namelist() or f'  version: "{tag}"' not in z.read(name).decode("utf-8").splitlines():
                raise ValueError(f"请使用 {VERSION} 随附的 Skills {SKILLS_VERSION}。")
    checked_plots()
    return marker


class Offline(Desktop):
    profile_name = PROFILE
    title_text = TITLE

    def start_isolated(self, marker):
        import aqt
        from aqt.qt import QFont, QFontDatabase
        assert "ankiforge_ai" not in sys.modules
        aqt.AnkiApp.KEY = "ForgeLesson-" + secrets.token_hex(16)
        self.app = aqt._run(["anki", "-b", str(self.base), "-p", self.profile_name, "-l", "zh_CN"], exec=False)
        assert self.app is not None
        assert self.app.platformName() == ("offscreen" if self.args.smoke
                                           and not self.args.native_window else "windows")
        self.report.update(qt_platform=self.app.platformName(),
                           device_pixel_ratio=self.app.primaryScreen().devicePixelRatio())
        if sys.platform == "win32":
            for face in ("msyh", "msyhbd"):
                QFontDatabase.addApplicationFont(f"C:/Windows/Fonts/{face}.ttc")
            for face in ("georgia.ttf", "georgiab.ttf", "NotoSerifSC-VF.ttf", "segoeui.ttf", "segoeuib.ttf"):
                if (path := Path("C:/Windows/Fonts") / face).is_file():
                    QFontDatabase.addApplicationFont(str(path))
            self.app.setFont(QFont("Microsoft YaHei", 10))
        self.mw = aqt.mw
        self.wait(lambda: self.mw.col and self.mw.isVisible(), "临时学习库启动")
        finish_opening(self.args)
        assert self.mw.pm.name == self.profile_name
        assert Path(self.mw.col.path).resolve() == self.base / self.profile_name / "collection.anki2"
        verify(self.args.package, self.base, self.report)
        from ankiforge_ai import __version__
        from ankiforge_ai.ui.agent_controller import active
        assert str(aqt.appVersion) == "26.11"
        assert (self.args.development or __version__ == VERSION) and self.report["build"] == marker
        self.controller = active()
        self.controller.link = self.link
        assert self.controller.path.parent.resolve() == self.base / self.profile_name
        assert not self.controller.bridge and not self.link.exists()
        self.mw.setWindowTitle(self.title_text)
        self.mw.windowTitleChanged.connect(lambda text: self.mw.setWindowTitle(self.title_text)
                                           if text != self.title_text else None)
        self.report.update(anki=aqt.appVersion, isolated=True, model_calls=0,
                           agent_connection=False, approval=False, human_result="unverified")

    def service(self, action):
        views, errors = [], []
        self.controller.run(action, views.append, errors.append)
        self.wait(lambda: views or errors, "准备临时课程", timeout=60)
        if errors:
            raise RuntimeError(errors[0])
        return views[0]

    def ready(self, d, version=0):
        self.wait(lambda: d._error or (d._ready and not d._busy and d.task["version"] > version),
                  "渲染草稿或回执")
        assert not d._error, d._error

    def home(self):
        from ankiforge_ai import _open_from_anki
        return _open_from_anki()

    def decorate(self, window):
        from ankiforge_ai.ui.learning_widgets import button, label, row
        if not hasattr(window, "demo_prob"):
            window.setWindowTitle(TITLE)
            window.demo_prob = button("概率练习", lambda: self.probability(window), "quiet")
            window.demo_exit = button("退出体验", self.mw.close, "quiet")
            line = row((label("示例练习   /   退出即清理", "muted"), 1),
                       window.demo_prob, window.demo_exit)
            line.setContentsMargins(18, 2, 12, 2)
            window.layout().insertLayout(0, line)

    def probability(self, window):
        def loaded(view):
            window.demo_prob.setEnabled(True)
            window.learning.open_task(view["id"], "trial" if view["state"] == "draft" else "review")

        def failed(message):
            from aqt.qt import QMessageBox
            window.demo_prob.setEnabled(True)
            QMessageBox.warning(window, "概率练习", message)

        window.demo_prob.setEnabled(False)
        self.controller.run(lambda service: lesson(service, PROB, self.probability_deck,
                                                    self.model, self.plots), loaded, failed)

    def install_controls(self):
        from aqt.qt import QAction
        from ankiforge_ai.ui.agent_controller import Controller
        from ankiforge_ai.ui import main_dialog

        # The Tools action and deck link also create a new window after close.
        # This subclass lives only in the disposable lesson process.
        owner = self

        class LessonWindow(main_dialog.MainDialog):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                owner.decorate(self)

        main_dialog.MainDialog = LessonWindow

        def offline(_owner):
            raise PermissionError("固定回放不启用助手连接。")

        self.controller.temporary_profile = True
        self.controller.fixed_lesson = Rehearsal(self.plots)
        Controller.connect = offline  # only in this disposable process
        action = QAction("返回体验工作台", self.mw)
        action.triggered.connect(lambda: self.home())
        self.mw.form.menuTools.addAction(action)
        present = self.controller.present

        def display(view, **kwargs):
            present(view, **kwargs)
            dialog = self.controller.windows.get(view["id"])
            if dialog is not None:
                dialog.setWindowTitle(TITLE)

        self.controller.present = display

    def smoke(self, window):
        from aqt.qt import QMenu, Qt
        from PyQt6.QtTest import QTest
        from ankiforge_ai.ui import studio_appearance as looks
        from ankiforge_ai.ui.variation_compare import ComparisonDialog
        page = window.learning
        studio = page.studio
        self.wait(lambda: page.loaded and not page.busy, "工作台")
        window.resize(1280, 804)
        self.capture(window, "home")
        assert not studio._pending and studio._target["resume"]["id"] == MAIN
        assert not studio.compose.isVisible() and not studio.starters.isVisible()
        assert len(studio.gallery.tiles) == 3 and not studio.next_study.isVisible()
        assert window.windowTitle() == TITLE
        import ankiforge_ai
        window.close()
        self.wait(lambda: ankiforge_ai._dialog_instance is None, "关闭工作台")
        ankiforge_ai._menu_action.trigger()
        window = self.wait(lambda: ankiforge_ai._dialog_instance, "从工具菜单重新打开")
        page = window.learning
        studio = page.studio
        self.wait(lambda: page.loaded and not page.busy and window.isVisible(), "重新打开工作台")
        assert window.windowTitle() == TITLE and window.demo_exit.isVisible() and window.demo_prob.isVisible()
        self.controller.show_tasks()
        settings = self.wait(lambda: self.controller.manager, "离线设置")
        self.wait(lambda: settings.isVisible() and settings.access.isVisible(), "离线设置打开")
        assert not settings.toggle.isVisible() and not settings.toggle.isEnabled() and not settings.ask.isVisible()
        self.capture(settings, "offline-settings")
        settings.close()
        self.wait(lambda: self.controller.manager is None, "离线设置关闭")
        self.report.update(fixed=[], native_menu_reopen=True, offline_actions=True)

        def draft(key):
            d = self.wait(lambda: self.controller.windows.get(key), key)
            self.ready(d)
            d.resize(1112, 752)
            assert d.mode == "trial" and not d.progress.back
            assert not d.on_request_batch and not d.on_share and not d.modes.buttons["edit"].isVisible()
            return d

        def close(dialog):
            dialog.close()
            self.settle(.5)
            self.wait(lambda: not page.busy, "返回工作台")

        def flip(d):
            d.trial.advance.click()
            self.wait(lambda: d.progress.back and d.trial.variation.isVisible()
                      and d.trial.variation.isEnabled(), "翻面")

        def measure(web, code, label):
            # Native Qt and the compositor can finish resizing on different
            # frames. Require the requested viewport and rendered contents.
            token = secrets.token_hex(8)
            web.eval("""(() => {
              requestAnimationFrame(() => requestAnimationFrame(() => {
                window.afLessonFrame='%s';
              }));
            })()""" % token)
            pending = [False]
            values = []

            def received(result):
                pending[0] = False
                if result:
                    values.append(result)

            def check():
                if values:
                    return values[0]
                if not pending[0]:
                    pending[0] = True
                    web.evalWithCallback("""(() => {
                      if (window.afLessonFrame!=='%s' || Math.abs(innerWidth-%d)>2 ||
                          Math.abs(innerHeight-%d)>2 || document.fonts.status!=='loaded') return;
                      %s
                    })()""" % (token, web.width(), web.height(), code), received)
                return None

            return self.wait(check, label)

        def exercise(parent, key, index, step, *, keep=False, narrow=False):
            parent.trial.variation.click()
            menu = self.wait(self.app.activePopupWidget, "换一道 · 本地选择")
            assert [a.text() for a in menu.actions()] == ["只改一处", "换个情境"]
            if step == "one":
                self.capture(menu, "choice")
            command = menu.actions()[index]
            QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(command).center())
            v = self.wait(lambda: next(iter(getattr(self.controller, "_variation_windows", {}).values()), None),
                          "换一道")
            assert not v.concern.isVisible() and not v.media.isVisible() and not v.discover.isVisible()
            v.resize(402 if narrow else 1112, 724 if narrow else 752)
            self.wait(lambda: v.practice and v.practice.ready and v.main.isEnabled(), "可独立作答")
            assert v.view["state"] == "ready" and not v.back and not v.view["handoff"]
            identity = OPTIONS[key][index]
            assert v.view["item"]["front"] == CARDS[identity]["front"]
            assert v.view["item"]["back"] == CARDS[identity]["back"]
            visible = []
            v.practice.web.evalWithCallback("document.querySelectorAll('.afs-answer,.afs-result,.af-review-note').length",
                                            visible.append)
            self.wait(lambda: visible, "题面隔离")
            assert visible == [0] and not v.original_view and not v.head.text()
            assert not parent.detail.isVisible() and parent.resume_exercise.isVisible()
            assert not any(s.isEnabled() for s in parent.trial.shortcuts)
            self.capture(v, step)
            if step == "one":
                v.response.setFocus()
                # Enter and Space in the answer are text, Tab goes to the flip action.
                from PyQt6.QtCore import QEvent
                from PyQt6.QtGui import QKeyEvent, QInputMethodEvent
                self.app.sendEvent(v.response, QInputMethodEvent("xian", []))
                event = QInputMethodEvent()
                event.setCommitString("先列下标，再算乘积。")
                self.app.sendEvent(v.response, event)
                QTest.keyClick(v.response, Qt.Key.Key_Space)
                QTest.keyClick(v.response, Qt.Key.Key_Return)
                saved = v.response.text()
                assert not v.back and saved == "先列下标，再算乘积。 \n"
                QTest.keyClick(v.response, Qt.Key.Key_Tab)
                target = v.focusWidget()
                assert target is v.main, getattr(target, "text", lambda: "")()
                QTest.keyClick(target, Qt.Key.Key_Space)
                assert v.back and v.response.text() == saved and v.response.isReadOnly()
                self.report["variant_keyboard"] = "answer → Tab → Space → reveal"
            else:
                v.main.click()
            self.wait(lambda: v.back and v.practice.ready and v.main.isEnabled(), "临时题答案")
            if step == "one":
                for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) * 3:
                    self.app.sendEvent(v.main, QKeyEvent(kind, Qt.Key.Key_Space,
                                       Qt.KeyboardModifier.NoModifier, " ", True, 3))
                assert v.back and not v.busy and v.view["state"] == "ready" and v.response.text() == saved
                assert v.mine.isVisible()
                QTest.mouseClick(v.mine, Qt.MouseButton.LeftButton)
                assert v.response.isHidden()
                QTest.mouseClick(v.mine, Qt.MouseButton.LeftButton)
                assert v.response.isVisible() and v.response.text() == saved
                self.report.update(variant_repeat_stopped=True, variant_ime_preserved=True)
            assert parent.detail.isVisible() and not parent.resume_exercise.isVisible()
            assert v.other.text() == "结束练习"
            self.capture(v, step + "-answer")
            self.report["fixed"].append([key, identity])
            if keep:
                v.main.click()
                self.wait(lambda: any(k.startswith("practice_") for k in self.controller.windows), "临时待审")
                taskid = next(k for k in self.controller.windows if k.startswith("practice_"))
                result = self.controller.windows[taskid]
                self.ready(result)
                assert not result.items[0]["selected"]
                result.set_mode("keep")
                self.wait(lambda: result.panel.isVisible() and not result.approve.isEnabled(), "待勾选")
                assert result.panel.summary.values["pending"] == 1
                assert result.panel.summary.values["excluded"] == 0 and result.approve.text() == "请先勾选"
                self.capture(result, "pending")
                close(result)
            else:
                if step == "one":
                    v.replace.click()
                    c = self.wait(lambda: v.findChild(ComparisonDialog), "核对改动")
                    self.wait(lambda: c.preview.ready and c.apply.isEnabled(), "差异排版")
                    math = measure(c.preview.web, """
                      const root=document.querySelector('main[data-render="ready"]');
                      if(!root) return;
                      const formulas=[...root.querySelectorAll('mjx-container')];
                      return {count:formulas.length,
                              visible:formulas.filter(el=>el.offsetHeight && el.offsetWidth).length,
                              fonts:[...document.fonts].filter(f=>f.status==='loaded').map(f=>f.family),
                              errors:!!root.querySelector('mjx-merror,[data-mjx-error]')};
                    """, "差异数学字体")
                    # Each complete pair and multiplication is independently typeset.
                    expected = sum(CARDS[k][side].count(marker) for k in (key, identity)
                                   for side in ("front", "back") for marker in (r"\(", r"\["))
                    assert math["visible"] == math["count"] == expected == 26 and not math["errors"], math
                    assert {"MJXTEX", "MJXTEX-I"} <= set(math["fonts"]), math
                    self.report["comparison"] = math
                    self.capture(c, "compare")
                    c.reject()
                if narrow:
                    assert v.other.isHidden() and v.leave.isVisible() and v.main.isVisible()
                    v.more.click()
                else:
                    assert v.other.isVisible()
                    v.other.click()
                menu = self.wait(lambda: next((w for w in v.findChildren(QMenu) if w.isVisible()), None),
                                 "选择结束")
                finish = next(a.menu() for a in menu.actions() if a.text() == "结束练习") if narrow else menu
                command = next(a for a in finish.actions() if a.text() == "直接结束")
                menu.close()
                command.trigger()
                self.wait(lambda: not self.controller._variation_windows, "临时练习结束")
            assert parent.progress.back and parent.items[parent.progress.current.note]["id"] == key

        studio.hero.action.click()
        d = draft(MAIN)
        assert d.progress.index == 0
        self.capture(d, "first")
        assert d.trial.scratch.isVisible()
        d.trial.scratch.setFocus()
        QTest.keyClick(d.trial.scratch, Qt.Key.Key_Space)
        assert not d.progress.back and d.trial.scratch.toPlainText() == " "
        d.trial.scratch.setPlainText("(−2, 1)   (0, −2)   (3, 3)\n1 × 1 + 2 × 4 + 4 × 3 = 21")
        flip(d)
        self.capture(d, "first-answer")
        exercise(d, "S1", 0, "one")
        exercise(d, "S1", 1, "transfer")
        assert "21" in d.trial.scratch.toPlainText()
        d.trial.advance.click()
        self.wait(lambda: d.progress.index == 1 and not d.progress.back, "第二题")
        self.capture(d, "second")
        close(d)

        def course(key):
            target = (studio._target or {}).get("resume", {})
            if target.get("id") == key:
                assert studio.hero.action.isVisible() and studio.hero.action.isEnabled()
                studio.hero.action.click()
            else:
                next(tile for tile in studio.gallery.tiles if tile.data["resume"].get("id") == key).click()
            return draft(key)

        d = course(IMAGE)
        for width, height in ((1112, 752), (1280, 804)):
            d.resize(width, height)
            self.settle(.25)
            dims = measure(d.web, """
              const trial = document.querySelector('article.current .side.shown');
              const ask = trial?.querySelector('.af-ask');
              const graph = trial?.querySelector('img');
              const zoom = trial?.querySelector('.afs-zoom summary');
              if (!ask || !graph?.naturalWidth || !zoom) return;
              return [innerWidth, innerHeight, ask.getBoundingClientRect().bottom,
                      graph.getBoundingClientRect().bottom, zoom.getBoundingClientRect().bottom];
            """, "图例与放大操作同屏")
            self.report.setdefault("graph_viewport", []).append(dims)
            assert min(dims[2:]) > 0 and max(dims[2:]) <= dims[1] + 1, dims
            self.capture(d, "eeg" if width == 1112 else "eeg-wide")
        flip(d)
        self.capture(d, "eeg-answer")
        exercise(d, "R1", 0, "negative")
        exercise(d, "R1", 1, "difference")
        d.trial.advance.click()
        self.wait(lambda: d.progress.index == 1 and not d.progress.back, "新图")
        looks.change(d, mode="dark", hero="planet")
        d.resize(400, 734)
        self.settle(.25)
        narrow = measure(d.web, """
          // Previous articles retain their last chosen side while hidden.
          const front=document.querySelector('article.current .side.shown');
          const graph=front?.querySelector('img');
          if(!graph?.naturalWidth || !front.querySelector('.af-ask')?.textContent.includes('C1′')) return;
          const bounds=graph.getBoundingClientRect();
          return [innerWidth, innerHeight, bounds.width, bounds.bottom];
        """, "窄窗题图宽度")
        assert narrow[0] >= 330 and narrow[2] >= narrow[0] * .9 and narrow[3] <= narrow[1], narrow
        self.report["narrow_graph"] = narrow
        self.capture(d, "pulse-phone")
        flip(d)
        self.capture(d, "pulse-phone-answer")
        d.resize(1280, 804)
        self.capture(d, "pulse")
        exercise(d, "P1", 1, "pulse-transfer")
        close(d)
        self.capture(window, "night")
        d = course(MAIN)
        assert d.progress.index == 1 and not d.progress.back
        self.capture(d, "resumed")
        looks.change(d, mode="light", hero="pine")
        flip(d)
        d.trial.advance.click()
        self.wait(lambda: d.mode == "keep" and d.approve.isEnabled(), "写入清单")
        from ankiforge_ai.ui.write_list import concise_title, question
        lead = d.items[0]
        headline = concise_title(question(lead, lead.get("faces") or []).split("\n", 1)[0])
        assert "(x ∗ h)[1]" in headline, headline
        self.report["checklist_first"] = headline
        self.capture(d, "keep")
        close(d)

        d = course(ENGLISH)
        self.capture(d, "english")
        flip(d)
        self.capture(d, "english-answer")
        exercise(d, "E1", 0, "spoken")
        d.trial.advance.click()
        self.wait(lambda: d.progress.index == 1 and not d.progress.back, "第二份报告")
        flip(d)
        exercise(d, "E3", 1, "reading", narrow=True)
        close(d)
        window.demo_prob.click()
        d = draft(PROB)
        self.capture(d, "probability")
        flip(d)
        self.capture(d, "probability-answer")
        d.resize(432, 702)
        self.capture(d, "probability-narrow")
        d.resize(1112, 752)
        exercise(d, "F2", 1, "dependence", keep=True)
        close(d)
        page.rail.controls["review"].click()
        self.wait(lambda: self.mw.state == "review" and self.mw.reviewer.card, "Anki 原生复习")
        assert self.mw.reviewer.card.id == self.fixture
        assert not window.isVisible()
        self.capture(self.mw, "native")
        self.mw.reviewer._showAnswer()
        self.settle(.5)
        assert self.mw.reviewer.state == "answer"
        self.capture(self.mw, "native-answer")
        self.mw.moveToState("deckBrowser")
        window = self.home()
        self.wait(lambda: window.isVisible(), "返回工作台")
        assert self.query(lambda col: col.note_count() == 1 and col.find_cards("") == [self.fixture]
                          and not col.db.scalar("select count(*) from revlog"))
        assert not self.controller.bridge and not self.link.exists()
        assert not self.service(lambda s: s.request(dict(op="capabilities"))["handoffs"])
        self.report.update(result="checked", resume_position=2, native_review=True,
                           native_fixture_cards=1, trial_writes=0, ratings=0, temporary_unselected=True,
                           image=True, keep=True, courses=list(COURSES))
        verify(self.args.package, self.base, self.report)
        window.demo_exit.click()


def prepare(base, out, args, report, marker):
    if not __debug__ or any(base.iterdir()):
        raise RuntimeError("只可在新建的空目录中启动。")
    payload = args.package.read_bytes()
    if hashlib.sha256(payload).hexdigest() != args.addon_sha.lower():
        raise ValueError("插件已更改。")
    args.package = base / "demo.ankiaddon"
    args.package.write_bytes(payload)
    install(args.package, base, profile=PROFILE)
    lab = Offline(base, out, report, args)
    try:
        lab.start_isolated(marker)
        from aqt.theme import Theme
        from ankiforge_ai.ui import studio_appearance
        lab.plots = load_plots()
        lab.install_controls()
        lab.mw.set_theme(Theme.LIGHT)
        assert studio_appearance.change(lab.mw, mode="light", hero="pine")
        decks, lab.model, lab.fixture = lab.query(lambda col: seed_collection(col, base))
        lab.probability_deck = lab.query(lambda col: col.decks.id("概率论"))
        lab.service(lambda s: seed_tasks(s, decks, lab.model, lab.plots))
        lab.mw.reset()
        dialog = lab.home()
        report.update(result="ready", automated_check=args.smoke, skills_sha256=args.skills_sha.lower(),
                      fixed_replay=True, original_notes=0)
        if args.smoke:
            lab.smoke(dialog)
            lab.wait(lambda: not lab.mw.col, "关闭临时学习库")
        else:
            print("体验已启动。请在临时窗口内操作，关闭临时 Anki 后自动清理。", flush=True)
            if code := lab.app.exec():
                raise RuntimeError(f"体验窗口异常退出（{code}）。")
    except Exception:
        if (getattr(lab, "mw", None) is not None and lab.mw.col
                and Path(lab.mw.col.path).resolve() == base / PROFILE / "collection.anki2"):
            lab.mw.close()
            lab.wait(lambda: not lab.mw.col, "关闭未能启动的临时库", timeout=20)
            report["failed_start_closed"] = True
        raise
    finally:
        lab.pool.shutdown()


def check_runtime():
    if (sys.platform != "win32" or not sys.flags.isolated or not sys.dont_write_bytecode
            or sys.version_info[:2] != (3, 13)):
        raise RuntimeError("请在 Windows 上使用 CPython 3.13 的 -I -B 模式。")
    location = os.environ.get("ANKIFORGE_ANKI")
    root = Path(location) if location else Path(os.environ["ProgramFiles"]) / "Anki"
    if not root.is_absolute() or root.drive.startswith("\\\\") or root.resolve().drive.startswith("\\\\"):
        raise RuntimeError("请将 ANKIFORGE_ANKI 指向本机 Anki 安装目录。")
    packages = root / "app_packages"
    from importlib.metadata import distributions
    versions = {dist.name.lower(): dist.version for dist in distributions(path=[str(packages)])
                if dist.name and dist.name.lower() in {"anki", "aqt"}}
    if versions != {"anki": "26.11", "aqt": "26.11"}:
        raise RuntimeError("找不到匹配的 Windows Anki 26.11。可在启动窗口用 ANKIFORGE_ANKI 指定包含 app_packages 的安装目录。")
    return packages


def isolate_process(args, base, scratch):
    """The child alone loads the installed dependencies and moves into the private base."""
    packages = check_runtime()
    sys.path.extend(str(packages / part) for part in
                    ("", "win32", "win32/lib", "Pythonwin", "pywin32_system32"))
    os.environ["PATH"] = str(packages / "pywin32_system32") + os.pathsep + os.environ["PATH"]
    tmp = str(base)
    os.environ.update(APPDATA=tmp, LOCALAPPDATA=tmp, HOME=tmp, USERPROFILE=tmp,
                      TEMP=str(scratch), TMP=str(scratch), ANKI_API_HOST="127.0.0.1",
                      ANKI_API_PORT="0", QT_QPA_PLATFORM="offscreen" if args.smoke and not args.native_window else "windows",
                      QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --disable-background-networking")
    tempfile.tempdir = str(scratch)
    sys.addaudithook(local_only)
    os.chdir(base)


def desktop_worker(args, marker, root):
    """Only this child imports the GUI and holds Anki's process-lifetime file handles."""
    base, scratch = root / "profile", root / "scratch"
    base.mkdir()
    scratch.mkdir()
    isolate_process(args, base, scratch)
    report = {"result": "fail"}
    try:
        prepare(base, args.out or base, args, report, marker)
    except Exception:
        report.update(result="fail")
        if args.out:
            (args.out / "failure.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise
    finally:
        if args.out:
            (args.out / "report.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def with_temporary_profile(args, marker):
    # On Windows, Anki keeps prefs21.db and crash.log open until process exit.
    # The owner never imports aqt. Only remove the directory we created here.
    import multiprocessing

    ctx = multiprocessing.get_context("spawn")
    with tempfile.TemporaryDirectory(prefix="forge-1226-") as tmp:
        worker = ctx.Process(target=desktop_worker, args=(args, marker, Path(tmp).resolve()))
        worker.start()
        try:
            worker.join()
        except BaseException:
            if worker.is_alive():
                worker.terminate()
            worker.join()
            raise
    if args.smoke and worker.exitcode == 0:
        assert not Path(tmp).exists()
        path = args.out / "report.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        assert report["result"] == "checked"
        report.update(result="pass", temporary_profile_removed=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return worker.exitcode


def ensure_closed():
    # Process names only. Never search for any existing profile or collection.
    import subprocess
    import csv
    tasklist = Path(os.environ["SystemRoot"]) / "System32" / "tasklist.exe"
    result = subprocess.run([str(tasklist), "/FO", "CSV", "/NH"], capture_output=True, timeout=12,
                            creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    names = {row[0].lower() for row in csv.reader(result.stdout.decode("mbcs", "replace").splitlines()) if row}
    if "tasklist.exe" not in names:
        raise RuntimeError("无法确认当前进程，未启动。")
    if names.intersection({"anki.exe", "anki-console.exe", "anki-launcher.exe"}):
        raise RuntimeError("请先正常退出正在运行的 Anki，再双击开始隔离体验。")


def run_isolated(args, marker):
    check_runtime()
    if args.interactive or args.native_window:
        ensure_closed()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
    return with_temporary_profile(args, marker)


def begin_opening(args):
    if args.interactive and getattr(args, "opening", None) is None:
        from start_desktop import opening
        args.opening = opening()


def finish_opening(args):
    if getattr(args, "opening", None) is not None:
        args.opening.set()


def announce(args, message):
    # Print UTF-8 through Python. Some Windows cmd hosts desynchronise when
    # reading a run of multibyte ECHO lines, dropping part of the next command.
    if args.interactive:
        print("AnkiForge  ·  " + message + "\n请保留这个窗口，退出隔离 Anki 后会自动关闭。", flush=True)


def main():
    args = parse_args()
    announce(args, "练一道示例。退出后清理临时库，未连接助手。")
    try:
        begin_opening(args)
        return run_isolated(args, verify_bundle(args))
    except Exception as exc:
        if args.smoke:
            raise
        finish_opening(args)
        print("未能开启临时库。" + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
