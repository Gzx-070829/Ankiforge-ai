"""Small passive template grammar. Anki owns requirement metadata and rendering."""

from __future__ import annotations

from dataclasses import dataclass
import re

from ..anki_writer.field_content import plain_text_from_anki_html
from . import card_faces


class TemplateError(ValueError):
    """Safe to display. Never include the template or field contents."""


@dataclass(frozen=True)
class Plan:
    kind: str
    roles: tuple[str, ...]
    warnings: tuple[str, ...] = ()
    requirements: tuple[tuple[int, str, tuple[int, ...]], ...] = ()
    study: bool = False
    layered: bool = False
    portable: bool = False
    contextual: bool = False
    pocket8: bool = False


# Only complete rules in this vocabulary qualify. No escapes, resources, CSS
# variables, at-rules, pseudo-elements or embedded HTML in style declarations.
_LENGTH = r"(?:0|(?:[0-9]{1,3}|[0-9]{0,3}\.[0-9]{1,3})(?:px|pt|em|rem|%))"
_COLOR = r"(?:#[0-9a-f]{3,4}|#[0-9a-f]{6}(?:[0-9a-f]{2})?|[a-z]+|(?:rgba?|hsla?)\([0-9., %/]+\))"
_FONT = r"""(?:[a-z0-9_\u3400-\u9fff-][a-z0-9_\u3400-\u9fff -]*|"[a-z0-9_\u3400-\u9fff -]+"|'[a-z0-9_\u3400-\u9fff -]+')"""
_STYLE = {
    "color": _COLOR, "background": _COLOR, "background-color": _COLOR,
    "font-size": rf"(?:{_LENGTH}|small|medium|large|larger|smaller)",
    "line-height": rf"(?:{_LENGTH}|[0-9]|[0-9]?\.[0-9]+|normal)",
    "font-family": rf"{_FONT}(?:,\s*{_FONT})*",
    "font-weight": r"(?:normal|bold|[1-9]00)", "font-style": r"(?:italic|normal)",
    "text-align": r"(?:left|right|center|start|end|justify)",
    "overflow-wrap": r"(?:normal|anywhere|break-word)",
    "white-space": r"(?:normal|pre-wrap|pre-line)",
    "max-width": _LENGTH, "height": r"auto",
    "margin": rf"(?:{_LENGTH}|auto)(?: +(?:{_LENGTH}|auto)){{0,3}}",
    "padding": rf"{_LENGTH}(?: +{_LENGTH}){{0,3}}",
}
_SELECTOR = r"(?:(?:\.[a-zA-Z_][\w-]*){1,3}|div|span|p|b|strong|i|em|u|small|hr|img|#answer)"


def _style(body):
    for part in body.split(";"):
        if not part.strip():
            continue
        key, _, value = part.partition(":")
        pattern = _STYLE.get(key.strip().lower())
        if not pattern or not re.fullmatch(pattern, value.strip(), re.I):
            raise TemplateError("样式含未支持的属性、取值或资源，请改选普通 Basic 或 AnkiForge Basic。")


def _css(css):
    if len(css) > 32768:
        raise TemplateError("样式过长，请改选简洁的笔记类型。")
    # Only inert comments. In particular, HTML can terminate a style element
    # even when a closing tag is inside a CSS comment.
    css = re.sub(r"/\*[^<>]{0,512}?\*/", " ", css).strip()
    pos = 0
    rules = []
    while pos < len(css):
        rule = re.compile(r"([^{}]+)\{([^{}]*)\}\s*").match(css, pos)
        if not rule or any(not 1 <= len(s.split()) <= 3 or any(
                not re.fullmatch(_SELECTOR, x) for x in s.split())
                for s in rule[1].split(",")):
            raise TemplateError("不支持此 CSS 选择器或样式结构，请改选普通 Basic 或 AnkiForge Basic。")
        _style(rule[2])
        rules.append(([s.strip() for s in rule[1].split(",")], rule[2]))
        pos = rule.end()
    return rules


def scope_css(css: str, selector: str) -> str:
    """Scope each selector to descendants of a trusted, separate face container.

    Example markup: <div id="face-1"><div class="card">...</div></div>.
    Callers must replace the original stylesheet and keep warnings outside.
    """
    if not re.fullmatch(r"[.#][A-Za-z_][A-Za-z0-9_-]*", selector):
        raise TemplateError("预览容器须使用单个固定类名或 ID。")
    layout = card_faces.for_stylesheet(css)
    if layout is not None:
        return layout.face.stylesheet(selector + " ")
    output = []
    for group, body in _css(css):
        scoped = ", ".join(f"{selector} {part}" for part in group)
        output.append(f"{scoped} {{{body}}}")
    return "\n".join(output)


# Match entire literal tags, never interpolate a field into an attribute.
_TAG = re.compile(
    r'<(div|span|p|b|strong|i|em|u|small|br|hr)'
    r'''((?:\s+(?:class=(?:"[a-zA-Z0-9_ -]+"|'[a-zA-Z0-9_ -]+')'''
    r'''|style=(?:"[^"<>]*"|'[^'<>]*')|id=(?:"answer"|'answer'|answer)))*)\s*(/?)>'''
)
_TOKEN = re.compile(r"\{\{([^{}<>]+)\}\}")
_CAPTION = re.compile(r"(?:来源|出处|补充说明|补充|解析|Source|Extra|Notes|Explanation)\s*[:：]", re.I)


def _slots(fmt, *, answer=False):
    """Remove passive wrappers, retaining field order and conditional markers."""
    if len(fmt) > 16384:
        raise TemplateError("卡片模板过长。")
    slots, stack = [], []
    pos = 0
    while pos < len(fmt):
        token = _TOKEN.match(fmt, pos)
        tag = _TAG.match(fmt, pos)
        end = re.compile(r"</([a-z]+)>").match(fmt, pos)
        caption = _CAPTION.match(fmt, pos) if answer else None
        if token:
            slots.append(token[1].strip())
            pos = token.end()
        elif tag and (not tag[3] or tag[1] in ("br", "hr")):
            for style in re.finditer(r"""\sstyle=(?:"([^"]*)"|'([^']*)')""", tag[2]):
                _style(style[1] or style[2] or "")
            if tag[1] not in ("br", "hr"):
                stack.append(tag[1])
            pos = tag.end()
        elif end and stack and stack.pop() == end[1]:
            pos = end.end()
        elif caption:
            pos = caption.end()
        elif fmt[pos].isspace():
            pos += 1
        else:
            raise TemplateError("模板含脚本、动态属性、固定题文或未支持的标记，请改选普通 Basic 或 AnkiForge Basic。")
    if stack:
        raise TemplateError("模板含未闭合的标签。")
    return slots


_EXTRA = {"extra", "back extra", "notes", "explanation", "补充", "补充说明", "说明", "备注", "解析", "背面额外信息"}
_SOURCE = {"source", "sources", "reference", "references", "来源", "出处", "参考资料", "资料来源"}


def _answer(slots, prompt, answer, supplements):
    if slots and slots[0] in ("FrontSide", prompt) and prompt != answer:
        slots = slots[1:]
    if not slots or slots[0] != answer:
        raise TemplateError("答案字段与题面方向不匹配，或使用了未支持的过滤器。")
    slots = slots[1:]
    shown = set()
    while slots:
        name = slots[0].removeprefix("#")
        if name not in supplements or name in shown:
            raise TemplateError("答案侧含重复、未知字段或未支持的条件。")
        if slots[:3] == ["#" + name, name, "/" + name]:
            slots = slots[3:]
        elif slots[0] == name:
            slots = slots[1:]
        else:
            raise TemplateError("补充字段的条件必须只包围该字段。")
        shown.add(name)
    if shown != supplements:
        raise TemplateError("补充或来源字段没有在答案侧展示。")


def analyze(model) -> Plan:
    if not model or model.get("type") not in (0, 1):
        raise TemplateError("请选择现有的问答、双向或原生 Cloze 笔记类型。")
    templates = model["tmpls"]
    names = [f["name"] for f in model["flds"]]
    cloze = model["type"] == 1
    if cloze and (model.get("originalStockKind") == 6 or any(
            "imageOcclusion" in t["qfmt"] for t in templates)):
        raise TemplateError("原生图片遮挡依赖交互画布，当前预览无法核验遮罩。请在 Anki 编辑器中创建或改用图文问答。")
    if not (2 <= len(names) <= 5 and len(templates) in ((1,) if cloze else (1, 2))):
        raise TemplateError("请选择含题面、答案及可选补充或来源字段的问答、双向或原生 Cloze。")
    if len(set(names)) != len(names) or any(
        not name or name != name.strip() or name[0] in "#/^!" or re.search(r"[{}<>:]", name)
        or name in {"FrontSide", "Card", "Tags", "Type", "Deck", "Subdeck", "CardFlag"}
        for name in names
    ):
        raise TemplateError("字段名有歧义或与 Anki 特殊字段冲突。")
    # Only an exact template match gets the built-in rendering privileges.
    layout = card_faces.for_model(model)
    if layout is not None:
        return Plan(
            "basic", tuple(field.lower() for field in layout.fields),
            requirements=((0, "any", (0,)),), study=True,
            layered=bool(layout.preview), portable=layout.preview == "portable",
            contextual=layout.contextual, pocket8=layout.face is card_faces.pocket_8,
        )
    _css(model.get("css", "").strip())
    front, back = names[:2]
    kind = "cloze" if cloze else "basic"
    roles = ["front", "back"]
    requirements = [[0, "any", [0]]]
    questions, answers = [], []
    for index, template in enumerate(templates):
        if template.get("did") or template.get("ord", index) != index:
            raise TemplateError("模板覆盖了目标牌组或顺序异常，请选择无牌组覆盖的笔记类型。")
        questions.append(_slots(template["qfmt"]))
        answers.append(_slots(template["afmt"], answer=True))
    prompt = "cloze:" + front if cloze else front
    if questions[0] != [prompt]:
        raise TemplateError("首张题面须仅显示首字段，原生 Cloze 须使用 cloze 过滤器；暂不支持输入答案或脚本。")
    gate = None
    if len(questions) == 2:
        q = questions[1]
        if q == [back]:
            kind = "reverse"
            requirements.append([1, "any", [1]])
        elif len(q) == 3 and q[0].startswith("#") and q[0][1:] in names[2:] and q[1:] == [back, "/" + q[0][1:]]:
            gate = q[0][1:]
            kind = "optional_reverse"
            requirements.append([1, "all", [1, names.index(gate)]])
        else:
            raise TemplateError("第二张须反向提问，可用一个独立字段控制反向生成。")
    if model.get("req") != requirements:
        raise TemplateError("Anki 原生生成条件与字段映射不一致，请重新保存模板或选择标准类型。")
    for name in names[2:]:
        role = ("reverse" if name == gate else "extra" if name.casefold() in _EXTRA else
                "source" if name.casefold() in _SOURCE else None)
        if not role or role in roles:
            raise TemplateError("附加字段用途不明或重复，请使用 Extra、Source 或独立的反向开关。")
        roles.append(role)
    supplements = set(names[2:]) - {gate}
    if cloze:
        _answer(answers[0], prompt, prompt, supplements | {back})
    else:
        _answer(answers[0], front, back, supplements)
        if len(answers) == 2:
            _answer(answers[1], back, front, supplements)
    warnings = ()
    if len(templates) == 2 and not supplements:
        warnings = ("双向模板没有独立的说明或来源字段。补充、图注和来源仅保留在任务中，避免反向题面泄题。",)
    return Plan(kind, tuple(roles), warnings,
                tuple((index, mode, tuple(fields)) for index, mode, fields in model["req"]))


def destination(plan, role):
    """Never append references or hints to the question of a reverse card."""
    other = "extra" if role == "source" else "source"
    if role in plan.roles:
        return role
    if other in plan.roles:
        return other
    return "back" if plan.kind in ("basic", "cloze") else None


def values(plan, front, back, extra="", source="", reverse=False, *, guide=""):
    """Inputs are independently escaped HTML blocks from the writer."""
    if not plain_text_from_anki_html(front).strip() or (
            plan.kind != "cloze" and not plain_text_from_anki_html(back).strip()):
        raise TemplateError("请填写非空题面与答案。")
    if reverse and plan.kind not in ("reverse", "optional_reverse"):
        raise TemplateError("当前笔记类型不生成反向卡，请选择双向笔记类型。")
    fields = dict(front=front, back=back, reverse="1" if reverse else "", extra="", source="", guide=guide)
    for role, content in (("extra", extra), ("source", source)):
        target = destination(plan, role)
        if target:
            fields[target] += content
    return [fields[role] for role in plan.roles]


_CLOZE_START = re.compile(r"\{\{[cC](?=[0-9:+-])")
_CLOZE = re.compile(r"\{\{c([0-9]{1,3})::([^{}]*)\}\}")


def _cloze_ordinals(note):
    text = note.fields[0]
    if any(_CLOZE_START.search(field) for field in note.fields[1:]):
        raise TemplateError("补充或来源中包含挖空标记，可能额外生成卡片。请改写为普通文字。")
    expected = set()
    for start in _CLOZE_START.finditer(text):
        match = _CLOZE.match(text, start.start())
        if not match:
            raise TemplateError("挖空格式不完整或含嵌套花括号。请使用 {{c1::答案::可选提示}}。")
        number = int(match[1])
        if not 1 <= number <= 500:
            raise TemplateError("挖空编号须在 c1 到 c500 之间。")
        body = match[2].partition("::")[0]
        if not plain_text_from_anki_html(body).strip() or body.startswith("image-occlusion:"):
            raise TemplateError("挖空答案不能为空，也不能是图片遮挡指令。")
        expected.add(number)
    if not expected:
        raise TemplateError("没有有效挖空，请在正文使用 {{c1::答案}}，普通代码或 Jinja 请选 Basic。")
    numbers = set(note.cloze_numbers_in_fields())
    if numbers != expected:
        raise TemplateError("Anki 识别的挖空编号与正文不一致，请检查挖空语法。")
    return tuple(sorted(n - 1 for n in numbers))


def ordinals(plan, note) -> tuple[int, ...]:
    """Use Anki's analyzed requirements for our two admitted Basic forms."""
    if plan.kind == "cloze":
        return _cloze_ordinals(note)
    result = []
    for index, mode, fields in plan.requirements:
        satisfies = all if mode == "all" else any
        if satisfies(note.fields[i].strip() for i in fields):
            result.append(index)
    if not result:
        raise TemplateError("没有可生成的非空题面。")
    return tuple(result)


def face_info(plan, index):
    direction = "cloze" if plan.kind == "cloze" else "reverse" if index else "forward"
    return dict(ord=index, direction=direction)


def render(plan, note):
    result = []
    for index in ordinals(plan, note):
        card = note.ephemeral_card(index)
        question, answer = card.question(), card.answer()
        # Desktop preview remains passive, including after other add-ons run.
        # Never whitelist arbitrary script tags in the preview's HTML parser.
        if plan.pocket8:
            question = question.removesuffix(card_faces.pocket_8.SCRIPT)
            answer = answer.removesuffix(card_faces.pocket_8.SCRIPT)
        result.append(dict(face_info(plan, index), question=question, answer=answer))
    return result


def create_basic(col, *, with_changes=False, study=False, study_version=1):
    """Only called by an explicit user action, never during capability discovery."""
    if study_version not in card_faces.LAYOUTS or (not study and study_version != 1):
        raise TemplateError("请选择支持的学习卡版本。")
    layout = card_faces.LAYOUTS[study_version]
    face = layout.face
    name = face.NAME if study else "AnkiForge Basic"
    if col.models.by_name(name):
        raise TemplateError(f"已有同名 {name}，未修改。请直接选择或先在 Anki 中重命名。")
    model = col.models.new(name)
    for field in layout.fields:
        col.models.add_field(model, col.models.new_field(field))
    template = col.models.new_template("Card 1")
    if study:
        template.update(qfmt=face.QUESTION, afmt=face.ANSWER)
        model["css"] = face.CSS
    else:
        template.update(qfmt="{{Front}}", afmt=(
            "{{FrontSide}}<hr id=answer>{{Back}}"
            "{{#Extra}}<div>{{Extra}}</div>{{/Extra}}"
            "{{#Source}}<div>{{Source}}</div>{{/Source}}"))
        model["css"] = ".card { font-family: arial; font-size: 20px; line-height: 1.5; text-align: start; }"
    col.models.add_template(model, template)
    added = col.models.add(model)
    created = col.models.by_name(name)
    return (created, added.changes) if with_changes else created
