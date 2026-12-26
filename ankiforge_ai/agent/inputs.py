"""Validate source spans and normalized media before any preview is persisted."""

from __future__ import annotations

import hashlib
import re
import secrets
from urllib.parse import urlsplit

from .collection import Problem, validate_png
from . import dependencies
from .images import ImageError, normalize_image

KIND = {"quote": "摘录", "summary": "归纳", "derived": "推导", "uncertain": "待核实", "image": "图证"}
ORIGIN = {"project": "与任务章节匹配", "agent": "与 Agent 提交的原文匹配", "workbench": "与工作台材料匹配",
          "editor": "用户提供的摘录", "excerpt": "工作台摘录", "image": "随卡原图已绑定"}
_FIELDS = ("front", "back", "extra", "selected", "caption", "image", "reverse",
           "quote", "locator", "offset", "evidence", "occlusions")
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_LIMITS = {"front": 500, "back": 1500, "extra": 600, "quote": 360, "locator": 100, "goal": 300,
           "caption": 240, "url": 600}
_MATH = set(("frac dfrac tfrac sqrt times cdot div pm mp le ge lt gt leq geq ne neq approx equiv "
             "sim propto infty sum prod int lim sin cos tan log ln exp left right big Big text "
             "mathrm mathbf mathit mathbb vec hat bar dot ddot overline underline partial nabla "
             "to rightarrow Rightarrow iff implies in notin cup cap subset subseteq forall exists "
             "alpha beta gamma delta epsilon theta lambda mu pi rho sigma tau phi omega Delta "
             "Gamma Sigma Omega Phi circ degree quad qquad cdots ldots binom min max abs "
             "displaystyle textstyle ast star mathcal operatorname").split())


def _text(name, value, allow_empty=False):
    if isinstance(value, str):
        value = value.replace("\r\n", "\n")
    if (not isinstance(value, str) or (not allow_empty and name not in ("extra", "caption") and not value.strip())
            or len(value) > _LIMITS[name] or re.search(r"[\x00-\x08\x0b-\x1f\ud800-\udfff]", value)):
        raise Problem(f"请检查 {name}，最多 {_LIMITS[name]} 字，不能包含控制字符。")
    if re.search(r"\[\s*(?:sound\s*:|/?latex\]|/?\${1,2}\]|anki:)", value, re.I):
        raise Problem(f"{name} 包含不支持的 Anki 标记，请改为普通文字或 MathJax。")
    from .portable_fields import PortableError, validate_text
    try:
        validate_text(value)
    except PortableError as exc:
        raise Problem(str(exc)) from None
    if re.search(r"\\[()[\]]", value):
        for cmd in re.findall(r"\\([a-zA-Z]+)", value):
            if cmd == "n":
                raise Problem(f"{name} 中有字面量 \\n。分行请在公式外换行，JSON 中用一个反斜杠加 n。")
            if cmd not in _MATH:
                raise Problem(f"{name} 的数学命令 \\{cmd[:35]} 不受支持，请改用简单等价式或普通文字。")
        rest = re.sub(r"\\\([^\n]*?\\\)|\\\[[^\n]*?\\\]", "", value)
        if re.search(r"\\[()[\]]", rest):
            raise Problem(f"{name} 的公式需在同一行正确配对。")
    return value.strip()


def _keys(obj, required, optional=()):
    if not isinstance(obj, dict) or not set(required) <= obj.keys() or obj.keys() - set(required) - set(optional):
        raise Problem("请求字段不符。仅支持草稿、修订与查询，批准须在 Anki 内完成。")


_BREAK = re.compile(r"(?<=[。！？；：.?!）)\]])[ \t]*<br[ \t]*/?>[ \t]*(?=\S)", re.I)
_LITERAL = re.compile(r"html|markup|<br\b|\btag\b|标签|网页|换行|分段|标记语言|\x60", re.I)


def generated_field(name, value, *, source="", allow_empty=False):
    """Read bare line breaks after prose/math in generated answers as newlines.

    Never parse HTML. Preserve literal examples, source quotations, editor
    text and existing fields. Validate before and after normalization.
    """
    text = _text(name, value, allow_empty)
    if ("<br" not in text.lower() or _LITERAL.search(source or "") or
            _LITERAL.search(_BREAK.sub("", text))):
        return text
    return _text(name, _BREAK.sub("\n", text), allow_empty)


def check_display(req, template):
    if type(req.get("require_display", False)) is not bool:
        raise Problem("请明确是否要求在复习卡显示补充和出处。")
    if req.get("require_display") and getattr(template, "warnings", ()):
        raise Problem("本模板不能完整显示补充和来源。请改用支持的单向问答或独立学习卡。")


def _identifier(value, task=False):
    if not isinstance(value, str) or not _ID.fullmatch(value) or not (
            8 <= len(value) <= 64 if task else len(value) <= 32):
        raise Problem("请使用字母、数字、下划线或短横线作为稳定编号。")
    return value


def _source(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 100000:
        raise Problem("请附上不超过十万字的材料原文。")
    return value.replace("\r\n", "\n")


def _url(url):
    if url == "":
        return ""
    value = _text("url", url)
    try:
        parts = urlsplit(value)
        if (parts.scheme == "https" and parts.hostname and "." in parts.hostname
                and not (parts.username or parts.password or parts.query)
                and not re.search(r"[\s\\<>]", value) and parts.port in (None, 443)):
            return value
    except ValueError:
        pass
    raise Problem("引用链接请用不含登录信息或查询参数的 HTTPS 地址，可附章节锚点。")


def _evidence(raw, source, origin, old):
    if "evidence" in raw:
        if any(k in raw for k in ("quote", "locator", "offset")):
            raise Problem("来源请使用 evidence 列表或单条摘录，不能混用。")
        refs = raw["evidence"]
    else:
        refs = [{k: raw[k] for k in ("quote", "locator", "offset") if k in raw}]
    if not isinstance(refs, list) or not 1 <= len(refs) <= 8:
        raise Problem("每条笔记请提供 1–8 段依据。")
    result = []
    for n, ref in enumerate(refs):
        allowed = ("quote", "offset", "url", "kind", "roi", "practice_crop")
        # Only the native editor can return a previously bound excerpt from
        # the other side of a version conflict. Never accept this over RPC.
        if origin == "editor" and source is None:
            allowed += ("_binding",)
        _keys(ref, ("locator",), allowed)
        locator = _text("locator", ref["locator"])
        if re.search(r"[/\\]|(?:^|\s)[A-Za-z]:|\n", locator):
            raise Problem("请用简短来源名，去掉本地路径。网页可填到引用链接。")
        kind = ref.get("kind", "quote")
        if not isinstance(kind, str) or kind not in KIND:
            raise Problem("请注明直接摘录、归纳、推导、图证或待核实。")
        url = _url(ref.get("url", ""))
        if kind == "image":
            if "offset" in ref or ref.get("quote", "") != "":
                raise Problem("图证只填写图名和位置。引用文字请另加一段摘录。")
            image_ref = dict(kind=kind, locator=locator, url=url, quote="", origin="image")
            if "roi" in ref:
                box = ref["roi"]
                _keys(box, ("x", "y", "w", "h"))
                if (any(type(v) is not int for v in box.values()) or
                        any(box[a] < 0 or box[b] < 1 or box[a] + box[b] > 1000
                            for a, b in (("x", "w"), ("y", "h")))):
                    raise Problem("图证区域用图片千分比整数标注，宽高须为正且不能越界。")
                image_ref["roi"] = dict(box)
            if "practice_crop" in ref:
                if type(ref["practice_crop"]) is not bool or "roi" not in ref:
                    raise Problem("请先框选完整图形，再用布尔值指定是否作为练习区。")
                if ref["practice_crop"]:
                    if any(r.get("practice_crop") for r in result):
                        raise Problem("一张卡只能指定一个练习区。")
                    image_ref["practice_crop"] = True
            result.append(image_ref)
            continue
        if "roi" in ref or "practice_crop" in ref:
            raise Problem("只有图证可以指定图片区域。")
        quote = _text("quote", ref.get("quote"))
        if "offset" in ref and (type(ref["offset"]) is not int or ref["offset"] < 0):
            raise Problem("摘录起点须为从零计算的字符位置。")
        candidates = [e for e in old if e.get("kind") != "image" and e["quote"] == quote and
                      ref.get("offset", e["offset"]) == e["offset"]]
        previous = next((e for e in candidates if e["locator"] == locator), None)
        if previous is None and n < len(old) and old[n] in candidates:
            previous = old[n]
        if previous is None and len(candidates) == 1:
            previous = candidates[0]
        if source is not None:
            version = hashlib.sha256(source.encode()).hexdigest()
            same = previous and previous.get("version") == version
            index = ref.get("offset", previous["offset"] if same else source.find(quote))
            if type(index) is not int or not 0 <= index < len(source) or not source.startswith(quote, index):
                raise Problem(f"第 {n+1} 段摘录无法在材料中逐字定位，请用原句修订。")
            multiple = source.find(quote, index + 1) >= 0 or source.find(quote) < index
            entry = dict(origin=previous["origin"] if same else origin, version=version,
                         offset=index, line=source.count("\n", 0, index) + 1,
                         multiple=multiple, first=multiple and "offset" not in ref and
                         (not same or previous.get("first", False)))
        elif "_binding" in ref:
            entry = dict(ref["_binding"])
            _keys(entry, ("origin", "version", "offset", "line"), ("multiple", "first"))
            if (not re.fullmatch(r"[0-9a-f]{64}", entry["version"])
                    or entry["offset"] != ref.get("offset")):
                raise Problem("原摘录版本已失效，请重新选择来源。")
        elif previous and ref.get("offset", previous["offset"]) == previous["offset"]:
            entry = dict(previous)
        elif origin == "editor":
            entry = dict(origin=origin, version=hashlib.sha256(quote.encode()).hexdigest(),
                         offset=0, line=None, multiple=False, first=False)
        else:
            raise Problem("替换摘录或位置时请在本次修订附上原文 source。")
        entry.update(kind=kind, quote=quote, locator=locator, url=url)
        result.append(entry)
    return result


def location(ref):
    label = ref["locator"]
    if ref.get("kind") == "image":
        return label + (" · 图片 " + ref["version"][:12] if ref.get("version") else "")
    if ref.get("line") and ref.get("origin") != "excerpt":
        label += f' · 第 {ref["line"]} 行，字符 {ref["offset"] + 1}'
    if ref.get("multiple"):
        label += "（多处匹配，显示首次）" if ref.get("first") else "（多处匹配）"
    return label


def _apply(item, raw, source, origin, cloze):
    previous_picture = item.get("png")
    had_caption = bool(item.get("caption"))
    for key in ("front", "back", "extra", "caption"):
        if key in raw:
            if origin in ("agent", "project") and key != "caption" and not cloze:
                original = source or "\n".join(r.get("quote", "") for r in item.get("evidence", ()))
                item[key] = generated_field(key, raw[key], source=original)
            else:
                item[key] = _text(key, raw[key], cloze and key == "back")
    for name in ("selected", "reverse"):
        if name in raw:
            if type(raw[name]) is not bool:
                raise Problem("选入和反向开关需要明确选择。")
            item[name] = raw[name]
    if "png" in raw and "image" in raw:
        raise Problem("每张卡只接受一张图片。")
    if "png" in raw:
        validate_png(raw["png"])
        item["png"] = raw["png"]
    if "image" in raw:
        if raw["image"] is None:
            if raw.get("caption"):
                raise Problem("移除图片时不能同时新增图注。")
            item.pop("png", None)
            item["caption"] = ""
        elif origin == "editor":
            # The editor already normalized newly picked files. An older PNG
            # restored from a conflict must retain its exact accepted bytes.
            validate_png(raw["image"])
            item["png"] = raw["image"]
        else:
            try:
                item["png"] = normalize_image(raw["image"])
            except ImageError as exc:
                raise Problem(str(exc)) from None
    replaced = bool(previous_picture and item.get("png") and previous_picture != item["png"])
    if replaced and had_caption and "caption" not in raw:
        raise Problem("换图时请同时核对并提交图注，无需图注可填空字符串。")
    if replaced and item.get("occlusions") and "occlusions" not in raw:
        raise Problem("换图后请在新图上重新确认遮挡框，并与图片一同提交。")
    if "occlusions" in raw:
        from .occlusion import OcclusionError, validate
        try:
            item["occlusions"] = validate(raw["occlusions"])
        except OcclusionError as exc:
            raise Problem(str(exc)) from None
    if item.get("caption") and not item.get("png"):
        raise Problem("请先添加图片，再填写图片说明。")
    if ("quote" not in item and not item.get("edit_target")) or any(
            k in raw for k in ("quote", "locator", "offset", "evidence")):
        if "evidence" not in raw:
            old = item.get("evidence", [])
            if old:
                # A shorthand edit targets only the primary quotation.
                current = old[0]
                value = {k: raw.get(k, current[k]) for k in ("quote", "locator")}
                if current.get("kind") != "image" or "quote" not in raw:
                    value.update(kind=current.get("kind", "quote"), url=current.get("url", ""))
                    if not replaced and "roi" in current:
                        value["roi"] = current["roi"]
                        if current.get("practice_crop"):
                            value["practice_crop"] = True
                if "offset" in raw:
                    value["offset"] = raw["offset"]
                evidence = _evidence({"evidence": [value]}, source, origin, old) + old[1:]
            else:
                evidence = _evidence(raw, source, origin, [])
        else:
            evidence = _evidence(raw, source, origin, item.get("evidence", []))
        item.update(evidence=evidence, quote=evidence[0]["quote"])
    refs = item.get("evidence") or []
    image_refs = [ref for ref in refs if ref.get("kind") == "image"]
    if image_refs:
        if not item.get("png"):
            raise Problem("图证需要随卡图片。请先附图，或将图证改为文字依据。")
        if replaced and "evidence" not in raw and not (
                len(image_refs) == 1 and refs[0]["kind"] == "image" and "locator" in raw):
            raise Problem("换图时请一同核对图证位置。可提交新的来源列表或修改首条图证的位置。")
        image_version = hashlib.sha256(validate_png(item["png"])).hexdigest()
        for ref in image_refs:
            ref["version"] = image_version
    if refs:
        item["locator"] = location(refs[0])
    item["schema"] = 4


def _budget(items):
    if sum(len(i.get("png", "")) for i in items) > 8 * 1024**2:
        raise Problem("整批图片无损转换后超过 6 MiB。请减少图片或分批提交。")


def new_cards(request, origin="agent", cloze=False, existing=None, *, kind="basic"):
    source = _source(request["source"]) if "source" in request else None
    cards = request["items"]
    if not isinstance(cards, list) or not 1 <= len(cards) <= 30:
        raise Problem("每批提交 1–30 条笔记。")
    result = {}
    used_notes = set()
    for raw in cards:
        is_edit = isinstance(raw, dict) and "note_id" in raw
        if is_edit:
            _keys(raw, ("id", "note_id", "revision"), _FIELDS)
            if (existing is None or type(raw["note_id"]) is not int
                    or not 0 < raw["note_id"] < 2**63 or not isinstance(raw["revision"], str)
                    or not re.fullmatch(r"[a-f0-9]{64}", raw["revision"])):
                raise Problem("请先在允许的牌组内查到笔记，再带上查询返回的版本修订。")
            if raw["note_id"] in used_notes or len(used_notes) >= 10:
                raise Problem("每次最多改 10 条不同的已有笔记。")
            used_notes.add(raw["note_id"])
        else:
            _keys(raw, ("id", "front", "back"), (*_FIELDS, "png"))
            refs = raw.get("evidence")
            if source is None and not (isinstance(refs, list) and refs and all(
                    isinstance(ref, dict) and ref.get("kind") == "image" for ref in refs)):
                raise Problem("新增笔记需要附上本次核对的材料。")
        key = _identifier(raw["id"])
        if key in result:
            raise Problem("候选卡编号重复。")
        item = dict(id=key, selected=True, reverse=False, extra="", caption="",
                    marker="ankiforge::" + secrets.token_hex(16), status="pending")
        if is_edit:
            item.update(existing(raw["note_id"], raw["revision"]))
            prior = dependencies.components(item)
        _apply(item, raw, source, origin, cloze)
        if is_edit:
            dependencies.changed(item, prior, kind="cloze" if cloze else kind)
        if is_edit and not any(k in raw for k in _FIELDS if k != "selected"):
            raise Problem("请指明要修改的字段。")
        result[key] = item
        _budget(result.values())
    return list(result.values())


def revise(task, req, origin="agent", cloze=False):
    changes = req["changes"]
    goal = _text("goal", req["goal"]) if "goal" in req else task.get("goal")
    goal_changed = goal != task.get("goal")
    if (not isinstance(changes, list) or len(changes) > len(task["items"])
            or not changes and not goal_changed):
        raise Problem("请只提交需要修改的条目。")
    source = _source(req["source"]) if "source" in req else None
    if source and not any(isinstance(p, dict) and ("quote" in p or "offset" in p or "evidence" in p) for p in changes):
        raise Problem("更新材料时请同时指定需要更新的摘录。")
    available = {item["id"]: item for item in task["items"]}
    for patch in changes:
        _keys(patch, ("id",), _FIELDS)
        item = available.pop(_identifier(patch["id"]), None)
        if not item or len(patch) == 1:
            raise Problem("修订编号未知、重复或没有改动。")
        before = dependencies.components(item)
        _apply(item, patch, source, origin, cloze)
        dependencies.changed(item, before, goal_changed=goal_changed, kind=task.get("kind"))
    if goal_changed:
        task["goal"] = goal
        for item in available.values():
            dependencies.changed(item, dependencies.components(item), goal_changed=True, kind=task.get("kind"))
    _budget(task["items"])
    task["version"] += 1
