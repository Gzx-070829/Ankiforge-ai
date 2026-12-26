"""Offscreen, offline Qt/Chromium checks only. No device or Apple claims."""
import json


def exercise(check, stable, js, web, shots, baseline, faces):
    from PyQt6.QtCore import QUrl
    from PyQt6.QtTest import QTest
    from PyQt6.QtWebEngineCore import QWebEngineSettings
    from ankiforge_ai.agent.card_faces.pocket_8 import SCRIPT
    from pocket_geometry import exercise as geometry

    geometry(check, stable, js, web, shots, baseline, faces)
    records = []
    for w, h in ((320, 568), (375, 667), (390, 844), (430, 932), (507, 768), (844, 390)):
        for side, index in (("q", 0), ("a", 1)):
            for n in (1, 2, 3, 4, 5, 6):
                # Exercise the actual inset declarations for a nonzero notch,
                # with the review toolbar area already excluded from height.
                face = faces[n][index]
                for where, size in (("top", 20), ("bottom", 34), ("left", 44 if w > h else 0),
                                    ("right", 44 if w > h else 0)):
                    env = f"env(safe-area-inset-{where},0px)"
                    assert env in face
                    face = face.replace(env, f"{size}px")
                data = check(face, f"safe-{n}-{side}", w, True, 150, height=h,
                             save=n in (3, 4, 6) and w in (320, 844))
                assert js("getComputedStyle(document.querySelector('.af-pocket8')).paddingBottom") == "34px"
                assert js("!Array.from(document.querySelectorAll('summary')).some(s => s.offsetWidth && s.offsetWidth < 44)")
        # As in Anki, the body is replaced between sides. The test fixture
        # blocks inline scripts. Run exactly the script shipped on each side
        # separately and verify no transient index leaks into another card.
        def show(n, side):
            markup = faces[n][side]
            assert markup.endswith(SCRIPT)
            check(markup, f"memory-{n}-{side}", w, height=h)
            js(SCRIPT.removeprefix("<script>").removesuffix("</script>"))
            state = stable()
            opened = js("[...document.querySelectorAll('.af-window')].findIndex(e=>e.open)")
            return opened, state

        for n, target in ((1, 1), (4, 2)):
            assert show(n, 0)[0] == -1
            js(f"document.querySelectorAll('.af-window > summary')[{target}].click()")
            stable()
            assert js("document.querySelectorAll('.af-window[open]').length") == 1
            i, state = show(n, 1)
            assert i == target and js("document.querySelector('.afs-recall').open")
            assert state["overflow"] <= 1 and state["minControl"] >= 44 and state["answerTop"] < 110
            records.append(dict(width=w, height=h, question=n, selected=target, after_flip=i))
            if w in (320, 390, 844) and n == 4:
                QTest.qWait(100)
                assert web.grab().save(str(shots / f"after-flip-{w}.png"))
        assert show(1, 0)[0] == -1
        js("document.querySelector('.af-window summary').click()")
        stable()
        assert show(4, 1)[0] == -1
        assert show(4, 0)[0] == -1
        for _ in range(2):
            js("document.querySelectorAll('.af-window summary')[2].click()")
            stable()
        assert show(4, 1)[0] == -1

    # Turn JS off in the actual page, including MathJax. Browser-native
    # <details> and the original image remain usable independently.
    base = QUrl(js("document.baseURI"))
    assert base.isLocalFile()
    page = web.page()
    disabled = QWebEngineSettings.WebAttribute.JavascriptEnabled
    page.settings().setAttribute(disabled, False)
    assert not page.settings().testAttribute(disabled)
    web.resize(320, 680)
    finished = []
    web.loadFinished.connect(finished.append)
    checks = []
    for n, expected in ((1, ("200 ms", "+4 μV")), (2, ("0.52", "direct comparison")),
                        (3, ("同分布", "1/9")), (4, ("400 ms", "−6 μV")),
                        (5, ("0.29", "entirely above zero")), (6, ("下标对", "−3"))):
        for side, token in enumerate(expected):
            finished.clear()
            web.setHtml('<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" '
                        'content="default-src \'none\'; img-src file:; style-src \'unsafe-inline\'">'
                        '<body class="card mobile iphone"><noscript>离线核验</noscript>' + faces[n][side], base)
            for _ in range(500):
                if finished:
                    break
                QTest.qWait(10)
            assert finished == [True], finished
            texts = []
            page.toPlainText(texts.append)
            for _ in range(200):
                if texts:
                    break
                QTest.qWait(10)
            assert texts and "离线核验" in texts[0] and token in texts[0], (n, side, texts)
            checks.append([n, side, token])
            if n in (3, 4, 6):
                QTest.qWait(100)
                assert web.grab().save(str(shots / f"no-js-{n}-{side}.png"))
    (shots.parent / "mobile.json").write_text(json.dumps(
        dict(engine="QtWebEngine", apple=False, safe_area="simulated CSS insets",
             ranges=records, javascript_disabled=checks), ensure_ascii=False, indent=2), "utf8")
