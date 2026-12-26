"""Display-only enhancement shared by rehearsal and the opted-in desktop faces.

Load after the template's original stylesheet. No card data, WebView bridge or
app globals are required. Moving existing nodes preserves the math and media.
"""

from ..agent.card_faces.pocket_7 import window_css

FACE_CSS = """
.af-studio-face .afs-sheet.af-page {
  --af-ink:#222c2a; --af-secondary:#515d59; --af-accent:#066962; --af-rule:#e4e3db;
  --af-edge:#136258; --af-paper:#fffefa; --af-tint:#ebf4ef;
  font-family:'Segoe UI','Microsoft YaHei','PingFang SC',sans-serif; font-size:18px;
  max-width:852px; margin:0 auto; padding:clamp(14px,3vh,32px) clamp(10px,2vw,26px);
  text-align:start; background:transparent; color:var(--af-ink);
}
.af-studio-face.af-dark .afs-sheet.af-page {
  --af-ink:#f6f2e9; --af-secondary:#bfc2c8; --af-accent:#8edace; --af-rule:#34383f;
  --af-edge:#8edace; --af-paper:#16191e; --af-tint:#1d302f;
}
.af-studio-face .afs-sheet.af-page.af-illustrated { max-width:1152px }
.af-studio-face .af-page .af-spread { display:grid; gap:18px; grid-template-columns:minmax(0,1fr) }
.af-studio-face .af-page .af-column { min-width:0 }
@container (max-width:629px) {
  /* Small displays must show the operation before the figure on the
     question, and the answer before repeating either on the reverse. */
  .af-studio-face .af-illustrated .af-column { order:-1; display:flex; flex-direction:column }
  .af-studio-face .af-illustrated.afs-answer .af-column > .afs-result {
    order:-2; margin:0; padding:0; border:0
  }
  .af-studio-face .af-illustrated .af-spread {gap:12px}
}
@container (min-width:630px) {
  .af-studio-face .af-illustrated .af-spread {
    grid-template-columns:minmax(0,1.4fr) minmax(0,1fr); gap:3cqi; align-items:start;
  }
  /* Reserve enough space for the signed calculation and its unit, including
     when a wide desktop dialog still has a narrow second column. */
  .af-studio-face .af-illustrated .af-spread:has(.af-quantity) {
    grid-template-columns:minmax(0,1.4fr) minmax(min(55%,342px),1fr);
  }
}
@container (min-width:630px) and (max-width:805px) {
  .af-studio-face .af-page.af-illustrated .af-ask { font-size:23px }
  .af-studio-face .af-page.af-illustrated .af-subline { font-size:18px; line-height:1.62 }
}
.af-studio-face .af-page .afs-line { gap:8px; padding:0; margin:0; min-width:0; color:var(--af-ink) }
.af-studio-face .af-page .afs-line > .afs-label { display:none }
.af-studio-face .af-page .afs-prompt, .af-studio-face .af-page .af-ask {
  font:700 clamp(22px,4.1cqi,28px)/1.54 'Noto Serif SC','Songti SC','STZhongsong','SimSun',serif;
  margin:0; color:var(--af-ink); text-wrap:pretty; overflow-wrap:anywhere;
}
.af-studio-face .af-page.af-prose :is(.afs-prompt,.af-ask) {
  font:400 clamp(18px,3.1cqi,21px)/1.72 'Segoe UI','Microsoft YaHei','PingFang SC',sans-serif;
  text-wrap:pretty; line-break:strict;
}
.af-studio-face .af-illustrated .af-ask { font-size:clamp(21px,3.22cqi,26px) }
.af-studio-face .af-page .af-subline {
  display:block; margin-top:10px; color:var(--af-secondary);
  font:400 clamp(17px,2.9cqi,20px)/1.66 'Segoe UI','Microsoft YaHei','PingFang SC',sans-serif;
  text-wrap:pretty; line-break:strict; word-break:normal;
}
.af-studio-face .af-page .afs-result {
  padding:0; border:0; background:none; border-radius:0; color:var(--af-accent);
}
.af-studio-face .af-page .afs-result:not(:has(.afs-letter)) > .afs-label {
  position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%);
}
.af-studio-face .af-page .afs-result:has(.afs-letter) > .afs-label {
  font-size:16px; font-weight:500; letter-spacing:0; margin-bottom:10px;
}
.af-studio-face .af-page .af-column > * + .afs-result {
  border-top:1px solid var(--af-rule); padding-top:16px; margin-top:20px;
}
.af-studio-face .af-page .afs-key { font-size:clamp(22px,4cqi,27px) }
.af-studio-face .af-illustrated .afs-key { font-size:clamp(21px,2.35cqi,25px) }
.af-studio-face .af-page :is(.af-front,.af-ask,.af-back,.af-review-note) {
  text-wrap:pretty; line-break:strict;
}
.af-studio-face .af-page .afs-key .af-back { text-wrap:pretty }
.af-studio-face .af-page.af-illustrated .afs-key .af-back:has(.af-quantity) { text-wrap:balance }
.af-studio-face .af-page :is(.af-front,.af-ask) { word-break:normal }
.af-studio-face .af-page .afs-prompt img { cursor:zoom-in }
/* The desktop prompt is the sole pan viewport while the question lives
   beside it. The static card keeps a separate pan viewport for touch. */
.af-studio-face .af-page.af-illustrated .afs-prompt .afs-pan { overflow:visible }
.af-studio-face .af-page .afs-prompt .afs-pan > img { margin:0 auto; max-height:none }
.af-studio-face .af-page mjx-container:not([display]) { padding-block:0.12em; vertical-align:middle }
.af-studio-face .af-page .afs-zoom[open] + .afs-prompt img { cursor:inherit }
.af-studio-face .af-page .af-measure { display:inline-block; max-width:100%; white-space:normal; vertical-align:baseline }
.af-studio-face .af-page .af-quantity {
  display:inline-flex; align-items:baseline; max-width:100%; white-space:pre; vertical-align:baseline
}
.af-studio-face .af-page .af-quantity > mjx-container { min-width:0; overflow-x:auto }
.af-studio-face .af-page .afs-key .afs-check {
  border:0; padding:0; margin-top:10px; color:var(--af-ink); text-wrap:pretty;
}
.af-studio-face .af-page .af-back > br:has(+ .afs-check) { display:none }
.af-studio-face .af-page .af-back:has(.afs-letter) .afs-letter {
  font:500 clamp(22px,3.4cqi,28px)/1.5 'Segoe UI',system-ui,sans-serif;
  color:var(--af-ink); text-wrap:pretty;
}
.af-studio-face .af-page .af-fold, .af-studio-face .af-page .af-follow {
  color:var(--af-ink); font:400 18px/1.65 'Segoe UI','Microsoft YaHei','PingFang SC',sans-serif;
  text-align:start; overflow-wrap:anywhere; margin:10px 0 0;
}
.af-studio-face .af-page :is(.af-fold,.af-follow,.afs-recall) > summary {
  color:var(--af-accent); font:500 16px/1.5 'Segoe UI','Microsoft YaHei','PingFang SC',sans-serif;
  min-height:34px; padding:6px 0; cursor:pointer;
}
.af-studio-face .af-page .af-fold[open] > summary { color:var(--af-secondary); margin-bottom:3px }
.af-studio-face .af-page .af-fold:focus-within summary:focus-visible {outline:2px solid var(--af-accent)}
.af-studio-face .af-page.af-illustrated.afs-answer .af-ask {margin:4px 0 0;padding:0;border:0;order:2}
.af-studio-face .af-page.af-illustrated.afs-answer .af-column {display:flex;flex-direction:column}
.af-studio-face .af-page.af-illustrated.afs-answer .af-column > .afs-result {margin:0;padding:0;border:0}
.af-studio-face .af-page.af-illustrated.afs-answer .af-column > .afs-proof {order:3}
.af-studio-face .af-page.af-illustrated .af-fold .af-subline {font-size:17px;margin-top:4px}
@container (max-width:629px) {
  /* Keep the matching chart beside its reading, ahead of secondary actions. */
  .af-studio-face .af-page.af-illustrated.afs-answer .af-column {display:contents}
  .af-studio-face .af-page.af-illustrated.afs-answer .af-spread {gap:7px}
  .af-studio-face .af-page.af-illustrated.afs-answer .af-spread > .afs-line {order:-1}
}
.af-studio-face .af-page .afs-more, .af-studio-face .af-page .afs-proof,
.af-studio-face .af-page .afs-recall { margin:14px 0 0; padding:9px 0 0; border-top:1px solid var(--af-rule) }
.af-studio-face .af-page .afs-proof summary { color:var(--af-secondary) }
.af-studio-face .af-page .afs-key mjx-container[display],
.af-studio-face .af-page .afs-more mjx-container[display] {
  background:var(--af-tint); padding:10px 14px; color:var(--af-ink);
  border-radius:3px 10px 10px 3px; border-left:3px solid var(--af-edge);
}
.af-studio-face .af-page :is(.afs-key,.afs-more) mjx-container[display]:has(+ mjx-container[display]) {
  border-bottom-right-radius:0; border-bottom-left-radius:0; margin-bottom:0 !important; padding-bottom:4px;
}
.af-studio-face .af-page :is(.afs-key,.afs-more) mjx-container[display] + mjx-container[display] {
  border-top-right-radius:0; border-top-left-radius:0; margin-top:0 !important; padding-top:4px;
}
.af-studio-face .af-page .afs-line:has(img) .af-front::before { display:none }
.af-studio-face .af-page .afs-line:has(img) .afs-prompt { order:-1; overflow:auto; max-height:none }
.af-studio-face .af-page .afs-line:has(img) .afs-zoom[open] + .afs-prompt {max-height:68vh}
.af-studio-face .af-page .afs-line:has(img) .afs-zoom[open] + .afs-prompt.af-bounded {
  max-height:min(68vh,var(--af-room))
}
.af-studio-face .af-page .afs-line:has(img) .afs-zoom:not([open]) + .afs-prompt.af-bounded .afs-pan > img {
  display:block; margin:0 auto; width:auto; height:auto; max-width:100%; max-height:var(--af-room);
}
.af-studio-face .af-page .afs-prompt :is(.afs-crop,.afs-figure,img) {
  margin:0 auto; background:white; filter:none; max-height:none;
}
.af-studio-face .af-page .afs-prompt .af-front > :is(.afs-crop,.afs-figure,img) {
  margin-top:0; outline:1px solid var(--af-rule); outline-offset:-1px; border-radius:9px;
}
.af-studio-face .af-page .afs-zoom { margin-inline-start:auto }
.af-studio-face .af-page .afs-line summary { font-weight:500; border:0; padding:5px 7px }
.af-studio-face .af-page .afs-zoom[open] + .afs-prompt { cursor:grab; touch-action:none }
.af-studio-face .af-page .afs-zoom[open] + .afs-prompt:active { cursor:grabbing }
.af-studio-face .af-page .af-overview {
  position:relative; display:none; padding:0; overflow:hidden; cursor:crosshair;
  border:1px solid var(--af-rule); border-radius:3px; background:white;
}
.af-studio-face .af-page .af-overview:has(+ .afs-zoom[open]) { display:block }
.af-studio-face .af-page .af-overview canvas { display:block; width:100%; height:100%; }
.af-studio-face .af-page .af-aperture {
  position:absolute; box-sizing:border-box; border:2px solid #066962;
  box-shadow:inset 0 0 0 1px white,0 0 0 120px #142a363b; pointer-events:none;
}
.af-studio-face .af-page .afs-prompt:focus-visible {outline:2px solid var(--af-accent);outline-offset:1px}
.af-studio-face .af-page .af-review-note:has(> .af-fold) {margin-top:0}
.af-studio-face .af-page .af-unavailable { font:400 17px/1.6 system-ui; color:var(--af-secondary) }
.af-studio-face .af-page .af-guide {margin:2px 0 0}
.af-studio-face .af-page .afs-line .afs-prompt .afs-pan {margin:0 auto}
.af-studio-face .af-page .afs-line:has(> .af-guide) > .afs-zoom:not([open]) {order:2}
.af-studio-face .af-page .afs-line:not(:has(.afs-zoom[open])) > .af-guide:not(:has(.af-window[open])) {
  display:contents;
}
.af-studio-face .af-page .af-guide .af-times {order:1; align-self:center}
.af-studio-face .af-page .af-guide .af-windows {order:3; width:100%; min-width:0}
.af-studio-face .af-page .af-guide .af-data {order:4; width:100%; min-width:0}
.af-studio-face .af-page .afs-line:has(.af-window[open]) > .afs-prompt {display:none}
.af-studio-face .af-page .af-guide .af-windows {margin:2px 0}
.af-studio-face .af-page .af-guide .af-times {text-align:start}
.af-studio-face .af-page .af-guide .af-pane {max-width:clamp(264px,60vh,418px)}
.af-studio-face .af-page .af-guide details summary {min-height:37px; padding:7px 3px; text-align:center}
.af-studio-face .af-page .af-guide summary:focus-visible {outline:2px solid currentColor;outline-offset:-2px}
.af-studio-face .af-page .af-guide:has(.af-window[open]) .af-times {display:none}
.af-studio-face .af-page .af-guide .af-data {margin-top:4px}
.af-studio-face .af-page .af-guide .af-data summary {text-align:start}
/* The two given sequences share columns. Let long formulae keep their own line. */
@container (min-width:562px) {
  .af-studio-face .af-page .af-series:has(> span:nth-child(4):last-child) > span {
    flex-basis:clamp(136px,25%,171px);
  }
}
@container (max-width:529px) {
  .af-studio-face .af-page.afs-question:has(.af-series) {padding-block:10px}
  .af-studio-face .af-page .af-series {margin-top:7px;row-gap:0}
  .af-studio-face .af-page .af-series + br + .af-series {margin-top:4px}
  .af-studio-face .af-page .af-series > span {padding-block:1px}
  .af-studio-face .af-page .af-request {margin-top:10px;padding:8px 11px}
  .af-studio-face .af-page .af-reminder {margin-top:6px}
}
@container (max-width:629px) {
  .af-studio-face .af-page.af-illustrated:has(.af-window[open] .af-reading) {padding-top:8px}
  .af-studio-face .af-page.af-illustrated .af-spread:has(.af-window[open] .af-reading) {gap:5px}
  .af-studio-face .af-page.af-illustrated .af-spread:has(.af-window[open] .af-reading) .af-subline {
    margin-top:3px;line-height:1.48;
  }
  .af-studio-face .af-page .af-window[open] .af-reading {line-height:1.45}
  .af-studio-face .af-page .af-window[open] .af-key {line-height:1.4}
}
""" + window_css(".af-studio-face .af-page")

FACE_INIT = r"""(function(root) {
  if (!root?.matches('.af-studio-face') || !CSS.supports('selector(:has(*))')) return;
  const english = root.closest('main[data-af-ui]')?.dataset.afUi === 'en';
  for (const sheet of root.querySelectorAll('.afs-sheet:not(.af-page)')) {
    const line = sheet.querySelector('.afs-line'), recall = sheet.querySelector('.afs-recall');
    const front = line?.querySelector('.afs-prompt > .af-front') || line?.querySelector('.afs-prompt');
    if (!front || (sheet.matches('.afs-answer') && !recall)) continue;
    const image = front.querySelector('img'), prompt = line.querySelector('.afs-prompt');
    const media = image?.closest('.afs-pan') || image?.closest('.afs-crop,.afs-figure') || image;
    const split = media && media.parentElement === front && media === front.lastElementChild;
    const make = cls => {
      const el = document.createElement('div');
      el.className = cls;
      return el;
    };
    const originalChildren = [...sheet.childNodes], listeners = new AbortController();
    const events = {signal:listeners.signal};
    // Keep a value with its unit, or a short numeric calculation together.
    // Operate only on rendered prose and leave MathJax, fields and cloze markup intact.
    const groups = [];
    const measure = /(?:[+−-]?\d+(?:\.\d+)?(?:[ \u00a0]?(?:[kMmunμµ]?V|[kM]?Hz|ms|[cmk]?m\/(?:h|s)|s|h|[cmk]?m|kg|°C|%|秒|分钟|张|米)(?![a-zA-Z]))?)(?:[ \u00a0]?[×÷+\-−=][ \u00a0]?[+−-]?\d+(?:\.\d+)?(?:[ \u00a0]?(?:[kMmunμµ]?V|[kM]?Hz|ms|[cmk]?m\/(?:h|s)|s|h|[cmk]?m|kg|°C|%|秒|分钟|米)(?![a-zA-Z]))?){0,5}/g;
    // One short comparison can reverse the meaning of a plot question.
    // A line break between two bars should never strand its minus sign.
    const comparison = /\|[A-Za-z]{1,4}\|\s?[−+\-]\s?\|[A-Za-z]{1,4}\|/;
    const phrases = new RegExp(comparison.source + '|' + measure.source, 'g');
    for (const prose of sheet.querySelectorAll('.af-front,.af-back,.afs-check,.af-review-note')) {
      for (const node of [...prose.childNodes]) {
        if (node.nodeType !== Node.TEXT_NODE || !/[\d|]/.test(node.data) || /\\[[(]/.test(node.data)) continue;
        let offset = 0, parts = [];
        for (const hit of node.data.matchAll(phrases)) {
          // An inline block creates a break opportunity even before a comma.
          // Group closing punctuation with the preceding value as in normal prose.
          const end = hit.index + hit[0].length;
          const value = hit[0] + (/^[，。、；！？：,;!?]/.exec(node.data.slice(end, end+1))?.[0] || '');
          if (!/[| \u00a0×÷%]/.test(value) || value.length > 26) continue;
          if (offset < hit.index) parts.push(document.createTextNode(node.data.slice(offset,hit.index)));
          const box = document.createElement('span');
          box.className = 'af-measure';
          box.textContent = value;
          parts.push(box);
          offset = hit.index + value.length;
        }
        if (offset) {
          if (offset < node.length) parts.push(document.createTextNode(node.data.slice(offset)));
          groups.push([node,parts]);
          node.replaceWith(...parts);
        }
      }
    }
    const draggable = image?.getAttribute('draggable');
    // The study UI owns only the generated disclosure controls. Never walk
    // through a learner's text, rewrite a field, or change the actual preview.
    const labels = [];
    if (english) {
      const captions = new Map([
        ['本题','Question'], ['参考答案','Answer'], ['回看题目','Review question'],
        ['展开说明','Explanation'], ['隐藏标记','Hide marks'], ['显示标记','Show marks'],
        ['查看原页','Source page'], ['只看图形','Figure only'], ['放大题图','Zoom'],
        ['放大原图','Zoom'], ['适合窗口','Fit'], ['定位详情','Location'],
        ['核对意思','Check your meaning'], ['自查要点','Self-check'],
        ['完整推导与自查','Show the working'], ['原始值表','Source values'],
        ['按时段读图　·　ms','Time windows · ms'], ['分段看图','Image sections'],
        ['左段','Left'], ['中段','Middle'], ['右段','Right'],
        ['左侧保留原图左缘','Original left edge retained']
      ]);
      for (const el of sheet.querySelectorAll(
          '.afs-label, .afs-more > summary, .afs-recall > summary, .af-source > summary, ' +
          '.af-location > summary, .afs-line > details > summary > span, .af-follow > summary, ' +
          '.af-guide summary, .af-guide .af-times, .af-guide .af-key')) {
        if (el.childNodes.length !== 1 || el.firstChild.nodeType !== Node.TEXT_NODE) continue;
        const old = el.firstChild.data;
        const count = /^(原题材料|依据) · (\d+) 段$/.exec(old);
        const caption = count ? (count[1] === '依据' ? 'Evidence' : 'Original material') + ' · ' + count[2]
                              : captions.get(old);
        if (!caption) continue;
        labels.push([el.firstChild,old]);
        el.firstChild.data = caption;
      }
    }
    // Move whole rendered nodes only. Undo every change before showing the
    // exact preview or switching back to the stock reviewer.
    const undo = [];
    // The unit after an inline equation is a *different* text node.
    // Let short expressions wrap with the unit. Keep long math scrollable.
    const quantities = () => {
      for (const math of sheet.querySelectorAll(':is(.af-front,.af-back,.af-ask,.af-review-note) mjx-container:not([display])')) {
        const text = math.nextSibling;
        if (math.parentElement.matches('.af-quantity') || text?.nodeType !== Node.TEXT_NODE) continue;
        const suffix = /^[ \u00a0]?(?:[kMmunμµ]?V|[kM]?Hz|ms|[cmk]?m\/(?:h|s)|s|h|[cmk]?m|kg|°C|%|秒|分钟|米)(?![a-zA-Z0-9])[。，、；,]?/.exec(text.data);
        if (!suffix) continue;
        const group = document.createElement('span'), value = text.data;
        group.className = 'af-quantity';
        text.data = value.slice(suffix[0].length);
        math.before(group);
        group.append(math, suffix[0]);
        undo.push(() => { group.replaceWith(math); text.data = value; });
      }
    };
    quantities();
    if (root.matches('.af-native') && /\\\(/.test(sheet.textContent)) {
      // The native reviewer may typeset *after* the template script.
      const typed = new MutationObserver(quantities);
      typed.observe(sheet, {childList:true,subtree:true});
      listeners.signal.addEventListener('abort', () => typed.disconnect(), {once:true});
    }
    const fold = (start, title, boundary) => {
      const details = document.createElement('details'), summary = document.createElement('summary');
      details.className = 'af-fold';
      summary.textContent = title;
      details.append(summary);
      start.before(details);
      const nodes = [];
      for (let n = start; n; n = n.nextSibling) nodes.push(n);
      if (boundary) boundary.remove();
      details.append(...nodes);
      // MathJax can replace nodes after this fold has been created.
      undo.push(() => details.replaceWith(...(boundary ? [boundary] : []), ...[...details.childNodes].slice(1)));
    };
    let trailingBreak, sub, firstBreak;
    sheet.afRestore = () => {
      listeners.abort();
      for (const fn of undo.reverse()) fn();
      for (const [node, old] of labels) node.data = old;
      if (sub) sub.replaceWith(firstBreak, ...sub.childNodes);
      const heading = sheet.querySelector('.af-ask');
      if (heading) {
        if (trailingBreak) heading.append(trailingBreak);
        front.prepend(...heading.childNodes);
      }
      if (image && draggable == null) image.removeAttribute('draggable');
      else if (image) image.setAttribute('draggable', draggable);
      for (const [source, parts] of groups) {
        parts[0].replaceWith(source);
        for (const part of parts.slice(1)) part.remove();
      }
      line.querySelector('.af-unavailable')?.remove();
      if (recall && !recall.contains(line)) recall.append(line);
      sheet.replaceChildren(...originalChildren);
      sheet.classList.remove('af-page','af-illustrated','af-prose');
      delete sheet.afRestore;
    };
    sheet.classList.add('af-page');
    if (recall) {
      const answer = sheet.querySelector('.af-back'), check = answer?.querySelector('.afs-check');
      const reason = sheet.querySelector('.af-review-note');
      const spoken = answer?.querySelector('.afs-letter');
      if (spoken) {
        const heading = sheet.querySelector('.afs-result > .afs-label')?.firstChild;
        if (heading?.nodeType === Node.TEXT_NODE) {
          const prior = heading.data;
          heading.data = english ? 'One possible response' : '一种表达';
          undo.push(() => { heading.data = prior; });
        }
      }
      if (check?.firstChild) {
        const label = /^(自查|核对要点|self[- ]check\b|check (?:both|your|whether)\b)/i;
        if (spoken || label.test(check.textContent.trim())) {
          fold(check.firstChild, spoken ? (english ? 'Check your meaning' : '核对意思') :
            (english ? 'Self-check' : '自查要点'));
        } else {
          const breaks = [...check.querySelectorAll(':scope > br')].filter(br => br.nextSibling);
          const cut = breaks.find(br => label.test(br.nextSibling.textContent.trim()));
          // Keep a complete first step. Only fold at authored line breaks,
          // never through a multi-line TeX expression or a diagram reading.
          const shortLead = !image && breaks.length >= 2 && check.textContent.length >= 65;
          const border = shortLead ? breaks[0] : breaks.length > 2 ? breaks[1] : cut;
          if (border) fold(border.nextSibling, border === cut
            ? (english ? 'Self-check' : '自查要点') : (english ? 'Show the working' : '完整推导与自查'), border);
        }
      }
      if (reason?.firstChild && (image || spoken || reason.textContent.length > 45)) {
        fold(reason.firstChild, english ? 'What changed?' : '这次换了什么');
      }
    }
    const spread = make('af-spread'), col = make('af-column');
    if (recall && !image) continue;
    if (recall) recall.replaceWith(line);
    if (!recall || !sheet.contains(recall)) {
      line.remove();
      while (sheet.firstChild) col.append(sheet.firstChild);
      sheet.append(spread);
      spread.append(col);
      if (split) {
        sheet.classList.add('af-illustrated');
        const ask = make('af-ask');
        while (front.firstChild && front.firstChild !== media) ask.append(front.firstChild);
        if (ask.lastChild?.nodeName === 'BR') trailingBreak = ask.removeChild(ask.lastChild);
        spread.prepend(line);
        col.prepend(ask);
      } else col.prepend(line);
    }
    const ask = col.querySelector('.af-ask') || front;
    // A short first line is the title. Do not break a multi-line expression.
    const br = ask.querySelector(':scope > br');
    if (!image || ask !== front) {
      if (br?.nextSibling && !ask.querySelector('.afs-passage,.af-series') &&
          !ask.textContent.includes('\\[') && !ask.textContent.includes('\\(')) {
        firstBreak = br;
        sub = make('af-subline');
        while (br.nextSibling) sub.append(br.nextSibling);
        br.replaceWith(sub);
      }
    }
    const headingText = [];
    for (const segment of ask.childNodes) {
      if (segment.nodeName === 'BR' || segment.classList?.contains('af-subline')) break;
      if (segment.nodeName !== 'MJX-CONTAINER') headingText.push(segment.textContent);
    }
    const words = headingText.join('').trim();
    if (words.length > (/[\u3000-\u9fff]/u.test(words) ? 25 : 65)) sheet.classList.add('af-prose');
    if (recall && split && ask.firstChild) fold(ask.firstChild, english ? 'Review question' : '回看题目');
    if (!image) continue;
    const missing = () => {
      if (image.naturalWidth || !image.complete || line.querySelector('.af-unavailable')) return;
      const msg = make('af-unavailable');
      msg.textContent = english ? 'Image unavailable. Check local media.' : '图片未载入，请检查本机媒体。';
      line.prepend(msg);
    };
    image.addEventListener('error', missing, events);
    missing();
    image.draggable = false;
    const zoom = line.querySelector('.afs-zoom'), original = line.querySelector('.afs-original');
    if (!zoom) continue;
    // Only an in-memory centre and scale can follow this card's flip.
    // No media, answer, source-page disclosure or field value is copied.
    const scope = root.closest('.sides') || root.closest('#qa') || root;
    if (scope.id === 'qa' && !recall) delete scope.afCamera;
    const summary = zoom.querySelector('summary'), [fit, enlarged] = summary.querySelectorAll('span');
    const captions = [fit.textContent, enlarged.textContent];
    const tab = prompt.getAttribute('tabindex');
    const clamp = v => Math.max(0, Math.min(1, v));
    const home = {x:.5,y:.5,open:false};
    let camera = scope.afCamera || home, drag, overview, aperture, saved;
    // A plain standalone figure can supply a locator. Never draw a source
    // behind a crop, an occlusion, a marked region or an alternate page.
    if (split && media.matches('.afs-pan') && image.parentElement === media &&
        media.children.length === 1 && image.naturalHeight && image.naturalWidth) {
      const ratio = image.naturalWidth / image.naturalHeight;
      if (ratio >= .55 && ratio <= 4) {
        overview = make('af-overview');
        overview.setAttribute('aria-hidden','true');
        const canvas = document.createElement('canvas');
        canvas.width = Math.min(260,Math.round(128*ratio));
        canvas.height = Math.round(canvas.width/ratio);
        overview.style.width = (canvas.width/2)+'px';
        overview.style.height = (canvas.height/2)+'px';
        canvas.getContext('2d')?.drawImage(image,0,0,canvas.width,canvas.height);
        aperture = make('af-aperture');
        overview.append(canvas,aperture);
        zoom.before(overview);
      }
    }
    const remember = () => {
      if (!zoom.open || !prompt.clientWidth || !prompt.clientHeight) return;
      const w = prompt.scrollWidth, h = prompt.scrollHeight;
      camera = {x:clamp((prompt.scrollLeft + prompt.clientWidth/2)/w),
                y:clamp((prompt.scrollTop + prompt.clientHeight/2)/h), open:true};
      if (!original?.open) scope.afCamera = camera;
      if (aperture) Object.assign(aperture.style, {
        left:100*prompt.scrollLeft/w+'%', top:100*prompt.scrollTop/h+'%',
        width:100*prompt.clientWidth/w+'%', height:100*prompt.clientHeight/h+'%'});
    };
    sheet.afSave = () => { remember(); return scope.afCamera; };
    const locate = point => {
      prompt.scrollTo(point.x * prompt.scrollWidth - prompt.clientWidth/2,
                      point.y * prompt.scrollHeight - prompt.clientHeight/2);
      remember();
    };
    // Calculate space from the actual header and wrapped answer. Keep
    // the measurement controls in view, even when a long result wraps.
    const room = () => {
      if (!overview || !prompt.clientWidth) return;
      const y = prompt.getBoundingClientRect().top + scrollY;
      const foot = Math.max(zoom.offsetHeight, overview.offsetHeight);
      const strips = !zoom.open && line.querySelector('.af-windows');
      const reserve = strips ? Math.min(58, strips.offsetHeight + 13) : 0;
      const height = Math.max(zoom.open ? 172 : 190, Math.floor(innerHeight-y-foot-18-reserve));
      prompt.style.setProperty('--af-room', height+'px');
      prompt.classList.add('af-bounded');
    };
    const setView = point => {
      camera = point;
      zoom.open = point.open;
      prompt.tabIndex = point.open ? 0 : -1;
      fit.firstChild.data = point === home ? (overview && !english ? '放大题图' : captions[0])
                                         : (english ? 'Resume zoom' : '回到放大位置');
      enlarged.firstChild.data = english ? 'Fit figure' : '查看整图';
      if (!original?.open) scope.afCamera = point === home ? undefined : point;
      room();
      if (point.open) locate(point);
      else prompt.scrollTo(0,0);
    };
    const onPoint = (el, e) => {
      const r = el.getBoundingClientRect();
      setView({x:clamp((e.clientX-r.left)/Math.max(1,r.width)),
               y:clamp((e.clientY-r.top)/Math.max(1,r.height)), open:true});
    };
    summary.addEventListener('click', e => {
      e.preventDefault();
      remember();
      setView({...camera, open:!zoom.open});
    }, events);
    overview?.addEventListener('click', e => onPoint(overview,e), events);
    media.addEventListener('click', e => {
      if (!zoom.open && e.button === 0) onPoint(overview ? image : media,e);
    }, events);
    prompt.addEventListener('scroll', remember, events);
    prompt.addEventListener('pointerdown', e => {
      if (!zoom.open || e.button !== 0) return;
      drag = [e.clientX + prompt.scrollLeft, e.clientY + prompt.scrollTop];
      prompt.setPointerCapture(e.pointerId);
      e.preventDefault();
    }, events);
    prompt.addEventListener('pointermove', e => {
      if (drag && prompt.hasPointerCapture(e.pointerId))
        prompt.scrollTo(drag[0] - e.clientX, drag[1] - e.clientY);
    }, events);
    prompt.addEventListener('lostpointercapture', () => { drag = null; }, events);
    const arrows = {ArrowLeft:[-60,0],ArrowRight:[60,0],ArrowUp:[0,-60],ArrowDown:[0,60]};
    line.addEventListener('keydown', e => {
      if (!zoom.open || !Object.hasOwn(arrows,e.key) || e.altKey || e.metaKey || e.ctrlKey ||
          !(e.target === summary || e.target === prompt)) return;
      e.preventDefault();
      e.stopPropagation();
      prompt.scrollBy(...arrows[e.key]);
    }, events);
    original?.addEventListener('toggle', () => {
      if (original.open) {
        saved = camera;
        setView(home);
      } else if (saved) {
        setView(saved);
        saved = null;
      }
    }, events);
    const observer = new ResizeObserver(() => {
      room();
      if (zoom.open && prompt.clientWidth && image.naturalWidth) locate(camera);
    });
    observer.observe(prompt);
    observer.observe(image);
    if (overview) {
      observer.observe(sheet.querySelector('.afs-result') || ask);
      window.addEventListener('resize',room, events);
    }
    // A real reviewer replaces #qa's children on every flip and grade.
    // Release the old image, canvas and window listener at that boundary.
    if (scope.id === 'qa') {
      const removed = new MutationObserver(() => {
        if (scope.contains(sheet)) return;
        removed.disconnect();
        listeners.abort();
        observer.disconnect();
      });
      removed.observe(scope, {childList:true});
      undo.push(() => removed.disconnect());
    }
    setView(camera);
    const windows = [...line.querySelectorAll('.af-window')];
    if (windows.length) {
      // Keep a selected strip through a flip of this card only. Never
      // persist table disclosure or inherit it on an adjacent prompt.
      const choose = index => {
        windows.forEach((section,i) => section.open = i === index);
        const panel = windows[index];
        if (panel) {
          if (zoom.open) setView(home);
          scope.afCamera = {...camera, open:false, panel:index};
          // Let a real tap keep its natural scroll position. The reading
          // context is rendered above the pixels, including after a flip.
        } else {
          scope.afCamera = camera === home ? undefined : {x:camera.x,y:camera.y,open:camera.open};
        }
      };
      windows.forEach((section,i) => section.querySelector('summary').addEventListener('click', e => {
        e.preventDefault();
        choose(section.open ? -1 : i);
      }, events));
      if (!camera.open && windows[camera.panel]) choose(camera.panel);
      undo.push(() => {
        for (const section of windows) section.open = false;
        const data = line.querySelector('.af-data');
        if (data) data.open = false;
      });
    }
    undo.push(() => {
      observer.disconnect();
      overview?.remove();
      prompt.style.removeProperty('--af-room');
      prompt.classList.remove('af-bounded');
      zoom.open = false;
      if (original) original.open = false;
      if (tab === null) prompt.removeAttribute('tabindex');
      else prompt.setAttribute('tabindex',tab);
      fit.firstChild.data = captions[0];
      enlarged.firstChild.data = captions[1];
      delete sheet.afSave;
    });
  }
})"""
