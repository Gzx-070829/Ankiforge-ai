"""Presentation only. No JavaScript call in this module can edit or save a note."""

from .native_face import FACE_CSS, FACE_INIT

STYLE = """
/* Early frames stay hidden until the requested face has actually been selected.
   Keep boxes measurable during math and media validation. */
main.installing {visibility:hidden}
main.installing * {visibility:hidden!important}
body {background:var(--af-panel);margin:0;padding:0 6px;}
main {color:var(--af-text)}
main > article {margin-inline:auto;max-width:56rem}
main > article:not(.current) {height:0;visibility:hidden;overflow:hidden;}
main.practising > article.current {padding:0;max-width:none}
body:has(main.practising) {padding:0; margin:0; background:var(--af-study-paper, var(--af-panel))}
main.practising .af-context {display:block; margin-top:8px; white-space:pre-wrap; color:var(--af-muted)}
main.practising .af-context mark {color:var(--af-good); background:var(--af-good-bg);
   font-weight:600; padding:2px 0; box-decoration-break:clone}
main.practising .proof p {font-size:16px; overflow-wrap:anywhere}
main.practising .image-view.zoomed {cursor:grab; touch-action:none}
main.practising .image-view.zoomed:active {cursor:grabbing}
main.practising .image-view:not(.zoomed) {cursor:zoom-in}
main.practising .side + .side {border:0;}
main.practising .side .face[data-layout] {margin:0; padding:0; overflow:visible; border:0; border-radius:0; }
main.practising .side .face[data-layout] {color:var(--af-text) !important; background:transparent !important;}
main.practising .face[data-layout="plain"] {text-align:start !important; font:18px/1.62 var(--af-font);padding:12px 0;}
main.practising .af-simple > .af-front {font:500 clamp(19px,3.6vw,23px)/1.54 'Noto Serif SC','STZhongsong','SimSun',serif; text-wrap:pretty}
main.practising .af-simple > .af-front img {display:block; margin:16px auto 0; max-height:48vh; object-fit:contain; filter:none}
main.practising .af-simple > hr {border:0; height:1px; margin:20px 0 16px; background:var(--af-border)}
main.practising .af-simple > .af-back {font:600 clamp(22px,3.8vw,26px)/1.6 var(--af-font); color:var(--af-good); text-wrap:pretty}
main.practising .af-simple :is(.af-extra,.af-caption,.af-source,.af-subline) {margin-top:12px;color:var(--af-muted);font:400 18px/1.7 var(--af-font);}
main.practising .af-simple .af-source {font-size:16px;}
main.practising .af-simple:has(.af-back) .af-source {display:none}
main.practising .af-simple :is(.af-front,.af-back) {overflow-x:auto;}
main.practising .af-simple details summary {cursor:pointer}
main.practising .af-simple > .af-back:has(.af-check) {color:var(--af-text);font-weight:500}
main.practising .af-simple .af-check {margin-top:14px;font:400 18px/1.62 var(--af-font)}
main.practising .af-simple .af-check summary {color:var(--af-good);font:500 16px/1.45 var(--af-font);
   padding:8px 2px; min-height:28px; outline-offset:-2px}
main.practising .af-simple .af-check summary:focus-visible {outline:2px solid var(--af-good)}
.variation-note {font:16px/1.7 var(--af-font); color:var(--af-text); margin-top:12px; white-space:pre-wrap}
.variation-note summary {cursor:pointer; color:var(--af-good); font-weight:600}
main.practising > article > header, main.practising .direction,
main.practising .side > b, main.practising .side:not(.shown),
main.practising .sides:not(.showing), main.practising .digest {display:none}
main.practising article.current > .native {visibility:visible;height:auto;overflow:visible;}
main.practising .sides {display:block}
main.practising .side {border:0;padding:0}
main.practising .face {padding:clamp(13px,2.2vw,25px);margin:0;border-radius:11px}
main.practising .face img {height:auto;max-width:100%}
main.practising.evidence .current {display:grid;grid-template-columns:minmax(0,1.5fr) minmax(255px,1fr);
                                   gap:22px;max-width:none;align-items:start}
main.practising.evidence .native {grid-row:1;grid-column:1;min-width:0}
main.practising.evidence .current > .digest {display:block;grid-column:2;grid-row:1;min-width:0;padding:0}
main.practising.evidence .digest > :not(.annotations),
main.practising.evidence .annotations > :not(.references),
main.practising.evidence .references > :not(.proof) {display:none}
main.practising.evidence .annotations, main.practising.evidence .references {border:0;padding:0;margin:0}
main.practising.evidence .proof {display:block;background:var(--af-side);width:100%;padding:12px 17px;
              overflow-wrap:anywhere;border-radius:10px;border-left:3px solid var(--af-good);box-sizing:border-box}
main.practising.evidence .proof summary {color:var(--af-good)}
main.practising.evidence .proof p {line-height:1.8;margin:10px 0 18px}
main.practising.evidence .proof p b {font-size:14px;color:var(--af-muted)}
main.practising.evidence .provenance {font-size:13px;color:var(--af-muted)}
main.practising.evidence .proof > summary {pointer-events:none}
main:not(.practising) .digest {padding-block:8px 20px}
main:not(.practising) header {padding:3px 9px 13px;font-size:13px}
main:not(.practising) header.compact {display:none}
main:not(.practising) .topic {font-size:13px;line-height:1.75}
.answer-row {background:var(--af-good-bg);padding:16px 17px;border-radius:2px 10px 10px 2px;
             border-left:3px solid var(--af-good)}
.answer-row > b {color:var(--af-good)}
.answer-text {line-height:1.75}
.question-text {font-size:20px;line-height:1.65;font-weight:400}
.changes {background:var(--af-side);padding:10px 16px;border-radius:10px;margin:0 0 14px}
.changes > summary {font-size:16px}
.changes .field > div {text-wrap:pretty;overflow-wrap:anywhere}
.changes .field mark {box-decoration-break:clone}
.changes .field > div > small {color:var(--af-muted)}
.changes .field > div:has(.raw) .raw {margin-top:3px}
.changes .field > div {padding:9px 0;line-height:1.7;border-bottom:1px solid var(--af-border)}
.changes .field > div:last-child {border-bottom:none}
.changes .math-delta {overflow-x:auto}
@media(min-width:640px) {
 .changes .field {display:grid;grid-template-columns:1fr 1fr;gap:0 20px}
 .changes .field > b {grid-column:span 2;font-size:13px;color:var(--af-muted)}
 .changes .field > div {border:none;min-width:0;padding:7px 0}
 .changes .field > div + div {border-left:1px solid var(--af-border);padding-left:18px}
 .changes .field > div > small {display:block;font-size:14px}
}
.changes .after, .changes .before {color:var(--af-text);font-size:16px}
.changes mark {color:var(--af-good);background:var(--af-good-bg);font-weight:600;border-radius:3px}
.changes .before mark {color:var(--af-accent);background:var(--af-soft)}
.changes .math-delta mjx-container {max-width:100%;overflow:auto;padding-block:4px}
.changes .raw {font-size:13px;color:var(--af-muted)}
.changes .raw pre {font:13px/1.5 monospace;white-space:pre-wrap}
.changes .raw summary {font-weight:400}
.image-tools button {border:1px solid var(--af-border);border-radius:6px;background:var(--af-input);
                     color:var(--af-text);font:14px/1.6 var(--af-font)}
.zoomed .image-canvas {width:230%}
@media(max-width:690px) {
 main.practising.evidence .current {grid-template-columns:minmax(0,1fr)}
 main.practising.evidence .current > .digest {grid-column:1}
 main.practising.evidence .current > .native {display:none}
 main.practising .face {padding:10px}
 .question-text {font-size:19px}
 .digest {padding-inline:3px}
 .answer-row {padding:11px}
}
"""

# The template's own scoped selectors each have an ID. Match that specificity
# only inside an enhanced face, and restore its DOM for the exact preview.
STYLE += FACE_CSS.replace(".af-studio-face", "main:is(#reader,.practising) .af-studio-face") + """
main:is(#reader,.practising) .af-studio-face .afs-sheet.af-page {
  padding:10px 0 18px; max-width:none;
}
main:is(#reader,.practising) .af-studio-face .af-page .afs-proof {display:none}
/* Generated faces keep a single expandable question with the answer. */
main:is(#reader,.practising) .af-studio-face .af-page.af-illustrated {padding-block:4px;}
main:is(#reader,.practising) .af-studio-face .af-page .afs-line summary {min-height:36px; padding:4px 9px;}
/* A short, wide trial has room for the plot and its Zoom action together.
   Only fit the standalone image. Crops and zoomed documents own their scale. */
@media (min-width:630px) and (max-height:520px) {
 main:is(#reader,.practising) .af-studio-face .af-page.af-illustrated
 .afs-line:not(:has(details[open])) .afs-prompt .afs-pan > img {
   display:block; width:auto; height:auto; max-width:100%; max-height:max(224px, calc(100vh - 70px));
   object-fit:contain; margin:0 auto;
 }
}
main:is(#reader,.practising) .af-studio-face .afs-sheet :is(.afs-more,.afs-recall) {margin-inline:0;}
main:is(#reader,.practising) .af-studio-face .af-page .af-column > .afs-line {margin-top:0;}
main:is(#reader,.practising) .af-studio-face .af-page .afs-result .afs-label {letter-spacing:.03em;}
main:is(#reader,.practising) .af-studio-face .af-page .afs-result .afs-label::after {display:none}
main:is(#reader,.practising) .af-studio-face .af-page .af-column > .afs-more:has(mjx-container[display]) summary {
  font-size:16px;
}
main.practising .af-studio-face mjx-container[display] {max-width:100%; box-sizing:border-box; overflow:auto}
main.practising :is(.af-simple,.af-studio-face) img {filter:none !important}
main.practising .af-studio-face .af-ask {overflow-wrap:anywhere}
main.practising .face.af-passage :is(.afs-key .af-back,.af-front),
main.practising .af-simple.af-passage > :is(.af-front,.af-back) {
  font:400 clamp(18px,2.75vw,20px)/1.65 var(--af-font) !important;
  text-wrap:pretty; overflow-wrap:anywhere;
}
main.practising .face.af-passage .afs-key .af-back {color:var(--af-text)}
@media(max-width:520px){
 main.practising .af-simple > .af-front {font-size:23px}
}
"""

# The face ordinal is not a dense array index. Python supplies the index among
# the rendered faces of this particular note, after checking its native ord.
SHOW = """
(() => {
  const root = document.getElementById("batch-%d");
  if (!root || root.dataset.render !== "ready") return;
  const article = root.querySelector(":scope > article#note-%d");
  const trial = Boolean(%d), actual = Boolean(%d), proof = Boolean(%d);
  const side = %d, back = %d, dark = Boolean(%d);
  document.body.style.setProperty('--af-study-paper', Boolean(%d) ? 'var(--af-sheet)' : 'var(--af-panel)');
  const group = article?.querySelectorAll(".native > .sides")[side];
  const face = group?.querySelectorAll(":scope > .side")[back];
  if (!article || (trial && (!group || !face))) {root.classList.add("installing"); return;}
  const same = root.afVisible === face && trial && root.classList.contains("practising");
  if (!same) root.afCurrent?.querySelector(".afs-sheet")?.afSave?.();
  const wasReading = root.classList.contains("evidence");
  const scroll = document.scrollingElement.scrollTop;
  if (same && proof && !wasReading) root.afPlace = scroll;
  if (!same) root.afPlace = 0;
  root.afVisible = trial ? face : null;
  const old = root.querySelector("article.current");
  if (old && old !== article) old.classList.remove("current");
  article.classList.add("current");
  for (const el of root.querySelectorAll("article")) el.inert = el !== article;
  root.classList.toggle("actual", actual && !trial);
  root.classList.toggle("practising", trial);
  root.classList.toggle("evidence", trial && proof);
  const ref = article.querySelector(".proof");
  if (ref) {
    ref.open = trial && proof;
    ref.querySelector("summary").tabIndex = trial ? -1 : 0;
  }
  for (const g of article.querySelectorAll(".native > .sides")) {
    g.classList.toggle("showing", g === group);
    for (const el of g.querySelectorAll(":scope > .side")) {
      el.classList.toggle("shown", el === face);
      el.inert = trial && el !== face;
    }
  }
  article.querySelector(".digest").inert = trial && !proof;
  const node = trial ? face.querySelector(".face[data-layout]") : null;
  if (root.afCurrent && root.afCurrent !== node) {
    const prev = root.afCurrent;
    prev.querySelector(".afs-sheet")?.afRestore?.();
    prev.querySelector(".af-subline")?.afUndo?.();
    prev.querySelector(".af-check")?.afUndo?.();
    prev.querySelector(".variation-note")?.remove();
    prev.classList.remove("af-dark","af-studio-face","af-simple","af-passage");
  }
  if (node && root.afCurrent !== node) {
    if (["learning", "portable"].includes(node.dataset.layout)) {
      node.classList.add("af-studio-face");
      node.classList.toggle("af-dark",dark);
      ({{INIT}})(node);
    } else if (node.querySelector(":scope > .af-front")) {
      node.classList.add("af-simple");
      const br = node.querySelector(":scope > .af-front > br");
      if (br?.nextSibling && !node.querySelector("img")) {
        const line = document.createElement("div");
        line.className = "af-subline";
        while(br.nextSibling) line.append(br.nextSibling);
        br.replaceWith(line);
        line.afUndo = () => line.replaceWith(br,...line.childNodes);
      }
      // Plain Basic templates also carry explicit author-written checks.
      // Only fold whole lines on a revealed answer, and undo the disclosure
      // before returning to Anki's unmodified HTML.
      const tail = back && [...node.querySelectorAll(":scope > .af-back > br")].find(line =>
        /^(自查|核对要点|self[- ]check\\b|check (?:both|your|whether)\\b)/i.test(line.nextSibling?.textContent.trim()));
      if (tail && tail.previousSibling && !tail.parentElement.textContent.includes(String.fromCharCode(92))) {
        const box = document.createElement("details"), summary = document.createElement("summary");
        box.className = "af-check";
        summary.textContent = root.dataset.afUi === "en" ? "Self-check" : "核对要点";
        box.append(summary);
        while (tail.nextSibling) box.append(tail.nextSibling);
        tail.replaceWith(box);
        box.afUndo = () => box.replaceWith(tail, ...[...box.childNodes].slice(1));
      }
    }
    const prose = node.querySelector(back ? ".af-back" : ".af-front");
    node.classList.toggle("af-passage", Boolean(prose && prose.textContent.length > 65 &&
      !prose.querySelector("img,mjx-container,.af-pairs,.afs-check")));
    if (back) {
      const why = article.querySelector(".digest > .variation-note");
      if (why) node.append(why.cloneNode(true));
    }
  }
  root.afCurrent = node;
  root.classList.remove("installing");
  window.getSelection()?.removeAllRanges();
  window.scrollTo(0, same ? (wasReading === proof ? scroll : proof ? 0 : root.afPlace) : 0);
  if (same && wasReading && !proof) {
    const place = root.afPlace;
    requestAnimationFrame(() => {
      if (root.afVisible === face && !root.classList.contains("evidence")) window.scrollTo(0, place);
    });
  }
})()
""".replace("{{INIT}}", FACE_INIT.replace("%", "%%"))
