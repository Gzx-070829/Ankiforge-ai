"""One disposable face on the desktop. No approval, editor, RPC or scheduling hooks."""
from __future__ import annotations

from html import escape
import json
from time import monotonic

from aqt.qt import QTimer, QVBoxLayout, QWidget, pyqtSignal, sip
from aqt.webview import AnkiWebView

from ..agent import collection, templates
from ..agent.card_faces import learning_3 as study, pocket_7 as portable
from .learning_theme import dark_mode, html_style
from .native_face import FACE_CSS, FACE_INIT
from .review_content import PassiveHTML
from .ui_locale import current_language, ui

SINGLE_CSS = """
html, body { background:var(--af-bg); color:var(--af-text); margin:0; padding:0; }
body { font:18px/1.6 var(--af-font); overflow-wrap:anywhere; }
.af-studio-face .afs-sheet.af-page { padding:14px 2px 18px; }
.af-studio-face .af-review-note { color:var(--af-secondary); font:17px/1.65 var(--af-font);
  white-space:pre-wrap; margin-top:16px; text-wrap:balance }
.af-studio-face .afs-sheet .af-source b { color:var(--af-ink) }
.af-studio-face .afs-sheet .af-source { font-size:16px; }
.af-studio-face .afs-prompt img { filter:none !important }
.af-studio-face summary:focus-visible { outline:2px solid var(--af-accent) }
.af-studio-face mjx-container[display] { max-width:100%; overflow-x:auto; overflow-y:hidden; box-sizing:border-box; }
.af-studio-face .af-column > .afs-proof:last-child:empty { display:none }
"""


def single(item, back, explanation="", *, english=False):
    """Format the request and evidence with the existing passive learning-card writer."""
    roles = ("front", "back", "extra", "source") + (("guide",) if hasattr(portable, "FIELDS") else ())
    plan = templates.Plan("basic", roles, study=True, layered=True, portable=True, contextual=hasattr(portable, 'prompt_block'))
    front, answer, extra, refs, *guides = collection.fields(dict(item, schema=4, reverse=False), preview=True, plan=plan)
    guide = guides[0] if guides else ""
    PassiveHTML.checked(front)
    guide = PassiveHTML.checked(guide, item.get("png"))
    # No answer, evidence location, personal method or solution enters the
    # front document, even in hidden controls or accessibility attributes.
    question = portable.QUESTION.replace("{{#Front}}{{Guide}}{{/Front}}", guide)
    line, marks = study._LINE, study.previous._MARKS
    if english:
        marks = marks.replace("隐藏标记", "Hide marks").replace("显示标记", "Show marks")
        question = question.replace("本题", "Question").replace("放大题图", "Zoom").replace("适合窗口", "Fit")
        line = (line.replace("查看原页", "Source page").replace("只看图形", "Figure only")
                .replace("放大原图", "Zoom").replace("适合窗口", "Fit"))
    if not back:
        return question.replace("{{Front}}", front)
    more, answer_label, recall, prompt = (("Explanation", "Answer", "Review question", "Question")
                                         if english else ("展开说明", "参考答案", "回看题目", "本题"))
    supplement = (f'<details class="afs-more"><summary>{more}</summary>' + extra + '</details>') if extra else ""
    clue = '<div class="af-review-note">' + escape(explanation) + '</div>' if explanation else ""
    return ('<div class="afs-sheet afs-answer" id="answer"><div class="afs-result">'
            f'<div class="afs-label">{answer_label}</div><div class="afs-key">' + answer + '</div></div>'
            + clue + supplement + f'<details class="afs-recall"><summary>{recall}</summary>'
            f'<div class="afs-line"><div class="afs-label">{prompt}</div>' + marks
            + line.replace("{{Front}}", front) + guide + '</div></details>'
            + ('<div class="afs-proof">' + refs + '</div>' if refs else "") + '</div>')


class PracticeView(QWidget):
    loaded = pyqtSignal()
    failed = pyqtSignal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.web = AnkiWebView(self, title=ui("AnkiForge · 临时练习", "AnkiForge · Practice"))
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.web)
        self.ready = self._closed = False
        self._dark = dark_mode()
        self._epoch = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll)

    def display(self, item, back=False, *, explanation=""):
        self._item, self._explanation = item, explanation
        self.ready = False  # A new question never inherits the last figure's location.
        self.set_back(back)

    def set_dark(self, dark):
        self._dark = dark
        if self._closed:
            return
        self.web.eval("document.querySelector('#af-palette').textContent=" + json.dumps(html_style(dark)) +
                      ";document.querySelector('.af-studio-face')?.classList.toggle('af-dark'," + json.dumps(dark) + ")")

    def set_back(self, back, *, explanation=None):
        if self._closed:
            return
        preserve = self.ready and bool(self._item.get("png"))
        self.ready = False
        self._timer.stop()
        if explanation is not None:
            self._explanation = explanation
        try:
            face = single(self._item, back, self._explanation, english=current_language() == "en")
        except (ValueError, TypeError, KeyError):
            self.failed.emit(ui("题面或图片无法安全显示。请核对材料后再试。", "Check the question and image, then try again."))
            return
        if not preserve:
            self._render(face)
            return
        epoch = self._epoch

        def resume(state=None):
            if sip.isdeleted(self) or self._closed or self._epoch != epoch:
                return
            camera = None
            if (isinstance(state, dict) and type(state.get("open")) is bool
                    and all(type(state.get(k)) in (int, float) and 0 <= state[k] <= 1 for k in ("x", "y"))):
                camera = {k: state[k] for k in ("x", "y", "open")}
                if not camera["open"] and type(state.get("panel")) is int and 0 <= state["panel"] <= 2:
                    camera["panel"] = state["panel"]
            self._render(face, camera)

        self.web.evalWithCallback("document.querySelector('.afs-sheet')?.afSave?.()", resume)
        QTimer.singleShot(450, resume)  # A stalled viewport must never prevent a flip.

    def _render(self, face, camera=None):
        """Render already escaped, local-only markup and verify MathJax and media readiness."""
        self.ready, self._pending = False, False
        self._timer.stop()
        self._epoch += 1
        self._began = monotonic()
        tone = " af-dark" if self._dark else ""
        self.web.stdHtml(
            f'<main id="single-{self._epoch}" class="af-studio-face{tone}" data-reveal '
            f'data-af-ui="{current_language()}" style="visibility:hidden">{face}</main>',
            js=["js/mathjax.js", "js/vendor/mathjax/tex-chtml-full.js"],
            head='<style id="af-palette">' + html_style(self._dark) + "</style><style>" +
                 portable.CSS + FACE_CSS + SINGLE_CSS + "</style>", context=self)
        self.web.eval("""
        (async function(){
          const main=document.getElementById('single-%d');
          if(!main)return;
          try {
            for (const copy of main.querySelectorAll("img[data-af-copy]")) {
              const source=main.querySelector(".afs-prompt .afs-pan > img");
              if (!source?.src.startsWith("data:image/png;base64,")) throw Error();
              copy.src=source.src;
              copy.removeAttribute("data-af-copy");
            }
            await MathJax.startup.promise;
            await MathJax.typesetPromise([main]);
            await Promise.all([...main.querySelectorAll('img')].map(el=>el.decode()));
            if (main.querySelector('mjx-merror,[data-mjx-error]')) throw Error();
            main.afCamera=%s;
            (%s)(main);
            // Chromium can defer glyph loading inside a visibility:hidden
            // subtree. Lay out the selected face without exposing it yet.
            main.inert=true;
            main.style.opacity='0';
            main.style.visibility='visible';
            void main.offsetHeight;
            await document.fonts.ready;
            if ([...document.fonts].some(f => f.family.startsWith('MJX') && f.status==='error')) throw Error();
            window.scrollTo(0,0);
            main.style.removeProperty('opacity');
            main.inert=false;
            // Do not enable a draft change against the previous WebEngine
            // frame. A hidden view will paint when shown, never block on it.
            const frame=()=>new Promise(done=>{
              if(document.hidden) return done();
              const finish=()=>{
                document.removeEventListener('visibilitychange',finish);
                done();
              };
              document.addEventListener('visibilitychange',finish);
              requestAnimationFrame(finish);
            });
            await frame();
            await frame();
            main.dataset.render='ready';
          } catch {main.dataset.render='failed'}
        })()""" % (self._epoch, json.dumps(camera), FACE_INIT))
        self._timer.start(50)

    def _poll(self):
        epoch = self._epoch
        if monotonic() - self._began > 16:
            self._timer.stop()
            self.failed.emit(ui("显示超时，请重新打开这道练习。", "The preview timed out. Reopen this exercise."))
            return
        if self._pending:
            return
        self._pending = True

        def finish(state):
            if self._closed or sip.isdeleted(self) or epoch != self._epoch or not self._timer.isActive():
                return
            self._pending = False
            if state in ("ready", "failed"):
                self._timer.stop()
                if state == "ready":
                    self.ready = True
                    self.loaded.emit()
                else:
                    self.failed.emit(ui("公式或图片未能完整显示，请核对原件。", "Math or images failed to load. Check the source."))

        self.web.evalWithCallback(f"document.getElementById('single-{epoch}')?.dataset.render", finish)

    def dispose(self):
        if not self._closed:
            self._closed = True
            self._timer.stop()
            self._item = self._explanation = None
            self.web.cleanup()
