"""Read a wide, standalone PNG in overlapping strips at one uniform scale.

No OCR, fitted points, redraw or approximate numeric coordinates. All cuts
reference pixels in the existing file. Only exact fixtures have numeric data.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from html import escape
import re
import struct


@dataclass(frozen=True)
class Plot:
    # Crop coordinates are in original bitmap pixels, end exclusive.
    axis: tuple[int, int]
    vertical: tuple[int, int]
    sections: tuple[tuple[int, int], ...]
    step: int
    start: int
    count: int
    keys: tuple[str, str]
    basis: str
    legend: str
    error: str
    rows: tuple[tuple, ...]
    provenance: str
    dispersion: str = "SD"


# The labels below come from the creators of these synthetic exercises.
# graph1.csv is the supplied event-potential.csv, including its SD columns.
_EVENT = Plot(
    (108, 214), (206, 1136), ((214, 879), (746, 1414), (1282, 1950)),
    100, -100, 3, ("A", "B"), "事件起点", "● A 实线　□ B 虚线", "均值 ± 1 SD",
    ((-1, .5, 1, .6), (0, .6, 2, .7), (2, .7, 4, .6), (6, 1.2, 2, .8),
     (2, .8, 5, 1), (-2, 1, 4, .7), (0, .7, 2, .5)), "随图 CSV")
_PULSE = Plot(
    (24, 154), (201, 1227), ((154, 857), (719, 1445), (1307, 2034)),
    60, 0, 4, ("C1", "C1′"), "事件起点", "● C1 实线　◇ C1′ 虚线", "",
    tuple(zip((0, 3, 1, -1, 2, 4, 6, 5, 3, 1), (1, 0, -2, -3, -1, 2, 3, 1, -1, 0))),
    "合成记录")
_FRONTAL = Plot(
    (0, 154), (175, 1007), ((154, 746), (598, 1210), (1062, 1674)),
    80, 0, 3, ("A", "B"), "刺激起点", "● A 实线　□ B 虚线", "均值 ± 1 SE",
    tuple(zip((0, -1, 5, 3, -2, -1, 1), (1, 3, 1, -1, 4, 2, -2))),
    "合成均值")
_PZ = Plot(
    (0, 154), (175, 1007), ((154, 746), (598, 1210), (1062, 1674)),
    75, 0, 3, ("R", "L"), "刺激起点", "○ R 虚线　▲ L 实线", "均值的 90% 置信区间",
    tuple(zip((1, 2, 4, -3, 3, -1, -2), (-1, -3, 2, 2, -2, 4, 1))),
    "合成均值")
_FCZ = Plot(
    (0, 154), (175, 1007), ((154, 746), (598, 1210), (1062, 1674)),
    60, -60, 3, ("T", "N"), "提示出现", "◇ T 虚线　■ N 实线", "均值 ± 2 SE",
    tuple(zip((1, 0, 2, 2, -3, 3, 4), (.25, .35, .3, .45, .35, .25, .5),
              (-1, 2, -3, 4, -1, -2, 1), (.4, .3, .4, .3, .5, .25, .4))),
    "合成均值和标准误", "SE")

# The original portable image and the lossless PNGs emitted by the desktop
# codecs are independently pinned. Anything else is just an image.
_PLOTS = {
    "4b125f2bd85703e22bb4ea78a883bdc2f3e62f87dacab243b78aeabeac87bf12": _EVENT,
    "b393b9b70efc6338dc0469ed5bbc06fb58be6bd93a18badafbadcf88f1754bf8": _EVENT,
    "e081444d217e34f640cef58d65b919183809b78fdce9c7b0f9f0b85d40a3b226": _FRONTAL,
    "12f1aad480feb8637a91b63e1932501b866d3f6646b9c18d136faeb3204afc5b": _PULSE,
    "67044807481c30f2d25dbec724b1a8c764e327f636d753890e0ecd045424452e": _PZ,
    "e862f45efd50a06b4b4132043c080fc8bc2f2575bc66cdd7038bab036d29e2e0": _FCZ,
}


def _num(value):
    return str(value).replace("-", "−")


def _table(plot):
    # Preserve values and units. Never supply a difference, rank or absolute value.
    a, b = plot.keys
    heads = ((f"{a} 均值", f"{a} {plot.dispersion}", f"{b} 均值", f"{b} {plot.dispersion}")
             if len(plot.rows[0]) == 4 else (a, b))
    header = "".join(f'<th scope="col">{col}</th>' for col in ("ms", *heads))
    rows = []
    for index, row in enumerate(plot.rows):
        time = _num(plot.start + index * plot.step)
        cells = "".join(f"<td>{_num(value)}</td>" for value in row)
        rows.append(f'<tr><th scope="row">{time}</th>{cells}</tr>')
    return ('<details class="af-data"><summary>原始值表</summary><div class="af-grid">'
            f'<table><caption>{plot.provenance}　·　{plot.basis}为 0 ms，电位 μV</caption>'
            f'<thead><tr>{header}</tr></thead><tbody>{"".join(rows)}</tbody></table></div></details>')


def _pane(src, width, height, axis, body, vertical):
    """A fixed left strip and an unscaled crop in the same parent frame."""
    top, bottom = vertical
    size = axis[1] - axis[0] + body[1] - body[0]
    # The original left axis is neither stretched nor aligned by eye.
    # Both pieces are positioned relative to the very same image dimensions.
    def piece(bounds):
        x, end = bounds
        scale = end - x
        return (f'<div style="width:{100*scale/size:.6f}%">'
                f'<img src="{src}" alt="" style="width:{100*width/scale:.6f}%;'
                f'left:{-100*x/scale:.6f}%;top:{-100*top/(bottom-top):.6f}%"></div>')
    return (f'<div class="af-pane" style="aspect-ratio:{size}/{bottom-top}">'
            f'{piece(axis)}{piece(body)}</div>')


def reading(plot, prompt):
    """Return the operation only. Never inspect an answer, CSV row or an unknown bitmap."""
    if not plot or not prompt or len(prompt) > 950:
        return ""
    # Accept one explicit labelled instant, exactly on the trusted time axis.
    # Ranges, multiple instructions, unsupported units and negations need the
    # actual prompt, not a guessed label. In particular 0.4 s is not 4 ms.
    if re.search(r"(?i)\d\s*(?:秒|s(?![a-z])|[μµu]s|[~～至到、,，/]\s*[-+−]?\d)|"
                 r"(?<![a-zμµ])(?:mV|nV|V)(?![a-z])|[−–—-] +\d|前\s*[+−-]?\d|(?:ms|毫秒)\s*(?:之?前|以前)|"
                 r"\d\s*[–—−-]\s*\d|不要|而非|不求|不是|并非|不取|改为|绝非|不得|无需|不用|忽略|而不|"
                 r"\b(?:instead|not|without|except|before|after|ignore)\b", prompt):
        return ""
    times = re.findall(r"(?<![.0-9a-zA-Z−+–—-])([+−-]?\d{1,5})\s*(?:ms(?![a-zA-Z])|毫秒)", prompt)
    if len(times) != 1:
        return ""
    time = int(times[0].replace("−", "-"))
    if time not in range(plot.start, plot.start + plot.step * len(plot.rows), plot.step):
        return ""
    lhs, rhs = map(re.escape, plot.keys)
    pair = rf"(?:{lhs}|{rhs})"
    token = rf"(?<![A-Za-z0-9′])({pair})\s*(?:−|-|减去|减)\s*({pair})(?![A-Za-z0-9′])"
    matches = list(re.finditer(token, prompt))
    if len(matches) != 1:
        return ""
    match = matches[0]
    x, y = match.groups()
    if x == y:
        return ""
    # Reject compound expressions such as -(A-B), A-B+C or |A|-|B|.
    left, right = prompt[:match.start()].rstrip(), prompt[match.end():].lstrip()
    bars = left.endswith("|") and right.startswith("|")
    if ("|" in prompt and (not bars or prompt.count("|") != 2)
            or re.search(r"[+−*/÷×-]\s*[(（|]*$|\d\s*[(（]$", left)
            or re.match(r"[)）|]*\s*[+−*/÷×^²³-]", right)):
        return ""
    absolute = bars or bool(re.search(r"绝对(?:值|差)|\babsolute\b|\babs\s*\(", prompt, re.I))
    if absolute and re.search(r"有符号|带符号|保留正负|保留符号|(?i:\bsigned\b)", prompt):
        return ""
    difference = f"{x} − {y}"
    if absolute:
        difference = "|" + difference + "|"
    return f"{_num(time)} ms · {difference}（μV）"


def _context(plot, prompt):
    if prompt is None:
        return ""
    phrase = reading(plot, prompt)
    if phrase:
        return '<div class="af-reading">' + phrase + '</div>'
    # Never make unknown pictures inherit another chart's labels. Copy
    # only escaped public question text, without embedding another image.
    return ('<details class="af-remind"><summary>回看题干</summary>' +
            escape(prompt).replace("\n", "<br>") + '</details>')


def window_name(tag, attrs):
    """Allow precisely the generated disclosure group on an offline card."""
    return (tag == "details" and len(attrs) == 2 and dict(attrs).get("class") == "af-window"
            and re.fullmatch(r"af-range-[0-9a-f]{16}", dict(attrs).get("name") or ""))


def guide(png, src, *, prompt=None):
    """Generate local-only HTML from a previously validated standalone PNG."""
    width, height = struct.unpack(">II", png[16:24])
    plot = _PLOTS.get(hashlib.sha256(png).hexdigest())
    if plot:
        axis, vertical, sections = plot.axis, plot.vertical, plot.sections
        label = "按时段读图"
    else:
        if width < 600 or width < 1.18 * height or width > 4 * height:
            return ""
        # An arbitrary bitmap might not even be a chart. Repeat its left
        # edge, never infer an axis, legend, numeric tick, unit or value.
        axis, vertical = (0, width//5), (0, height)
        sections = tuple((width*a//100, width*b//100) for a, b in ((20, 54), (43, 77), (66, 100)))
        label = "分段看图"
    context = _context(plot, prompt)
    group = ""
    if prompt is not None:
        # Native exclusive details require neither a script nor a WebView
        # message. Older browsers simply allow multiple sections at once.
        key = hashlib.sha256((src + "\n" + prompt).encode("utf8")).hexdigest()[:16]
        group = f' name="af-range-{key}"'
    windows = []
    for i, body in enumerate(sections):
        if plot:
            start = plot.start + plot.step * i * (plot.count - 1)
            stop = start + plot.step * (plot.count - 1)
            title = f'{_num(start)}至{_num(stop)}<b class="af-ms"> ms</b>'
            note = plot.legend if 'class="af-reading"' in context else f'{plot.legend}　·　μV'
            foot = f"{plot.basis}为 0 ms" + ("　·　" + plot.error if plot.error else "")
        else:
            title = ("左段", "中段", "右段")[i]
            note = "左侧保留原图左缘"
            foot = ""
        pieces = _pane(src, width, height, axis, body, vertical)
        windows.append(f'<details class="af-window"{group}><summary>{title}</summary>{context}'
                       f'<div class="af-key">{note}</div>{pieces}'
                       + (f'<div class="af-unit">{foot}</div>' if foot else "") + '</details>')
    return ('<div class="af-guide' + ('' if plot else ' af-bitmap') + '">'
            f'<div class="af-times">{label}' + ("　·　ms" if plot else "") + '</div>'
            f'<div class="af-windows">{"".join(windows)}</div>'
            + (_table(plot) if plot else "") + '</div>')
