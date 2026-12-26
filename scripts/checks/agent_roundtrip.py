"""The real shipped CLI on loopback. Only the response text and clipboard are synthetic."""
from __future__ import annotations
from pathlib import Path
from time import perf_counter
from unittest.mock import Mock,patch

COURSE="人数与比例"
RULE="先看分母"
PARTS=["上次 20 人中 8 人通过，本次 30 人中 9 人通过。",
       "甲组 15 人中 6 人完成，乙组 25 人中 10 人完成。"]
SOURCE="# 课堂观察\n## 通过\n"+PARTS[0]+"\n## 完成\n"+PARTS[1]
FRONT=PARTS[0]+"\n通过率如何变化？"
OWN=PARTS[0]+"\n人数增加，通过率也一定上升吗？请用两个分数解释。"
RETURNED=PARTS[0]+"\n只看通过人数能判断通过率吗？"
ANSWER="通过率下降。上次 8/20 = 40%，本次 9/30 = 30%。"
SUPPORT="人数增加了 1，分母却从 20 增至 30。"
TASK="classroom_rates"
NEXT="test_rate_transfer"


def cli(r,number):
    from PyQt6.QtCore import QMimeData
    from aqt.qt import sip
    from ankiforge_ai.ui import studio_start
    from study_scenarios import browser_read
    assert r.args.scene=="cli" and not r.args.old and r.args.smoke
    assert r.base.parent.parent.name.startswith("rc1-session-")
    assert Path(r.mw.col.path).resolve()==r.base/r.profile_name/"collection.anki2"
    assert not r.controller.allowed_deck and not r.link.exists()
    assert r.cli.name=="forge.py" and r.cli.is_file() and r.cli.parent.parent.joinpath("SKILL.md").is_file()
    w,p,studio=r.w,r.p,r.ui
    did=r.meta["deck"]
    events=r.report['cli_trace']=dict(synthetic_response=True,model_calls=0,read_grant=False)

    def local(action,**data):
        return r.service(lambda s:s.learning_library(action,**data))

    def connect(button):
        r.click(button,"settings")
        r.wait(lambda:r.controller.manager and r.controller.manager.isVisible(),"connection settings")
        m=r.controller.manager
        assert not r.controller.bridge
        r.click(m.toggle,"turn on local link")
        r.wait(lambda:r.link.exists() and r.controller.bridge,"local CLI link")
        m.hide()
        caps=r.send("capabilities",prepare={"deck_id":did,"method":"concept"})
        assert not caps.get("read_deck_id") and caps["deck_id"]==did
        r.session=caps['session']
        return caps

    def denied():
        future=r.pool.submit(r.wire,dict(op="capabilities",pickup=True,kind="project"))
        r.wait(future.done,"blocked before share")
        reply=future.result()
        assert reply.get("error")=="handoff_unavailable" and not any(q in str(reply) for q in PARTS)

    def checked_home():
        before=studio._recent
        if p.project:
            p.show_home()
        else:
            p.refresh()
        r.wait(lambda:studio._recent is not before and not p.busy and studio._target,"home after write")
        assert studio._target['resume']['state']=="done" and not studio._recent['opening'],studio._target
        info=studio._recent["next_study"]
        assert info.get("status")=="active" and info["course_name"]==COURSE,info.get("status")
        assert studio.hero.action.text().strip()=="继续本课"
        events['done_state']='done'
        return info

    if number==1:
        assert r.read()==[0,0,0]
        cid=local("save",course=None,name=COURSE,enabled=True,options={"method":"concept","budget":2})['id']
        local("bind",course=cid,deck_id=did,enabled=True,share=True)
        local("remember",lifetime="course",course=cid,method="concept",scope="比较两个比例",
              name=RULE,instructions="先列出两个分母，用分数比较比例。",exceptions="不用于纯人数计数。")
        p.refresh()
        r.wait(lambda:not p.busy and p.course.findData(cid)>=0,"new course")
        if not studio.adjust.isChecked():
            r.click(studio.adjust,"options")
        p.course.setCurrentIndex(p.course.findData(cid))
        r.wait(lambda:not p.busy and p.course.currentData()==cid,"select synthetic course")
        p.budget.setValue(2)
        material=QMimeData()
        material.setText(SOURCE)
        if not p.source.isVisible():
            studio.compose_text()
        p.source.insertFromMimeData(material)
        assert SOURCE==p.source.toPlainText()
        r.type_text(p.goal,"看清分母变化，比较比例","goal")
        r.snap(w,'source')
        r.click(p.create,"start")
        r.wait(lambda: p.project and not p.busy,"local project")
        project=p.project
        assert not project.get("handoff") and not project.get("shared") and not p.details.discover.isChecked()
        r.snap(w,'project')
        caps=connect(p.details.share)
        assert RULE in str(caps["guidance"]["active"]) and not r.controller.allowed_deck
        denied()
        events["denied_before_grant"]=True
        r.wait(lambda:not p.busy and p.details.share.isEnabled(),"allow sharing")
        r.click(p.details.share,"explicit share")
        r.wait(lambda:p.project.get("handoff") and p.handoff and p.handoff.isVisible(),"grant")
        grant=p.project["handoff"]
        assert not grant["discover"]
        p.handoff.close()
        denied()
        events["code_required"]=True
        data=r.send("capabilities",pickup=True,kind="project",code=grant['code'])["handoff"]["data"]
        assert data["id"]==project["id"] and all(s in str(data["reading"]) for s in PARTS)
        assert RULE in str(data['guidance'])
        assert not r.controller.allowed_deck
        points=[a for a in data["plan"] if a["role"]=="card"]
        assert len(points)==2, [(t["role"],t.get("section")) for t in data["plan"]]
        def item(i,front,back):
            point=points[i]
            return dict(id=("first","second")[i],point=point["id"],front=front,back=back,
                        refs=[dict(section=point["section"],quote=PARTS[i])])
        items=[item(0,FRONT,ANSWER),item(1,PARTS[1]+"\n哪一组完成率更高？","相同。6/15 = 10/25 = 40%。")]
        events.update(input=SOURCE,cli_payload=items,course=COURSE,rule=RULE)
        clock=perf_counter()
        r.send("project",action="draft",id=data["id"],version=data["version"],batch=TASK,
               use=data["guidance"]["use"],items=items,deck_id=did,model_id=r.meta["model"])
        d=r.trial(TASK)
        events["draft_ms"]=round((perf_counter()-clock)*1000,2)
        assert not d.progress.back and len(d.items)==2 and d.items[0]['front']==FRONT
        assert r.read()==[0,0,0]
        d.resize(1060,740)
        r.snap(d,"first-draft")
        r.type_text(d.trial.scratch,"8/20 与 9/30","answer")
        r.click(d.trial.advance,"reveal")
        r.snap(d,"original-answer")
        r.click(d.trial.edit,"edit")
        if not d.fields["front"].isVisible(): r.click(d.edit_note,"editor")
        field=d.fields["front"]
        r.click(field.viewport(),"focus")
        field.selectAll()
        r.type_text(field,OWN,"local edit")
        assert field.toPlainText()==OWN
        r.snap(d,"local-edit")
        v=d.task["version"]
        changes=[dict(id="first",front=RETURNED,extra=SUPPORT)]
        events.update(local_edit=OWN,remote_reply=changes)
        reply=r.send("revise",id=TASK,version=v,changes=changes)
        assert OWN not in str(reply)
        r.wait(lambda:d.load_new.isVisible(),"new version")
        assert not d.approve.isEnabled()
        r.snap(d,"revision")
        r.click(d.load_new,"compare")
        r.wait(lambda:d._conflicts and d.conflict.isVisible(),"conflict")
        assert not d.approve.isEnabled() and d._conflicts[0]["value"]==OWN
        assert r.read()==[0,0,0]
        r.snap(d,"difference")
        assert d.conflict_plain.isVisible(), "plain choices must be readable at first paint"
        assert all(text.isVisible() and text.toPlainText()==value and text.extraSelections()
                   for (text, _, _), value in zip(d.conflict_choices,(OWN,RETURNED),strict=True))
        events["first_paint_local_and_remote_with_highlights"]=True
        r.click(d.conflict_choices[0][2],"keep mine")
        assert not d._conflicts and d.items[0]['front']==OWN and d.items[0]['extra']==SUPPORT
        newer=d.task["version"]
        r.click(d.save,"confirm merge")
        r.ready(d,newer)
        r.snap(d,"preserved")
        assert d.task['version']>newer>v and not d.approve.isEnabled()
        assert d.items[0]['front']==OWN and d.items[0]['extra']==SUPPORT
        r.click(d.to_keep,'take to list')
        r.wait(lambda:d.mode=="keep" and d.panel.list.isVisible() and d.approve.isEnabled(),"write list")
        r.snap(d,"before-selection")
        d.panel.list.setCurrentRow(1)
        r.key(d.panel.list,r.Q.Key.Key_Space,"exclude 2")
        r.wait(lambda:d.approve.isEnabled() and not d._busy and
               [i["selected"] for i in d.items]==[True,False],"selection saved")
        r.snap(d,"one-selected")
        events["before_approval"]=r.read()
        assert events["before_approval"]==[0,0,0] and d.panel.summary.values["new"]==1
        r.click(d.approve,"confirm one")
        r.wait(lambda:d.receipt and d._ready and d.task["state"]=="done","written")
        assert r.read()==[1,1,0]
        r.snap(d,"result")
        assert [x['status'] for x in d.items]==['created','skipped']
        assert not any(PARTS[1] in f for f in r.query(lambda c:c.get_note(c.db.scalar("select id from notes")).fields))
        events.update(status=['created','skipped'],version=d.task['version'],records=r.read())
        browser_read(r,d.browse,(OWN,ANSWER,SUPPORT))
        r.wait(lambda:not p.busy,"home ready")
        checked_home()
        r.snap(w,"after-save")
        r.controller.disconnect()
        r.wait(lambda:not r.link.exists(),"disconnect")
    else:
        assert r.read()==[1,1,0] and not getattr(studio,"_chat",None)
        r.snap(w,"return")
        checked_home()
        r.click(studio.hero.action,'continue course')
        win=r.wait(lambda: getattr(studio,"_chat",None) if getattr(studio,"_chat",None) and
                   not sip.isdeleted(studio._chat) and studio._chat.isVisible() else None,"chat")
        assert not win.copy.isEnabled()
        r.click(win.prompt.viewport(),"focus")
        win.prompt.selectAll()
        words="换一组材料，检验我是否知道该用哪一个分母。"
        r.type_text(win.prompt,words,'new goal')
        r.snap(win,'disconnected')
        caps=connect(win.setup)
        assert RULE in str(caps["guidance"]["active"])
        r.wait(win.recheck.isVisible,"renew local scope")
        r.click(win.recheck,"check again")
        r.wait(lambda:win.copy.isEnabled() and not win.pending,"can copy")
        assert win.prompt.toPlainText()==words and not win.include_paths.isChecked()
        denied()
        clip=Mock()
        clip.setText.side_effect=lambda v:setattr(clip.text,"return_value",v)
        with patch.object(studio_start,"QApplication",clipboard=Mock(return_value=clip)):
            r.click(win.copy,"copy new request")
            r.wait(lambda:not win.pending,"copy")
        text=clip.text()
        assert (win.copied and not win.received and all(t not in text
                for t in (*PARTS,OWN,ANSWER,r.session,str(r.link),str(r.cli),str(Path.home()))))
        r.snap(win,'copied')
        info=win.target
        data=r.send("capabilities",prepare=dict(deck_id=did,course_check=info["course_check"]))["guidance"]
        assert data["course_applied"] and data["continuation_version"]==1 and RULE in str(data["active"])
        assert all(s not in str(data) for s in PARTS)
        front="小组原有 5 人，3 人达标。增至 10 人后有 5 人达标。达标率提高了吗？"
        back="没有。原来 3/5 = 60%，现在 5/10 = 50%。"
        req=dict(id=NEXT,method="concept",goal="核对分母",source=front,use=data['use'],
                 deck_id=did,model_id=r.meta['model'],
                 items=[dict(id='transfer',front=front,back=back,quote=front,locator='第二份独立材料')])
        response=r.send('submit',**req)
        review=r.trial(NEXT)
        r.wait(lambda:win.received and not win.stale,"confirmed matching receipt",timeout=7)
        assert r.read()==[1,1,0] and review.items[0]["front"]==front and not win.copy.isVisible()
        r.snap(win,'received')
        r.snap(review,'continuation')
        retry=r.send('submit',**req)
        assert response["id"]==retry["id"] and retry["version"]==response["version"]
        assert r.read()==[1,1,0]
        r.close_view(review)
        r.wait(lambda:win.open_draft.isVisible() and win.open_draft.isEnabled() and not r.p.busy, "open matched response")
        r.click(win.open_draft, "try the matching draft")
        reopened = r.trial(NEXT)
        assert reopened.items[0]["front"] == front and r.read()==[1,1,0]
        r.close_view(reopened)
        events.update(reopened_response=True,reopened_done=True, text_preserved=True,course_rule=RULE,
                      no_prior_source_access=True,match_confirmed=True,new_prompt=words,
                      next=[front,back],retry_same_version=True,records=r.read())
        r.controller.disconnect()
        r.wait(lambda:not r.link.exists(),"disconnect")
