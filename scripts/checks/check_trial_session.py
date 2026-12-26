"""Repeatable native actions with the exact launch modules from an extracted archive.

Only disposable, synthetic fixtures. No system clipboard, existing profile, network
connection to a provider or automatic approvals in the shipped launcher.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import os
import sys
import tempfile
from time import perf_counter as now

HERE = Path(__file__).resolve().parent


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tools", type=Path, help="Extracted 资料/桌面安装 directory")
    parser.add_argument("out", type=Path, help="New report directory outside the trial")
    parser.add_argument("scene", choices=(
        "bench", "night", "cli", "e2e", "mobile", "course", "matrix", "recovery", "old-handoff",
    ))
    build = parser.add_mutually_exclusive_group()
    build.add_argument("--old", action="store_true", help="Use the original 0.25.4 lab")
    build.add_argument("--dev", action="store_true", help="Allow an unpinned development package")
    parser.add_argument("--visits", type=int, choices=range(1, 6), default=2)
    opt = parser.parse_args()
    if opt.old and opt.scene not in ("bench", "night", "old-handoff"):
        parser.error("Only bench, night and old-handoff support the 0.25.4 desktop")
    if not opt.old and opt.scene == "old-handoff":
        parser.error("old-handoff requires the original 0.25.4 lab and --old")
    opt.tools = opt.tools.resolve(strict=True)
    if not (opt.tools / "run").is_dir() or opt.out.resolve().is_relative_to(opt.tools):
        parser.error("Use the tools folder of a verified trial and a separate output directory")
    return opt


OPTIONS = arguments() if __name__ in ("__main__", "__mp_main__") else None
TOOLS = OPTIONS.tools if OPTIONS else HERE
sys.path.insert(0, str(TOOLS / "run" if OPTIONS else HERE.parent / "trial"))
if OPTIONS and OPTIONS.old:
    # A frozen baseline retains its original module names and class.
    import open_overnight_0252 as host
    import open_assistant_0253 as lab
    import overnight_0252 as lesson
    CourseHost = host.Night
else:
    import open_saved_course as host
    import open_workbench as lab
    import course_questions as lesson
    CourseHost = host.SavedCourse

MATERIAL = '采样率为 200 Hz，采样间隔为 1/200 秒，即 5 ms。'
QUESTION = '相邻采样点相隔多久？'
ANSWER = '5 ms'
digest = lambda f: sha256(f.read_bytes()).hexdigest()


class Operator:
    """Use Qt's event layer to avoid moving the user's pointer to another app."""
    def attach(self, w):
        from aqt.qt import Qt
        from PyQt6.QtTest import QTest
        assert self.app.platformName() == 'windows' and self.args.smoke
        assert self.base.parent.parent.name.startswith("rc1-session-")
        assert Path(self.mw.col.path).resolve() == self.base/self.profile_name/'collection.anki2'
        self.report.update(startup_to_home_ms=round((now()-self.args.start)*1000,2), routes={},
                           baseline=self.args.old, run_sha256={f.name:digest(f)
                           for f in (Path(host.__file__),Path(lab.__file__),Path(lesson.__file__))},
                           skills_sha256=self.args.skills_sha, human=False)
        self.Q, self.T, self.w, self.p, self.ui = Qt, QTest, w, w.learning, w.learning.studio
        self.route = None
        w.resize(1060,740)
        self.settle(.21)

    def measuring(self, name):
        self.route = dict(events=[], scroll=0, blocking=[], capture_ms=0)
        self.report['routes'][name] = self.route
        self.origin = now()

    def measured(self):
        t = self.route
        t['actions'] = len(t['events'])
        t['to_ready_ms'] = round((now()-self.origin)*1000-t.pop('capture_ms'),2)
        self.route = None

    def step(self, label):
        if self.route is not None:
            self.route['events'].append(label)

    def snap(self, widget, name):
        start = now()
        self.settle(.18)
        self.report.setdefault('views',{})[name] = dict(dpr=widget.devicePixelRatioF(),width=widget.width(),
                                                         height=widget.height())
        assert widget.isVisible() and widget.grab().save(str(self.out/(name+'.png')))
        if self.route is not None:
            self.route['capture_ms'] += (now()-start)*1000

    def click(self, w, name, point=None):
        assert w.isVisible() and w.isEnabled(), (name, w.isVisible(), w.isEnabled())
        if w.visibleRegion().isEmpty():
            from PyQt6.QtWidgets import QScrollArea
            parent=w.parentWidget()
            while parent and not isinstance(parent,QScrollArea):
                parent=parent.parentWidget()
            assert parent, ("covered",name)
            parent.ensureWidgetVisible(w)
            self.T.qWait(30)
            if self.route is not None: self.route['scroll']+=1
        self.step(name)
        pos = point or w.rect().center()
        self.T.mouseClick(w, self.Q.MouseButton.LeftButton, pos=pos)

    def key(self, w, key, name):
        self.step(name)
        self.T.keyClick(w, key)
        self.app.processEvents()

    def type_text(self, w, text, name):
        from PyQt6.QtGui import QInputMethodEvent
        assert w.isEnabled() and w.isVisible()
        if not w.hasFocus():
            self.click(w.viewport() if hasattr(w,'viewport') else w, 'focus '+name)
        self.step(name)
        event = QInputMethodEvent()
        event.setCommitString(text)
        self.app.sendEvent(w,event)
        self.app.processEvents()
        result = w.toPlainText() if hasattr(w,'toPlainText') else w.text()
        assert text in result, (name, result)

    def paste(self, w):
        from PyQt6.QtCore import QMimeData
        assert w.isVisible() and w.isEnabled()
        if not w.hasFocus():
            self.click(w.viewport(),'focus material')
        self.step('paste text')
        data=QMimeData()
        data.setText(MATERIAL)
        w.insertFromMimeData(data)
        self.app.processEvents()

    def nested(self, op, handle, kind, popup=False):
        from aqt.qt import QTimer
        # Only a modal belonging to this test's Qt application.
        find = self.app.activePopupWidget if popup else self.app.activeModalWidget
        parent = find()
        timer, limit=QTimer(self.mw), QTimer(self.mw)
        seen, errors=[],[]
        def tick():
            win = find()
            if not win or win is parent or not win.isVisible(): return
            timer.stop()
            try:
                seen.append(type(win).__name__)
                assert seen[-1] in kind, (seen,kind)
                if self.route is not None and not popup:
                    self.route['blocking'].append(seen[-1])
                handle(win)
            except BaseException as e:
                errors.append(e)
                if type(win).__name__ == "WriteOne" and not win._saving_draft:
                    # Only discard text entered by this failed synthetic fixture.
                    win.front_input.clear()
                    win.back_input.clear()
                win.close()
        def expired():
            win=find()
            errors.append(TimeoutError(('dialog',kind,seen)))
            if win and win is not parent: win.close()
        timer.timeout.connect(tick)
        limit.setSingleShot(True)
        limit.timeout.connect(expired)
        timer.start(35)
        limit.start(9000)
        try:
            op()
            self.wait(lambda: errors or (seen and (find() is parent or not find())),'modal '+str(kind),timeout=12)
        finally:
            timer.stop()
            limit.stop()
        if errors: raise errors[0]

    def read(self):
        return self.query(lambda c: [c.note_count(),c.card_count(),c.db.scalar('select count(*) from revlog')])

    def trial(self, key=None):
        d=self.wait(lambda:self.controller.windows.get(key) if key else next(iter(self.controller.windows.values()),None),'trial')
        self.ready(d)
        self.wait(lambda:d.mode=='trial' and d.trial.advance.isVisible() and d.trial.advance.isEnabled(),'ready trial',timeout=8)
        assert not d.approve.isEnabled()
        return d

    def close_view(self, d):
        key = d.task["id"]
        d.close()
        self.wait(lambda:key not in self.controller.windows,'close review')
        self.settle(.36)
        self.wait(lambda:not self.p.busy,'home')

    def keyboard(self, d, demo=False):
        field = d.answer if demo else d.trial.scratch
        advance = d.next if demo else d.trial.advance
        if not field.isVisible() and not demo:
            d.trial.toggle_scratch()
        self.click(field.viewport(),'focus scratch')
        if not field.hasFocus():
            d.activateWindow()
            field.setFocus()
            self.settle(.1)
        from PyQt6.QtGui import QInputMethodEvent
        self.app.sendEvent(field, QInputMethodEvent('xian', []))
        self.app.processEvents()
        assert not (d.back if demo else d.progress.back)
        self.type_text(field, "先想想" , "IME")
        self.key(field,self.Q.Key.Key_Space,'input space')
        self.key(field,self.Q.Key.Key_Return,'newline')
        assert not (d.back if demo else d.progress.back)
        assert field.toPlainText().startswith('先想想 \n')
        self.type_text(field,'18 km/h' if demo else '5 ms','answer')
        entry = field.toPlainText()
        self.key(field,self.Q.Key.Key_Tab,'tab')
        self.settle(.04)
        current = d.focusWidget()
        self.report['keyboard_'+('demo' if demo else 'draft')] = data = dict(
            focus=current is advance,
            target=current.text() if current and hasattr(current,'text') else type(current).__name__)
        if current is not advance and self.args.old:
            self.click(advance,'flip')
        else:
            assert current is advance, data
            self.key(current, self.Q.Key.Key_Space, 'space')
        self.wait(lambda: (d.view.ready and d.back) if demo else (d._ready and d.progress.back), 'flipped')
        assert field.toPlainText()==entry
        if not self.args.old:
            from PyQt6.QtCore import QEvent
            from PyQt6.QtGui import QKeyEvent
            for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease)*4:
                self.app.sendEvent(advance, QKeyEvent(kind,self.Q.Key.Key_Space,
                                   self.Q.KeyboardModifier.NoModifier," ",True,3))
            self.settle(.08)
            assert (d.back and d.index==0 if demo else d.mode=='trial' and d.progress.back)
            data["auto_repeat_stopped"] = True
        data.update(kept=True,ime_commit=True,input_space_newline=True)
        self.snap(d,'example-back' if demo else 'manual-back')

    def finish(self):
        self.report['counts'] = self.read()
        self.report['bridge_at_exit'] = bool(self.controller.bridge)
        self.w.close()
        self.mw.close()


class Bench(Operator,lab.Lab):
    def visit(self, number, w, dialog):
        self.attach(w)
        assert not self.controller.bridge and not self.link.exists()
        if self.args.scene == 'old-handoff':
            assert self.args.old
            sys.path.insert(0,str(HERE))
            from handoff_recovery import old_handoff
            old_handoff(self,number,dialog)
        elif self.args.scene == 'matrix':
            sys.path.insert(0,str(HERE))
            from window_sizes import matrix
            matrix(self,number,dialog)
        elif self.args.scene in ('cli','e2e','mobile','recovery'):
            sys.path.insert(0,str(HERE))
            from study_scenarios import exercise
            exercise(self, number, dialog)
        else:
            self.home_route(number,dialog)
        self.finish()

    def home_route(self,number,dialog):
        from ankiforge_ai.ui.studio_start import Sample
        st, p, w = self.ui, self.p,self.w
        self.measuring('example' if number==1 else 'manual-return')
        if self.args.old:
            assert dialog and dialog.isVisible()
            self.route['blocking'].append('assistant on top')
            self.snap(dialog,'old-prompt')
            self.key(dialog,self.Q.Key.Key_Escape,'dismiss initial request')
        else:
            assert not dialog
        w.activateWindow()
        if number!=1:
            self.wait(lambda: st.hero.action.isVisible(), 'resume')
            self.snap(w,'return-home')
            revisit = st.hero.other if not self.args.old and st.hero.other.isVisible() and st.hero.other.text() == "再答一次" else st.hero.action
            self.click(revisit,'resume')
            d=self.trial()
            self.measured()
            assert d.items[0]['front']==QUESTION and d.items[0]['back']==ANSWER
            assert not d.trial.scratch.toPlainText()
            self.snap(d,'resume')
            self.close_view(d)
            return
        self.snap(w,'home')
        self.click(st.sample.action,'try sample')
        example=self.wait(lambda:next((w for w in self.app.topLevelWidgets() if isinstance(w,Sample) and w.isVisible()),None),'sample')
        self.wait(lambda:example.view.ready and example.next.isEnabled(),'sample ready')
        self.measured()
        self.snap(example,'example')
        self.keyboard(example,True)
        example.close()
        self.settle(.12)
        assert self.read()==[0,0,0]
        self.measuring('paste-to-trial')
        self.manual()
        d=self.trial()
        self.measured()
        assert d.items[0]['front']==QUESTION and d.items[0]['back']==ANSWER
        assert d.task['state']=='draft'
        d.resize(1060,740)
        self.snap(d,'manual')
        self.keyboard(d)
        self.close_view(d)
        assert self.read()==[0,0,0]

    def manual(self):
        from PyQt6.QtWidgets import QMenu
        if self.args.old:
            def choose(m):
                action=next(a for a in m.actions() if '手写' in a.text())
                self.click(m, 'manual or provider',m.actionGeometry(action).center())
            self.nested(lambda:self.click(self.p.add_file,'material menu'), choose, ('QMenu',), True)
            panel=self.w.card_maker_panel
            self.wait(lambda:panel.isVisible() and panel.manual_btn.isVisible() and panel.manual_btn.isEnabled(),'handwrite',timeout=10)
            self.paste(panel.material_input)
            self.snap(self.w,'classic')
            launch=panel.manual_btn
        else:
            self.paste(self.p.goal)
            self.snap(self.w,'pasted')
            launch=self.ui.write
        def handle(box):
            self.type_text(box.front_input,QUESTION,'write question')
            self.key(box.front_input,self.Q.Key.Key_Tab,'tab')
            self.type_text(box.back_input,ANSWER,'write answer')
            self.snap(box,'compose')
            self.click(box.done_btn,'save draft')
        self.nested(lambda:self.click(launch,'write one'),handle,('CardEditDialog','WriteOne'))


class Course(Operator, CourseHost):
    def visit(self, number, w, task):
        self.attach(w)
        if self.args.scene=='course':
            sys.path.insert(0,str(HERE))
            from course_progress import course_state
            course_state(self,number,task)
        elif number==1:
            d=self.trial(task['id'])
            d.resize(1060,740)
            self.snap(d,'exercise')
            self.measuring('save-rule')
            def handle(box):
                self.click(box.choices['miss'],'zero contribution')
                self.type_text(box.question,'下标的和对吗？','reminder')
                self.snap(box,'save')
                self.click(box.save,'apply to course')
            self.nested(lambda:self.click(d.night_teach,'adjust'),handle,('NextQuestion',))
            self.measured()
            assert self.service(lambda s:lesson.summary(s,self.meta))['reminder']=='下标的和对吗？'
            self.click(d.trial.advance,'flip')
            self.wait(lambda:d._ready and d.progress.back,'answer')
            self.snap(d,'answer')
            self.close_view(d)
        else:
            self.snap(w,'return')
            self.measuring('next-question')
            self.click(self.ui.hero.action,'next question')
            d=self.trial()
            if '下标的和对吗？' not in d.items[0]['front']:
                other=set(self.controller.windows)
                self.click(d.night_new, 'new')
                d=self.trial(self.wait(lambda:next((k for k in self.controller.windows if k not in other),None),'new'))
            assert '下标的和对吗？' in d.items[0]['front']
            self.measured()
            self.snap(d,'new')
            self.close_view(d)
        assert not self.controller.bridge
        self.finish()


def main():
    assert __debug__ and sys.platform=='win32'
    opt = OPTIONS
    out=opt.out.resolve()
    addon=TOOLS/'ankiforge_ai.ankiaddon'
    skills=TOOLS/'ankiforge-skills.zip'
    flags=['--smoke','--native-window','--out',str(out),'--package',str(addon),'--skills',str(skills),
           '--addon-sha',digest(addon),'--skills-sha',digest(skills)]
    if opt.dev: flags.append('--development')
    args=host.brief.parse_args(flags)
    args.scene=opt.scene
    args.old=opt.old
    marker=host.brief.verify_bundle(args)
    assert not (opt.old and opt.dev)
    if opt.dev:
        assert marker['state'] == 'development' or marker.get('commit')
    else:
        assert opt.old == marker['commit'].startswith('3e7305d')
    host.brief.check_runtime()
    host.brief.ensure_closed()
    out.mkdir(exist_ok=False,parents=True)
    runner=Course if opt.scene in ('night','course') else Bench
    with tempfile.TemporaryDirectory(prefix='rc1-session-') as tmp:
        root=Path(tmp).resolve()/runner.space.folder
        for number in range(1,opt.visits+1):
            args.start=now()
            host.launch(args,marker,root,number,allow_create=number==1,runner_class=runner)
    assert not Path(tmp).exists()
    result=dict(case=opt.scene, addon=args.addon_sha, skills=args.skills_sha,
                temp_removed=True, processes=opt.visits, model_calls=0, human=False)
    (out/'summary.json').write_text(json.dumps(result,indent=2),'utf8')
    print(result)


if __name__=='__main__':
    main()
