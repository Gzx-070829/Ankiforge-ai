"""Windows-only end-to-end scenarios using a verified, process-private RC1 collection."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

QUESTION = "相邻采样点相隔多久？"
ANSWER = "5 ms"
EDITED = "采样率为 200 Hz，相邻采样点相隔多久？"
EXTRA = "每秒均匀采样 200 次，一个周期为 1/200 秒。"


def javascript(r, web, expression):
    values = []
    web.evalWithCallback(expression, values.append)
    r.wait(lambda: values, "native WebEngine response")
    return values[0]


def physical_button(r, web, selector):
    from PyQt6.QtCore import QPoint
    box = javascript(r,web,"""(() => {
      const b=document.querySelector('%s'); if (!b || b.disabled) return null;
      const a=b.getBoundingClientRect();
      return [(a.x+a.width/2)/innerWidth,(a.y+a.height/2)/innerHeight,b.innerText];
    })()""" % selector)
    assert box and 0 < box[0] < 1 and 0 < box[1] < 1, (selector,box)
    r.click(web.focusProxy() or web, "native "+box[2],
            QPoint(round(web.width()*box[0]),round(web.height()*box[1])))
    return box[2]


def browser_read(r, button, expected, name="browser"):
    from aqt import dialogs
    r.click(button,"browse")
    browser=r.wait(lambda: dialogs.getInstance("Browser"), "Anki browser")
    nid = r.query(lambda c:c.db.scalar("select id from notes"))
    r.wait(lambda:list(browser.selected_notes()) == [nid] and browser.editor.note
           and browser.editor.note.id == nid,"browser selection")
    browser.resize(1040,725)
    r.wait(lambda: browser.editor.web and browser.editor.web._domDone and
           javascript(r, browser.editor.web, "typeof saveNow === 'function' && document.readyState==='complete'"),
           "Anki editor page ready", timeout=12)
    r.settle(.63)
    fields = list(browser.editor.note.fields)
    assert all(v in fields[i].replace("<br>", "\n") for i, v in enumerate(expected)), (fields, expected)
    r.snap(browser,name)
    r.report[name] = dict(selected=1, fields=fields[:3], collection_match=True)
    browser.close()
    r.wait(lambda:not dialogs.getInstance("Browser"),"close browser")
    r.settle(.32)


def portable(r):
    """Export precisely this approved card. A separate process later reopens this APKG."""
    from anki import import_export_pb2 as io
    outfile = r.out/"confirmed.apkg"
    assert not outfile.exists() and r.read()==[1,1,0]
    def do(col):
        note=col.get_note(col.db.scalar("select id from notes"))
        assert "随身卡 8" in note.note_type()["name"], note.note_type()["name"]
        count=col.export_anki_package(
            out_path=str(outfile),
            options=io.ExportAnkiPackageOptions(with_media=True,with_scheduling=False),
            limit=io.ExportLimit(deck_id=col.db.scalar("select did from cards")))
        assert count==1
        return list(note.fields)
    words=r.query(do)
    assert EDITED in words[0] and ANSWER in words[1] and EXTRA in words[2]
    with ZipFile(outfile) as f:
        assert not f.testzip()
    r.report['approved_apkg']=dict(notes=1, cards=1, model=8, fields=words, scheduling=False,
                                     file_sha256=sha256(outfile.read_bytes()).hexdigest())


def remember_counts(col):
    return col.db.all("select id,nid,did,ord,type,queue,due,ivl,factor,reps,lapses,left,odue,odid,flags,data from cards")


def native_review(r):
    mw = r.mw
    initial = r.query(remember_counts)
    assert len(initial)==1 and initial[0][9]==0 and r.read()==[1,1,0]
    mw.show()
    mw.raise_()
    mw.activateWindow()
    mw.resize(1000,740)
    r.settle(.4)
    # Click the workbench's Anki review action when present, then use the
    # built-in "Study Now", "Show Answer" and Good controls in the real reviewer.
    if mw.state!='deckBrowser':
        mw.moveToState('deckBrowser')
        r.settle(.4)
    r.wait(lambda:mw.web._domDone and javascript(r,mw.web,"!!document.querySelector('tr.deck')"),"decks")
    def rows():
        if mw.state != "deckBrowser" or not mw.web._domDone:
            return []
        return javascript(r,mw.web,"""Array.from(document.querySelectorAll('tr.deck')).map(
            row => Array.from(row.cells).map(c => c.innerText.trim()))""")
    ungraded=rows()
    assert ungraded and ungraded[0][1:4]==["1","0","0"]
    r.snap(mw,"native-decks")
    mw.moveToState("overview")
    r.wait(lambda:mw.state=='overview' and mw.web._domDone and
           javascript(r,mw.web,"!!document.querySelector('button[autofocus]')"),"study now")
    physical_button(r,mw.web,"button[autofocus]")
    reviewer = mw.reviewer
    r.wait(lambda:mw.state=="review" and reviewer.card and reviewer.state=="question"
           and reviewer.card.id==initial[0][0],"native question",timeout=9)
    body=lambda:javascript(r,reviewer.web,"document.querySelector('#qa')?.innerText || ''")
    r.wait(lambda: "相邻采样点" in body(), "actual note rendered")
    assert ANSWER not in body() and EXTRA not in body()
    r.snap(mw,"native-question")
    r.wait(lambda:javascript(r,mw.bottomWeb,"!!document.querySelector('#ansbut')"),"show answer")
    show=physical_button(r,mw.bottomWeb,"#ansbut")
    r.wait(lambda:reviewer.state=="answer" and ANSWER in body(), "native flip",timeout=9)
    assert r.read()==[1,1,0]
    r.wait(lambda: javascript(r,mw.bottomWeb,"""!!document.querySelector('[data-ease="3"]')"""), "native Good button",timeout=7)
    r.snap(mw,"native-answer")
    grade=physical_button(r,mw.bottomWeb,'[data-ease="3"]')
    r.wait(lambda:r.read()==[1,1,1],"schedule applied",timeout=8)
    r.settle(.46)
    after=r.query(remember_counts)
    assert after[0][9]==1 and r.query(lambda c:c.db.scalar("select ease from revlog"))==3
    mw.moveToState("deckBrowser")
    r.wait(lambda: (current:=rows()) and current!=ungraded, "graded deck row")
    graded=rows()
    assert graded and graded[0][1:4]==["0","1","0"]
    undo_start=perf_counter()
    mw.onUndo()
    r.wait(lambda:r.read()==[1,1,0],"undo rating",timeout=8)
    assert r.query(remember_counts)==initial
    # The native webview is repainted asynchronously after the transaction.
    # Check both independently before recording the restored view.
    r.wait(lambda:rows()==ungraded, "restored deck row", timeout=9)
    r.report["deck_after_undo"]=dict(initial=ungraded,graded=graded,restored=rows(),
        observed_ms=round(1000*(perf_counter()-undo_start),2))
    assert r.read()==[1,1,0] and r.query(remember_counts)==initial
    r.report['native']=dict(before=[1,1,0], after=[1,1,1], after_undo=r.read(),
                            rating=3, schedule_restored=True, buttons=[show,grade])
    r.snap(mw,"native-undo")


def edit_question(r,d):
    r.click(d.trial.edit,"manual edit")
    r.wait(lambda:d.mode=="review" and d.tabs.isVisible(),"editing")
    if not d.fields["front"].isVisible(): r.click(d.edit_note,"editor")
    r.wait(lambda:d.fields["front"].isVisible(),"manual text fields")
    question=d.fields["front"]
    assert question.toPlainText()==QUESTION
    r.click(question.viewport(),"question")
    r.T.keyClick(question,r.Q.Key.Key_Home,r.Q.KeyboardModifier.ControlModifier)
    r.type_text(question,"采样率为 200 Hz，","add context")
    assert question.toPlainText()==EDITED
    r.type_text(d.fields["extra"],EXTRA,"show reasoning on back")
    assert d.save.isVisible() and not d.approve.isEnabled()
    r.snap(d,"edit")
    version=d.task['version']
    r.click(d.save,"save draft only")
    r.ready(d,version)
    assert d.items[0]['front']==EDITED and d.items[0]['back']==ANSWER and d.items[0]['extra']==EXTRA
    assert r.read()==[0,0,0]
    r.snap(d,"revised")
    if d.mode!='trial':
        r.click(d.to_trial,"retry after edit")
    r.wait(lambda: d.mode=="trial" and not d.progress.back and d.trial.advance.isEnabled(),"new prompt")
    assert not d.trial.scratch.toPlainText()
    r.snap(d,"retry")
    r.type_text(d.trial.scratch,'1 s / 200 = 5 ms','independent answer')
    r.key(d.trial.scratch,r.Q.Key.Key_Tab,"focus reveal")
    assert d.focusWidget() is d.trial.advance
    r.key(d.trial.advance,r.Q.Key.Key_Space,"reveal")
    r.wait(lambda:d.progress.back,"flip")
    r.snap(d,"retry-answer")
    r.click(d.trial.advance,"review list")
    r.wait(lambda:d.approve.isVisible() and d.approve.isEnabled() and d.mode=="keep","review list")
    r.snap(d,"checklist")
    assert d.approve.text()=="确认写入" and d.panel.summary.values['cards']==1
    assert r.read()==[0,0,0]
    r.report['preconfirm'] = dict(original=QUESTION,edited=EDITED,answer=ANSWER,records=r.read(),
                                   versions=[version,d.task["version"]], summary=d.panel.summary.impact.text())
    started=perf_counter()
    r.click(d.approve,"confirm exactly one")
    r.wait(lambda:d.receipt and d._ready and d.task["state"]=="done","receipt")
    r.report['saved']=dict(confirmed=1, milliseconds=round((perf_counter()-started)*1000,2),records=r.read())
    assert r.read()==[1,1,0] and not d.clean.isVisible()
    r.snap(d,"receipt")


def exercise(r, number, dialog):
    assert __debug__ and r.args.smoke and not r.args.old and not dialog
    assert r.base.parent.parent.name.startswith('rc1-session-') and r.app.platformName()=="windows"
    assert Path(r.mw.col.path).resolve()==r.base/r.profile_name/'collection.anki2'
    if r.args.scene == "cli":
        from agent_roundtrip import cli
        return cli(r,number)
    if r.args.scene == "recovery":
        from visual_review import inspect
        return inspect(r,number)
    assert r.args.scene in ("e2e","mobile")
    if number==1:
        assert r.read()==[0,0,0]
        r.snap(r.w,"initial")
        r.manual()
        d=r.trial()
        d.resize(1060,740)
        assert not d.trial.position.isVisible() and not d.trial.bar.isVisible()
        r.snap(d,'manual')
        r.keyboard(d)
        assert r.read()==[0,0,0]
        edit_question(r,d)
        if r.args.scene=="mobile":
            r.close_view(d)
            r.mw.onUndo()
            r.wait(lambda:r.read()==[0,0,0],"undo confirmed note")
            r.report['native_write_undo']=True
            return
        browser_read(r,d.browse,(EDITED,ANSWER,EXTRA))
        portable(r)
        native_review(r)
    elif r.args.scene=="mobile":
        assert r.read()==[0,0,0]
        r.snap(r.w,"undone-home")
        assert r.ui._recent["receipt_presence"] == "missing", r.ui.hero.text
        assert r.ui.hero.text[0] == "未找到原笔记" and r.ui.hero.action.text().strip() == "查看回执"
        assert not r.ui.hero.other.isVisible()
        ident = r.ui._target["resume"]["id"]
        r.click(r.ui.hero.action,"historical receipt")
        d = r.wait(lambda:r.controller.windows.get(ident),"open historical receipt")
        r.wait(lambda:d.receipt and d._ready and d.panel.summary.context.isVisible(),"read after undo")
        assert not d.browse.isVisible() and not d.approve.isVisible()
        assert d.items[0]["current"] == {"state":"removed","exists":False}
        assert "撤销" in d.panel.summary.context.text() and "当时" in d.panel.summary.impact.text()
        r.snap(d,"undone-receipt")
        r.report["after_undo"] = dict(home=r.ui.hero.text[0],action=r.ui.hero.action.text().strip(),
                                    receipt=d.panel.summary.context.text(),current=d.items[0]["current"])
        r.close_view(d)
        assert r.read()==[0,0,0]
    else:
        assert r.read()==[1,1,0] and not r.controller.bridge
        record=r.ui._target
        assert record and record['resume']['state']=='done' and not r.ui._recent['opening']
        assert r.ui._recent["receipt_presence"] == "present" and r.ui.hero.action.text().strip()=='在 Anki 查看'
        r.snap(r.w,"return")
        browser_read(r,r.ui.hero.action,(EDITED,ANSWER,EXTRA),"return-browser")
        assert r.read()==[1,1,0]
