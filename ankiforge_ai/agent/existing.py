"""One selected deck, bounded searches and in-place edits of verifiable fields."""

from __future__ import annotations

import base64
from copy import deepcopy
import hashlib
import json
import re
import unicodedata
from pathlib import Path

from ..anki_writer.field_content import plain_text_from_anki_html, render_plain_text_anki_html
from .collection import Problem, digest, duplicate_key, plan_for
from .inputs import _text
from .images import MAX_BYTES
from .templates import destination

_CHANGED = "笔记内容、标签、媒体或卡片已变化。请重新查询并核对差异，不会覆盖现有修改。"
_SCOPE = "请先在“草稿与 Agent”中允许本次连接查询这个普通牌组。"
_COMPLEX = "这条笔记包含复杂格式、其他媒体或无法识别的来源。请在 Anki 浏览器中编辑。"
_CONTENT = ("front", "back", "extra", "caption", "evidence", "png", "reverse")


def _require(deck_id, allowed):
    if type(deck_id) is not int or not 0 < deck_id < 2**63 or deck_id != allowed:
        raise Problem(_SCOPE)


def _ordered(note, did):
    cards = sorted(note.cards(), key=lambda c: c.ord)
    if not cards or any(c.did != did or c.odid for c in cards):
        raise Problem("笔记含范围外的卡或位于筛选牌组，请在 Anki 浏览器中核对。")
    return cards


def _signature(note, cards, model):
    # Reviewing a card need not invalidate a proposal. Replacing it always does.
    return digest([note.id, note.guid, note.mid, list(note.fields), sorted(note.tags),
                   [(c.id, c.did, c.odid, c.ord) for c in cards], model.get("req"),
                   model.get("flds"), model.get("tmpls"), model.get("css")])


def _body(card):
    content = {k: deepcopy(card.get(k, "")) for k in _CONTENT}
    content["png"] = hashlib.sha256(content["png"].encode()).hexdigest() if content["png"] else ""
    return content


def diff(card):
    before = card["edit_target"]["before"]
    return [{"field": k, "before": before[k], "after": v}
            for k, v in _body(card).items() if before[k] != v]


def _plain(text, role):
    if re.search(r"[<>]", re.sub(r"<br\s*/?>", "", text, flags=re.I)):
        raise Problem(_COMPLEX)
    value = plain_text_from_anki_html(text).strip()
    if role == "reverse":
        return bool(value)
    if role == "source":
        return _text("quote", value, True)
    return _text(role, value, role != "front")


def _study_mnemonic(note, item, receipt, plan):
    """Permit a separate handwritten Extra only if all other fields still match."""
    if not plan.study or item.get("caption") or receipt.get("layout") != [plan.kind, *plan.roles]:
        return None
    from .collection import _block
    index = plan.roles.index("extra")
    previous = list(note.fields)
    previous[index] = _block("extra", item.get("extra", ""))
    if digest(previous) != receipt["fields"]:
        return None
    raw = note.fields[index]
    wrapper = re.fullmatch(r'<div class="af-extra">(.*)</div>', raw, re.S)
    return _plain(wrapper[1] if wrapper else raw, "extra")


def _owned(db, note, plan, identity, *, practice_hint=None):
    """Decode generated fields only with this collection's matching receipt."""
    if db is None:
        return
    rows = db.execute("SELECT body FROM tasks INNER JOIN note_refs ON tasks.id=note_refs.task "
                      "WHERE note_refs.nid=? AND tasks.body IS NOT NULL "
                      "AND json_extract(tasks.body,'$.collection')=? ORDER BY tasks.rowid DESC",
                      (note.id, identity))
    stamp = digest(list(note.fields))
    for body, in rows:
        task = json.loads(body)
        for item in task["items"]:
            receipt = item.get("receipt") or {}
            if (item.get("note_id") == note.id and receipt.get("guid") == note.guid
                    and receipt.get("fields") and receipt.get("model_id") == note.mid):
                if receipt["fields"] != stamp:
                    extra = _study_mnemonic(note, item, receipt, plan)
                    if extra is None:
                        continue
                    item = dict(item, extra=extra)
                if receipt.get("layout") != [plan.kind, *plan.roles]:
                    raise Problem("这条笔记的字段用途已变化或旧记录缺少字段映射，请在 Anki 浏览器中核对。")
                keys = ["front", "back", "png", "reverse"]
                if destination(plan, "extra"):
                    keys.extend(("extra", "caption"))
                if destination(plan, "source"):
                    keys.extend(("evidence", "quote", "locator"))
                result = {k: item[k] for k in keys if k in item}
                if result.get("quote") and not result.get("evidence"):
                    # A reopened 0.17 receipt retained the location as one
                    # string. No full document or original hash is implied.
                    result["evidence"] = [dict(quote=result["quote"], locator=result["locator"],
                        kind="quote", origin="note", url="", offset=0, line=None,
                        version=digest(result["quote"]))]
                if practice_hint is not None:
                    # Local routing only. Do not copy an old goal, rule text,
                    # one-off omissions, project access or an old capability.
                    rules = task.get("origin_rules", {})
                    options = rules.get("options", {})
                    practice_hint.update(method=task["method"], languages=task.get("preferences", {}).get("languages"),
                                         course=rules.get("course", task.get("_practice_course", "")),
                                         direction=options.get("direction") or task.get("preferences", {}).get("direction"),
                                         topic=options.get("topic"))
                return result


def _decode(db, note, plan, identity, *, practice_hint=None):
    if plan.kind == "occlusion":
        raise Problem("已有遮挡笔记请在 Anki 的原生遮挡编辑器中修改。")
    if sum(len(raw) for raw in note.fields) > 48000 or len(plan.roles) != len(note.fields):
        raise Problem(_COMPLEX)
    known = _owned(db, note, plan, identity, practice_hint=practice_hint)
    if known:
        return known
    # Unowned notes are editable only if the original field can be displayed as
    # inert text. Never echo arbitrary media, markup, JavaScript or Anki filters.
    content = {role: _plain(value, role) for role, value in zip(plan.roles, note.fields)}
    source = content.pop("source", "")
    if source:
        ref = dict(quote=source, locator="已有笔记 · 来源字段", kind="uncertain", url="",
                   origin="note", line=None, offset=0, version=digest(source))
        content.update(evidence=[ref], quote=source, locator=ref["locator"])
    return content


def _media(target, item):
    if not item.get("png"):
        return
    from .collection import _image_name, validate_png
    if not target._media_matches(_image_name(item), validate_png(item["png"])):
        raise Problem(_CHANGED)


def search(target, request, allowed, db=None):
    did = request["deck_id"]
    _require(did, allowed)
    deck = target.col.decks.get(did, default=False)
    if not deck or deck["dyn"] or deck["id"] != did:
        raise Problem(_SCOPE)
    query, offset, limit = request["query"], request.get("offset", 0), request.get("limit", 5)
    if (not isinstance(query, str) or not 1 <= len(query.strip()) <= 80
            or not query.isprintable() or type(offset) is not int or not 0 <= offset <= 2**31 - 1
            or type(limit) is not int or not 1 <= limit <= 10):
        raise Problem("请用 1–80 字的普通关键词，起点从零计，每次查询 1–10 条。")
    query = query.strip()
    mode = request.get("view", "legacy")
    chosen = None
    if mode == "detail":
        if ("note_ids" in request) == ("note_id" in request) or offset:
            raise Problem("请按摘要保留原关键词，用 note_id 或 note_ids 指定要查的旧题。")
        chosen = request.get("note_ids", [request.get("note_id")])
        if (not isinstance(chosen, list) or not 1 <= len(chosen) <= 10
                or any(type(n) is not int or not 0 < n < 2**63 for n in chosen)
                or len(set(chosen)) != len(chosen) or "note_ids" in request and "limit" in request):
            raise Problem("每次选择 1–10 个不重复的笔记编号。批量取详情无需设置 limit。")
        limit = len(chosen)
    elif mode not in ("summary", "legacy") or "note_id" in request or "note_ids" in request:
        raise Problem("请先用 summary 查摘要，再用 detail 和原关键词核对选中的旧题。")
    # Bind literal strings, not Anki search syntax. Do not expose sibling cards
    # in another deck, tags, model HTML, local paths, media contents or revlog.
    restrict = "AND n.id IN (" + ",".join("?" for _ in chosen) + ") " if chosen else ""
    candidates = target.col.db.list(
        "SELECT n.id FROM notes n WHERE n.id IN (SELECT nid FROM cards WHERE did=? AND odid=0) "
        "AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.nid=n.id AND (c.did!=? OR c.odid!=0)) "
        "AND (instr(lower(n.flds),lower(?)) OR instr(lower(n.flds),lower(?))) "
        + restrict + "ORDER BY n.id LIMIT ? OFFSET ?",
        did, did, query, render_plain_text_anki_html(query), *(chosen or ()), limit + 1, offset)
    hits, skipped_rows = [], []
    if chosen:
        found = set(candidates)
        candidates = [n for n in chosen if n in found]
    for pos, nid in enumerate(candidates[:limit], offset + 1):
        note = target.col.get_note(nid)
        model = target.col.models.get(note.mid)
        try:
            cards = _ordered(note, did)
            plan = plan_for(target.col, model)
        except Problem:
            skipped_rows.append(dict(position=pos, reason="牌组范围或模板不支持"))
            continue
        if plan.kind == "occlusion":
            skipped_rows.append(dict(position=pos, reason="图像遮挡题请在 Anki 浏览器中核对"))
            continue
        visible = [plain_text_from_anki_html(raw[:48000]).strip() for raw in note.fields]
        if not any(query.casefold() in value.casefold() for value in visible):
            skipped_rows.append(dict(position=pos, reason="在可展示正文内未核实关键词"))
            continue
        hit = dict(note_id=nid, model_id=note.mid, has_image=any(
            re.search(r"<img\b", raw, re.I) for raw in note.fields), editable=False,
            front=visible[0][:500], back=visible[1][:500])
        try:
            content = _decode(db, note, plan, target.identity)
            _media(target, content)
            # Already capped at 500/1500/600 by _text. Never offer a partial
            # editable value that a client might inadvertently write back.
            hit.update(editable=True, front=content["front"], back=content["back"],
                       extra=content.get("extra", ""),
                       revision=_signature(note, cards, model))
            if mode == "detail":
                hit.update(source=content.get("quote", ""), caption=content.get("caption", ""),
                           reverse=content.get("reverse", False))
        except Problem as exc:
            hit["reason"] = str(exc)
        if mode == "summary":
            for key in ("back", "extra", "revision"):
                hit.pop(key, None)
            front = " ".join(hit["front"].split())
            hit["front"] = front[:61] + "…" + front[-34:] if len(front) > 96 else front
        hits.append(hit)
    result = dict(deck_id=did, hits=hits, next_offset=offset + limit if len(candidates) > limit else None)
    if mode != "legacy":
        if chosen:
            # For an out-of-scope ID never confirm existence, a field value
            # or a reason derived from a different deck.
            found = {hit["note_id"] for hit in hits}
            skipped_rows = [dict(position=i, note_id=n, reason="本牌组和关键词下未找到可核对的旧题")
                            for i, n in enumerate(chosen, 1) if n not in found]
        skipped = len(skipped_rows)
        if skipped_rows:
            result["omissions"] = skipped_rows
        complete = not (offset or skipped or result["next_offset"])
        notes = ["仅比较本牌组关键词命中项，不能据此判断掌握程度。"]
        if not complete:
            notes.append("未查完整，请核对分页、关键词和旧题版本。")
        if skipped:
            notes.append(f"{skipped} 条未能核对，原因见 omissions。")
        if any(not h["editable"] for h in hits):
            notes.append("部分旧题仅供参考，无法安全修改。")
        result.update(complete=complete, skipped=skipped, notice="".join(notes))
    return result


def _read(target, nid, revision, allowed):
    _require(target.deck_id, allowed)
    if not target.col.db.scalar("select 1 from cards where nid=? and did=? and odid=0",
                                nid, target.deck_id):
        raise Problem(_CHANGED)
    note = target.col.get_note(nid)
    cards = _ordered(note, target.deck_id)
    if (note.mid != target.model["id"] or revision != _signature(note, cards, target.model)):
        raise Problem(_CHANGED)
    return note, cards


def load(target, nid, revision, allowed, db, *, practice_hint=None):
    note, cards = _read(target, nid, revision, allowed)
    content = dict(extra="", caption="", reverse=False, evidence=[], quote="", locator="")
    content.update(_decode(db, note, target.plan, target.identity, practice_hint=practice_hint))
    _media(target, content)
    content["edit_target"] = dict(id=nid, guid=note.guid, revision=revision,
                                  card_ids=[c.id for c in cards], ords=[c.ord for c in cards],
                                  raw=list(note.fields), before=_body(content),
                                  key=digest(duplicate_key(content)))
    return content


def preserve(card, result, plan, preview):
    """Preserve the original HTML. Anki may still normalize Unicode on save."""
    prior = card["edit_target"]
    changes = {x["field"] for x in diff(card)}
    dependencies = {"front": {"front", "png"}, "back": {"back"}, "extra": set(), "guide": {"png", "evidence"},
                    "source": set(), "reverse": {"reverse"}}
    if plan.study and card.get("png"):
        dependencies["front"].add("evidence")  # image regions rendered on the back
    for primary, keys in (("extra", {"extra", "caption"}), ("source", {"evidence"})):
        role = destination(plan, primary)
        if role:
            dependencies[role].update(keys)
        elif changes & keys:
            raise Problem("此双向模板没有独立的补充或来源栏，无法写入该修改。请保留原值或在 Anki 中修改模板。")
    for index, (role, original) in enumerate(zip(plan.roles, prior["raw"])):
        if not (changes & dependencies[role]):
            if preview and role == "front" and card.get("png"):
                from .collection import _image_name
                original = original.replace('src="' + _image_name(card) + '"',
                                            'src="data:image/png;base64,' + card["png"] + '"')
            result[index] = original
    return result


def checked_origin(target, item, allowed, *, preview=False):
    """Verify the source independently of what the new answer will contain."""
    prior = item["edit_target"]
    note, cards = _read(target, prior["id"], prior["revision"], allowed)
    if prior["before"]["png"]:
        match = re.search(r'<img src="(ankiforge-[a-f0-9]{64}\.png)"', prior["raw"][0])
        if not match:
            raise Problem(_CHANGED)
        path = Path(target.col.media.dir()) / match[1]
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
            raise Problem(_CHANGED)
        with path.open("rb") as source:
            data = base64.b64encode(source.read(MAX_BYTES + 1))
            if hashlib.sha256(data).hexdigest() != prior["before"]["png"]:
                raise Problem(_CHANGED)
            if preview and any(x["field"] == "png" for x in item["diff"]):
                prior["old_image"] = data.decode("ascii")
    return note, cards


def verify(target, item, allowed, *, preview=False):
    note, cards = checked_origin(target, item, allowed, preview=preview)
    expected = target.rendered_fields(item)
    if not diff(item) or tuple(note.fields) == expected:
        raise Problem("内容没有改变，请修改需要更新的字段或取消选中。")
    if preview and target.normalize:
        changed = [str(index + 1) for index, (old, new) in enumerate(zip(note.fields, expected))
                   if old != new and unicodedata.normalize("NFC", old) == new]
        if changed:
            item["normalization"] = "、".join(changed)
    projected = target._note(item)
    if [c.ord for c in cards] != list(target._ordinals(projected, item)):
        raise Problem("这项修改会增加或移除已有卡片。请保留原来的挖空编号与反向开关。")
    return note


def update(target, item, allowed):
    note = verify(target, item, allowed)
    values = target.rendered_fields(item)
    target.before_change()
    target.write_media(item)
    if getattr(target, "write_access", None):
        target.require_write()
        # The original may include a separate media file. Database change
        # counters alone cannot detect a replacement on disk.
        if item["edit_target"]["before"]["png"]:
            note, _ = checked_origin(target, item, allowed)
            target.require_write()
    note.fields[:] = values
    note.add_tag(item["marker"])
    target.col.update_note(note)
    if getattr(target, "write_access", None):
        target.wrote_note()
