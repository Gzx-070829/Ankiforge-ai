"""Offline, offscreen QtWebEngine width simulations for check_portable_025.py."""
from __future__ import annotations

import json
import os
import re
from tempfile import TemporaryDirectory
from pathlib import Path
from time import monotonic


MEASURE = """(() => {
 const all = sel => [...document.querySelectorAll(sel)];
 const rect = el => el.getBoundingClientRect();
 const img = document.querySelector("img");
 const key = document.querySelector(".afs-key");
 const math = all("mjx-container").filter(el => rect(el).width);
 const controls = all("summary").map(el => rect(el).height).filter(Boolean);
 return JSON.stringify({
   width: innerWidth, usable:document.documentElement.clientWidth,
   overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
   math: math.length, mathErrors: all("mjx-merror,[data-mjx-error]").length,
   mathPans: math.filter(el => el.scrollWidth > el.clientWidth &&
       getComputedStyle(el).overflowX === "auto").length,
   answerTop: key && rect(key).top,
   minControl: controls.length ? Math.min(...controls) : null,
   ink: getComputedStyle(document.querySelector(".afs-sheet")).color,
   imageWidth: img && rect(img).width, natural: img && img.naturalWidth,
   filter: img && getComputedStyle(img).filter, alt: img && img.alt,
   imagePans: !!(img && img.closest(".afs-pan") && img.closest(".afs-pan").scrollWidth >
                  img.closest(".afs-pan").clientWidth && img.closest(".afs-prompt").scrollWidth <=
                  img.closest(".afs-prompt").clientWidth+1)
 })
})()"""


def inspect_widths(baseline, faces, name, png, out, packages, *, extension=None):
    os.environ.update(QT_QPA_PLATFORM="offscreen", QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu",
                      QT_SCALE_FACTOR="1")
    from PyQt6.QtCore import QUrl, QT_VERSION_STR
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtTest import QTest

    app = QApplication(["PortableOfflineFixture"])
    assert app.platformName() == "offscreen"
    web = QWebEngineView()
    page = web.page()
    assert page.profile().isOffTheRecord()
    web.resize(320, 640)
    web.show()

    def wait_until(ready):
        deadline = monotonic() + 15
        while not ready():
            if monotonic() > deadline:
                raise RuntimeError("QtWebEngine did not finish the offline fixture")
            QTest.qWait(10)

    def js(code):
        result = []
        page.runJavaScript(code, result.append)
        wait_until(lambda: result)
        return result[0]

    def stable():
        # Opening a native details element may change the viewport by one
        # scrollbar. Observe consecutive frames *after* layout, including the
        # initial frame. Keep exact pixel equality on return.
        js("""window.afFrames=false;
              requestAnimationFrame(()=>requestAnimationFrame(()=>window.afFrames=true)); void 0""")
        wait_until(lambda: js("window.afFrames"))
        return json.loads(js(MEASURE))

    shots = out / "simulated"
    shots.mkdir()
    results = []
    vendor = packages / "_aqt/data/web/js/vendor/mathjax/tex-chtml-full.js"
    assert vendor.is_file()
    with TemporaryDirectory(dir=out) as root:
        (Path(root) / name).write_bytes(png)
        loaded = []
        web.loadFinished.connect(loaded.append)
        web.setHtml(
            '<!doctype html><meta charset=utf-8>'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
            'script-src file:; style-src \'unsafe-inline\'; img-src file:; font-src file:">'
            '<style>body{margin:8px}body.nightMode{background:#202124}</style>'
            f'<script src="{vendor.as_uri()}"></script><body></body>',
            QUrl.fromLocalFile(str(Path(root) / "fixture.html")))
        wait_until(lambda: loaded)
        assert loaded == [True] and js("!!window.MathJax")
        wait_until(lambda: js("typeof MathJax.typesetPromise==='function'"))

        def check(face, label, width, dark=False, scale=100, action="", save=False, height=640):
            web.resize(width, height)
            wait_until(lambda: js("innerWidth") == width)
            classes = "card mobile " + ("ipad" if width > 430 else "iphone") + (" nightMode" if dark else "")
            js(f"""
                window.done=false;
                MathJax.typesetClear();
                document.documentElement.style.fontSize="{scale}%";
                document.body.className="{classes}";
                document.body.innerHTML={json.dumps(face)};
                {action}
                window.scrollTo(0,0);
                MathJax.typesetPromise([document.body]).then(async () => {{
                  await Promise.allSettled([...document.images].map(el => el.decode()));
                  void document.body.offsetHeight;
                  await document.fonts.ready;
                  window.done=true;
                }});
                void 0
            """)
            wait_until(lambda: js("window.done"))
            data = stable()
            data.update(label=label, dark=dark, scale=scale, height=height)
            results.append(data)
            assert not data["mathErrors"] and data["overflow"] <= 1, data
            assert data["answerTop"] is None or data["answerTop"] < 110, data
            assert data["minControl"] is None or data["minControl"] >= 44, data
            assert data["filter"] in ("none", None), data
            if save:
                QTest.qWait(120)
                path = shots / f'{label}-{width}-{"night" if dark else "day"}.png'
                assert web.grab().save(str(path))
            return data

        for width in (320, 375, 390, 430, 507, 844):
            for dark in (False, True):
                for index, pair in sorted(faces.items()):
                    for side, face in zip(("q", "a"), pair):
                        data = check(face, f"{index}-{side}", width, dark, height=390 if width == 844 else 640,
                                     save=(width == 320 or (width == 390 and index in (1, 2, 6))))
                        if side == "q" and index in (1, 4):
                            assert data["natural"] and data["imageWidth"] > 240, data
                        if index == 6:
                            assert data["math"] >= 2, data
                            if side == "q":
                                assert data["mathPans"] == 0, data
                            elif "af-series" in face and width == 320:
                                js("document.querySelector('details').open=true")
                                expanded = stable()
                                assert web.grab().save(str(shots / ("derivation-320-" + ("night" if dark else "day") + ".png")))
                                data["expandedMathPans"] = expanded["mathPans"]
                                assert not expanded["overflow"] and not expanded["mathErrors"] and not expanded["mathPans"], expanded
        graph = faces[1][0]
        check(baseline[1][0], "dev1", 320, save=True)
        check(faces[5][1], "large-text", 320, True, 150, save=True)
        zoom = check(graph, "zoom", 375, action='document.querySelector(".afs-zoom").open=true;', save=True)
        assert zoom["imagePans"] and 675 <= zoom["imageWidth"] <= 900, zoom
        js('document.querySelector(".afs-zoom summary").click()')
        assert not json.loads(js(MEASURE))["imagePans"]
        lost = check(graph.replace(name, "missing.png"), "missing", 320, True, save=True)
        assert lost["natural"] == 0 and "下载媒体" in lost["alt"], lost
        fallback = re.sub(r"(?m)^[^{}\n]*:has\([^\n]+\}\s*$", "", graph)
        # Stand-in for a *non-sensitive* legacy viewport. Remove every :has
        # rule to exercise engines that cannot expose the original control.
        def viewport(html):
            return re.sub(r"<img [^>]+>", lambda m: (
                '<span class="afs-crop" style="--af-ratio:2080/1376;--af-width:200%;'
                '--af-shift:translate(-25%,-25%)">' + m[0] + '</span>'), html)

        cropped = check(viewport(fallback), "no-has", 320, save=True)
        assert cropped["imageWidth"] > 500 and js(
            'getComputedStyle(document.querySelector(".afs-crop")).overflow') == "hidden"
        recall = check(viewport(faces[1][1]), "recall", 375, action=(
            'document.querySelector(".afs-recall").open=true;'), save=True)
        assert recall["imageWidth"] > 600
        toggle = 'document.querySelector(".afs-original summary").click()'
        js(toggle)
        full = stable()
        assert 240 < full["imageWidth"] < 375, full
        js(toggle)
        returned = stable()
        audit = dict(cropped=recall, full=full, returned=returned)
        (out / "toggle.json").write_text(json.dumps(audit, indent=2), encoding="utf8")
        assert not js('document.querySelector(".afs-original").open')
        assert returned["imageWidth"] == recall["imageWidth"], audit
        assert returned["usable"] == recall["usable"] and returned["overflow"] <= 1, audit
        expr = " + ".join(f"x_{{{i}}}" for i in range(1, 25))
        for mode, delimiters in (("inline", "()"), ("display", "[]")):
            markup = "\\" + delimiters[0] + expr + "\\" + delimiters[1]
            long = re.sub(r"\\\(.*?\\\)", lambda _: markup, faces[6][0], count=1)
            data = check(long, f"long-{mode}", 320, True, 125, save=True)
            assert data["mathPans"], data
        check(faces[3][1], "proof", 375, action='document.querySelector(".afs-more").open=true;', save=True)
        if extension:
            extension(check, stable, js, web, shots, baseline, faces)
        web.close()
    (out / "widths.json").write_text(json.dumps(
        dict(engine="QtWebEngine", qt=QT_VERSION_STR, hardware="simulation", measurements=results),
        ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print("QtWebEngine width simulations", len(results))
