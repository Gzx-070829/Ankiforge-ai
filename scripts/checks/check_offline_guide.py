"""Use a fresh, offline Qt WebEngine view. No storage from a used trial."""
import json
import hashlib
import os
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory


def probe(guide, out, home, old):
    os.environ.update(QT_QPA_PLATFORM='offscreen', QT_SCALE_FACTOR='1', APPDATA=home,
                      LOCALAPPDATA=home, USERPROFILE=home, HOME=home,
                      QTWEBENGINE_CHROMIUM_FLAGS='--disable-gpu --disable-background-networking')
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtTest import QTest
    from PyQt6.QtCore import QUrl, Qt, QT_VERSION_STR
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWebEngineCore import QWebEngineUrlRequestInterceptor, QWebEnginePage

    blocked, errors, layouts, keypath = [], [], {}, {}
    class Guard(QWebEngineUrlRequestInterceptor):
        def interceptRequest(self, event):
            u = event.requestUrl()
            if u.scheme() == 'data':
                return
            if u.isLocalFile():
                file = Path(u.toLocalFile()).resolve()
                if file == guide or (file.is_relative_to(guide.parent)
                                     and file.suffix.lower() in {'.png', '.webp', '.css', '.js'}):
                    return
            blocked.append(u.scheme())
            event.block(True)

    class Page(QWebEnginePage):
        def javaScriptConsoleMessage(self, level, message, line, source):
            if level == self.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
                errors.append((line, message[:100]))

    out.mkdir(parents=True, exist_ok=False)
    app = QApplication(['RC1'])
    v = QWebEngineView()
    guard = Guard()
    page = Page(v)
    v.setPage(page)
    assert page.profile().isOffTheRecord()
    page.profile().setUrlRequestInterceptor(guard)
    v.resize(1200, 780)
    v.show()
    v.setFocus()
    def wait(condition):
        deadline = time.monotonic() + 15
        while not condition():
            QTest.qWait(15)
            if errors or time.monotonic() > deadline:
                raise AssertionError((errors, blocked))
    def js(expr):
        found = []
        page.runJavaScript(expr, found.append)
        wait(lambda: found)
        assert not errors, errors
        return found[0]
    def click(key):
        assert js(f"(()=>{{let b=document.getElementById('{key}');if(!b?.offsetHeight)return false;b.click();return true}})()"), key
    def take(name):
        wait(lambda: js("document.fonts.status==='loaded' && [...document.images].every(img=>!img.src||img.complete&&img.naturalWidth)"))
        QTest.qWait(153)
        box = js("""(() => {const d=document.querySelector('dialog[open]'), b=document.querySelector('#flip');
            return {width:innerWidth, height:innerHeight, overflow:document.documentElement.scrollWidth-document.documentElement.clientWidth,
                    theme:document.documentElement.dataset.color, dialog:d?.scrollWidth-d?.clientWidth||0,
                    scrolling:d?.scrollHeight-d?.clientHeight||0, flipBottom:b?.getBoundingClientRect().bottom||0}
            })()""")
        layouts[name] = box
        assert v.grab().save(str(out/(name+'.png')))
        assert max(box['overflow'],box['dialog']) <= 1, box
    ready = []
    page.loadFinished.connect(ready.append)
    v.setUrl(QUrl.fromLocalFile(str(guide)))
    wait(lambda: ready)
    assert ready[0]
    if js("document.documentElement.dataset.color==='dark'"):
        click('theme')
    for link in js("[...document.links].map(a=>a.href)"):
        u = QUrl(link)
        f = Path(u.toLocalFile()).resolve()
        assert u.isLocalFile() and f.is_relative_to(guide.parent) and f.is_file(), link
    take('home')
    click('preview')
    take('front')
    js("document.getElementById('reply').focus()")
    QTest.qWait(90)
    assert js("document.activeElement.id") == 'reply'
    QTest.keyClicks(v.focusProxy(), '8 - 16 + 4')
    QTest.qWait(85)
    keypath['typed'] = js("document.getElementById('reply').value")
    assert keypath['typed'] == '8 - 16 + 4'
    QTest.keyClick(v.focusProxy(), Qt.Key.Key_Tab)
    QTest.qWait(90)
    keypath['after_tab'] = js('document.activeElement.id')
    QTest.keyClick(v.focusProxy(), Qt.Key.Key_Space)
    QTest.qWait(190)
    keypath['retained'] = js("document.getElementById('reply').value")
    keypath['answer'] = js("!document.getElementById('answer').hidden")
    keypath['position'] = js("document.getElementById('position').innerText")
    take('after-space')
    print(keypath, flush=True)
    (out/'keyboard.json').write_text(json.dumps(keypath, ensure_ascii=False,indent=2), 'utf8')
    if not old:
        assert keypath['after_tab']=='flip' and keypath['answer'] and keypath['retained']==keypath['typed']
        assert js("document.getElementById('mine').textContent") == keypath['typed']
        # These synthetic keydown events exercise the page's shortcut guard only.
        # They do not emulate candidate selection by a system IME.
        assert js("""(() => {
            const h=document.getElementById('result');
            if(document.activeElement !== h) return false;
            for(const flags of [{repeat:true},{isComposing:true}]) {
                h.dispatchEvent(new KeyboardEvent('keydown',
                    {key:' ',code:'Space',bubbles:true,cancelable:true,...flags}));
                if(document.getElementById('answer').hidden) return false;
            }
            return true;
        })()""")
        terms = [
            ['(−4, 6) → 8','(−1, 3) → −16','(1, 1) → 4'],
            ['(−1, 4) → 16','(0, 3) → 8'],
            ['(−3, 5) → 4','(−1, 3) → −9','(0, 2) → 16'],
        ]
        for idx, value in enumerate(['−4','24','11']):
            if idx:
                assert not js("document.getElementById('reply').value")
                click('flip')
            assert js("document.getElementById('sum').textContent").endswith('= '+value)
            assert js("document.querySelectorAll('#pairs span').length")>=2
            assert js("[...document.querySelectorAll('#pairs span')].map(p=>p.innerText)") == terms[idx]
            assert js("!document.getElementById('proof').open")
            click('flip')
            assert js("document.getElementById('method').innerText.includes('仅此题')") == (idx == 1)
            if idx == 1:
                assert '下一题' in js("document.getElementById('other').textContent")
                assert js("document.getElementById('other').innerText") == '下一题 · 原问法'
            assert '乘积不为零' in js("document.getElementById('cue').textContent")
            assert '列出乘积不为零的下标对（x 在前）' in js("document.getElementById('cue').innerText")
            click('other')
        js("document.getElementById('reply').focus()")
        QTest.qWait(80)
        QTest.keyClicks(v.focusProxy(), '8')
        QTest.keyClick(v.focusProxy(), Qt.Key.Key_Return)
        QTest.qWait(80)
        assert js("document.getElementById('reply').value") == '8\n'
        assert js("document.getElementById('answer').hidden")
    click('close')
    if not old:
        wait(lambda: js("document.activeElement.id==='preview' && !document.getElementById('reply').value"
                        " && !document.getElementById('mine').textContent"))
    for width, height in [(320,660),(390,813),(640,385),(1024,768)]:
        v.resize(width,height)
        for theme in ('light','dark'):
            if js("document.documentElement.dataset.color")!=theme:
                click('theme')
            name=f"{width}-{theme}"
            take(name+'-home')
            click('preview')
            take(name+'-front')
            click('flip')
            take(name+'-back')
            click('close')
    assert not blocked and not errors
    page.profile().setUrlRequestInterceptor(None)
    v.close()
    (out/'report.json').write_text(json.dumps(dict(qt=QT_VERSION_STR, offscreen=True, mobile_device=False,
        sha256=hashlib.sha256(guide.read_bytes()).hexdigest(), keyboard=keypath, layouts=layouts,
        blocked=blocked,errors=errors, baseline=old, human=False),ensure_ascii=False,indent=2),'utf8')


if __name__ == '__main__':
    assert __debug__ and len(sys.argv) in (3,4)
    with TemporaryDirectory(prefix='forge-guide-') as home:
        probe(Path(sys.argv[1]).resolve(strict=True),Path(sys.argv[2]).resolve(),home,sys.argv[3:]==['--old'])
