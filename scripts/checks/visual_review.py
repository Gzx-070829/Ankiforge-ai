"""Windows visual acceptance. Deliberate failure injected only in the temporary test owner."""
from __future__ import annotations

from unittest.mock import patch

FRONT = ("研究组对两个条件使用相同的分组划分。报告里只写了模型 A 的准确率上升，"
         "却没有给出与模型 B 的直接比较。下周组会，你会怎么用一句英语说明结果，"
         "同时让听众明白这份材料不能支持哪个结论？")
BACK = ("Accuracy improved under condition A. We did not directly compare the two models.\n"
        "只报告观察到的变化。没有比较 B，就不能说 A outperformed B。")
MATERIAL = "合成练习。原报告描述了 A 的改善，没有 A 与 B 的直接比较。"
TEMP = "We observed a gain. No head-to-head comparison was made."
RETRY = "Saving was interrupted. Check the draft and retry."


def inspect(r,number):
    from ankiforge_ai.ui import studio_appearance as look
    from ankiforge_ai.agent.service import Service,Problem
    from aqt.qt import QMessageBox
    from study_scenarios import javascript
    w,p,st=r.w,r.p,r.ui
    ui = r.report["layout"] = {}
    assert r.read()==[0,0,0] and not r.controller.bridge

    def check(name,window,*controls):
        r.snap(window,name)
        ui[name]=[]
        for b in controls:
            a=b.visibleRegion().boundingRect()
            dims=[b.width(),b.height(),a.width(),a.height()]
            ui[name].append([b.text().strip() if hasattr(b,"text") else type(b).__name__,dims])
            assert b.isVisible() and a.width() >= min(b.width()-2,46) and a.height()>=min(b.height()-3,30), (name,ui[name])

    def set_lang(code):
        w.toggle_language(code)
        r.wait(lambda:p.loaded and not p.busy and p.language==code,"UI language")
        r.settle(.3)

    if number==1:
        w.resize(399,665)
        check("start-small",w,st.sample.action,st.write,st.bridge.action)
        assert look.change(w,mode="dark",hero="planet")
        set_lang("en")
        check("start-en",w,st.sample.action,st.write,st.bridge.action)
        r.type_text(p.goal,MATERIAL,"question")
        check("material-en",w,st.write,p.create)
        assert p.flush()
        def handle(box):
            r.type_text(box.front_input,FRONT,"long question")
            r.key(box.front_input,r.Q.Key.Key_Tab,"tab")
            r.type_text(box.back_input,BACK,"spoken answer")
            r.click(box.show_source,"view")
            check("compose-small",box,box.done_btn,box.cancel,box.show_source)
            assert box.source.toPlainText()==MATERIAL
            def cancel(discard):
                r.click(discard.button(QMessageBox.StandardButton.Cancel),"stay")
            r.nested(lambda:r.click(box.cancel,"back"),cancel,("QMessageBox",))
            assert box.front_input.toPlainText()==FRONT and box.back_input.toPlainText()==BACK
            with patch.object(Service,"local_batch",side_effect=Problem(RETRY)) as once:
                r.click(box.done_btn,"save")
                r.wait(lambda:box.message.isVisible() and box.done_btn.isEnabled(),"retry allowed")
                assert once.call_count==1 and RETRY in box.message.text()
                assert box.front_input.toPlainText()==FRONT and box.back_input.toPlainText()==BACK
                check("save-failure",box,box.done_btn,box.cancel)
            r.click(box.done_btn,"retry")
        r.nested(lambda:r.click(st.write,"write"),handle,("WriteOne",))
        d=r.trial()
        assert d.items[0]["front"]==FRONT and d.items[0]["back"]==BACK
        assert d.task["state"]=="draft" and d.task["version"]==1
        d.resize(410,690)
        r.settle(.32)
        check("long-en",d,d.trial.mark,d.trial.edit,d.trial.advance)
        assert not d.trial.position.isVisible() and not d.trial.bar.isVisible()
        assert "outperformed" not in javascript(r,d.web,"document.body.innerText")
        r.type_text(d.trial.scratch,TEMP,"reason")
        r.key(d.trial.scratch,r.Q.Key.Key_Tab,"tab")
        assert d.focusWidget() is d.trial.advance
        r.key(d.trial.advance,r.Q.Key.Key_Space,"space")
        r.wait(lambda:d.progress.back and d._ready,"answer")
        check("back-en",d,d.trial.mark,d.trial.edit,d.trial.advance,d.trial.variation)
        assert d.trial.scratch.toPlainText()==TEMP
        d.resize(1228,770)
        check("wide-answer",d,d.trial.mark,d.trial.edit,d.trial.advance,d.trial.variation)
        r.click(d.trial.advance,"list")
        r.wait(lambda:d.approve.isVisible() and d.approve.isEnabled(),"confirm")
        assert d.approve.text()=="Confirm write", d.approve.text()
        check("wide-list",d,d.approve)
        d.resize(390,640)
        r.settle(.37)
        check("list-en",d,d.approve)
        assert d.panel.notes.single(d.items[0]) and d.panel.summary.values["new"]==1
        assert d.panel.list.horizontalScrollBar().maximum()==0
        r.close_view(d)
        w.resize(412,690)
        r.wait(lambda:st._target and st.hero.other.isVisible(),"completed trial")
        check("return-en",w,st.hero.action,st.hero.other)
        assert look.change(w,hero="none")
        check("no-cover",w,st.hero.action,st.hero.other)
        assert st._parked and not p.source.isVisible() and not p.goal.isVisible()
        assert r.read()==[0,0,0]
        r.report.update(injected_save_failure=True,kept_on_cancel=True,one_retry=True)
    else:
        r.wait(lambda:st._target and st.hero.other.isVisible(),"continue manual")
        assert p.language=="en" and st.hero.scene=="none" and look.is_dark()
        assert st._parked and not p.source.isVisible() and not p.goal.isVisible()
        assert not p.rail.isHidden() and st.hero.action.text().strip()=="Review list"
        check("restored-en",w,st.hero.action,st.hero.other)
        r.click(st.hero.action,"checklist after restart")
        d=r.wait(lambda:next(iter(r.controller.windows.values()),None),"list after restart")
        r.wait(lambda:d.mode=="keep" and d.approve.isEnabled(),"manual list")
        assert d.items[0]["front"]==FRONT and d.items[0]["back"]==BACK
        assert not d.trial.scratch.toPlainText()
        r.close_view(d)
        assert look.change(w,mode="light",hero="moon")
        set_lang("zh")
        r.wait(lambda:st.hero.other.isVisible(),"revisit")
        check("return-zh",w,st.hero.action,st.hero.other)
        r.click(st.hero.other,"revisit")
        d=r.trial()
        d.resize(420,680)
        assert not d.trial.scratch.toPlainText()
        check("long-zh",d,d.trial.edit,d.trial.advance)
        r.click(d.trial.advance,"flip")
        r.wait(lambda:d.progress.back,"flipped")
        check("back-zh",d,d.trial.edit,d.trial.advance,d.trial.variation)
        r.close_view(d)
        r.wait(lambda:st.resume_text.isVisible(),"source parked")
        r.click(st.resume_text,"recover input")
        assert MATERIAL in [p.goal.text().strip(),p.source.toPlainText().strip()]
        r.snap(w,"source-available")
        assert r.read()==[0,0,0]
        r.report.update(no_answer_restored=True,source_preserved=True,appearance_persisted=True)
