"""Compose inert, per-face review HTML from Anki's native ephemeral cards."""

from __future__ import annotations

from html import escape
from html.parser import HTMLParser
import re

from .text_changes import highlight
from .ui_locale import current_language, preference_label, review_label, scope_label, ui
from ..agent.inputs import KIND, location
from ..agent.quality import IMAGE_ADVISORY
from ..agent.templates import scope_css
from .review_summary import annotations, answer_summary, question_summary

LABELS = dict(front="题面", back="答案", extra="补充", selected="选入本批", media="图片、图注或关联来源",
              png="图片", caption="图片说明", evidence="来源", reverse="反向卡", occlusions="遮挡框")
_STATUS = dict(updated="已更新", created="已写入", skipped="已跳过", failed="失败", not_attempted="未尝试",
               uncertain="待核对", pending="未写入")
_CURRENT = dict(unchanged="当前一致", edited="之后有修改", media_changed="图片缺失或已变化",
                removed="之后已删除或撤销", replaced="原笔记已不存在", cards_changed="卡片或类型有变化",
                moved="已移动牌组", tracking_removed="已移除追踪标签", unverified="当前内容未核实")
DIRECTIONS = dict(forward="正向", reverse="反向", cloze="挖空 c", occlusion="遮挡 ")
_NAMES = dict(source="来源", clarity="题面", goal="目标", facts="文字线索")
_STATES = dict(review="请复核", missing="缺依据", no_signal="未触发提示", unchecked="未检查")


def field_label(key):
    return review_label(LABELS[key])


def text_value(key, value, *, technical=False):
    if not value and value is not False:
        return ui("（无）", "(none)")
    if key == "evidence":
        return "\n".join(
            f'{preference_label("evidence", e.get("kind","quote"), KIND.get(e.get("kind"), "摘录"))} · '
            f'{location(e) if technical else e["locator"]}'
            + (ui(" · 版本 ", " · Version ") + e["version"][:12] if technical and e.get("version") and e["kind"] != "image" else "")
            + (ui(" · 练习区", " · Practice crop") if e.get("practice_crop") else "")
            + (ui(" · 图中区域 ", " · Area ") + text_value("occlusions", [e["roi"]]) if technical and e.get("roi") else "")
            + (f'\n{e["quote"]}' if e.get("quote") else "")
            + (f'\n{e["url"]}' if e.get("url") else "")
            for e in value)
    if key == "occlusions":
        return "\n".join(ui(f'第 {i} 框   左上 {v["x"]}, {v["y"]}   宽高 {v["w"]} × {v["h"]}',
                            f'Box {i}   Top left {v["x"]}, {v["y"]}   Size {v["w"]} × {v["h"]}')
                         for i, v in enumerate(value, 1))
    if key == "png":
        return ui("有图", "Image attached")
    if key == "media":
        lines = ([value.get("caption") or ui("（无图注）", "(no caption)")] if value.get("png")
                 else [ui("已移除图片和图注", "Image and caption removed")])
        for related in ("occlusions", "evidence"):
            if value.get(related):
                lines.append(text_value(related, value[related], technical=technical))
        return "\n".join(lines)
    if isinstance(value, bool):
        return ui("是", "Yes") if value else ui("否", "No")
    return str(value)


def skip_reason(item):
    """One classification for preview, receipt totals and individual rows."""
    decision = (item.get("match") or {}).get("decision")
    if not item.get("selected") and decision in ("covered", "pending"):
        return "已覆盖" if decision == "covered" else "待确认"
    if item.get("duplicate"):
        return "重复跳过"
    if not item.get("selected") and item.get("pending_selection"):
        return "待确认"
    return "已排除" if not item.get("selected") else ""


def receipt_status(item):
    # Older clients include unattempted rows in "failed" for compatibility.
    return "not_attempted" if item.get("not_attempted") else item.get("status", "pending")


def item_title(item, draft):
    if not draft:
        status = review_label(_STATUS.get(receipt_status(item), "待核对"))
        if item.get("current"):
            observation = item["current"]
            states = observation.get("changes") or [observation["state"]]
            return status + " · " + ui("、", ", ").join(review_label(_CURRENT[k]) for k in states)
        reason = skip_reason(item) if item.get("status") == "skipped" else ""
        return status + (ui(" · 重复", " · Duplicate") if reason == "重复跳过" else " · " + scope_label(reason) if reason else "")
    reason = skip_reason(item)
    if reason:
        return {"已覆盖": ui("已覆盖，跳过", "Covered · Skip"), "待确认": ui("待确认，暂不写入", "Pending · Skip"),
                "重复跳过": ui("重复，将跳过", "Duplicate · Skip")}.get(reason, scope_label(reason))
    if item.get("conflict"):
        return ui("有冲突，待确认", "Conflict · Check first")
    if item.get("edit_target"):
        if structure_change(item):
            return ui("结构变更，暂停更新", "Structure changed · On hold")
        return ui("将原位更新", "Update in place")
    return ui("将写入", "Add note")


class PassiveHTML(HTMLParser):
    """A final guard for native output, including filters and other add-ons."""
    allowed = {"div", "span", "small", "p", "b", "strong", "i", "em", "u", "br", "hr",
               "img", "details", "summary", "table", "caption", "thead", "tbody", "tr", "th", "td"}
    _copy = ""

    @classmethod
    def checked(cls, markup, png=None):
        """Bind exact local cutouts, never pass a path through to the WebView."""
        parser = cls()
        if png and '<img src="ankiforge-' in markup:
            from base64 import b64decode
            from ..agent.collection import _png_name
            parser._copy = '<img src="' + _png_name(b64decode(png, validate=True)) + '" alt="" style="'
        parser.feed(markup)
        parser.close()
        if parser._copy:
            markup = markup.replace(parser._copy, '<img data-af-copy="" alt="" style="')
        return markup

    def handle_starttag(self, tag, attrs):
        if tag not in self.allowed or len(dict(attrs)) != len(attrs):
            raise ValueError
        for key, value in attrs:
            if value is None:
                raise ValueError
            if key == "name":
                from ..agent.figure_windows import window_name
                if window_name(tag, attrs):
                    continue
            if key in {"class", "id"} and re.fullmatch(r"[a-zA-Z0-9_ -]+", value):
                continue
            if tag == "span" and key in {"data-ordinal", "data-cloze"}:
                continue
            if key == "style" and not re.search(r"url|@|\\|[<>]|/\*|expression|import", value, re.I):
                continue
            if tag == "img" and key == "alt" and value in ("", "题图。如果未显示，请先下载媒体再作答。"):
                continue
            if tag == "th" and key == "scope" and value in {"row", "col"}:
                continue
            if tag == "img" and key == "src" and self._copy and self.get_starttag_text().startswith(self._copy):
                continue
            if tag == "img" and key == "src" and re.fullmatch(
                    r"data:image/png;base64,[A-Za-z0-9+/]+=*", value):
                continue
            raise ValueError
        if tag == "img" and "src" not in dict(attrs):
            raise ValueError

    def handle_endtag(self, tag):
        if tag not in self.allowed:
            raise ValueError

    def handle_comment(self, data):
        raise ValueError


def _side(face, key, label, number, classes, png):
    markup = face[key]
    ident = f'af-{number}-{face["ord"]}-{key}'
    style = ""
    layout = ""
    if markup.startswith("<style>"):
        from ..agent.card_faces import for_stylesheet

        css, closed, markup = markup[7:].partition("</style>")
        if not closed:
            raise ValueError
        built_in = for_stylesheet(css)
        if built_in is not None and built_in.preview:
            layout = f' data-layout="{built_in.preview}"'
        elif face.get("direction") == "forward" and markup.strip().startswith('<div class="af-front">'):
            layout = ' data-layout="plain"'
        # Anki's reviewer.css uses body.nightMode, more specific than .card.
        # Preserve that ordering *inside* this face. A user's .card.nightMode
        # is still more specific and keeps its own colours.
        night = f"#{ident} div.nightMode {{background-color:var(--canvas);color:var(--fg)}}"
        style = "<style>" + night + scope_css(css, "#" + ident) + "</style>"
    if not markup.strip():
        raise ValueError
    markup = PassiveHTML.checked(markup, png)
    if png:
        # Transfer the same PNG only once per note. Replace only the exact
        # generated src after validation. Native markup cannot supply this
        # marker. Distinct images (including rendered masks) stay intact.
        markup = markup.replace(f'<img src="data:image/png;base64,{png}"', '<img data-af-copy=""')
    return (f'<div class="side"><b>{label}</b>{style}<div id="{ident}">'
            f'<div class="face {escape(classes)}"{layout}>{markup}</div></div></div>')


def _field_pair(change, item=None):
    key = change["field"]
    pair = []
    for side, prefix in (("before", ui("原", "Before")), ("after", ui("改为", "After"))):
        text = escape(text_value(key, change[side], technical=True))
        if key == "evidence" and change[side]:
            other = change["after" if side == "before" else "before"] or []
            refs = change[side]
            changed = [r for i, r in enumerate(refs) if i >= len(other) or r != other[i]]
            primary = text_value(key, changed or refs)
            if primary == text_value(key, other):
                primary = ui("版本或位置有变化", "Revision or location changed")
            text = escape(primary) + (f'<details class="raw"><summary>{ui("定位详情", "Location")}</summary>'
                                      f'<pre>{text}</pre></details>')
        if key == "png" and change[side] and item:
            png = item["edit_target"].get("old_image") if side == "before" else item.get("png")
            if png:
                text = f'<img alt="{prefix}{ui("图", " image")}" src="data:image/png;base64,{escape(png)}">'
        elif key == "png" and change[side]:
            text = f'<img alt="{prefix}{ui("图", " image")}" src="data:image/png;base64,{escape(change[side])}">'
        elif key in {"front", "back", "extra"} and isinstance(change[side], str) and change[side]:
            data = change[side]
            other = change["after" if side == "before" else "before"]
            pretty = highlight(data, other if isinstance(other, str) else "")
            if r"\(" in data or r"\[" in data:
                text = f'<span class="math-delta tex2jax_process">{pretty}</span>'
            else:
                text = pretty
        pair.append(f'<div class="{side}"><small>{prefix}</small> {text}</div>')
    return f'<div class="field"><b>{field_label(key)}</b>{"".join(pair)}</div>'


def _revision(changes):
    title = ui("与上版对照 · ", "Since last draft · ") + ui("、", ", ").join(field_label(c["field"]) for c in changes["changes"])
    before, after = changes["before"], changes["after"]
    if before != after and before is not None and after is not None:
        title += f' · {int(before)} → {int(after)}' + ui(" 张卡", " cards")
    fields = "".join(_field_pair(c) for c in changes["changes"])
    return f'<details open class="changes tex2jax_ignore"><summary>{title}</summary>{fields}</details>'


def structure_change(item):
    before = (item.get("edit_target") or {}).get("ords")
    directions = item.get("directions") or item.get("faces")
    if not before or not directions:
        return ""
    old, new = set(before), {f["ord"] for f in directions}
    if old == new:
        return ""
    cloze = directions[0]["direction"] == "cloze"
    changes = []
    for verb, ordinals in ((ui("移除", "Remove"), old - new), (ui("新增", "Add"), new - old)):
        if ordinals:
            labels = [f"c{n + 1}" if cloze else review_label("反向卡" if n else "正向卡") for n in sorted(ordinals)]
            changes.append(verb + " " + ui("、", ", ").join(labels))
    if current_language() == "en":
        return (f"Structure change · {len(old)} → {len(new)} cards · " + ", ".join(changes)
                + ". New cards have no review history. An in-place update is blocked. Restore the cloze "
                  "numbers or reverse setting, or exclude this note and change it in Anki.")
    return (f"结构变更方案　{len(old)} → {len(new)} 张卡　" + "，".join(changes)
            + "。新卡没有原卡的复习历史。此方案不会原位写入，请还原挖空编号或反向开关，"
              "或排除此条，另在 Anki 中调整结构。")


def _differences(item):
    fields = ui("、", ", ").join(field_label(change["field"]) for change in item["diff"]) or ui("无字段变化", "No field changes")
    header = ui("与原笔记对照 · ", "Compared with original · ") + fields
    impact = structure_change(item)
    output = [f'<details open class="changes tex2jax_ignore"><summary>{header}</summary>']
    if impact:
        output.append(f'<b>{impact}</b>')
    output.extend(_field_pair(change, item) for change in item["diff"])
    return "".join(output) + "</details>"


def assessment_text(item):
    results = []
    for key, value in item.get("assessment", {}).items():
        if value.get("hints") == [IMAGE_ADVISORY]:
            results.append(ui("本地规则不读图，请对照原图判断。", "Local checks do not inspect images. Verify against the original."))
            continue
        checks = "、".join(value["checks"])
        results.append(f'{review_label(_NAMES[key])} · {review_label(_STATES[value["status"]])}'
                       + ("（" + checks + "）" if checks else ""))
    return [ui("本地规则范围（仅供参考）", "Local checks"), *results] if results else []


def preview(item, number, draft, classes_for, faces, *, delta=None):
    title = item_title(item, draft)
    parts = dict.fromkeys(str(item[k]) for k in ("section_title", "point_title", "practice") if item.get(k))
    section = " / ".join(map(escape, parts))
    if len(section) > 84:
        section = f'<details class="topic tex2jax_ignore"><summary>{ui("章节与练习目标", "Section and goal")}</summary>{section}</details>'
    elif section:
        section = f'<div class="topic tex2jax_ignore">{section}</div>'
    action = ui("预计", "Expected") if draft and item["selected"] and not item.get("duplicate") else ui("预览", "Preview")
    if item.get("edit_target") and not structure_change(item):
        if draft and item["selected"] and not item.get("conflict"):
            action = ui("原位保留", "Keep")
        elif not draft and item.get("status") == "updated":
            action = ui("已保留", "Kept")
    compact = ' class="compact"' if draft and len(faces) == 1 else ""
    index = ui(f"第 {number} 条　", f"Note {number} · ")
    unit = ui("张卡", "card" if len(faces) == 1 else "cards")
    body = [f'<article id="note-{number}"><header{compact}>{index}{title}'
            f'<span>{action} {len(faces)} {unit}</span></header>',
            '<section class="digest">', _revision(delta) if delta and not item.get("edit_target") else "",
            _differences(item) if item.get("edit_target") else "", section, question_summary(item, faces)]
    body.append(answer_summary(item, faces))
    if item.get("variation_explanation"):
        body.append(f'<details class="variation-note tex2jax_ignore"><summary>{ui("这次换了什么", "What changed")}</summary>'
                    + escape(item["variation_explanation"]) + '</details>')
    if item.get("extra"):
        body.append(f'<details class="supplement"><summary>{ui("补充说明", "Extra")}</summary>'
                    f'<div class="extra-text">{escape(item["extra"])}</div></details>')
    body.append(annotations(item, show_changes=not delta and not item.get("edit_target")))
    body.append('</section><section class="native">')
    for face in faces:
        direction = face["direction"]
        label = review_label(DIRECTIONS[direction])
        if direction in ("cloze", "occlusion"):
            label += str(face["ord"] + 1)
        if direction != "forward" or len(faces) > 1:
            body.append(f'<div class="direction">{label}</div>')
        classes = classes_for(face["ord"])
        body.append(f'<div class="sides" data-direction="{direction}">')
        body.append(_side(face, "question", ui("正面", "Front"), number, classes, item.get("png")))
        body.append(_side(face, "answer", ui("背面", "Back"), number, classes, item.get("png")))
        body.append("</div>")
    body.append("</section></article>")
    return "".join(body)
