"""Read-only annotations outside the native card faces. Never part of note fields."""
from __future__ import annotations

from html import escape
import re

from .ui_locale import preference_label, review_label, ui

from ..agent.collection import citation_title
from ..agent.inputs import KIND, ORIGIN
from ..agent.occlusion import validate
from ..agent.quality import IMAGE_ADVISORY
from ..agent.templates import _CLOZE
from ..anki_writer.field_content import render_plain_text_anki_html

_METHOD = dict(same_session="同一会话", separate_context="另一上下文")
_DECISION = dict(keep="建议保留", revise="建议修改", uncertain="不确定", optional="可选调整")
_CATEGORY = dict(fact="事实或计算", condition="条件遗漏", unsupported="依据不足",
                 citation="引用缺失", off_topic="答非所问", goal="目标偏离",
                 burden="记忆负担", optional="可选润色", uncertain="无法判断",
                 duplicate="内容重复", consistency="前后不一致")


def specific_hints(item):
    return list(dict.fromkeys(hint for hint in item.get("warnings", ()) if hint != IMAGE_ADVISORY))


def _current(item):
    review = item.get("review") or {}
    return (review.get("record") or {}) if review.get("state") == "recorded" else {}


def needs_attention(item):
    review = item.get("review") or {}
    check = {} if _current(item) else item.get("check") or {}
    return bool(review.get("reasons") or review.get("state") == "stale"
                or check.get("decision") in ("revise", "uncertain") or check.get("uncovered")
                or _current(item).get("uncovered")
                or _current(item).get("decision") in ("revise", "uncertain") or specific_hints(item))


def question(item, faces):
    text = item.get("front", "")
    if faces and faces[0]["direction"] == "cloze":
        text = _CLOZE.sub(lambda m: "[" + (m[2].partition("::")[2] or "…") + "]", text)
    return text


def question_summary(item, faces):
    text = render_plain_text_anki_html(question(item, faces))
    thumb = (f'<button type="button" class="thumbnail" aria-label="{review_label("查看原图与依据")}"></button>'
             if item.get("png") else "")
    return f'<div class="question-row"><div class="question-text">{text}</div>{thumb}</div>'


def _answers(item, faces):
    # Anki has already validated ordinals. Never use the supplementary back
    # field as the answer to a deletion or reveal a hint as its answer.
    for face in faces:
        direction = face["direction"]
        if direction == "cloze":
            number = face["ord"] + 1
            answers = [m[2].partition("::")[0] for m in _CLOZE.finditer(item["front"])
                       if int(m[1]) == number]
            yield review_label("挖空 c") + str(number), ui("、", ", ").join(answers)
        elif direction == "reverse":
            yield ui("反向答案", "Reverse"), item["front"]
        elif direction == "occlusion":
            yield ui("遮挡说明", "Mask notes"), item.get("back")
            return
        else:
            yield ui("正向答案", "Forward") if len(faces) > 1 else ui("答案", "Answer"), item.get("back")


def answer_summary(item, faces):
    answers = [(key, answer) for key, answer in _answers(item, faces) if answer]
    if not answers:
        return ""
    body = "".join(f'<div class="answer-row"><b>{key}</b>'
                   f'<div class="answer-text">{render_plain_text_anki_html(value)}</div></div>'
                   for key, value in answers)
    # Count each short line once. A conclusion with three brief calculation
    # lines should not be hidden just because it uses explicit line breaks.
    lines = sum(max(1, (len(line) + 54) // 55) for _, value in answers for line in value.split("\n"))
    if len(answers) > 3 or lines > 4:
        key, first = answers[0]
        lead = escape(first.strip().split("\n")[0][:96])
        return (f'<details class="answer-list"><summary>{ui("展开完整答案", "Full answer")}'
                f'<span class="lead tex2jax_ignore">{key}　{lead}…</span></summary>{body}</details>')
    return body


def _paragraph(label, value):
    return f'<p><b>{review_label(label)}</b>　{escape(value)}</p>' if value else ""


def _agent(item):
    review = item.get("review") or {}
    record = _current(item)
    if not record:
        return f'<span class="no-record">{ui("旧复核已失效", "Review expired")}</span>' if review.get("invalidated") else ""
    decision = review_label(_DECISION[record["decision"]])
    method = review_label(_METHOD[record["method"]])
    category = review_label(_CATEGORY.get(record["category"]))
    title = f'Agent · {decision}' + (f' · {category}' if category and category != decision else '')
    if record.get("uncovered") and record["decision"] != "uncertain":
        title += ui(" · 部分内容未核实", " · Partially verified")
    stamp = record["time"].replace("T", " ").replace("+00:00", " UTC")
    coverage = review_label({"full": "全文", "excerpt": "摘录", "none": "无原文"}.get(record.get("text_access")))
    if coverage and item.get("png"):
        coverage += " · " + (ui("看过随卡图", "Image seen") if record.get("image_seen") else ui("未看随卡图", "Image unseen"))
    result = [f'<details class="agent-record"><summary>{title}</summary>',
              f'<p>{method} · {escape(stamp)}</p>', _paragraph("Agent 声明的范围", coverage)]
    for key, label in (("independent_answer", "先行作答"), ("evidence", "依据位置"),
                       ("reason", "理由"), ("suggestion", "最小修改"), ("uncovered", "未覆盖")):
        result.append(_paragraph(label, record.get(key)))
    return "".join(result) + "</details>"


def _light(check):
    if not check:
        return ""
    decision = review_label(_DECISION.get(check.get("decision"), "请核对"))
    category = review_label(_CATEGORY.get(check.get("category")))
    title = f'{ui("轻量复核", "Quick review")} · {decision}' + (f' · {category}' if category else '')
    access = {"full": "相关原文", "excerpt": "仅摘录，未读全文", "none": "未查文字"}.get(check.get("text_access"), "未声明")
    seen = ui("已看原图", "Image seen") if check.get("image_seen") else ui("未用原图", "Image unused")
    scope = ui("同会话自查 · ", "Same-chat check · ") + review_label(access) + " · " + seen
    reason = _paragraph("实际声明范围", scope) + _paragraph("理由", check.get("reason")) + _paragraph("未覆盖", check.get("uncovered"))
    if check.get("decision") in ("uncertain", "revise") or check.get("uncovered"):
        return f'<div class="attention"><b>{title}</b>{reason}</div>'
    return f'<details class="agent-record"><summary>{title}</summary>{reason}</details>'


def _region(roi, index):
    rect, = validate([roi])
    style = ";".join(f"{name}:{rect[key]/10:g}%" for key, name in zip("xywh", ("left", "top", "width", "height")))
    return f'<i class="region" aria-hidden="true" style="{style}"><b>{index}</b></i>'


def _picture(png, regions):
    if not re.fullmatch(r"[A-Za-z0-9+/]+=*", png):
        raise ValueError
    controls = [f'<button type="button" class="zoom" aria-pressed="false">{ui("放大原图", "Zoom")}</button>']
    if len(regions) > 1:
        controls.extend(f'<button type="button" data-region="{n}">{ui("定位", "Locate")} {n}</button>' for n in regions)
    return (f'<div class="image-tools">{"".join(controls)}</div>'
            f'<div class="image-view" tabindex="0" role="region" aria-label="{ui("原图，放大后可用方向键移动", "Zoom and pan with arrow keys")}">'
            f'<div class="image-canvas"><img alt="{ui("随卡原图", "Source image")}" src="data:image/png;base64,{png}">'
            f'{"".join(regions.values())}</div></div>')


def _evidence(item):
    refs = item.get("evidence") or []
    if not refs and item.get("quote"):
        refs = [dict(kind="quote", quote=item["quote"], locator=item["locator"])]
    if not refs and not item.get("png"):
        return f'<span class="no-record">{ui("无依据", "No source")}</span>'
    title = (f"{review_label(citation_title(item))} · {len(refs)}" + ui(" 段", "") if refs
             else ui("随卡原图", "Source image"))
    if refs and item.get("png"):
        title += ui("与原图", " + image")
    rows, details, regions = [], [], {}
    for n, ref in enumerate(refs, 1):
        label = f'{n}　{preference_label("evidence", ref["kind"], KIND[ref["kind"]])} · {escape(ref["locator"])}'
        provenance = [preference_label("origin", ref.get("origin"), ORIGIN.get(ref.get("origin"), ui("此前摘录", "Earlier excerpt")))]
        if ref["kind"] == "image" and ref.get("roi"):
            regions[n] = _region(ref["roi"], n)
        if ref.get("line") and ref.get("origin") != "excerpt":
            label += ui(f' · 第 {int(ref["line"])} 行', f' · Line {int(ref["line"])}')
            provenance.append(ui("字符 ", "Character ") + str(int(ref["offset"]) + 1))
        if ref.get("multiple"):
            label += ui("（多处匹配，显示首次）", " (first of several)") if ref.get("first") else ui("（多处匹配）", " (several matches)")
        quote = ('<span class="af-quote"><br>' + escape(ref["quote"]) + '</span>') if ref.get("quote") else ""
        if quote and (not item.get("sections") or ref.get("origin") != "project"):
            label += ui(" · 仅存摘录", " · Excerpt only")
        url = "<br>" + escape(ref["url"]) if ref.get("url") else ""
        rows.append(f'<p><b>{label}</b>' + quote + url + "</p>")
        if ref.get("version"):
            provenance.append(ui("版本 ", "Revision ") + ref["version"])
        details.append(_paragraph(str(n), " · ".join(provenance)))
    if item.get("png"):
        rows.append(_picture(item["png"], regions))
    if details:
        rows.append(f'<details class="provenance"><summary>{ui("定位详情", "Location")}</summary>'
                    + "".join(details) + "</details>")
    return f'<details class="proof"><summary>{title}</summary>{"".join(rows)}</details>'


def annotations(item, *, show_changes=True):
    review = item.get("review") or {}
    record = _current(item)
    parts = ['<section class="annotations tex2jax_ignore">']
    parts.append(_light(item.get("check")))
    if show_changes and review.get("changes"):
        parts.append(_paragraph("改动", "、".join(review["changes"])))
    reasons = review.get("reasons") or []
    if reasons:
        parts.append('<div class="attention">' + _paragraph("请重新核对", reasons[0]))
        if len(reasons) > 1:
            label = ui(f"另有 {len(reasons)-1} 处改动需核对", f"More changes · {len(reasons)-1}")
            parts.append(f'<details><summary>{label}</summary>')
            parts.extend(f'<p>{escape(reason)}</p>' for reason in reasons[1:])
            parts.append('</details>')
        parts.append('</div>')
    if record.get("decision") in ("uncertain", "revise"):
        uncertain = record["decision"] == "uncertain" and record.get("uncovered")
        message = _paragraph("未能核实", uncertain) if uncertain else _paragraph("Agent 提醒", record.get("reason"))
        parts.append('<div class="attention">' + message
                     + _paragraph("建议", record.get("suggestion")) + '</div>')
    hints = specific_hints(item)
    if hints:
        first = _paragraph("本地提示", hints[0])
        if len(hints) > 1:
            label = ui(f"另有 {len(hints) - 1} 条提示", f"More checks · {len(hints)-1}")
            first += f'<details><summary>{label}</summary>'
            first += "".join(f'<p>{escape(h)}</p>' for h in hints[1:]) + '</details>'
        parts.append('<div class="hint">' + first + '</div>')
    parts.append(f'<div class="references">{_evidence(item)}{_agent(item)}</div>')
    return "".join(parts) + "</section>"
