"""Three native 02 visits, paired with check_trial_session.py. Never installed as a launcher."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

import course_questions as lesson
import open_saved_course as host


def stamp(task):
    body = {key: task[key] for key in ("id", "version", "items", "origin_rules")}
    return sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def course_state(r, number, task):
    from aqt.qt import QComboBox, QMessageBox, QPushButton, QLabel
    from PyQt6.QtCore import QPoint
    from ankiforge_ai.agent.collection import Problem
    from ankiforge_ai.ui.learning_library import LibraryDialog

    # This probe also exercises deletion. Never infer ownership from a window caption.
    assert __debug__ and r.args.smoke and r.args.native_window and r.args.scene == "course"
    assert r.app.platformName() == "windows" and not r.controller.bridge and not r.link.exists()
    assert r.base.parent.name == host.FOLDER and r.base.parent.parent.name.startswith("rc1-session-")
    assert Path(r.mw.col.path).resolve() == r.base / host.PROFILE / "collection.anki2"
    assert r.controller.path.resolve() == r.base / host.PROFILE / "ankiforge-review.sqlite3"
    assert r.out == r.args.out / f"visit-{number}" and r.read() == [0, 0, 0]
    assert task and task["state"] == "draft" and task["origin_rules"]["local_lesson"]
    old, cid, deck = r.args.old, r.meta["course"], r.meta["deck"]
    assert old == (not hasattr(lesson, "routed"))
    r.w.resize(1100, 760)
    r.report["fixture_writes"] = []
    r.report["opening_draft"] = stamp(task)

    def state():
        return r.service(lambda s: s.learning_library("state"))

    def fixture(action, **kw):
        r.report["fixture_writes"].append(action)
        return r.service(lambda s: s.learning_library(action, **kw))

    def previous():
        return r.service(lambda s: lesson.previous(s, r.meta["course"]))

    def home():
        r.wait(lambda: not r.teaching and not r.generating and not r.p.busy, "local control settled")
        before = r.ui._recent
        r.controller.learning_changed()
        r.wait(lambda: r.ui._recent is not before and not r.p.busy, "new course snapshot")
        r.settle(.07)
        return r.ui._recent["lesson"]

    def blocked():
        def attempt(s):
            try:
                lesson.create(s, r.meta)
            except Problem as error:
                return str(error)
            raise AssertionError("an invalid course generated a draft")
        message = r.service(attempt)
        assert message
        return message

    def button(scope, text):
        return r.wait(lambda: next((w for w in scope.findChildren(QPushButton)
            if w.isVisible() and w.isEnabled() and w.text().strip() == text), None), text, timeout=4)

    def flip(view):
        if not view.progress.back:
            r.click(view.trial.advance, "flip")
        r.wait(lambda: view.progress.back and view._ready and not view._busy, "answer ready")

    def adjust(view, operation):
        r.nested(lambda: r.click(view.night_teach, "adjust"), operation, ("NextQuestion",))
        r.wait(lambda: not r.teaching and not r.generating, "settings closed")

    def replace_text(field, text, label):
        r.click(field, "focus " + label)
        field.selectAll()
        r.type_text(field, text, label)
        assert field.text() == text

    def choose(box, key, hint):
        control = box.choices[key]
        r.click(control, key, QPoint(12, control.height() // 2))
        assert control.isChecked()
        replace_text(box.question, hint, "reminder")

    def settings():
        box = LibraryDialog(r.w, r.controller, course=cid)
        box.show()
        r.wait(lambda: box.isVisible() and box.profiles and not box._busy, "course settings")
        assert box.course == cid
        return box

    def close_settings(box):
        r.wait(lambda: not box._busy, "library operation")
        box.reject()
        assert not box.isVisible()
        box.deleteLater()

    def confirm(trigger, label):
        def yes(message):
            assert message.defaultButton() == message.button(QMessageBox.StandardButton.No)
            r.snap(message, label)
            r.click(message.button(QMessageBox.StandardButton.Yes), label)
        r.nested(lambda: r.click(trigger, label), yes, ("QMessageBox",))

    def select(combo, index):
        assert combo.isVisible() and index >= 0
        for _ in range(abs(combo.currentIndex() - index)):
            key = r.Q.Key.Key_Down if combo.currentIndex() < index else r.Q.Key.Key_Up
            r.key(combo, key, "choose row")
        assert combo.currentIndex() == index

    def original():
        current = r.service(lambda s: s.request(dict(op="open", session=s.session, id=task["id"])))
        assert stamp(current) == stamp(task)
        return stamp(current)

    extra = next(p for p in state()["packages"] if p["id"] == "forge.formula")
    key = dict(id=extra["id"], version=extra["version"])

    def enable_extra(scope):
        box = settings()
        if scope == "course":
            box.tabs.setCurrentWidget(box.courses)
            methods = box.courses
            select(methods.method, methods.method.findData(key["id"]))
            assert methods.course.currentData() == cid and methods.pack["id"] == key["id"]
            trigger, message = methods.apply, methods.summary
        else:
            box.tabs.setCurrentIndex(1)
            select(box.method, next(i for i, p in enumerate(box.packages) if p["id"] == key["id"]))
            assert box.pack["id"] == key["id"]
            trigger, message = box.toggle, box.effect
        r.snap(box, "settings-" + scope)
        assert trigger.isEnabled() == old, trigger.text()
        if old:
            if scope == "course":
                def apply(config):
                    r.snap(config, "old-course-confirm")
                    r.click(button(config, "保存本课设置"), "apply incompatible method")
                r.nested(lambda: r.click(trigger, "assign"), apply, ("QDialog",))
            else:
                r.click(trigger, "enable globally")
        else:
            assert "只支持" in message.text() and message.isVisible()
        close_settings(box)
        # Only the earlier release allows these from the UI. Seed either old state
        # in RC1's private journal, then return to the normal product controls.
        if not old:
            if scope == "course":
                fixture("assign", **key, course=cid, enabled=True)
            else:
                fixture("enable", **key, enabled=True)
        info = home()
        assert "unavailable" in info
        names = [entry["name"] for entry in info["choices"]]
        expected = ["找出零贡献"] if old else ["找出零贡献", extra["name"]]
        assert sorted(names) == sorted(expected), names
        r.report[scope] = dict(blocked=blocked(), choices=names, enabled_via_ui=old)
        r.snap(r.w, "blocked-" + scope)

    def resolve(scope, suffix="", *, replacement=None):
        def handle(dialog):
            menu = dialog.findChild(QComboBox)
            target = "找出零贡献" if old else extra["name"]
            select(menu, next(i for i in range(menu.count()) if target in menu.itemText(i)))
            if not old:
                assert ("本课" if scope == "course" else "全局") in menu.currentText()
                assert "不兼容" in menu.currentText()
            r.snap(dialog, "review-" + scope + suffix)
            if not old:
                visible = lambda: [w.text() for w in dialog.findChildren(QLabel) if w.isVisible()]
                assert not any(target in t or key["id"] in t for t in visible()), "duplicated method in decision"
                more = button(dialog, "适用范围与版本")
                r.click(more, "inspect scope")
                assert any(key["id"] in t and key["version"] in t for t in visible())
                assert any("例外" in t for t in visible())
                if scope == "global" and not suffix:
                    r.snap(dialog, "method-details")
                r.click(more, "hide technical details")
                assert not any(key["id"] in t for t in visible())
                assert target in menu.currentText()
            r.click(button(dialog, "只停用这一条" if old else "仅本课停用"), "pause one")
        trigger = r.ui.next_study.rule.action if old else button(r.w, "核对问法")
        r.nested(lambda: r.click(trigger, "check conflict"), handle, ("QDialog",))
        info = home()
        if old:
            assert info["unavailable"] and not info["choices"] and not previous()["enabled"]
            r.report[scope]["still_blocked_after_only_choice"] = blocked()
        else:
            if replacement is None:
                assert info["reminder"] == "提醒甲" and info["enabled"] and previous()["style"] == "miss"
            else:
                assert info["title"] == lesson.COURSE and not info["rule"] and not info["enabled"]
                assert not previous() and not info["reminder"]
            data = state()
            assignment = next(a for a in data["assignments"] if a["id"] == key["id"]
                              and a["course"] == (replacement or cid))
            assert not assignment["enabled"]
            assert next(p for p in data["packages"] if p["id"] == key["id"])["enabled"] == (scope == "global")
            r.report[scope + suffix if replacement else scope]["global_kept"] = scope == "global"
        r.snap(r.w, "after-" + scope + suffix)

    if number == 1:
        view = r.trial(task["id"])
        assert not previous()
        def save(box):
            choose(box, "miss", "提醒甲")
            r.snap(box, "save-lesson")
            r.click(box.save, "save lesson method")
        adjust(view, save)
        flip(view)
        assert "提醒甲" not in view.items[0]["front"] and previous()["reminder"] == "提醒甲"
        r.close_view(view)
        for scope in ("course", "global"):
            enable_extra(scope)
            resolve(scope)
            if not old:
                r.click(r.w.night_undo, "undo exclusion")
                assert len(home()["choices"]) == 2
                r.report[scope]["undo_blocked"] = blocked()
                resolve(scope, "-again")
            if scope == "course":
                fixture("unassign", id=key["id"], course=cid)
                if old:
                    fixture("assign", id=previous()["id"], version=previous()["version"], course=cid, enabled=True)
                assert home()["reminder"] == "提醒甲"
        # Leave the second result untouched for a full process restart.
    elif number == 2:
        info = home()
        r.snap(r.w, "reopened-global")
        if old:
            assert info["unavailable"] and not info["choices"]
            r.report["reopened_block"] = blocked()
            fixture("enable", **key, enabled=False)
            fixture("assign", course=cid, id=previous()["id"], version=previous()["version"], enabled=True)
            info = home()
        else:
            assert next(p for p in state()["packages"] if p["id"] == key["id"])["enabled"]
        assert info["reminder"] == "提醒甲" and info["enabled"]
        r.click(r.ui.hero.action, "new question")
        view = r.trial()
        assert "提醒甲" in view.items[0]["front"]
        flip(view)
        adjust(view, lambda box: r.click(box.pause, "pause"))
        saved = previous()
        assert not saved["enabled"]
        def trial(box):
            choose(box, "pair", "提醒乙")
            r.snap(box, "try-while-paused")
            r.click(box.temporary, "try once")
        adjust(view, trial)
        once = r.trial(r.wait(lambda: next((i for i in r.controller.windows if i != view.task["id"]), None),
                              "separate trial"))
        assert "提醒乙" in once.items[0]["front"] and previous() == saved
        assert [p["scope"] for p in once.task["origin_rules"]["active"]] == ["once"]
        r.snap(once, "one-question")
        flip(once)
        r.snap(once, "one-answer")
        if not old:
            def adopt(box):
                assert box.question.text() == "提醒乙" and box.choices["pair"].isChecked()
                assert box.activate.isVisible() and not box.activate.isChecked()
                r.snap(box, "paused-adoption")
                r.click(box.save, "save without resuming")
            r.nested(lambda: r.click(once.trial.adopt, "set for course"), adopt, ("NextQuestion",))
            assert not once.trial.adopt.isVisible() and not once._adopt_trial
            r.snap(once, "adopted-once")
            changed = previous()
            assert changed["version"] != saved["version"] and not changed["enabled"]
            assert changed["reminder"] == "提醒乙"
            r.click(once.night_undo, "undo adoption")
            r.wait(lambda: "已撤销" in once.night_status.text(), "adoption undone")
            assert previous() == saved
            assert not once.trial.adopt.isVisible()
            r.report["paused_adoption_undo"] = True
        r.click(once.night_new, "new with paused default")
        after = r.trial(r.wait(lambda: next((k for k in r.controller.windows if k not in
                              (view.task["id"], once.task["id"])), None), "new draft"))
        assert not after.task["origin_rules"]["active"] and "提醒" not in after.items[0]["front"]
        assert previous() == saved
        flip(after)
        r.snap(after, "still-paused")
        for d in (view, once, after):
            r.close_view(d)

        # Keep the same ID through a rename. An unrelated default must not be claimed.
        box = settings()
        replace_text(box.name, "信号与系统重命名", "rename course")
        r.click(box.save, "save title")
        r.wait(lambda: not box._busy and box.name.text() == "信号与系统重命名", "renamed")
        close_settings(box)
        assert home()["title"] == "信号与系统重命名" and previous() == saved
        other = fixture("save", course=None, name="另一门课", enabled=True, options={})["id"]
        for target in (other, cid):
            box = settings()
            box.tabs.setCurrentWidget(box.courses)
            select(box.courses.course, box.courses.course.findData(target))
            confirm(box.courses.bind, "switch-away" if target == other else "switch-back")
            close_settings(box)
            info = home()
            assert bool(info.get("unavailable")) == (target == other)
            if target == other:
                r.report["other_course_blocked"] = blocked()
        assert previous() == saved
        box = settings()
        replace_text(box.name, lesson.COURSE, "restore name")
        r.click(box.save, "save")
        r.wait(lambda: not box._busy and box.name.text() == lesson.COURSE, "original name")
        assert box.remove.isEnabled() == old and box.remove.isVisible()
        r.snap(box, "course-deletion")
        if old:
            confirm(box.remove, "confirm-delete")
        close_settings(box)
        if not old:
            fixture("delete", course=cid)
        assert all(p["id"] != cid for p in state()["profiles"])
        # Recreate under the same title and bind the same deck through the library UI.
        box = LibraryDialog(r.w, r.controller)
        box.show()
        r.wait(lambda: box.profiles and not box._busy, "empty default")
        box.tabs.setCurrentWidget(box.courses)
        r.click(box.courses.new, "create course")
        replace_text(box.name, lesson.COURSE, "same name")
        r.click(box.save, "save new course")
        r.wait(lambda: not box._busy and box.course and box.course not in (cid, other), "new id")
        new_id = box.course
        assert box.name.text() == lesson.COURSE and box.courses.course.currentData() == new_id
        assert box.courses.deck.currentData() == deck
        r.click(box.courses.bind, "same deck")
        close_settings(box)
        assert any(b["deck_id"] == deck and b["course"] == new_id for b in state()["bindings"])
        info = home()
        assert info["unavailable"] and r.meta["course"] == cid
        r.report["same_name_still_blocked"] = blocked()
        r.snap(r.w, "same-name-new-id")
        if not old:
            def replace(message):
                approval = message.findChild(QPushButton, "confirmCourseRoute")
                assert approval and message.defaultButton() != approval
                r.snap(message, "confirm-route")
                r.click(approval, "accept checked course")
            for i in range(2):
                r.nested(lambda: r.click(button(r.w, "恢复课程"), "restore"), replace, ("QMessageBox",))
                # A replacement must not inherit the deleted course's local exclusion.
                # The global rule still blocks generation until explicitly reviewed.
                info = home()
                assert r.meta["course"] == new_id and info["unavailable"] and not previous()
                row, = info["choices"]
                assert row["title"] == lesson.COURSE and row["course"] == new_id
                assert row["origin"] == "global" and row["id"] == key["id"] and row["active"]
                if i == 0:
                    r.click(r.w.night_undo, "undo rebind")
                    assert home()["recovery"]["course"] == new_id and r.meta["course"] == cid
            r.report["confirmed_replacement_undo"] = True
            r.report["global-replacement"] = dict(blocked=blocked(), inherited_exclusion=False)
            r.snap(r.w, "blocked-replacement")
            resolve("global", "-replacement", replacement=new_id)
        r.report["last_before_reopen"] = stamp(r.service(lambda s: lesson.repeat(s, r.meta)))
    elif number == 3:
        before = json.loads((r.args.out / "visit-2" / "report.json").read_text(encoding="utf8"))
        assert stamp(task) == before["last_before_reopen"]
        info = home()
        r.snap(r.w, "reopened-same-name")
        current = next(b["course"] for b in state()["bindings"] if b["deck_id"] == deck)
        if old:
            assert current != cid and info["unavailable"]
            r.report["same_name_failed_after_restart"] = blocked()
        else:
            assert current == cid and cid != task["origin_rules"]["course"]
            assert info["title"] == lesson.COURSE and not info["rule"]
            data = state()
            assert next(p for p in data["packages"] if p["id"] == key["id"])["enabled"]
            assert not next(a for a in data["assignments"]
                            if a["id"] == key["id"] and a["course"] == cid)["enabled"]
            r.click(r.ui.hero.action, "new question after recovery")
            view = r.trial()
            assert view.task["id"] != task["id"] and view.task["origin_rules"]["course"] == cid
            assert not view.task["origin_rules"]["active"]
            r.snap(view, "recovered-new-question")
            r.close_view(view)
            r.report["new_draft_after_reopen"] = True
    else:
        raise ValueError("Use exactly three visits for the local course probe.")
    r.report["original_unchanged"] = original()
    assert not any(b["share"] for b in state()["bindings"])
    assert not r.controller.bridge and not r.link.exists() and r.read() == [0, 0, 0]
