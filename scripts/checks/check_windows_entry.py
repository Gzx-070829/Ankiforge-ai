"""No-argument, no hook, installed-kit check. Never use a real profile.

The CMD runs under a private redirected environment. Accept only after a second
check of the exact path read from our own yes/no box. Window messages go only to
our launcher's one validated child. The optional crash affects only that child.
"""
from __future__ import annotations

import argparse
import ctypes as ct
from ctypes import wintypes as w
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import time

if not (__debug__ and sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode):
    raise SystemExit("Use 64-bit Windows CPython 3.13 with -IB")
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "release"), str(HERE.parent / "trial")]
from windows_launchers import LocalFiles
from windows_launchers import MAIN, CHAT, START, NIGHT, TOOLS, ENTRIES
import windows_controls as win
from open_sample_lesson import TITLE as LESSON
from open_saved_course import TITLE as LOCAL, COURSE
from open_workbench import TITLE as LAB, SPACE

NAMES = {"main": MAIN, "01": START, "02": NIGHT, "03": CHAT}
STUDIO = "AnkiForge · 写一张"
REVIEW = "AnkiForge AI · 试学与审核"
ERROR = "AnkiForge AI  ·  启动未完成"
HASH = lambda f:sha256(f.read_bytes()).hexdigest()
PY = Path(sys.executable).resolve()
SHELL = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"


class Launch:
    def __init__(self, kit, paths, out, label, work):
        self.kit, self.out, self.name, self.work = kit, out, label, work
        self.entry = kit / paths[label]
        self.kind = ENTRIES[paths[label]]
        self.title = {START:LESSON, CHAT:LAB, NIGHT:LOCAL}[self.kind]
        self.space = {START:None, CHAT:SPACE, NIGHT:COURSE}[self.kind]
        self.target = work/self.space.folder if self.space else None
        self.folder = kit/TOOLS
        self.ids = set()
        self.gui = None
        self.guard = None
        self.record = dict(name=paths[label], sha256=HASH(self.entry), arguments=[], automation_in_product=False)
        self.env = dict(os.environ, **{key:str(work) for key in
                         ("APPDATA","LOCALAPPDATA","HOME","USERPROFILE","TEMP","TMP","TMPDIR")})
        self.env.update(ANKIFORGE_PYTHON=str(PY),QT_SCREEN_SCALE_FACTORS="1.25;1.25;1.25;1.25")
        # Even the preflight has the same process-private paths. Do not ask the
        # caller's LocalAppData about existing courses.
        if self.space:
            expr = ("import sys;sys.path.insert(0,sys.argv[1]);import open_workbench as a;"
                    "print(a.retained.fixed_root(a.SPACE if sys.argv[2]=='lab' else a.retained.COURSE))")
            query = subprocess.check_output(
                [str(PY),"-IB","-X","utf8","-c",expr,str(self.folder/"run"),
                 "lab" if self.kind==CHAT else "course"], env=self.env, cwd=work, creationflags=subprocess.CREATE_NO_WINDOW)
            assert Path(query.decode().strip()) == self.target == self.target.resolve()
            self.record["preflight"] = self.target.name
        assert work.parent==out and not work.is_junction() and work.name.startswith("rc1-test-")

    def start(self, lines=None):
        self.t = time.monotonic()
        cmd = f'"{SHELL}" /d /s /c ""{self.entry.name}""'
        r = subprocess.run(cmd, executable=str(SHELL), cwd=self.entry.parent, env=self.env,
                           creationflags=subprocess.CREATE_NO_WINDOW, input=lines or b"",
                           capture_output=True, timeout=20)
        console = r.stdout.decode("utf-8","replace")
        assert r.returncode == 0 and not r.stderr and "不是内部或外部命令" not in console, (console,r.stderr)
        pid = re.search(r"AnkiForge PID (\d+)",console)
        if lines is not None:
            assert not pid and "按回车重试" in console
            return
        assert pid, console
        self.pid=int(pid[1])
        self.guard=win.process(self.pid,PY)
        self.record["terminal_released_ms"] = self.ms()

    def ms(self):
        return round((time.monotonic()-self.t)*1000)

    def lookup(self, name, *, direct=False):
        if win.alive(self.guard,0)!=win.WAITING:
            return {}
        if not direct and not self.gui:
            candidates=win.children(self.pid)
            if len(candidates)==1:
                self.child=next(iter(candidates))
                self.gui=win.process(self.child,PY)
        ids=({self.pid} if direct else {self.child} if self.gui and
             win.alive(self.gui,0)==win.WAITING and self.child in win.children(self.pid) else set())
        return {h:info for h,info in win.own_windows(ids).items() if info[1]==name}

    def one(self,name,*,direct=False,timeout=18):
        def ready():
            result=self.lookup(name,direct=direct)
            if len(result)==1:
                return next(iter(result))
        return win.wait(ready, name,timeout)

    def consent(self, accept):
        assert self.target and not self.target.exists()
        box = self.one(self.title,direct=True)
        assert self.lookup(self.title,direct=True)[box][2]=="#32770"
        assert win.item(box,6) and win.item(box,7) and win.send(box,0x400,0,0)&65535 == 7
        text = win.message(box,self.pid)
        assert text.strip().endswith(str(self.target)) and "不同步" in text, text
        assert self.lookup(self.title,direct=True).get(box)[0]==self.pid and not self.target.exists()
        self.record.update(visible_consent_ms=self.ms(), verified_destination=True, answer="yes" if accept else "no")
        self.t=time.monotonic()
        button=win.item(box,6 if accept else 7)
        assert win.pid_at(button)==self.pid
        win.send(button,0xF5,0,0)

    def enter(self):
        title = "AnkiForge AI   ·   正在打开工作台…"
        status = self.one(title,direct=True,timeout=16)
        assert self.lookup(title,direct=True)[status][0] == self.pid
        self.record["opening_ms"] = self.ms()
        if self.record["step"]=="create" and self.name=="main":
            win.png(status,self.out/"opening.png")
        def find():
            error=self.lookup(ERROR,direct=True)
            if error:
                raise RuntimeError(win.message(next(iter(error)),self.pid))
            views=self.lookup(self.title)
            if len(views)==2 or (self.kind==NIGHT and len(views)==3):
                main,= [h for h,(_,_,_,parent) in views.items() if parent not in views]
                child=next((h for h,(_,_,_,parent) in views.items() if parent==main),None)
                if child is None:
                    return
                return main,child
        main,studio=win.wait(find,"two owned Anki windows",72)
        self.record.update(visible_ms=self.ms(),studio_and_anki=True)
        self.main,self.studio=main,studio
        if self.target:
            assert (self.target/self.space.flag).is_file()
            meta=json.loads((self.target/self.space.flag).read_bytes())
            assert meta["location"]==str(self.target) and meta["format"]==self.space.format
            assert meta["addon"]==HASH(self.folder/"ankiforge_ai.ankiaddon")
            assert meta["skills"]==HASH(self.folder/"ankiforge-skills.zip")
            self.record["metadata_matches"]=True
        else:
            assert len(list(self.work.glob("forge-1226-*")))==1
        time.sleep(1.45)
        self.owned(studio)
        assert not self.lookup(title,direct=True), "Opening indicator still visible"
        return studio

    def owned(self,hwnd):
        assert win.alive(self.guard,0)==win.WAITING and win.alive(self.gui,0)==win.WAITING
        assert self.child in win.children(self.pid) and win.pid_at(hwnd)==self.child
        assert win.own_windows({self.child})[hwnd][1] in (self.title,STUDIO,REVIEW,"AnkiForge · 离线示例")

    def snap(self, hwnd, name):
        self.owned(hwnd)
        win.png(hwnd,self.out/(name+".png"))

    def click(self,hwnd,x,y):
        self.owned(hwnd)
        a,b=win.size(hwnd)
        assert 0<x<a and 0<y<b
        for msg,flag in ((0x200,0),(0x201,1),(0x202,0)):
            assert win.post(hwnd,msg,flag,x+(y<<16))
        time.sleep(.24)

    def type(self,hwnd,letters):
        self.owned(hwnd)
        for ch in letters.upper():
            key=ord(ch)
            assert 32<=key<=90
            scan=win.user.MapVirtualKeyW(key,0)<<16
            assert win.post(hwnd,0x100,key,scan|1)
            assert win.post(hwnd,0x101,key,scan|0xc0000001)
        time.sleep(.25)

    def exercise(self):
        # Physical client coordinates at 125%. Messages are posted to this Qt
        # window only. Remote desktop cursor position and clipboard are irrelevant.
        win.fit(self.studio)
        self.snap(self.studio,"empty")
        self.click(self.studio,1190,280)
        form=self.one(STUDIO,timeout=5)
        self.click(form,120,259)
        self.type(form,"200 SAMPLES PER SECOND    TIME BETWEEN SAMPLES")
        self.click(form,130,490)
        self.type(form,"5 MS")
        self.snap(form,"composed")
        x,y=win.size(form)
        self.click(form,x-86,y-56)
        review=self.one(REVIEW,timeout=12)
        win.fit(review)
        time.sleep(1.3)
        self.snap(review,"trial")
        self.click(review,380,500)
        self.type(review,"5 MS")
        self.snap(review,"typed")
        self.click(review,1190,842)
        time.sleep(.8)
        self.snap(review,"flipped")
        self.owned(review)
        assert win.post(review,0x10,0,0)
        win.wait(lambda:not self.lookup(REVIEW),"return to studio")
        time.sleep(.75)
        self.snap(self.studio,"after")
        self.record["trial"]="typed and revealed, no approval"

    def interrupt_own_worker(self):
        # Only interrupt our disposable GUI after it has been through a clean
        # close and restart. The controlling process and lease exit on their own.
        assert self.space==SPACE and self.target.parent==self.work and self.record["metadata_matches"]
        self.owned(self.studio)
        handle=win.process(self.child,PY,can_interrupt=True)
        try:
            self.owned(self.studio)
            assert win.api(win.kernel,"TerminateProcess",w.BOOL,w.HANDLE,w.UINT)(handle,75)
            assert win.alive(handle,15000)==0
        finally:
            win.close(handle)
        error=self.one(ERROR,direct=True)
        msg=win.message(error,self.pid)
        assert "保留" in msg and str(self.target) in msg
        assert win.pid_at(error)==self.pid and win.post(error,0x10,0,0)
        self.record["interrupted_own_test_child"]=True
        self.end(code=1)

    def end(self,code=0):
        assert win.alive(self.guard,30000)==0
        status=w.DWORD()
        assert win.exit_code(self.guard,ct.byref(status)) and status.value==code, status.value
        self.record["exit"]=code

    def finish(self):
        # Scope cleanup to known, still-owned dialogs. Never quit another Anki.
        if self.guard and win.alive(self.guard,0)==win.WAITING:
            for name in (STUDIO,REVIEW,"AnkiForge · 离线示例",self.title):
                views=self.lookup(name)
                for h in sorted(views,key=lambda h: views[h][3] not in views):
                    if h in self.lookup(name):
                        self.owned(h)
                        assert win.post(h,0x10,0,0)
                        time.sleep(.6)
            for name,button_id in ((ERROR,1),(self.title,7)):
                for h in self.lookup(name,direct=True):
                    if name==ERROR and win.pid_at(h)==self.pid:
                        assert win.post(h,0x10,0,0)
                        continue
                    b=win.item(h,button_id)
                    if b and win.pid_at(b)==self.pid:
                        win.send(b,0xF5,0,0)
            self.end()
        if self.gui:
            win.close(self.gui)
        if self.guard:
            win.close(self.guard)

    def inspect(self):
        if not self.space:
            assert not list(self.work.glob("forge-1226-*"))
            self.record["temporary_removed"]=True
            return
        if self.record.get("answer")=="no":
            assert not self.target.exists()
            self.record["nothing_created"]=True
            return
        store=self.target/"profile"/self.space.profile
        for name in ("ankiforge-review.sqlite3","collection.anki2"):
            path=store/name
            assert path.is_file() and path.resolve().is_relative_to(self.work)
            db=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
            try:
                # SQLite needs the Anki collation name even to parse its schema.
                # quick_check checks pages (not the custom index order). No writes.
                db.create_collation("unicase", lambda a,b:(a.casefold()>b.casefold())-(a.casefold()<b.casefold()))
                assert db.execute('pragma quick_check').fetchone()[0]=="ok"
                if name=="collection.anki2":
                    counts=[db.execute("select count(*) from "+tbl).fetchone()[0] for tbl in ("notes","cards","revlog")]
                    assert counts==[0,0,0]
                    self.record["collection"]=counts
                else:
                    if self.space==SPACE and self.require_draft:
                        rows=db.execute("select body from tasks").fetchall()
                        assert len(rows)==1 and "200 samples per second" in rows[0][0].lower()
                        assert "5 ms" in rows[0][0].lower()
                        self.record["draft_matches"]=True
                    tables=[r[0] for r in db.execute("select name from sqlite_master where type='table'")]
                    self.record["retained"]={t:db.execute('select count(*) from "' + t + '"').fetchone()[0]
                                             for t in tables if re.fullmatch(r'\w*(tasks|batches|drafts)',t)}
            finally:
                db.close()
        self.record["integrity"]="ok"


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("kit",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("--only",choices=NAMES)
    ap.add_argument("--crash",action="store_true",help="interrupt only a new test process after a clean first visit")
    p=ap.parse_args()
    out,kit=p.out.resolve(),p.kit.resolve()
    assert kit.is_dir() and not out.exists() and not out.is_relative_to(kit)
    from windows_launchers import launcher
    official=launcher(LocalFiles())
    assert all((kit/name).is_file() and (kit/name).read_bytes()==value for name,value in official.items())
    paths={k:next(n for n,e in ENTRIES.items() if e==v and n!=MAIN) if k!="main" else MAIN for k,v in NAMES.items()}
    out.mkdir(parents=True)
    win.dpi(-4)
    results=[]
    def visit(key,step,**options):
        obj=Launch(kit,paths,out,key,work)
        obj.record.update(step=step)
        obj.require_draft = not p.only or p.only=="main"
        try:
            print(key,step,flush=True)
            if step=="cancel":
                obj.env["ANKIFORGE_ANKI"]=str(work/"absent")
                obj.start(b"\r\n")
                assert not obj.target.exists()
                obj.record["cancelled"]=True
            else:
                obj.start()
                if step in ("decline","create"):
                    obj.consent(step=="create")
                if step=="decline":
                    obj.end()
                else:
                    hwnd=obj.enter()
                    if options.get("trial"):
                        obj.exercise()
                    else:
                        obj.snap(hwnd,key+"-"+step)
                    if step=="interrupt":
                        obj.interrupt_own_worker()
        finally:
            obj.finish()
        if step!="cancel":
            obj.inspect()
        results.append(obj.record)
        (out/"steps.json").write_text(json.dumps(results,ensure_ascii=False,indent=2),"utf8")

    with tempfile.TemporaryDirectory(prefix="rc1-test-",dir=out) as tmp:
        work=Path(tmp).resolve()
        if p.only in (None,"main"):
            visit("main","cancel")
            visit("main","decline")
            visit("main","create",trial=True)
            visit("main","restored")
            if p.crash:
                visit("main","interrupt")
                visit("main","recovered")
        if p.only in (None,"03"):
            if p.only:
                visit("03","decline")
                visit("03","create")
            visit("03","shared")
        if p.only in (None,"01"):
            visit("01","temporary")
        if p.only in (None,"02"):
            visit("02","decline")
            visit("02","create")
            visit("02","restored")
    assert not work.exists()
    summary=dict(result="pass", redirected_private_root=True, scratch_removed=True,
                 model_calls=0, startup="cmd, no command arguments", human=False,
                 addon=HASH(kit/TOOLS/"ankiforge_ai.ankiaddon"),skills=HASH(kit/TOOLS/"ankiforge-skills.zip"),
                 steps=results)
    (out/"report.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),"utf8")
    print(summary["result"],len(results))


if __name__=="__main__":
    main()
