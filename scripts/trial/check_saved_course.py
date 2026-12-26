"""Independent process visits to the same disposable course. No human or inference."""
from hashlib import sha256
import json
from time import monotonic


def visit(r, number, w, task):
    from aqt.qt import QTimer, QMenu, Qt, sip
    from PyQt6.QtGui import QInputMethodEvent
    from PyQt6.QtTest import QTest
    from ankiforge_ai.ui import studio_appearance as appearance
    import course_questions as n
    from course_window import NextQuestion
    assert r.args.smoke and r.out.is_relative_to(r.args.out) and not r.controller.bridge
    w.resize(1136, 760)
    out = r.report

    def ready(d):
        r.wait(lambda: not d._busy and d._ready and d.mode == "trial" and d.trial.advance.isEnabled(), "trial")
        assert d.night_teach.isVisible() and d.night_new.isVisible()
        assert not d._error and not d.approve.isEnabled()
        return d

    def shown(key):
        return ready(r.wait(lambda: r.controller.windows.get(key), "trial window"))

    def read(d):
        return d.items[0]["front"]

    def flip(d):
        if not d.progress.back:
            d.trial.advance.click()
        r.wait(lambda: d.progress.back and d._ready and d.trial.variation.isEnabled() and
               d.trial.variation.isVisible(), "answer")

    def close(d):
        d.close()
        r.wait(lambda: sip.isdeleted(d) or d._closed, "return")
        r.settle(.24)
        r.wait(lambda: not w.learning.busy, "home refresh")

    def settings(d, action):
        timer = QTimer(d)
        seen, bad = [], []

        def choose():
            dlg = r.app.activeModalWidget()
            if not isinstance(dlg, NextQuestion):
                return
            timer.stop()
            try:
                if action in ("save", "temporary", "cancel"):
                    assert dlg.temporary.isVisible() and dlg.save.isVisible()
                    temp = action == "temporary"
                    if temp:
                        assert dlg.question.text() == "下标的和对吗？"
                    else:
                        assert not dlg.save.isEnabled()
                    dlg.choices["pair" if temp else "miss"].click()
                    hint = "先配对，再相乘。" if temp else "下标的和对吗？"
                    dlg.question.setText(hint)
                    assert dlg.question.text() == hint and dlg.temporary.isEnabled()
                    assert hint not in dlg.state.text() and not hasattr(dlg, "preview")
                    if action != "cancel":
                        r.capture(dlg, action)
                    assert dlg.save.isEnabled()
                elif action == "pause":
                    assert dlg.pause.isVisible() and dlg.question.text() == "下标的和对吗？"
                    dlg.resize(384, 475)
                    r.capture(dlg, "pause")
                elif action == "adopt":
                    assert dlg.choices["pair"].isChecked() and dlg.question.text() == "先配对，再相乘。"
                    assert not dlg.temporary.isVisible() and dlg.save.isEnabled()
                    assert dlg.activate.isVisible() and not dlg.activate.isChecked()
                    assert dlg.save.text() == "保存并暂停"
                    r.capture(dlg, "keep-trial-paused")
                seen.append(True)
                QTest.mouseClick(dlg.save if action == "adopt" else getattr(dlg, action), Qt.MouseButton.LeftButton)
            except BaseException as error:
                bad.append(error)
                dlg.reject()

        timer.timeout.connect(choose)
        timer.start(100)

        def stop():
            dlg = r.app.activeModalWidget()
            if isinstance(dlg, NextQuestion) and dlg.parentWidget() is d:
                bad.append(ValueError("method not saved " + dlg.problem.text()))
                dlg.locked = False
                dlg.reject()

        timeout = QTimer(d)
        timeout.setSingleShot(True)
        timeout.timeout.connect(stop)
        timeout.start(14500)
        trigger = d.trial.adopt if action == "adopt" else d.night_teach
        assert trigger.isVisible() and trigger.isEnabled(), action
        QTest.mouseClick(trigger, Qt.MouseButton.LeftButton)
        r.wait(lambda: seen or bad, "teaching dialogue")
        timeout.stop()
        if bad:
            raise bad[0]

    def current():
        return r.service(lambda s: n.previous(s, r.meta["course"]))

    def next_draft(trigger):
        opened = set(r.controller.windows)
        t = monotonic()
        trigger.click()
        key = r.wait(lambda: next((k for k in r.controller.windows if k not in opened), None), "new draft")
        dialog = shown(key)
        out["new_to_ready_ms"] = round((monotonic()-t)*1000, 2)
        return dialog

    def transfer(d):
        d.trial.variation.click()
        menu = r.wait(lambda: next((m for m in d.findChildren(QMenu) if m.isVisible()), None), "change")
        change = menu.actions()[0]
        menu.close()
        change.trigger()
        p = r.wait(lambda: next(iter(r.controller._variation_windows.values()), None), "practice")
        r.wait(lambda: p.practice and p.practice.ready and p.main.isEnabled() and not p.busy, "variant")
        assert not p.back and p.view["state"] == "ready" and "本机出题" in p.context.text()
        assert p.view["item"]["front"] != read(d) and "下标的和对吗？" in p.view["item"]["front"]
        p.resize(488, 734)
        r.capture(p, "variation")
        p.main.click()
        r.wait(lambda: p.back and p.main.isEnabled() and p.practice.ready, "variant answer")
        r.capture(p, "variation-answer")
        p._run("finish", outcome="skip")
        r.wait(lambda: p.closed, "return from variation")
        assert d.progress.back and not r.controller.bridge

    if number == 1:
        assert not current() and task["id"].startswith("night_base_")
        d = shown(task["id"])
        d.resize(1104, 742)
        r.capture(d, "first")
        point, xs, hs = n.data(n.CODE.fullmatch(task["id"])[2])
        attempt = "、".join(f"({k}, {j})" for k, j in n.terms(point, xs, hs))
        d.trial.scratch.setPlainText(attempt)
        flip(d)
        r.capture(d, "first-answer")
        settings(d, "cancel")
        assert not current()
        settings(d, "save")
        saved = current()
        assert saved["enabled"] and saved["style"] == "miss"
        assert saved["reminder"] == "下标的和对吗？" and "下标的和对吗？" not in read(d)
        assert d.trial.scratch.toPlainText() == attempt
        r.capture(d, "saved")
        assert d.night_undo.isVisible()
        d.night_undo.click()
        r.wait(lambda: "已撤销" in d.night_status.text(), "undo course setting")
        assert not current()
        settings(d, "save")
        saved = current()
        assert saved["enabled"] and saved["reminder"] == "下标的和对吗？"
        out["undo_verified"] = True
        out.update(cancel_kept_empty=True, original_unchanged=True, saved_version=saved["version"])
        close(d)
    elif number == 2:
        assert task["id"].startswith("night_base_") and current()["enabled"]
        r.capture(w, "tomorrow")
        studio = w.learning.studio
        assert studio.hero.action.text().strip() == "再来一题", studio.hero.action.text()
        assert studio.next_study.old.action.isVisible()
        assert not studio.gallery_box.isVisible()
        w.resize(449, 744)
        r.capture(w, "tomorrow-narrow")
        assert studio.hero.other.isVisible() and studio.hero.other.text() == "调整问法"
        assert studio.hero.other.visibleRegion().boundingRect().width() >= 60
        assert not studio.next_study.rule.isVisible()
        assert appearance.change(w, mode="dark", hero="moon")
        r.capture(w, "moon-night")
        w.resize(1136, 760)
        r.capture(w, "night-desktop")
        assert appearance.change(w, mode="light", hero="pine")
        r.capture(w, "tomorrow-pine")
        w.resize(449, 744)
        r.capture(w, "pine-narrow")
        assert appearance.change(w, mode="dark", hero="planet")
        r.capture(w, "planet-narrow")
        w.resize(1136, 760)
        assert appearance.change(w, mode="light", hero="moon")
        r.settle(.23)
        studio.next_study.old.action.click()
        old = shown(task["id"])
        assert "下标的和对吗？" not in read(old) and not old.trial.scratch.toPlainText()
        r.capture(old, "previous")
        old_text = read(old)
        close(old)
        d = next_draft(studio.hero.action)
        assert d.task["id"].startswith("night_miss_") and "下标的和对吗？" in read(d)
        assert n.PROMPTS["miss"][1] in read(d) and read(d).splitlines()[1:3] != old_text.splitlines()[1:3]
        d.resize(1104, 742)
        r.capture(d, "new")
        assert d.trial.receipt.text() == "本课 · 找出零贡献", d.trial.receipt.text()
        assert not d.trial.method.isVisible() and not d.trial.method.toolTip()
        box = d.trial.scratch
        box.setFocus()
        r.settle(.16)
        r.app.sendEvent(box, QInputMethodEvent("hui dao", []))
        commit = QInputMethodEvent()
        commit.setCommitString("回到原题")
        r.app.sendEvent(box, commit)
        QTest.keyClick(box, Qt.Key.Key_Space)
        box.insertPlainText("还在这里")
        assert box.toPlainText() == "回到原题 还在这里" and not d.progress.back
        r.capture(d, "typing")
        QTest.keyClick(box, Qt.Key.Key_Tab)
        assert not box.hasFocus() and not d.progress.back
        out["qt_ime_preedit_commit_space_tab"] = True
        d.studio.navigate("home")
        r.wait(lambda: not w.learning.busy and studio._target["resume"].get("id") == d.task["id"], "workbench")
        r.settle(.31)
        r.capture(w, "continue")
        assert studio.hero.action.text().strip() == "继续作答", studio.hero.action.text()
        windows = set(r.controller.windows)
        studio.hero.action.click()
        r.settle(.38)
        assert ready(d).trial.scratch.toPlainText() == "回到原题 还在这里"
        assert set(r.controller.windows) == windows and not d.progress.back
        out["live_answer_preserved"] = True
        d.trial.scratch.clear()
        d.resize(422, 685)
        r.capture(d, "narrow")
        assert appearance.change(d, mode="dark", hero="moon")
        r.capture(d, "narrow-night")
        assert appearance.change(d, mode="light", hero="moon")
        flip(d)
        assert "找出零贡献" in d.trial.method.toolTip()
        r.capture(d, "narrow-answer")
        d.resize(1104, 742)
        r.capture(d, "new-answer")
        transfer(d)
        saved = current()
        settings(d, "temporary")
        once = shown(r.wait(lambda: next((k for k in r.controller.windows if k.startswith("night_pair_")), None),
                            "temporary"))
        assert n.requirement("pair") in read(once) and "先配对，再相乘。" in read(once)
        assert "下标的和对吗？" not in read(once) and current() == saved
        assert once.trial.receipt.text() == "仅此题 · 先列下标对"
        assert [rule["scope"] for rule in once.task["origin_rules"]["active"]] == ["once"]
        r.capture(once, "trial-once")
        flip(once)
        after = next_draft(once.night_new)
        assert after.task["id"].startswith("night_miss_") and "下标的和对吗？" in read(after)
        flip(after)
        r.capture(after, "default-again")
        out.update(saved_after_process_exit=True, scratch_cleared=True, regenerated=True, old_intact=True,
                   once_consumed=True, default_restored=True, local_transfer=True)
        for item in (d, once, after):
            close(item)
    else:
        assert current()["enabled"] and current()["style"] == "miss"
        assert task["id"].startswith("night_miss_") and "下标的和对吗？" in task["items"][0]["front"]
        r.capture(w, "after-restart")
        d = next_draft(w.learning.studio.hero.action)
        assert d.task["id"].startswith("night_miss_") and "下标的和对吗？" in read(d)
        flip(d)
        settings(d, "pause")
        assert not current()["enabled"] and "下标的和对吗？" in read(d)
        close(d)
        w.resize(424, 707)
        r.capture(w, "paused-home")
        d = next_draft(w.learning.studio.hero.action)
        assert d.task["id"].startswith("night_base_") and "下标的和对吗？" not in read(d)
        r.capture(d, "paused-result")
        flip(d)
        settings(d, "temporary")
        once = shown(r.wait(lambda: next((k for k in r.controller.windows if k.startswith("night_pair_")), None),
                            "temporary"))
        assert n.requirement("pair") in read(once) and "先配对，再相乘。" in read(once)
        r.capture(once, "trial-once")
        flip(once)
        saved = current()
        settings(once, "adopt")
        assert not once.trial.adopt.isVisible() and not once._adopt_trial
        applied = current()
        assert not applied["enabled"] and applied["style"] == "pair"
        assert applied["version"] != saved["version"] and applied["reminder"] == "先配对，再相乘。"
        assert once.night_undo.isVisible()
        once.night_undo.click()
        r.wait(lambda: "已撤销" in once.night_status.text(), "undo trial adoption")
        assert current() == saved and n.requirement("pair") in read(once)
        assert not once.trial.adopt.isVisible()
        out["trial_adoption_preserved_pause_and_undo"] = True
        after = next_draft(once.night_new)
        assert after.task["id"].startswith("night_base_") and "下标的和对吗？" not in read(after)
        assert not current()["enabled"]
        flip(after)
        out.update(default_after_exit=True, paused=True, unconsumed_old_draft_intact=True, once_consumed=True)
        for item in (after, once, d):
            close(item)
    out["counts"] = r.query(lambda c: [c.note_count(), c.card_count(), c.db.scalar("select count(*) from revlog")])
    assert out["counts"] == [0, 0, 0]
    assert not r.link.exists() and not r.controller.bridge and not r.service(
        lambda s: s.request(dict(op="capabilities"))["handoffs"])
    w.leave.click()


def guards(root, args):
    """Only invoked by the smoke harness in a newly owned temporary directory."""
    from open_saved_course import lease, validate, PROFILE
    assert args.smoke and root.parent.name.startswith("forge-night-test-")
    path = root/"profile"/PROFILE/"collection.anki2"
    before = sha256(path.read_bytes()).hexdigest()
    with lease(root):
        try:
            with lease(root):
                raise AssertionError("second launch was allowed")
        except (ValueError, OSError):
            pass
    extra = root/"profile"/"addons21"/"outside"
    extra.mkdir()
    try:
        validate(root, args)
        raise AssertionError("unrecognized addon")
    except ValueError:
        pass
    extra.rmdir()
    validate(root, args)
    assert before == sha256(path.read_bytes()).hexdigest()
