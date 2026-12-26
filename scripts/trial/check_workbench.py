"""Two fresh Windows processes, the shipped CLI and synthetic feedback. No external assistant."""
from pathlib import Path
from time import perf_counter


def visit(r, number, w, dialog):
    from aqt.qt import QMenu, QTimer, sip
    from ankiforge_ai.ui import studio_start
    from ankiforge_ai.ui.ui_locale import activate_language
    assert r.args.smoke and r.base.parent.parent.name.startswith("forge-lab-test-")
    assert r.cli.is_file() and r.cli.parent.parent.joinpath("SKILL.md").is_file()
    assert r.cli.parent.parent.parent == r.link.parent.parent
    assert r.base / r.profile_name / "collection.anki2" == Path(r.mw.col.path).resolve()
    studio = w.learning.studio
    assert dialog is None and getattr(studio, "_chat", None) is None
    assert r.query(lambda c: not c.note_count() and not c.card_count() and not c.db.scalar("select count(*) from revlog"))
    if number == 1:
        assert studio.bridge.action.isVisible() and studio.bridge.action.isEnabled()
        studio.bridge.action.click()
    else:
        # On return the first-use actions give way to the unfinished work.
        assert not studio.bridge.action.isVisible() and w.learning.add_file.isVisible()
        selected = []

        def from_menu():
            menu = r.app.activePopupWidget()
            if isinstance(menu, QMenu):
                action = next((a for a in menu.actions() if a.text() == "接续已有对话"), None)
                if action and action.isEnabled() and action.isVisible():
                    selected.append(action.text())
                    action.trigger()
                menu.close()

        QTimer.singleShot(0, from_menu)
        w.learning.add_file.click()
        assert selected == ["接续已有对话"], "回访的添加菜单中缺少接续已有对话"
    dialog = r.wait(lambda: getattr(studio, "_chat", None), "从已有对话开始")
    assert type(dialog) is studio_start.FromChat and dialog.isVisible() and dialog.route_text.isHidden()
    assert not dialog.copied and not dialog.received and "course_check" not in dialog.message()
    assert not r.link.exists() and not r.controller.bridge and not r.controller.allowed_deck
    assert str(r.cli) not in dialog.message() and str(r.link) not in dialog.message()
    dialog.paths.click()
    assert dialog.include_paths.isVisible() and not dialog.include_paths.isChecked()
    dialog.include_paths.click()
    assert str(r.cli) in dialog.message() and f'--link "{r.link}"' in dialog.message()
    dialog.include_paths.click()
    dialog.paths.click()
    assert dialog.route_text.isHidden() and not dialog.include_paths.isChecked()
    assert str(r.cli) not in dialog.message() and str(r.link) not in dialog.message()
    assert not r.link.exists() and not dialog.copy.isEnabled()
    assert not r.controller.bridge and not r.controller.allowed_deck

    def shot(widget, name, width=485, height=424):
        widget.resize(width, height)
        r.settle(.2)
        assert widget.isVisible() and widget.grab().save(str(r.out / (name + ".png")))

    def local(action, **fields):
        return r.service(lambda s: s.learning_library(action, **fields))

    def prepare():
        return r.send("capabilities", prepare=dict(method="concept"))

    shot(dialog, "closed")
    sentence = dialog.prompt.toPlainText()
    dialog.setup.click()
    r.wait(lambda: r.controller.manager and r.controller.manager.isVisible(), "连接设置")
    manager = r.controller.manager
    assert not r.link.exists()
    manager.toggle.click()
    r.wait(lambda: r.link.exists() and "等待" in dialog.step.text() and dialog.copy.isEnabled(), "等待工具")
    manager.hide()
    shot(dialog, "waiting")
    caps = prepare()
    assert not caps.get("read_deck_id")
    r.session = caps["session"]
    deck = caps["deck_id"]
    assert deck == r.meta["deck"]
    r.wait(lambda: "工具已访问" in dialog.step.text(), "工具访问")
    assert dialog.prompt.toPlainText() == sentence and "已发送" not in dialog.step.text()
    shot(dialog, "reached")
    title = "数据分析与科研表达 · 人数、比例与分母的变化如何影响同一个结论"
    if number == 1:
        assert not caps["guidance"]["active"]
        course = local("save", course=None, name=title, enabled=True, options={"method": "concept"})["id"]
        saved = local("remember", lifetime="course", course=course, scope="比较比率",
                      name="先列分母", method="concept", instructions="换一组人数，判断占比，列两个分母说明理由。",
                      exceptions="不用于纯计数。")
        binding = dict(course=course, deck_id=deck, enabled=True)
        local("bind", **binding, share=False)
        assert not prepare()["guidance"]["active"]
        local("bind", **binding, share=True)
        caps = prepare()
        assert caps["guidance"]["active"][0]["id"] == saved["id"]
        r.report.update(unshared_hidden=True, explicit_binding=True)
    rule = caps["guidance"]["active"]
    assert len(rule) == 1 and "先列分母" in str(rule)
    assert not caps.get("read_deck_id")
    dialog.close()
    if number == 2:
        extended = studio_start.FromChat(w.learning, lesson=title)
        extended.show()
        shot(extended, "course-long", 450, 524)
        assert title in extended.prompt.toPlainText()
        extended.close()
        activate_language("en")
        english = studio_start.FromChat(w.learning, lesson="A change in totals and a change in the response rate")
        english.show()
        shot(english, "prompt-en", 450, 514)
        assert english.copy.isEnabled() and english.width() <= 450 and "Tool connected" in english.step.text()
        assert "A change in totals and a change in the response rate" in english.prompt.toPlainText()
        assert str(r.link) not in english.message() and not english.copied
        english.close()
        activate_language("zh")
    source, answer = (("上次 20 人中 8 人通过，本次 30 人中 9 人通过。", "降低。上次 8/20 = 40%，本次 9/30 = 30%。")
                      if number == 1 else
                      ("上次 80 人中 20 人通过，本次 84 人中 21 人通过。", "不变。上次 20/80 = 25%，本次 21/84 = 25%。"))
    question = source + "\n通过率如何变化？请列出两次的分母和算式。"
    task = "lab_254_" + str(number)
    started = perf_counter()
    r.send("submit", id=task, method="concept", goal="用一道题辨别人数和比例",
           source=source, deck_id=deck, model_id=r.meta["model"], use=caps["guidance"]["use"],
           items=[dict(id="rate", front=question, back=answer, locator="自拟练习", quote=source)])
    review = r.wait(lambda: r.controller.windows.get(task), "自动试答")
    r.ready(review)
    assert review.isVisible() and review.mode == "trial" and not review.progress.back
    assert review.items[0]["front"] == question and not review.approve.isEnabled()
    r.report.update(request_to_ready_ms=round((perf_counter()-started)*1000, 2), method="先列分母",
                    method_from_previous_process=number == 2, approved_automatically=False,
                    query_old_cards=False, prompt_copied=False, lesson=source, result_text=answer)
    shot(review, "question", 450, 690)
    review.trial.advance.click()
    r.wait(lambda: review.progress.back and review._ready, "翻面")
    shot(review, "answer", 450, 690)
    review.close()
    r.wait(lambda: task not in r.controller.windows, "关闭试学")
    r.settle(.68)
    r.wait(lambda: not w.learning.busy and studio._target and studio._target["pair"] == (False, task)
           and studio._recent.get("next_study", {}).get("course_check"), "回到本次已答题目")
    shot(w, "home", 455, 744)
    assert studio.next_study.isVisible() and studio.next_study.done, (
        studio.hero.action.text(), studio._recent.get("next_study", {}).get("status"))
    info = studio._recent["next_study"]
    assert info["status"] == "active" and info["pair"] == (False, task)
    assert studio.hero.action.text().strip() == "继续本课" and studio.hero.action.isEnabled()
    assert studio.next_study.old.action.text() == "回看原题"
    studio.hero.action.click()
    more = r.wait(lambda: studio._chat if studio._chat and not sip.isdeleted(studio._chat) and studio._chat.isVisible() else None, "下一道请求")
    assert isinstance(more, studio_start.CourseChat) and more.target == info
    assert not more.stale and not more.received and more.route_text.isHidden()
    assert not any(s in more.message() for s in (source, question, answer, r.session, str(r.cli)))
    assert title in more.prompt.toPlainText() and str(r.link) not in more.message()
    assert "我的练习" in more.message() and str(deck) in more.message()
    shot(more, "continue", 450, 530)
    check_live(r, more, studio, local, shot, number)
    if number == 2:
        course_id = studio._target["course"]
        assert course_id and more.isVisible() and more.stale and not more.copy.isEnabled()
        w.learning.updated()
        r.wait(lambda: not w.learning.busy and studio._recent.get("next_study", {}).get("status") == "access",
               "撤回授权")
        assert not prepare()["guidance"]["active"] and studio._go_next is None
        assert "course_check" not in studio._recent["next_study"]
        shot(w, "unshared", 455, 744)
        assert studio.next_study.old.action.text() == "看清单"
        assert studio.hero.action.text().strip() == "回看原题"
        r.report.update(revoked=True, stale_route_hidden=True)
    more.close()
    assert r.query(lambda c: not c.note_count() and not c.card_count() and not c.db.scalar("select count(*) from revlog"))
    w.close()
    if number == 1:
        r.controller.disconnect()
        r.wait(lambda: not r.link.exists(), "手动断开")
    r.mw.close()
    r.wait(lambda: not r.mw.col and not r.link.exists(), "关闭并撤销连接")
    r.report.update(link_removed=True, note_writes=0, ratings=0)


def check_live(r, d, studio, local, shot, number):
    """Keep this exact Qt window open. Only replace its clipboard, never the real CLI."""
    import re
    from unittest.mock import patch
    from ankiforge_ai.ui import studio_start

    doc = d.prompt.toPlainText() + "\n还要说明分母。"
    d.prompt.setPlainText("上一题，换一组人数。")
    assert d.target["course_name"] in d.message() and str(r.link) not in d.message()
    d.prompt.setPlainText(doc)
    deck = r.meta["deck"]
    course = studio._target["course"]
    accepted, refused = [], []
    def copy():
        assert d.copy.isVisible() and d.copy.isEnabled()
        d.copy.click()
        r.wait(lambda: not d.pending, "核对目标")
    def prepare():
        body = d.message()
        checks = re.findall(r'course_check="([0-9a-f]{16})"', body)
        assert checks == [d.target["course_check"]], "缺少或重复课程核对码"
        assert body.startswith(doc) and f'deck_id={deck}' in body
        assert str(r.link) not in body and str(r.cli) not in body and r.controller.session not in body
        return dict(deck_id=deck, course_check=checks[0])
    def expect_rejected(where, args):
        if d.copy.isEnabled():
            copy()
        else:
            d._copy()
        assert d.stale and not d.copy.isEnabled() and d.prompt.toPlainText() == doc
        assert d.recheck.isVisible() and not d.received and d.step.text().strip(), where
        clip.setText.assert_not_called()
        future = r.pool.submit(r.wire, dict(op="capabilities", prepare=args))
        r.wait(future.done, "验证旧请求停止")
        result = future.result()
        assert result.get("error") and "guidance" not in result and "接续" in str(result), where
        refused.append(where)
    def renew():
        assert d.recheck.isVisible() and d.recheck.isEnabled()
        d.recheck.click()
        r.wait(lambda:not d.pending, "重新核对")
        assert not d.stale and d.copy.isEnabled() and not d.include_paths.isChecked()
        assert d.prompt.toPlainText() == doc
        clip.setText.assert_not_called()
    def success(where):
        clip.text.return_value = d.message()
        copy()
        assert not d.stale and d.copy.text() == "已复制，未发送"
        assert d.copied and not d.received and "粘贴" in d.step.text()
        clip.setText.assert_called_once_with(clip.text.return_value)
        clip.reset_mock()
        args = prepare()
        g = r.send("capabilities", prepare=args)["guidance"]
        assert g["continuation_version"] == 1 and not r.controller.allowed_deck
        assert g["course_applied"] and g["deck_id"] == deck and g["active"][0]["name"] == "先列分母"
        assert doc not in str(g)
        accepted.append(where)
        return args, g["active"][0]

    with patch.object(studio_start, "QApplication") as app:
        clip = app.clipboard.return_value
        live, rule = success("fresh")
        if number == 1:
            # Changing text while the desktop request is pending must not copy either version.
            d.copy.click()
            assert d.pending
            d.prompt.setPlainText(doc + " 再补一句")
            r.wait(lambda:not d.pending, "编辑时不复制")
            clip.setText.assert_not_called()
            d.prompt.setPlainText(doc)
            r.query(lambda c: c.decks.select(1))
            expect_rejected("deck", live)
            shot(d, "stale-deck", 450, 505)
            r.query(lambda c: c.decks.select(deck))
            renew()
            live, rule = success("back")
            r.controller.disconnect()
            r.wait(lambda: not r.link.exists(), "断开清理")
            d.refresh()
            assert not d.copy.isEnabled() and d.stale
            r.controller.connect()
            r.wait(lambda: r.link.exists(), "手动重连")
            d.refresh()
            expect_rejected("reconnect", live)
            renew()
            success("after_recheck")
        else:
            other = local("save", course=None, name="乙课", enabled=True, options={"method":"concept"})["id"]
            local("bind", deck_id=deck, course=other, enabled=True, share=True)
            expect_rejected("course", live)
            local("bind", deck_id=deck, course=course, enabled=True, share=True)
            renew()
            live, rule = success("course_restored")
            fields = dict(course=course, id=rule["id"], version=rule["version"])
            local("assign", **fields, enabled=False)
            expect_rejected("method", live)
            local("assign", **fields, enabled=True)
            renew()
            live, _ = success("method_restored")
            local("bind", deck_id=deck, course=course, enabled=True, share=False)
            expect_rejected("revoke", live)
            shot(d, "revoked-open", 450, 510)
            d.recheck.click()
            r.wait(lambda:not d.pending, "撤权中复核")
            assert d.stale and not d.copy.isEnabled() and d.prompt.toPlainText() == doc
            clip.setText.assert_not_called()
    r.report.update(clipboard="test double only", continued=accepted, stale_stopped=refused,
                    raw_paths_opt_in=True, user_text_unchanged=True)
