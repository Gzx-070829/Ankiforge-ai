"""Observe 0.25.4 through its own Windows widgets and packaged CLI. No product patches."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock, patch


SOURCE = "报名人数从 40 变到 60，通过人数从 20 变到 24。"
FRONT = SOURCE + "通过率怎样变化？"
CHANGED = FRONT + " 先列两次的分母。"
ANSWER = "降低。上次 20/40 = 50%，本次 24/60 = 40%。"
TASK = "baseline_rate"
COURSE = "图表与比率"


def old_handoff(self, number, dialog):
    from aqt.qt import sip
    from ankiforge_ai import __version__
    from ankiforge_ai.ui import studio_start

    def isolated():
        if not __debug__:
            raise RuntimeError("旧版复现必须启用断言")
        assert self.args.smoke and self.args.old and self.args.scene == "old-handoff"
        assert __version__ == "0.25.4" and self.report["build"]["commit"].startswith("3e7305d")
        assert number in (1, 2) and self.base.parent.parent.name.startswith("rc1-session-")
        assert self.controller.col is self.mw.col and self.mw.pm.name == self.profile_name
        assert Path(self.mw.col.path).resolve() == self.base / self.profile_name / "collection.anki2"
        assert self.controller.path.parent.resolve() == self.base / self.profile_name
        assert self.controller.link == self.link and self.controller.isolated_cli == self.cli
        assert self.link.parent.parent.resolve().name.startswith("forge-course-tmp-")
        assert self.cli.resolve().is_relative_to(self.link.parent.parent.resolve())
        assert not self.controller.allowed_deck

    isolated()
    page, studio, controller = self.p, self.ui, self.controller
    deck = self.meta["deck"]
    result = self.report["old_handoff"] = dict(visit=number, clipboard="in-memory double", cases=[],
                                             cli=True, model=False, confirmed_here=0)
    assert dialog and dialog.isVisible() and not controller.bridge and not self.link.exists()
    assert self.read() == ([0, 0, 0] if number == 1 else [1, 1, 0])
    self.snap(dialog, "old-initial-prompt")
    self.click(dialog.setup, "connection settings")
    self.wait(lambda: controller.manager and controller.manager.isVisible(), "旧版连接设置")
    self.click(controller.manager.toggle, "enable isolated CLI")
    self.wait(lambda: self.link.exists() and dialog.copy.isEnabled(), "旧版独立连接")
    controller.manager.hide()
    dialog.close()
    self.settle(.16)

    def wire(**request):
        job = self.pool.submit(self.wire, request)
        self.wait(job.done, "旧版 CLI 返回")
        return job.result()

    def refresh():
        previous = studio._recent
        page.refresh()
        self.wait(lambda: not page.busy and studio._recent is not previous, "刷新旧版首页")
        return studio._recent

    def guidance():
        caps = self.send("capabilities", prepare=dict(deck_id=deck, method="concept"))
        assert caps["deck_id"] == deck and not caps.get("read_deck_id")
        self.session = caps["session"]
        return caps["guidance"]

    def payload(ident, use, front=FRONT):
        return dict(id=ident, deck_id=deck, model_id=self.meta["model"], use=use, method="concept",
                    goal="比较两次的分母", source=SOURCE, items=[dict(id="rate", front=front,
                    back=ANSWER, quote=SOURCE, locator="合成材料")])

    def clean_extra(ident, front):
        # A fixture may only remove the fresh probe it just created. This
        # never touches the source task, a written receipt or Anki notes.
        isolated()
        assert ident != TASK and ident.startswith("baseline_extra_") and not controller.windows

        def clean(s):
            view = s.request(dict(op="open", id=ident, session=s.session))
            assert view["collection"] == s.target.identity and view["id"] == ident
            assert view["state"] == "draft" and view["version"] == 1 and view["deck_id"] == deck
            assert [i["front"] for i in view["items"]] == [front]
            s.clean(s.cancel(view))

        self.service(clean)

    def done():
        isolated()
        assert self.read() == [1, 1, 0]
        stored = self.query(lambda c: c.db.all("select c.did,n.flds from notes n join cards c on c.nid=n.id"))
        assert len(stored) == 1 and stored[0][0] == deck
        assert CHANGED in stored[0][1] and "20/40" in stored[0][1] and "24/60" in stored[0][1]
        methods = guidance()["active"]
        assert [r["name"] for r in methods] == ["先列分母"]
        data = refresh()
        assert list(data["resume"]) == [(False, TASK)] and data["resume"][False, TASK]["state"] == "done"
        result.update(next_study_available=bool(data["next_study"]), method_count=len(methods),
                      hero_action=studio.hero.action.text().strip(), checked_action=bool(studio._go_next),
                      readback=True, notes=1, cards=1, reviews=0)
        self.snap(self.w, "old-after-write" if number == 1 else "old-reopened")
        assert not data["next_study"] and not studio._go_next
        controller.disconnect()
        self.wait(lambda: not self.link.exists(), "关闭旧版独立连接")

    if number == 2:
        done()
        return

    def setup(s):
        course = s.learning_library("save", course=None, name=COURSE, enabled=True, options=dict(method="concept"))["id"]
        s.learning_library("bind", course=course, deck_id=deck, enabled=True, share=True)
        s.learning_library("remember", course=course, lifetime="course", method="concept", name="先列分母",
                           instructions="先说分母，再比较两个比率。", scope="比例比较", exceptions="不用于纯计数。")

    assert not guidance()["active"]
    self.service(setup)
    initial = guidance()
    assert initial["active"][0]["name"] == "先列分母"
    self.send("submit", **payload(TASK, initial["use"]))
    original = self.trial(TASK)
    assert original.items[0]["front"] == FRONT
    self.click(original.trial.advance, "flip source")
    self.wait(lambda: original.progress.back and original._ready, "旧版原题翻面")
    self.close_view(original)
    clip = Mock()
    with patch.object(studio_start, "QApplication", clipboard=Mock(return_value=clip)):
        for case in ("deck", "rename", "newer", "unfinished"):
            before = refresh()
            info = before["next_study"]
            assert list(before["resume"]) == [(False, TASK)] and info["pair"] == (False, TASK)
            assert info["course_name"] == COURSE and info["deck_id"] == deck and info["course_check"]
            self.click(studio.hero.action, "open checked continuation")
            chat = self.wait(lambda: studio._chat if studio._chat and not sip.isdeleted(studio._chat)
                             and studio._chat.isVisible() else None, "旧版接续窗")
            assert chat.target == info
            prompt = "换一组人数，等我答完再解释。"
            self.click(chat.prompt.viewport(), "focus old prompt")
            chat.prompt.selectAll()
            self.type_text(chat.prompt, prompt, "old prompt")
            text = chat.message()
            args = dict(deck_id=deck, course_check=info["course_check"])
            assert f'deck_id={deck}' in text and f'course_check="{args["course_check"]}"' in text
            assert all(x not in text for x in (self.session, str(self.link), str(self.cli), FRONT))
            clip.text.return_value = text
            self.click(chat.copy, "copy checked request")
            self.wait(lambda: not chat.pending, "复制旧版请求")
            clip.setText.assert_called_once_with(text)
            clip.reset_mock()
            prepared = self.send("capabilities", prepare=args)["guidance"]
            assert prepared["deck_id"] == deck and prepared["active"][0]["name"] == "先列分母"
            if case == "deck":
                alternate = self.query(lambda c: c.decks.id("临时对照"))
                assert alternate != deck
                self.query(lambda c: c.decks.select(alternate))
                assert self.query(lambda c: c.decks.current()["id"]) == alternate
            elif case == "rename":
                self.query(lambda c: c.decks.rename(c.decks.get(deck), "临时改名"))
                assert self.query(lambda c: c.decks.get(deck)["name"]) == "临时改名"
            elif case == "newer":
                newer = "baseline_extra_later"
                self.send("submit", defer_open=True, **payload(newer, guidance()["use"]))
            else:
                self.send("revise", id=TASK, version=1, changes=[dict(id="rate", front=CHANGED)])
                updated = self.trial(TASK)
                assert updated.items[0]["front"] == CHANGED and not updated.progress.visited
                self.snap(updated, "old-unfinished-front")
                self.close_view(updated)
            after = refresh()
            if case == "newer":
                assert after["next_study"]["pair"] == (False, newer)
            elif case == "unfinished":
                row = after["resume"][False, TASK]
                assert row["seen"] == 0 and row["changed"]
            assert chat.stale and not chat.copy.isEnabled() and chat.prompt.toPlainText() == prompt
            clip.setText.assert_not_called()
            self.snap(chat, "old-" + case + "-blocked")
            chat.close()
            again = wire(op="capabilities", prepare=args)
            ident = "baseline_extra_" + case
            question = SOURCE + "请比较两次通过率，并说明理由。"
            response = wire(op="submit", session=self.session, **payload(ident, prepared["use"], question))
            item = dict(case=case, stale_ui=True, copied_text_preserved=True, prepare_rejected="error" in again,
                        submit=response.get("state", "error"), destination=response.get("deck_id"),
                        original_deck=deck, counts=self.read())
            result["cases"].append(item)
            assert item["prepare_rejected"] and "guidance" not in again and item["counts"] == [0, 0, 0]
            assert item["submit"] == "draft" and item["destination"] == deck and response["id"] == ident
            arrived = self.trial(ident)
            assert arrived.items[0]["front"] == question and arrived.task["deck_id"] == deck
            self.snap(arrived, "old-" + case + "-accepted")
            self.close_view(arrived)
            clean_extra(ident, question)
            if case == "deck":
                self.query(lambda c: c.decks.select(deck))
            elif case == "rename":
                self.query(lambda c: c.decks.rename(c.decks.get(deck), info["deck_name"]))
            elif case == "newer":
                clean_extra(newer, FRONT)

    data = refresh()
    assert list(data["resume"]) == [(False, TASK)] and data["resume"][False, TASK]["changed"]
    self.click(studio.hero.action, "review updated source")
    review = self.wait(lambda: controller.windows.get(TASK), "恢复唯一一份核对中的草稿")
    self.ready(review)
    if review.mode == "review":
        self.click(review.to_trial, "retry source")
    review = self.trial(TASK)
    assert review.items[0]["front"] == CHANGED and not review.progress.back
    self.click(review.trial.advance, "flip revised source")
    self.wait(lambda: review.progress.back and review._ready, "重看原题答案")
    self.close_view(review)
    assert refresh()["next_study"]["course_check"]
    self.snap(self.w, "old-before-write")
    self.click(studio.next_study.old.action, "revisit original")
    review = self.trial(TASK)
    self.click(review.trial.advance, "flip before checklist")
    self.wait(lambda: review.progress.back and review._ready, "翻面后查看清单")
    self.click(review.trial.advance, "open checklist")
    self.wait(lambda: review.mode == "keep" and review.approve.isEnabled() and review.approve.isVisible(),
              "旧版写入清单")
    self.snap(review, "old-confirm")
    isolated()
    assert self.read() == [0, 0, 0] and list(controller.windows) == [TASK]
    assert controller.windows[TASK] is review and review.task["deck_id"] == deck
    assert review.task["version"] == 2 and [i["front"] for i in review.items if i["selected"]] == [CHANGED]
    assert review.panel.isVisible() and self.query(lambda c: c.decks.current()["id"]) == deck
    self.click(review.approve, "confirm one synthetic note")
    self.wait(lambda: not review._busy and (review._error or not review.draft), "旧版写入回执")
    assert not review._error and review.task["state"] == "done"
    result["confirmed_here"] = 1
    self.snap(review, "old-receipt")
    self.close_view(review)
    done()
