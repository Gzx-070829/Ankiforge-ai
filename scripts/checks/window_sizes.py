"""Native 03 continuation probe. Only imported by the disposable RC1 session harness."""
from __future__ import annotations

from pathlib import Path
import re
from unittest.mock import Mock, patch


COURSE = "图表与比率"
OTHER = "集合练习"
FRONT = "报名人数从 40 变到 60，通过人数从 20 变到 24。通过率怎样变化？"
PROMPT = "换一组人数，等我答完再解释。"
TASK = "matrix_rate_start"


def matrix(self, number, dialog):
    """Keep a single typed request visible while local fixtures change around it."""
    from aqt.qt import sip
    from PyQt6.QtCore import QPoint
    from ankiforge_ai.ui import studio_start

    assert __debug__ and self.args.smoke and self.args.scene == "matrix" and not self.args.old
    assert self.base.parent.parent.name.startswith("rc1-session-")
    assert Path(self.mw.col.path).resolve() == self.base / self.profile_name / "collection.anki2"
    assert self.controller.path.parent.resolve() == self.base / self.profile_name
    scratch = self.link.parent.parent.resolve()
    assert scratch.name.startswith("forge-course-tmp-") and self.cli.resolve().is_relative_to(scratch)
    assert self.controller.link == self.link and not self.link.exists() and not self.controller.bridge
    assert not self.controller.allowed_deck and self.read() == [0, 0, 0] and not dialog
    page, studio, controller = self.p, self.ui, self.controller
    did = self.meta["deck"]
    result = self.report["matrix"] = dict(visit=number, clipboard="in-memory double", states=[],
                                           cli=True, no_auto_prompt=True, model=False, writes=False)
    clip = Mock()
    clip.setText.side_effect = lambda text: setattr(clip.text, "return_value", text)

    def local(action="state", **fields):
        return self.service(lambda s: s.learning_library(action, **fields))

    def loaded():
        win = getattr(studio, "_chat", None)
        return win if win is not None and not sip.isdeleted(win) and win.isVisible() else None

    def refresh():
        before = studio._recent
        page.refresh()
        self.wait(lambda: not page.busy and studio._recent is not before, "刷新课程和接续入口")
        return studio._recent.get("next_study", {})

    def ordinary():
        caps = self.send("capabilities", prepare=dict(method="concept", deck_id=did))
        assert not caps.get("read_deck_id") and caps["guidance"]["deck_id"] == did
        self.session = caps["session"]
        return caps["guidance"]

    def refuse(request):
        future = self.pool.submit(self.wire, request)
        self.wait(future.done, "核对过期 CLI 请求")
        reply = future.result()
        assert reply.get("error") and "guidance" not in reply and "items" not in reply

    def safe(message):
        for value in (str(self.link), str(self.cli), str(scratch), controller.session, FRONT):
            assert value not in message
        assert not re.search(r"(?i)([a-z]:[\\/]|/Users/|/home/|token\s*=|--link)", message)

    def type_prompt(win):
        self.click(win.prompt.viewport(), "focus prompt")
        win.prompt.selectAll()
        self.type_text(win.prompt, PROMPT, "IME prompt")
        assert win.prompt.toPlainText() == PROMPT

    def toggle_paths(win):
        box = win.include_paths
        self.click(box, "toggle path inclusion", QPoint(9, box.height() // 2))

    def copy(win):
        text = win.message()
        safe(text)
        assert PROMPT in text and not win.include_paths.isChecked()
        clip.reset_mock()
        self.click(win.copy, "copy prompt")
        self.wait(lambda: not getattr(win, "pending", False), "核对并复制")
        clip.setText.assert_called_once_with(text)
        assert win.prompt.toPlainText() == PROMPT and win.copied and not win.received
        assert win.step.text().strip()
        clip.reset_mock()
        return text

    def start():
        assert not loaded()
        if studio.bridge.action.isVisible():
            self.click(studio.bridge.action, "open chat")
        else:
            def choose(menu):
                act = next(a for a in menu.actions() if "对话" in a.text() or "chat" in a.text().lower())
                self.click(menu, "open chat", menu.actionGeometry(act).center())
            self.nested(studio.menu_add, choose, ("QMenu",), True)
        win = self.wait(loaded, "打开接续对话")
        assert not win.copy.isEnabled() and win.route_text.isHidden()
        type_prompt(win)
        safe(win.message())
        self.snap(win, "matrix-offline")
        self.click(win.setup, "connection settings")
        self.wait(lambda: controller.manager and controller.manager.isVisible(), "显示连接设置")
        self.click(controller.manager.toggle, "enable local connection")
        self.wait(lambda: self.link.exists() and win.copy.isEnabled(), "连接可用")
        controller.manager.hide()
        assert win.prompt.toPlainText() == PROMPT
        self.click(win.paths, "show optional paths")
        assert win.include_paths.isVisible() and not win.include_paths.isChecked()
        toggle_paths(win)
        assert str(self.link) in win.message() and str(self.cli) in win.message()
        assert controller.session not in win.message()
        toggle_paths(win)
        self.click(win.paths, "collapse details")
        assert "course_check" not in copy(win)
        assert not controller.last_rpc
        self.snap(win, "matrix-copied")
        win.close()
        self.wait(lambda: not loaded(), "关闭普通对话")
        self.settle(.12)

    def course(ident=None, enabled=True, name=COURSE):
        return local("save", course=ident, name=name, enabled=enabled, options=dict(method="concept"))["id"]

    def bind(key, *, enabled=True, share=True):
        local("bind", course=key, deck_id=did, enabled=enabled, share=share)

    def rule(name, *, once=False, previous=None, target=None):
        opts = dict(deck_id=did, solo=True) if once else {}
        if previous:
            opts.update(previous=previous["id"], version=previous["version"])
        return local("remember", course=target or cid, method="concept", name=name,
                     lifetime="once" if once else "course", instructions="先说分母，再比较两个比率。",
                     scope="比例比较", exceptions="不用于纯计数。", **opts)

    def request(key, use):
        return dict(id=key, deck_id=did, model_id=self.meta["model"], use=use, method="concept",
                    goal="先辨别分母", source=FRONT, items=[dict(id="rate", front=FRONT,
                    back="降低。上次 20/40 = 50%，本次 24/60 = 40%。", quote=FRONT, locator="合成材料")])

    # Only the dialog's Python clipboard adapter is replaced. All widgets,
    # service operations, packaging, connection and CLI requests remain real.
    with patch.object(studio_start, "QApplication", clipboard=Mock(return_value=clip)):
        start()
        guide = ordinary()
        if number == 1:
            assert not guide["course_applied"] and not guide["active"]
            cid = course()
            other = course(name=OTHER)
            bind(cid)
            saved = rule("先列分母")
            rule("另一课问法", target=other)
            initial = ordinary()
            assert [r["id"] for r in initial["active"]] == [saved["id"]]
            self.send("submit", **request(TASK, initial["use"]))
            trial = self.trial(TASK)
            assert trial.items[0]["front"] == FRONT
            self.click(trial.trial.advance, "flip")
            self.wait(lambda: trial.progress.back and trial._ready, "回答翻面")
            self.close_view(trial)
        else:
            assert guide["course_applied"] and [r["scope"] for r in guide["active"]] == ["course"]
            cid = next(b["course"] for b in local()["bindings"] if b["deck_id"] == did)
            assert all(r["scope"] != "once" for r in guide["active"])
        fresh = refresh()
        assert fresh["status"] == "active" and fresh["course_name"] == COURSE
        assert fresh["pair"] == (False, TASK) and fresh["course_check"]
        self.snap(self.w, "matrix-ready")
        self.click(studio.hero.action, "checked course")
        win = self.wait(loaded, "打开本课接续")
        assert win.target == fresh and win.route_text.isHidden()
        safe(win.message())
        type_prompt(win)
        win.resize(474, 502)

        def checked():
            message = copy(win)
            info = win.target
            assert COURSE in message and info["deck_name"] in message
            assert f"deck_id={did}" in message and f'course_check="{info["course_check"]}"' in message
            args = dict(deck_id=did, course_check=info["course_check"])
            caps = self.send("capabilities", prepare=args)
            assert caps["guidance"]["continuation_version"] == 1
            assert caps["guidance"]["course_applied"] and caps["guidance"]["deck_id"] == did
            assert FRONT not in str(caps) and "handoffs" not in caps
            return args, caps["guidance"]

        def observe(scope, state, status, scopes, *, screenshot=False):
            active = ordinary()
            assert sorted(r["scope"] for r in active["active"]) == sorted(scopes), (scope, state)
            info = refresh()
            assert info["status"] == status, (scope, state, info.get("status"))
            assert win.prompt.toPlainText() == PROMPT and loaded() is win
            changed = info != win.target
            ready = bool(info.get("course_check"))
            if changed:
                assert win.stale and not win.copy.isEnabled() and win.recheck.isVisible()
                assert win.step.text().strip()
                clip.setText.assert_not_called()
            if ready and win.stale:
                self.click(win.recheck, "recheck request")
                self.wait(lambda: not win.pending, "更新课程核对")
                assert not win.stale and info == win.target and not win.include_paths.isChecked()
            assert win.copy.isEnabled() == ready and win.prompt.toPlainText() == PROMPT
            if ready:
                _, reply = checked()
                assert reply["active"] == active["active"]
            else:
                assert not studio._go_next
                self.click(win.recheck, "blocked recheck")
                self.wait(lambda: not win.pending, "拒绝失效接续")
                assert win.stale and not win.copy.isEnabled() and win.prompt.toPlainText() == PROMPT
                clip.setText.assert_not_called()
            if screenshot:
                self.snap(win, "matrix-" + scope + "-" + state)
            result["states"].append(dict(scope=scope, state=state, observed=status, checked_copy=ready,
                                         rules=sorted(scopes), text_preserved=True, stale_before_check=changed))

        if number == 1:
            observe("course", "active", "active", ["course"], screenshot=True)
            # An edit during the asynchronous check must prevent copying
            # either the obsolete text or the still-changing replacement.
            self.click(win.copy, "copy then edit")
            assert win.pending
            win.prompt.setPlainText(PROMPT + " 再举一个反例。")
            self.wait(lambda: not win.pending, "编辑期间不复制")
            clip.setText.assert_not_called()
            assert not win.copied
            win.prompt.setPlainText(PROMPT)
            result["edit_while_checking_blocked"] = True
            old, old_guide = checked()
            self.click(win.paths, "inspect checked prompt")
            toggle_paths(win)
            self.click(win.paths, "hide details")
            assert win.include_paths.isChecked()
            fields = dict(id=saved["id"], version=saved["version"], course=cid)
            local("assign", enabled=False, **fields)
            observe("course", "paused", "check", [], screenshot=True)
            refuse(dict(op="capabilities", prepare=old))
            refuse(dict(op="submit", session=self.session, **request("blocked_pause", old_guide["use"])))
            local("assign", enabled=True, **fields)
            bind(cid, share=False)
            observe("course", "revoked", "access", [], screenshot=True)
            bind(cid)
            saved = rule("先确认分母", previous=saved)
            observe("course", "edited", "active", ["course"])
            assert not win.include_paths.isChecked()
            result["paths_cleared_on_renewal"] = True
            bind(other)
            observe("course", "conflict", "access", ["course"])
            assert ordinary()["active"][0]["name"] == "另一课问法"
            bind(cid)

            built = next(p for p in local()["packages"] if p["id"] == "forge.concept" and p["builtin"])
            general = dict(id=built["id"], version=built["version"])
            local("enable", enabled=True, **general)
            observe("global", "active", "active", ["global", "course"], screenshot=True)
            local("enable", enabled=False, **general)
            observe("global", "paused", "active", ["course"])
            local("enable", enabled=True, **general)
            bind(cid, share=False)
            observe("global", "revoked", "access", ["global"])
            bind(cid)
            local("enable", id=built["id"], version="1.3.0", enabled=True)
            observe("global", "edited", "active", ["global", "course"])
            local("enable", enabled=True, **general)
            local("assign", course=cid, enabled=False, **general)
            observe("global", "conflict", "active", ["course"])
            local("unassign", course=cid, id=built["id"])
            local("enable", enabled=False, **general)

            rule("仅这次先读条件", once=True)
            observe("once", "active", "once", ["once"], screenshot=True)
            course(cid, enabled=False)
            observe("once", "paused", "access", [])
            course(cid)
            local("cancel_trial", deck_id=did)
            observe("once", "revoked", "active", ["course"])
            one = rule("仅这次比较条件", once=True)
            observe("once", "edited", "once", ["once"])
            try:
                rule("另一临时问法", once=True)
            except RuntimeError as exc:
                assert "待试" in str(exc) or "pending" in str(exc).lower()
            else:
                raise AssertionError("待试的问法被替换")
            assert ordinary()["active"][0]["id"] == one["id"]
            observe("once", "conflict", "once", ["once"])

            bind("", enabled=False, share=False)
            observe("none", "active", "access", [], screenshot=True)
            bind(cid, enabled=False)
            observe("none", "paused", "access", [])
            bind(cid, share=False)
            observe("none", "revoked", "access", [])
            rule("改问法不自动授权", previous=saved)
            observe("none", "edited", "access", [])
            bind(other, share=False)
            observe("none", "conflict", "access", [])
            bind(cid)
            observe("course", "restored", "active", ["course"])
        else:
            observe("course", "reopened", "active", ["course"], screenshot=True)
            for case in ("deck", "rename", "reconnect", "newer", "unfinished"):
                old, receipt = checked()
                before = win.target["deck_name"]
                if case == "deck":
                    self.query(lambda c: c.decks.select(c.decks.id("临时对照")))
                elif case == "rename":
                    self.query(lambda c: c.decks.rename(c.decks.get(did), "临时改名"))
                elif case == "reconnect":
                    controller.disconnect()
                    self.wait(lambda: not self.link.exists() and not win.copy.isEnabled(), "断开接续")
                    assert win.prompt.toPlainText() == PROMPT
                    self.snap(win, "matrix-disconnected")
                    controller.connect()
                    self.wait(lambda: self.link.exists(), "重新连接")
                    ordinary()
                elif case == "newer":
                    later = f"matrix_unrelated_{number}"
                    draft = self.send("submit", defer_open=True, **request(later, ordinary()["use"]))
                    assert draft["id"] == later and draft["state"] == "draft"
                else:
                    # An actual new version needs another look before it can
                    # count as tried. Do not fabricate a checkpoint in SQLite.
                    version = studio._recent["resume"][False, TASK]["version"]
                    changed = f"第 {number} 版。{FRONT} 先列两次的分母。"
                    edit = self.send("revise", id=TASK, version=version, defer_open=True,
                                     changes=[dict(id="rate", front=changed)])
                    assert edit["version"] == version + 1
                current = refresh()
                assert win.stale and not win.received and not win.copy.isEnabled() and win.prompt.toPlainText() == PROMPT
                clip.setText.assert_not_called()
                refuse(dict(op="capabilities", prepare=old))
                refuse(dict(op="submit", session=self.session, **request("blocked_" + case, receipt["use"])))
                if case == "deck":
                    self.query(lambda c: c.decks.select(did))
                elif case == "rename":
                    self.query(lambda c: c.decks.rename(c.decks.get(did), before))
                elif case == "newer":
                    assert current["pair"] == (False, later) and not current.get("course_check")
                    self.snap(win, "matrix-newer-blocked")

                    def remove_fixture(s):
                        # Only the extra synthetic task created just above.
                        task = s.request(dict(op="open", id=later, session=s.session))
                        assert task["id"] == later != TASK and task["deck_id"] == did
                        assert task["items"][0]["front"] == FRONT and task["version"] == 1
                        assert task["collection"] == s.target.identity and task["state"] == "draft"
                        s.clean(s.cancel(task))

                    self.service(remove_fixture)
                elif case == "unfinished":
                    row = studio._recent["resume"][False, TASK]
                    assert row["changed"] and not current.get("course_check")
                    self.snap(win, "matrix-unfinished-blocked")
                    win.close()
                    self.wait(lambda: not loaded(), "关闭已失效请求")
                    self.click(studio.hero.action, "review changed draft")
                    review = self.wait(lambda: controller.windows.get(TASK), "重新核对原稿")
                    self.ready(review)
                    if review.mode == "review":
                        self.click(review.to_trial, "retry updated question")
                    review = self.trial(TASK)
                    assert review.items[0]["front"] == changed and not review.progress.back
                    self.snap(review, "matrix-unfinished-review")
                    self.click(review.trial.advance, "flip updated draft")
                    self.wait(lambda: review._ready and review.progress.back, "新版翻面")
                    self.close_view(review)
                    live = refresh()
                    assert live["course_check"] != old["course_check"] and live["pair"] == (False, TASK)
                    result["states"].append(dict(scope="recovery", state=case, stale_submit_blocked=True,
                                                 updated_trial_completed=True, text_preserved=True))
                    break
                observe("recovery", case, "active", ["course"], screenshot=True)
                assert win.target["course_check"] != old["course_check"]
                result["states"][-1]["stale_submit_blocked"] = True
        if loaded():
            win.close()
        controller.disconnect()
        self.wait(lambda: not self.link.exists(), "关闭本机连接")
        assert self.read() == [0, 0, 0] and not controller.allowed_deck and not controller.windows
        assert [(k, state) for k, state, _ in self.service(lambda s: s.recent())] == [(TASK, "draft")]
        result.update(only_original_draft=True, typed_prompt_preserved=True, paths_opt_in=True,
                      explicit_connection=True, disconnected=True)
