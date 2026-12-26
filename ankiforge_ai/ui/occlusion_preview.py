"""Serial native Image Occlusion rendering. Only verified static images leave the WebView."""
from __future__ import annotations

import base64
import hashlib
import json
import struct

from aqt.qt import QBuffer, QIODevice, QTimer, Qt, sip
from aqt.theme import theme_manager
from aqt.webview import AnkiWebView

from ..agent.images import png_bytes
from ..agent.occlusion import CSS_SHA, MARKER, OcclusionError, passive, shapes, validate


# The active rectangle must actually cover its entire interior. On the back
# only the outline remains. Do not infer readiness from img.complete alone.
_PROBE = """(() => {
 const c = document.getElementById("image-occlusion-canvas");
 const i = document.querySelector("#image-occlusion-container img");
 const e = document.getElementById("err");
 const a = document.querySelector(".cloze,.cloze-highlight");
 if (!c || !i || !e || !a || !i.complete || !i.naturalWidth || e.textContent) return null;
 const r = c.getBoundingClientRect();
 if (r.width < 1 || r.height < 1 || r.x < 0 || r.y < 0 ||
     r.right > innerWidth + .5 || r.bottom > innerHeight + .5) return null;
 const d = a.dataset;
 const x = Math.ceil(+d.left*c.width)+2, y = Math.ceil(+d.top*c.height)+2;
 const w = Math.floor((+d.left + +d.width)*c.width)-x-2;
 const h = Math.floor((+d.top + +d.height)*c.height)-y-2;
 if (w < 2 || h < 2) return null;
 const ctx = c.getContext('2d');
 const pixels = ctx.getImageData(x,y,w,h).data;
 const expected = a.className === "cloze" ? 255 : 0;
 for (let n=3; n<pixels.length; n+=4) if (pixels[n] !== expected) return null;
 if (expected === 0) {
   // A newly allocated, never painted canvas is also transparent. On a
   // real answer there is an outline around the revealed area.
   const edge = ctx.getImageData(x-5, y+Math.floor(h/2), 6, 1).data;
   if (!edge.some((v,n)=>n%4===3 && v>0)) return null;
 }
 return JSON.stringify([e.dataset.frame, d.ordinal, expected,
   i.naturalWidth, i.naturalHeight, r.x, r.y, r.width, r.height, innerWidth, innerHeight]);
})()"""


def _face(row, serial, answer):
    """No incoming HTML, scripts, filenames or text fields enter this page."""
    ordinal = row["ord"]
    rects = validate(row["occlusions"])
    if (row["direction"] != "occlusion" or type(ordinal) is not int or not 0 <= ordinal < len(rects)
            or hashlib.sha256(row["occlusion_css"].encode()).hexdigest() != CSS_SHA):
        raise OcclusionError("遮挡模板、样式或编号已变化，请重新预览。")
    for key in ("question", "answer"):
        if row[key].count(MARKER) != 1:
            raise OcclusionError("遮挡预览标记异常。")
        for fragment in row[key].split(MARKER):
            passive(fragment)
    png = png_bytes(row["png"])
    width, height = struct.unpack_from(">II", png, 16)
    url = base64.b64encode(png).decode("ascii")
    masks = shapes(rects, ordinal, answer)
    toggle = '<div><button id="toggle">Toggle Masks</button></div>' if answer else ""
    # Use the built-in reviewer API with fixed markup and a PNG we just validated.
    html = (f'<style>{row["occlusion_css"]}</style><div style="display: none">{masks}</div>'
            f'<div id="err" data-frame="{serial}"></div>'
            f'<div id="image-occlusion-container"><img src="data:image/png;base64,{url}">'
            '<canvas id="image-occlusion-canvas"></canvas></div>'
            '<script>anki.imageOcclusion.setup();</script>' + toggle)
    return html, width, height


class OcclusionPreview:
    """Call start() on the GUI thread and cancel() when changing tasks or closing."""

    def __init__(self, parent, rows, on_success, on_error):
        self.parent = parent
        self.rows = rows
        self.success, self.error = on_success, on_error
        self.results = []
        self.web = None
        self.started = self.closed = False
        self.serial = self.total = 0
        self.timer = QTimer(parent)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._timeout)
        parent.destroyed.connect(self.cancel)

    def start(self):
        if self.started or self.closed:
            return
        self.started = True
        QTimer.singleShot(0, self._advance)

    def cancel(self, *_):
        if self.closed:
            return
        self.closed = True
        if not sip.isdeleted(self.timer):
            self.timer.stop()
            self.timer.deleteLater()
        if not sip.isdeleted(self.parent):
            self.parent.destroyed.disconnect(self.cancel)
        if self.web and not sip.isdeleted(self.web):
            self.web.cleanup()
            self.web.close()
            self.web.deleteLater()
        self.web = None
        self.success = self.error = self.rows = self.parent = None
        self.results = []

    def _fail(self, reason):
        if self.closed:
            return
        callback = self.error
        self.cancel()
        callback(reason)

    def _timeout(self):
        self._fail("原生遮挡画布未能及时完成绘制，请检查框选位置或改用图文问答。")

    def _advance(self):
        if self.closed:
            return
        if not self.rows or len(self.rows) > 30:
            self._fail("每次预览需包含 1 至 30 张遮挡卡，请拆分任务。")
            return
        if self.serial == 2 * len(self.rows):
            callback, results = self.success, self.results
            self.cancel()
            callback(results)
            return
        try:
            import aqt
            row = self.rows[self.serial // 2]
            self.answer = bool(self.serial % 2)
            self.serial += 1
            markup, w, h = _face(row, self.serial, self.answer)
            self.original = (w, h)
            width = min(960, max(600, w), int(960 * w / h))
            height = round(width * h / w)
            self.rect = validate(row["occlusions"])[row["ord"]]
            if (min(width, height) < 80 or self.rect["w"] * width < 8000
                    or self.rect["h"] * height < 8000):
                raise OcclusionError("图片过长或遮挡区域太小，请裁剪原图或扩大方框。")
            if not self.answer:
                self.results.append({k: v for k, v in row.items() if k not in ("png", "occlusions", "occlusion_css")})
            if self.web is None:
                self.web = AnkiWebView()
                self.web.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
                self.web.resize(width + 40, height + 160)
                self.web.show()
                self.web.stdHtml(aqt.mw.reviewer.revHtml(), css=["css/reviewer.css"],
                                 js=["js/mathjax.js", "js/vendor/mathjax/tex-chtml-full.js", "js/reviewer.js"])
            else:
                self.web.resize(width + 40, height + 160)
            classes = theme_manager.body_classes_for_card_ord(row["ord"])
            method = "_showAnswer" if self.answer else "_showQuestion"
            self.web.eval(f"{method}({json.dumps(markup)}, '', {json.dumps(classes)})")
            self.previous = None
            self.timer.start(10000)
            QTimer.singleShot(80, self._poll)
        except OcclusionError as exc:
            self._fail(str(exc))
        except Exception:
            self._fail("无法安全加载原生遮挡预览，请重新选择图片和模板。")

    def _poll(self):
        if self.closed:
            return
        try:
            self.web.evalWithCallback(_PROBE, self._capture)
        except Exception:
            self._fail("遮挡预览页面已关闭。")

    def _capture(self, response):
        if self.closed:
            return
        try:
            if not response:
                QTimer.singleShot(80, self._poll)
                return
            serial, active, alpha, w, h, x, y, cw, ch, vw, vh = json.loads(response)
            if (serial != str(self.serial) or active != str(self.results[-1]["ord"] + 1)
                    or alpha != (0 if self.answer else 255) or (w, h) != self.original
                    or abs(ch - cw * h / w) > 1):
                QTimer.singleShot(80, self._poll)
                return
            screen = self.web.grab().toImage()
            sx, sy = screen.width() / vw, screen.height() / vh
            frame = screen.copy(round(x*sx), round(y*sy), round(cw*sx), round(ch*sy))
            # Wait for a second identical composited frame. A ready DOM may
            # precede the repaint by several ticks on Qt WebEngine.
            if frame.isNull() or frame != self.previous:
                self.previous = frame
                QTimer.singleShot(90, self._poll)
                return
            if not self.answer:
                for i in (.2, .5, .8):
                    for j in (.2, .5, .8):
                        px = int((self.rect["x"] + self.rect["w"] * i) * frame.width() / 1000)
                        py = int((self.rect["y"] + self.rect["h"] * j) * frame.height() / 1000)
                        if frame.pixelColor(px, py).name() != "#ff8e8e":
                            QTimer.singleShot(90, self._poll)
                            return
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            if not frame.save(buf, "PNG"):
                raise ValueError
            self.total += buf.size()
            if self.total > 32 * 1024 * 1024:
                self._fail("遮挡预览超过 32 MiB，请拆分任务。")
                return
            data = base64.b64encode(bytes(buf.data())).decode("ascii")
            img = f'<img src="data:image/png;base64,{data}" style="max-width:100%;height:auto">'
            side = "answer" if self.answer else "question"
            self.results[-1][side] = self.results[-1][side].replace(MARKER, img)
            self.timer.stop()
            QTimer.singleShot(0, self._advance)
        except Exception:
            self._fail("遮挡画面校验失败，请检查图片及框选范围。")
