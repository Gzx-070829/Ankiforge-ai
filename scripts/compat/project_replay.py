"""AnkiForge 0.20.0 · replay six lessons in a new, disposable Windows Anki profile.

Run with -I -B and either --interactive or --check --out NEW_DIR. For archived packages only. Uses
the shared desktop helper in scripts/trial. No Agent, clipboard or model needed.
"""
from __future__ import annotations

import argparse
import base64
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
    from ..trial.anki_desktop import Desktop, PROFILE, install, verify
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "trial"))
    from anki_desktop import Desktop, PROFILE, install, verify


VERSION = "0.20.0"
DECK = "AnkiForge 临时体验"
FEEDBACK = "demo_original_020"
KEYS = ("chapter", "engineering", "recognition", "expression", "chart")
_META = {"title", "method", "goal", "preferences", "budget", "notes", "exclude", "selected"}
_INPUT = {"source", "image_file", "material_title"}
_FIELDS = {
    "create": _META | _INPUT, "append": _INPUT, "change": _META, "plan": {"plan"},
    "draft": {"batch", "items", "checks", "require_display"},
}


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = p.add_mutually_exclusive_group(required=True)
    modes.add_argument("--interactive", action="store_true", help="手动体验，关闭临时 Anki 后清理")
    modes.add_argument("--check", action="store_true", help="离屏核对，自动确认临时库中的原卡修改")
    for key in ("package", "skills", "sample"):
        p.add_argument("--" + key, type=Path, required=True)
    for key in ("addon-sha", "skills-sha"):
        p.add_argument("--" + key, required=True)
    p.add_argument("--out", type=Path, help="新建的离屏报告目录")
    args = p.parse_args(argv)
    if not __debug__ or (args.check and not args.out):
        p.error("须启用断言。--check 需要用 --out 指定新报告目录。")
    for key in ("package", "skills", "sample", "out"):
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
            raise ValueError("交付包摘要不匹配，请核对插件和 Skills 包。")
    with zipfile.ZipFile(args.package) as z:
        marker = json.loads(z.read("build_info.json"))
        manifest = json.loads(z.read("manifest.json"))
    if (manifest.get("package") != "ankiforge_ai" or manifest.get("version") != VERSION
            or manifest.get("human_version") != VERSION or marker.get("state") != "committed"
            or not re.fullmatch("[a-f0-9]{40}", str(marker.get("commit")))
            or not re.fullmatch("[a-f0-9]{64}", str(marker.get("runtime_sha256")))):
        raise ValueError("只接受已冻结的 0.20.0 AnkiForge 候选包。")
    with zipfile.ZipFile(args.skills) as z:
        required = {"ankiforge/SKILL.md", "ankiforge/scripts/forge.py", "ankiforge/scripts/forge_mcp.py",
                    "ankiforge/references/projects.md"}
        if not required.issubset(z.namelist()) or z.testzip():
            raise ValueError("缺少本版学习项目、CLI 或 MCP 文件。")
        for suffix in ("", "-concept", "-formula", "-language", "-visual"):
            name = "ankiforge" + suffix + "/SKILL.md"
            if name not in z.namelist() or '  version: "1.3.0"' not in z.read(name).decode("utf-8").splitlines():
                raise ValueError("请使用 0.20.0 随附的 Skills 1.3.0。")
    return marker


def _png(root, name):
    if name not in ("engineering.png", "chart.png"):
        raise ValueError("仅可读取随附的两张示例图片。")
    folder = root / "materials"
    path = folder / name
    if (folder.resolve() != folder or path.resolve() != path or not path.is_file()
            or path.stat().st_size > 2 * 1024**2):
        raise ValueError("示例图片缺失、被重定向或过大。")
    payload = path.read_bytes()
    if not payload.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("示例图片不是 PNG。")
    return base64.b64encode(payload).decode("ascii")


def load_sample(path):
    """Accept data events only. No arbitrary file imports, sharing, commits or cleanups."""
    if path.stat().st_size > 8 * 1024**2:
        raise ValueError("示例文件过大。")
    sample = json.loads(path.read_text(encoding="utf-8-sig"))
    if (not isinstance(sample, dict) or set(sample) != {"schema", "projects", "feedback"}
            or sample["schema"] != 1 or set(sample["projects"]) != set(KEYS)):
        raise ValueError("示例必须包含五个学习项目和一次原卡反馈。")
    feedback = sample["feedback"]
    fields = {"front", "back", "extra", "source", "quote", "reason"}
    if (not isinstance(feedback, dict) or set(feedback) != fields | {"replacement"}
            or not all(isinstance(feedback[k], str) for k in fields)
            or not isinstance(feedback["replacement"], dict) or set(feedback["replacement"]) != {"back"}
            or not isinstance(feedback["replacement"]["back"], str)
            or feedback["replacement"]["back"] == feedback["back"]):
        raise ValueError("原卡示例应只修改答案。")
    known = {FEEDBACK}
    for key in KEYS:
        events = sample["projects"][key]
        if not isinstance(events, list) or not 1 <= len(events) <= 64:
            raise ValueError("项目缺少重放记录或记录过多。")
        pid = None
        batches = set()
        changed_extra = False
        for event in events:
            if not isinstance(event, dict) or not re.fullmatch(r"[a-zA-Z0-9_-]{8,64}", str(event.get("id", ""))):
                raise ValueError("示例需要有效的项目和批次编号。")
            ident = event["id"]
            if event.get("op") == "edit_extra":
                if (key != "chapter" or changed_extra or ident not in batches
                        or set(event) != {"op", "id", "item", "extra"}
                        or not isinstance(event["item"], str)
                        or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", event["item"])
                        or not isinstance(event["extra"], str) or not event["extra"].strip()
                        or len(event["extra"]) > 600):
                    raise ValueError("只允许一次整章草稿中的补充说明重放。")
                changed_extra = True
                continue
            if event.get("op") == "revise":
                if (set(event) != {"op", "id", "changes"} or ident not in batches
                        or not isinstance(event["changes"], list)
                        or any(not isinstance(c, dict) or set(c) - {"id", "front", "back", "extra", "selected"}
                               for c in event["changes"])):
                    raise ValueError("仅可重放本项目已创建草稿的文字与选择修改。")
                continue
            action = event.get("action")
            if (event.get("op") != "project" or action not in _FIELDS
                    or set(event) - {"op", "id", "action"} - _FIELDS[action]):
                raise ValueError("示例包含不支持的操作、文件路径、用户会话或目标。")
            if action == "create":
                if pid or ident in known:
                    raise ValueError("学习项目编号不能重复。")
                pid = ident
                known.add(pid)
            elif ident != pid:
                raise ValueError("请先建立项目并使用同一项目编号。")
            if "image_file" in event:
                event["image"] = _png(path.parent, event.pop("image_file"))
            if action == "draft":
                bid = event.get("batch")
                if not isinstance(bid, str) or bid in known or not re.fullmatch(r"[a-zA-Z0-9_-]{8,64}", bid):
                    raise ValueError("每份草稿需有单独的批次编号。")
                known.add(bid)
                batches.add(bid)
        if not batches:
            raise ValueError("每个项目应有至少一批可审核的草稿。")
    return sample


def replay_project(service, events, deck, model, *, pid=None):
    pid = pid or events[0]["id"]

    def status():
        return service.request(dict(op="project", action="status", id=pid, session=service.session),
                               origin="desktop")

    for event in events:
        request = dict(event, session=service.session)
        if event["op"] == "revise":
            prior = service.request(dict(op="status", id=event["id"], session=service.session))
            request.update(version=prior["version"])
            service.request(request, origin="editor")
            continue
        if event["action"] != "create":
            request.update(version=status()["version"])
        if event["action"] == "draft":
            request.update(deck_id=deck, model_id=model)
        service.request(request, origin="desktop")
    return status()


def seed(col, base, feedback):
    """The sole native note created during preparation, in a verified empty library."""
    from ankiforge_ai.agent.inputs import _text
    from ankiforge_ai.agent.templates import create_basic
    from ankiforge_ai.anki_writer.field_content import render_plain_text_anki_html

    if Path(col.path).resolve() != base / PROFILE / "collection.anki2" or col.note_count() or col.find_cards(""):
        raise RuntimeError("体验需要刚创建的空学习库。")
    did = col.decks.id(DECK)
    col.decks.select(did)
    model = create_basic(col, study=True)
    note = col.new_note(model)
    source = feedback["source"]
    if feedback["quote"] not in source:
        source += "\n" + feedback["quote"]
    texts = [_text(key, feedback[key], key == "extra") for key in ("front", "back", "extra")]
    note.fields[:] = [render_plain_text_anki_html(s) for s in (*texts, _text("quote", source))]
    col.add_note(note, did)
    card, = note.cards()
    return dict(deck=did, model=model["id"], note=note.id, card=card.id, fields=list(note.fields))


def load_lessons(service, sample, original, *, chapter=None, start=0):
    from ankiforge_ai.agent import feedback
    deck, model = original["deck"], original["model"]
    projects = {}
    for k, events in sample["projects"].items():
        if k == "chapter" and chapter:
            projects[k] = replay_project(service, events[start:], deck, model, pid=chapter["id"])
        else:
            projects[k] = replay_project(service, events, deck, model)
    data = sample["feedback"]
    ticket = feedback.issue(service, [original["note"]], data["reason"])
    details = service.request(dict(op="project", action="feedback", id=ticket["id"], session=service.session))
    selected, = details["selected"]
    request = dict(op="submit", id=FEEDBACK, session=service.session, deck_id=deck, model_id=model,
                   feedback=ticket["id"], goal="按复习反馈补好原答案，保留原有助记和来源", method="concept",
                   items=[dict(id="original", note_id=original["note"], revision=selected["revision"],
                               back=data["replacement"]["back"])])
    result = service.request(request)
    assert result["state"] == "draft" and not result["problems"]
    assert [c["field"] for c in result["items"][0]["diff"]] == ["back"]
    return projects


_STEPS = [
    ("chapter", "01　整理整章", "先看哪些内容值得做成卡，再到首批草稿按章节筛选。"
     "可勾选几条练习排除和撤销，确认写入前看清整批保留项。"),
    ("engineering", "02　公式、条件与图解", "在资料页核对文字和附图。打开草稿，比较公式、选用条件与计算过程，"
     "点「实际卡面」检查单位和公式的显示。"),
    ("recognition", "03　同一对话，两种练法", "先读理解组的任务目标，再切到主动表达组。"
     "对照两组的题面，看自己需要判断对方的意思，还是开口说一句话。"),
    ("chart", "04　带着原图判断", "先看图例、坐标和单位。打开草稿，按 Alt+E 查看图证并放大，"
     "核对哪些结论能读出来，哪些还缺依据。"),
    ("chapter", "05　接着上次学习", "这里重放追加材料后的进度。回到首批查看手动补充，再对照后续材料与草稿。"
     "可以保存一处修改，关闭审核后重新打开同一批。"),
    ("feedback", "06　按反馈修改原卡", "临时库预先放了一条示例笔记。查看原卡与建议的答案差异。"
     "如需体验更新，点「确认更新」，再从回执进入 Anki 核对原有助记和来源。"),
]


def make_guide(lab, projects):
    from aqt.qt import QAction, QDialog, QHBoxLayout, QListWidget, QVBoxLayout
    from ankiforge_ai.ui.learning_theme import dark_mode, qt_style
    from ankiforge_ai.ui.learning_widgets import button, combo, label, pane, row

    class Guide(QDialog):
        def __init__(self):
            super().__init__(lab.mw)
            self.setWindowTitle("AnkiForge AI · 临时体验")
            self.setStyleSheet(qt_style(dark_mode()))
            self.resize(850, 530)
            layout = QVBoxLayout(self)
            layout.setContentsMargins(22, 20, 22, 18)
            layout.setSpacing(14)
            layout.addWidget(label("从学习材料到 Anki 卡片", "title"))
            layout.addWidget(label("临时库重放已有示例。没有在线生成或 Agent 回复，"
                                   "请跳过交接与启用连接，直接查看或修改草稿。", "muted"))
            body = QHBoxLayout()
            body.setSpacing(18)
            layout.addLayout(body, 1)
            self.menu = QListWidget()
            self.menu.setAccessibleName("选择体验场景")
            self.menu.addItems([title for _, title, _ in _STEPS])
            self.menu.setMinimumWidth(216)
            body.addWidget(self.menu, 2)
            page, column = pane()
            body.addWidget(page, 5)
            self.heading = label("", "heading")
            self.instructions = label()
            self.info = label("", "muted")
            self.language = combo("练习方向", [("recognition", "理解对话"), ("expression", "主动表达")])
            self.batch = combo("选择要查看的批次")
            for widget in (self.heading, self.language, self.instructions, self.info):
                column.addWidget(widget)
            column.addStretch()
            column.addWidget(self.batch)
            self.plan = button("看资料和计划", self.open_project)
            self.review = button("打开草稿", self.open_draft, "primary")
            column.addLayout(row(self.plan, None, self.review))
            layout.addLayout(row((label("关掉本次 Anki 后，材料与修改会清除。请勿输入私人资料。"
                                        "可从 Anki 的「工具」菜单返回此页。", "muted"), 1),
                                 button("结束体验", lab.mw.close)))
            self.menu.currentRowChanged.connect(self.select)
            self.language.currentIndexChanged.connect(self.select)
            self.menu.setCurrentRow(0)
            self.workbench = None

        def select(self, *_):
            n = self.menu.currentRow()
            key, title, instructions = _STEPS[n]
            self.language.setVisible(key == "recognition")
            self.key = self.language.currentData() if key == "recognition" else key
            self.heading.setText(title[3:])
            self.instructions.setText(instructions)
            self.batch.clear()
            self.plan.setVisible(key != "feedback")
            if key == "feedback":
                self.info.setText("仅修改答案。是否写入由你决定。")
                self.review.setText("查看原卡差异")
                self.batch.addItem("示例原笔记", FEEDBACK)
            else:
                p = projects[self.key]
                self.info.setText(f'{p["title"]}　·　初始预算 {p["budget"]} 张\n{p["goal"][:120]}')
                self.review.setText("看草稿与结果")
                for i, group in enumerate(p["batches"], 1):
                    self.batch.addItem(f'第 {i} 批　·　{len(group["points"])} 个学习点', group["id"])
                if n == 4:
                    self.batch.setCurrentIndex(self.batch.count() - 1)
            self.batch.setVisible(self.batch.count() > 1)

        def open_project(self):
            from ankiforge_ai import _open_from_anki
            self.workbench = _open_from_anki()
            self.workbench.show_learning(projects[self.key]["id"])
            self.workbench.raise_()
            self.workbench.activateWindow()

        def open_draft(self):
            ident = self.batch.currentData()
            owner = lab.controller
            owner.run(lambda s: s.request(dict(op="open", session=s.session, id=ident)), owner.present)

    guide = Guide()

    def show():
        guide.showNormal()
        guide.raise_()
        guide.activateWindow()

    action = QAction("返回 AnkiForge 临时体验", lab.mw)
    action.triggered.connect(show)
    lab.mw.form.menuTools.addAction(action)
    show()
    return guide


class Offline(Desktop):
    def start_isolated(self, marker):
        import aqt
        from aqt.qt import QFont, QFontDatabase
        assert "ankiforge_ai" not in sys.modules
        aqt.AnkiApp.KEY = "ForgeLesson-" + secrets.token_hex(16)
        self.app = aqt._run(["anki", "-b", str(self.base), "-p", PROFILE, "-l", "zh_CN"], exec=False)
        assert self.app is not None
        if self.args.check:
            assert self.app.platformName() == "offscreen"
        if sys.platform == "win32":
            for face in ("msyh", "msyhbd"):
                QFontDatabase.addApplicationFont(f"C:/Windows/Fonts/{face}.ttc")
            self.app.setFont(QFont("Microsoft YaHei", 10))
        self.mw = aqt.mw
        self.wait(lambda: self.mw.col and self.mw.isVisible(), "临时学习库启动")
        assert self.mw.pm.name == PROFILE
        assert Path(self.mw.col.path).resolve() == self.base / PROFILE / "collection.anki2"
        verify(self.args.package, self.base, self.report)
        from ankiforge_ai import __version__
        from ankiforge_ai.ui.agent_controller import active
        assert __version__ == VERSION and self.report["build"] == marker
        self.controller = active()
        self.controller.link = self.link
        assert self.controller.path.parent.resolve() == self.base / PROFILE
        assert not self.controller.bridge and not self.link.exists()
        self.mw.setWindowTitle(f"临时体验 · 关闭后清除 · AnkiForge {VERSION}")
        self.report.update(anki=aqt.appVersion, isolated=True, model_calls=0,
                           agent_connection=False, approval=False, human_result="unverified")

    def service(self, action):
        views, errors = [], []
        self.controller.run(action, views.append, errors.append)
        self.wait(lambda: views or errors, "准备项目与原卡反馈", timeout=60)
        if errors:
            raise RuntimeError(errors[0])
        return views[0]

    def lessons(self, sample, original):
        self.controller.allowed_deck = original["deck"]
        chapter, start = None, 0
        events = sample["projects"]["chapter"]
        for index, event in enumerate(events):
            if event["op"] == "edit_extra":
                chapter = self.service(lambda s: replay_project(
                    s, events[:index], original["deck"], original["model"]))
                self.save_extra(event, chapter)
                start = index + 1
                break
        return self.service(lambda s: load_lessons(s, sample, original, chapter=chapter, start=start))

    def save_extra(self, event, chapter):
        """Use only the fixed Extra control. Do not expose setup actions to a participant."""
        ident = event["id"]
        task = self.service(lambda s: s.request(dict(op="open", session=s.session, id=ident)))
        assert task["project"]["id"] == chapter["id"] and task["state"] == "draft"
        self.controller.present(task)
        dialog = self.controller.windows[ident]
        if not self.args.check:
            dialog.hide()
        index, = [i for i, item in enumerate(dialog.items) if item["id"] == event["item"]]
        dialog.tabs.setCurrentIndex(1)
        dialog.picker.setCurrentIndex(index)
        field = dialog.fields["extra"]
        assert not field.isReadOnly()
        field.setPlainText(event["extra"])
        assert dialog.save.isEnabled()
        if self.args.check:
            dialog.scroll.ensureWidgetVisible(field)
            self.capture(dialog, "edit-extra")
        dialog.save.click()
        self.wait(lambda: dialog._error or dialog.task["version"] > task["version"], "保存重放的补充说明")
        assert not dialog._error and dialog.task["state"] == "draft", dialog._error
        assert dialog.items[index]["extra"] == event["extra"].strip()
        dialog.close()
        self.report["extra_saved_in_editor"] = True

    def check_guide(self, guide, projects, original, sample):
        """Drive actual Qt controls. The one permitted write is a synthetic update."""
        assert self.args.check and not self.args.interactive and self.app.platformName() == "offscreen"
        self.capture(guide, "start")
        checked = set()
        counts = {}
        expected = {}
        for event in sample["projects"]["chapter"]:
            if event["op"] == "edit_extra":
                expected[event["id"], event["item"]] = dict(extra=event["extra"].strip())
            elif event["op"] == "revise":
                for change in event["changes"]:
                    values = expected.setdefault((event["id"], change["id"]), {})
                    for field, value in change.items():
                        if field != "id":
                            values[field] = value.strip() if isinstance(value, str) else value
        reopened = set()
        for index in range(5):
            guide.menu.setCurrentRow(index)
            for language in range(2 if index == 2 else 1):
                if index == 2:
                    guide.language.setCurrentIndex(language)
                key = guide.key
                p = projects[key]
                guide.plan.click()
                w = guide.workbench
                page = w.learning
                self.wait(lambda: not page.busy and page.project and page.project["id"] == p["id"],
                          "打开学习任务 " + key)
                assert page.details.plan.count() == len(p["plan"]) > 0
                if not index:
                    self.capture(w, "plan")
                page.details.tabs.setCurrentIndex(1)
                selected = [i for i, sec in enumerate(p["sections"]) if sec["selected"]]
                assert selected
                page.details.sections.setCurrentRow(selected[-1] if index == 4 else selected[0])
                self.wait(lambda: getattr(page.details, "_image", None) or page.details.text.toPlainText() not in
                          ("", "正在读取本节…"), "读取已保存的材料")
                if p["sections"][page.details.sections.currentRow()]["has_image"]:
                    assert page.details._image and not page.details._image.isNull()
                if index in (3, 4):
                    self.capture(w, "materials-" + str(index))
                page.details.tabs.setCurrentIndex(2)
                assert page.details.batches.count() == len(p["batches"]) > 0
                w.close()
                for i in range(guide.batch.count()):
                    guide.batch.setCurrentIndex(i)
                    bid = guide.batch.currentData()
                    guide.review.click()
                    d = self.wait(lambda: self.controller.windows.get(bid), "显示草稿 " + bid)
                    self.ready(d)
                    assert d.task["project"]["id"] == p["id"] and d.task["deck_id"] == original["deck"]
                    assert d.task["model_id"] == original["model"] and d.draft
                    counts[bid] = d.task["preview_cards"]
                    for item in d.items:
                        pair = (bid, item["id"])
                        if pair in expected:
                            assert all(item.get(k) == v for k, v in expected[pair].items())
                            reopened.add(pair)
                    if bid not in checked:
                        self.capture(d, f"draft-{key}-{i+1}")
                    checked.add(bid)
                    d.close()
        assert checked == {group["id"] for p in projects.values() for group in p["batches"]}
        assert reopened == expected.keys()
        assert self.query(lambda c: c.note_count()) == 1
        guide.menu.setCurrentRow(5)
        guide.review.click()
        d = self.wait(lambda: self.controller.windows.get(FEEDBACK), "原卡反馈")
        self.ready(d)
        item, = d.items
        assert item["target_note_id"] == original["note"] and [v["field"] for v in item["diff"]] == ["back"]
        self.capture(d, "original-difference")
        d.approve.click()
        self.wait(lambda: not d._busy and (d._error or not d.draft and d._ready), "临时库技术确认")
        assert not d._error and d.task["state"] == "done", d._error
        self.capture(d, "original-updated")
        d.close()

        def read(col):
            from ankiforge_ai.anki_writer.field_content import plain_text_from_anki_html
            assert col.note_count() == 1
            note = col.get_note(original["note"])
            assert [c.id for c in note.cards()] == [original["card"]]
            assert all(note.fields[i] == original["fields"][i] for i in (0, 2, 3))
            return plain_text_from_anki_html(note.fields[1]).strip()

        assert self.query(read) == sample["feedback"]["replacement"]["back"].replace("\r\n", "\n").strip()
        assert not self.controller.bridge and not self.link.exists()
        self.report.update(result="pass", scenarios=6, batches=counts, approval=True,
                           chapter_changes_reopened=len(reopened),
                           project_approvals=0, original_updates=1, note_and_card_ids_preserved=True,
                           other_fields_preserved=True, participants=0)


def prepare(base, out, args, report, marker):
    if not __debug__ or any(base.iterdir()):
        raise RuntimeError("只可在新建的空目录中启动。")
    sample = load_sample(args.sample)
    # Install a private copy. Re-check its digest even if the input file changed.
    payload = args.package.read_bytes()
    if hashlib.sha256(payload).hexdigest() != args.addon_sha.lower():
        raise ValueError("插件已更改。")
    args.package = base / "demo.ankiaddon"
    args.package.write_bytes(payload)
    install(args.package, base)
    lab = Offline(base, out, report, args)
    try:
        lab.start_isolated(marker)
        original = lab.query(lambda col: seed(col, base, sample["feedback"]))
        projects = lab.lessons(sample, original)
        assert lab.query(lambda col: col.note_count()) == 1
        assert not lab.controller.bridge and not lab.link.exists()
        lab.mw.reset()
        guide = make_guide(lab, projects)
        report.update(result="ready", skills_sha256=args.skills_sha.lower(), projects=len(projects),
                      original_notes=1, automated_check=args.check)
        if args.check:
            lab.check_guide(guide, projects, original, sample)
            guide.close()
            lab.mw.close()
            lab.wait(lambda: not lab.mw.col, "关闭临时学习库")
        else:
            print("AnkiForge 体验已启动。请在临时窗口内操作，关闭该窗口后清理。", flush=True)
            lab.app.exec()
        return 0
    finally:
        lab.pool.shutdown()


def check_runtime():
    if (sys.platform != "win32" or not sys.flags.isolated or not sys.dont_write_bytecode
            or sys.version_info[:2] != (3, 13)):
        raise RuntimeError("请在 Windows 上使用 CPython 3.13 的 -I -B 模式。")
    packages = Path(os.environ["ProgramFiles"]) / "Anki" / "app_packages"
    if not packages.is_dir():
        raise RuntimeError("缺少 Windows Anki 26.9.3。")
    return packages


def desktop_worker(args, marker, root):
    """Only this child imports the GUI and holds Anki's process-lifetime file handles."""
    packages = check_runtime()
    base, scratch = root / "profile", root / "scratch"
    base.mkdir()
    scratch.mkdir()
    sys.path.extend(str(packages / part) for part in
                    ("", "win32", "win32/lib", "Pythonwin", "pywin32_system32"))
    os.environ["PATH"] = str(packages / "pywin32_system32") + os.pathsep + os.environ["PATH"]
    tmp = str(base)
    os.environ.update(APPDATA=tmp, LOCALAPPDATA=tmp, HOME=tmp, USERPROFILE=tmp,
                      TEMP=str(scratch), TMP=str(scratch), ANKI_API_HOST="127.0.0.1",
                      ANKI_API_PORT="0", QT_QPA_PLATFORM="offscreen" if args.check else "windows",
                      QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --disable-background-networking")
    tempfile.tempdir = str(scratch)
    sys.addaudithook(local_only)
    report = {"result": "fail"}
    try:
        os.chdir(base)
        result = prepare(base, args.out or base, args, report, marker)
        if result:
            raise RuntimeError("临时体验未正常结束。")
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
    with tempfile.TemporaryDirectory(prefix="forge-020-demo-") as tmp:
        worker = ctx.Process(target=desktop_worker, args=(args, marker, Path(tmp).resolve()))
        worker.start()
        try:
            worker.join()
        except BaseException:
            if worker.is_alive():
                worker.terminate()
            worker.join()
            raise
        return worker.exitcode


def run_isolated(args, marker):
    check_runtime()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
    return with_temporary_profile(args, marker)


def main():
    args = parse_args()
    return run_isolated(args, verify_bundle(args))


if __name__ == "__main__":
    sys.exit(main())
