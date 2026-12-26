"""Anki-native generation, readback and durable receipt checks on one collection."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import unicodedata

from . import templates
from .images import ImageError, png_bytes
from .portable_fields import ALT, PortableError, validate_fields

from ..anki_writer.field_content import (
    plain_text_from_anki_html,
    duplicate_key_from_plain_text,
    render_plain_text_anki_html,
)


class Problem(ValueError):
    """A message safe to show to the user and to return to the client."""


class WriteInterrupted(Problem):
    """Stopped at the last local boundary before changing a note."""


def digest(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def validate_png(value):
    try:
        return png_bytes(value)
    except ImageError as exc:
        raise Problem(str(exc)) from None


def plan_for(col, model):
    if model and model.get("originalStockKind") == 6:
        from .occlusion import is_stock
        if is_stock(col, model):
            return templates.Plan("occlusion", (), ("正面只遮当前方框，其他标注仍然可见。",))
    try:
        return templates.analyze(model)
    except templates.TemplateError as exc:
        raise Problem(str(exc)) from None


def _image_name(card):
    return _png_name(validate_png(card["png"]))


def _png_name(png):
    return "ankiforge-" + hashlib.sha256(png).hexdigest() + ".png"


def duplicate_key(card):
    front = duplicate_key_from_plain_text(unicodedata.normalize("NFC", card["front"]))
    if card.get("occlusions"):
        return (front, _image_name(card) if card.get("png") else "", digest(card["occlusions"]))
    return (front, _image_name(card)) if card.get("png") else front


_PLAIN_DIV = re.compile(r'<div class="af-front">([^<&]*)</div>')
_RENDERED_IMAGE = re.compile(r'<img src="(ankiforge-[0-9a-f]{64}\.png)"')


def _stored_key(raw):
    # Plain and simple generated fields are common. Other markup must pass
    # through the very same HTML parser, including entities and line breaks.
    if "<" not in raw and "&" not in raw:
        value = raw
    elif wrapped := _PLAIN_DIV.fullmatch(raw):
        value = wrapped[1]
    else:
        value = plain_text_from_anki_html(raw)
    key = duplicate_key_from_plain_text(unicodedata.normalize("NFC", value))
    if "<img" in raw and (picture := _RENDERED_IMAGE.search(raw)):
        return key, picture[1]
    return key


def _legacy_fields(card, preview=False):
    escape = render_plain_text_anki_html
    style = ('style="max-width:36em;margin:0 auto;line-height:1.55;'
             'overflow-wrap:anywhere;overflow-x:auto;text-align:start"')
    image = ""
    if card.get("png"):
        src = "data:image/png;base64," + card["png"] if preview else _image_name(card)
        image = f'<br><img src="{src}" style="max-width:100%;height:auto">'
    question = f'<div {style}>{escape(card["front"])}{image}</div>'
    detail = f'<br><small>{escape(card["extra"])}</small>' if card["extra"] else ""
    evidence = escape(card["locator"]) + " · " + escape(card["quote"])
    answer = (f'<div {style}>{escape(card["back"])}{detail}'
              f'<div style="margin-top:1em;font-size:0.8em;opacity:0.8">{evidence}</div></div>')
    return question, answer


def _block(name, text):
    value = render_plain_text_anki_html(text)
    return f'<div class="af-{name}">{value}</div>' if text else ""


def citation_title(card):
    """A variant inherits the old context, not evidence for a changed premise."""
    refs = card.get("evidence") or []
    if "_practice_basis" in card and card["_practice_basis"] == digest(refs):
        return "原题材料"
    prior = card.get("edit_target")
    if prior and refs == prior["before"]["evidence"] and any(
            '<details class="af-source"><summary>原题材料 · ' in field for field in prior["raw"]):
        return "原题材料"
    return "依据"


def _source_html(card):
    from .inputs import KIND, location

    escape = render_plain_text_anki_html
    refs = card.get("evidence", [])
    if not refs:
        if not card.get("quote"):
            return ""
        refs = [dict(locator=card["locator"], quote=card["quote"], kind="quote")]
    fold_location = card.get("schema", 1) >= 3
    prior = card.get("edit_target")
    if prior and refs == prior["before"]["evidence"]:
        # In stock Basic the answer and the citation occupy one Anki field.
        # Keep the existing disclosure style when rebuilding just the answer.
        for original in prior["raw"]:
            if '<details class="af-source">' in original:
                fold_location = '<details class="af-location">' in original
                break
    body = []
    for ref in refs:
        url = "<br>" + escape(ref["url"]) if ref.get("url") else ""
        quote = "<br>" + escape(ref["quote"]) if ref.get("quote") else ""
        label = location(ref)
        details = ""
        if fold_location and label != ref["locator"]:
            details = ('<details class="af-location"><summary>定位详情</summary>'
                       + escape(label) + '</details>')
            label = ref["locator"]
        body.append(f'<div><b>{KIND[ref["kind"]]} · {escape(label)}</b>'
                    f'{quote}{url}{details}</div>')
    return (f'<details class="af-source"><summary>{citation_title(card)} · {len(body)} 段</summary>'
            + "".join(body) + "</details>")


def fields(card, preview=False, plan=None, model=None):
    """Keep old receipts byte-stable. Bind new content to semantic field roles."""
    if card.get("schema", 1) < 2:
        return _legacy_fields(card, preview)
    plan = plan or templates.Plan("basic", ("front", "back"))
    image = ""
    guide_html = ""
    if card.get("png"):
        checked = None if preview else validate_png(card["png"])
        src = "data:image/png;base64," + card["png"] if preview else _png_name(checked)
        alt = f' alt="{ALT}"' if card["schema"] >= 4 and plan.kind != "occlusion" else ""
        image = f'<br><img src="{src}"{alt} style="max-width:100%;height:auto">'
    front = _block("front", card["front"])
    if plan.layered:
        if plan.contextual:
            from .card_faces.pocket_6 import prompt_block
        else:
            from .card_faces.learning_3 import prompt_block
        front = prompt_block(front, card["front"])
    if image:
        if plan.study:
            from .card_faces.learning_1 import annotated_image
            try:
                if plan.layered:
                    from .card_faces.learning_3 import practice_image
                    image = practice_image(image, card)
                else:
                    image = annotated_image(image, card.get("evidence", ()))
            except ValueError as exc:
                raise Problem("请核对随卡图片的图证区域。") from exc
        if plan.portable and card["schema"] >= 4:
            from .card_faces.pocket_4 import picture_viewport
            # Only the standalone prompt may be repeated. No masks, crops,
            # regions, answer-side originals, references or captions.
            if ("guide" in plan.roles and image.startswith("<br><img ") and not card.get("occlusions")
                    and not any(ref.get("roi") or ref.get("practice_crop") for ref in card.get("evidence", ()))):
                from .figure_windows import guide
                # Keep six references short even during a preview. The
                # renderer binds them to this front's single verified PNG.
                checked = checked or validate_png(card["png"])
                guide_html = guide(checked, _png_name(checked) if preview else src,
                                   prompt=card["front"] if plan.contextual else None)
            image = picture_viewport(image)
        front = front[:-6] + image + "</div>"
    back = _block("back", card["back"])
    if plan.layered:
        if plan.pocket8 and card["schema"] >= 4:
            from .card_faces.pocket_8 import answer_block
        elif plan.portable and "guide" in plan.roles and card["schema"] >= 4:
            from .card_faces.pocket_5 import answer_block
        elif plan.portable and card["schema"] >= 4:
            from .card_faces.pocket_4 import answer_block
        else:
            from .card_faces.learning_3 import answer_block
        back = answer_block(back, card["back"])
    extra = _block("extra", card.get("extra")) + _block("caption", card.get("caption"))
    source = _source_html(card)
    if plan.kind == "occlusion":
        from . import occlusion
        try:
            result = occlusion.fields(model, card, image, back + extra + source)
            return tuple(result[f["name"]] for f in model["flds"])
        except occlusion.OcclusionError as exc:
            raise Problem(str(exc)) from None
    if card.get("occlusions"):
        raise Problem("请为遮挡框选择原生图片遮挡笔记类型。")
    try:
        result = templates.values(plan, front, back, extra, source, card.get("reverse", False), guide=guide_html)
    except templates.TemplateError as exc:
        raise Problem(str(exc)) from None
    if card.get("edit_target"):
        from .existing import preserve
        result = preserve(card, result, plan, preview)
    if not preview and card["schema"] >= 4:
        prior = card.get("edit_target", {}).get("raw", ())
        try:
            validate_fields(html for index, html in enumerate(result)
                            if index >= len(prior) or html != prior[index])
        except PortableError as exc:
            raise Problem(str(exc)) from None
    return tuple(result)


class Target:
    """Only instantiate inside an Anki operation on the captured collection."""

    def __init__(self, col):
        self.col = col
        path = os.path.normcase(os.path.realpath(col.path))
        self.identity = digest([path, os.stat(path).st_ino, col.crt])
        self.undo_id = None
        self.undo_warning = ""
        self._pending_undo = 0
        self.write_access = None
        self._review_epoch = None

    def active_deck_id(self):
        """Current Anki deck, including filtered decks excluded from write targets."""
        return self.col.decks.current()["id"]

    def deck_choices(self):
        decks = [{"id": x.id, "name": x.name} for x in self.col.decks.all_names_and_ids()
                 if not self.col.decks.get(x.id)["dyn"]]
        current = self.active_deck_id()
        return dict(decks=decks, deck_id=current if any(d["id"] == current for d in decks) else decks[0]["id"])

    def capabilities(self):
        models, unavailable = [], []
        for info in self.col.models.all_names_and_ids():
            model = self.col.models.get(info.id)
            try:
                plan = plan_for(self.col, model)
            except Problem as exc:
                unavailable.append(dict(name=info.name, reason=str(exc)))
                continue
            models.append(dict(id=info.id, name=info.name, kind=plan.kind, warnings=list(plan.warnings),
                               fields=[f["name"] for f in model["flds"]], roles=list(plan.roles)))
        default = next((m["id"] for m in models if m["kind"] == "basic" and len(m["roles"]) == 2),
                       next((m["id"] for m in models if m["kind"] == "basic"), None))
        return dict(**self.deck_choices(), models=models, unsupported=unavailable, model_id=default)

    def inspect(self, deck_id, model_id):
        deck = self.col.decks.get(deck_id, default=False)
        model = self.col.models.get(model_id)
        if not deck or deck["id"] != deck_id or deck["dyn"]:
            raise Problem("请选择现有的普通牌组。")
        self.plan = plan_for(self.col, model)
        from anki.config import Config
        self.normalize = self.col.get_config_bool(Config.Bool.NORMALIZE_NOTE_TEXT)
        self.deck_id, self.model = deck_id, model
        config = [deck_id, deck["name"], model_id, model["name"],
                  model["flds"], model["tmpls"], model["css"]]
        self.legacy_signature = digest(config)
        signature = digest([*config, model.get("req"), model["type"], self.plan.kind, self.normalize])
        return deck["name"], model["name"], signature

    def rendered_fields(self, item, preview=False):
        values = fields(item, preview, self.plan, self.model)
        if self.normalize:
            return tuple(unicodedata.normalize("NFC", value) for value in values)
        return values

    def _note(self, item, preview=False):
        note = self.col.new_note(self.model)
        note.fields[:] = self.rendered_fields(item, preview)
        note.add_tag(item["marker"])
        return note

    def _ordinals(self, note, item):
        if self.plan.kind == "occlusion":
            return tuple(range(len(item.get("occlusions", []))))
        try:
            return templates.ordinals(self.plan, note)
        except templates.TemplateError as exc:
            raise Problem(str(exc)) from None

    def _preview_ordinals(self, note, item):
        indices = self._ordinals(note, item)
        if len(indices) > 30 or len(indices) * len(item.get("png", "")) > 16 * 1024**2:
            raise Problem("这条笔记生成的卡片或重复图片太多，请拆成几条后再预览。")
        return indices

    def status_faces(self, item):
        """Count current card directions without producing an approval preview."""
        if self.plan.kind == "occlusion":
            # Only the native render comparison can validate these masks.
            return [dict(ord=f["ord"], direction=f["direction"]) for f in self.previews(item)]
        # The stored form validates PNGs and preserves untouched edit fields.
        # Replacing an inline image with its filename cannot change a supported
        # field requirement or introduce a cloze marker.
        note = self._note(item)
        return [templates.face_info(self.plan, i) for i in self._preview_ordinals(note, item)]

    def previews(self, item):
        note = self._note(item, preview=True)
        if self.plan.kind == "occlusion":
            from . import occlusion
            try:
                if self.normalize:
                    item = dict(item, front=unicodedata.normalize("NFC", item["front"]))
                return occlusion.render(self.col, self.model, note, item)
            except occlusion.OcclusionError as exc:
                raise Problem(str(exc)) from None
        self._preview_ordinals(note, item)
        return templates.render(self.plan, note)

    def preview(self, item):
        face = self.previews(item)[0]
        return face["question"], face["answer"]

    def receipt_presence(self, originals):
        """A single local identity check. Editing or studying a note preserves its GUID."""
        if not originals or any(not guid or not nid for nid, guid in originals):
            return "unknown"
        marks = ",".join("?" for _ in originals)
        actual = dict(self.col.db.all("SELECT id, guid FROM notes WHERE id IN (" + marks + ")",
                                      *(nid for nid, _ in originals)))
        found = sum(actual.get(nid) == guid for nid, guid in originals)
        return "present" if found == len(originals) else "partial" if found else "missing"

    def contains_notes(self, ids, deck_id):
        """Check membership without fetching fields or disclosing which ID moved."""
        if not ids:
            return True
        marks = ",".join("?" for _ in ids)
        count = self.col.db.scalar(
            "SELECT count(*) FROM (SELECT nid FROM cards WHERE nid IN (" + marks + ")"
            " GROUP BY nid HAVING min(did)=? AND max(did)=? AND max(odid)=0 AND min(odid)=0)",
            *ids, deck_id, deck_id)
        return count == len(ids)

    def existing(self, items, *, scoped=False, exclude_ids=()):
        # One read, no N+1 get_note() and no comparison against an answer field.
        if not items:
            return set()
        if self.plan.kind == "occlusion":
            return self._occlusion_matches(items)
        keys = {duplicate_key(x) for x in items}
        matches = set()
        query = "select substr(flds,1,instr(flds,char(31))-1) from notes where mid=?"
        params = [self.model["id"]]
        if scoped:
            # Match exactly the deck boundary used by search, including mixed
            # siblings and temporary placement in a filtered deck.
            query += (" AND id IN (SELECT nid FROM cards WHERE did=? AND odid=0)"
                      " AND NOT EXISTS (SELECT 1 FROM cards c WHERE c.nid=notes.id AND (c.did!=? OR c.odid!=0))")
            params.extend([self.deck_id, self.deck_id])
        if exclude_ids:
            query += " AND id NOT IN (" + ",".join("?" for _ in exclude_ids) + ")"
            params.extend(exclude_ids)
        for raw in self.col.db.list(query, *params):
            key = _stored_key(raw)
            if key in keys:
                matches.add(key)
        return matches

    def _occlusion_matches(self, items):
        # The stock first field encodes the masks. The second is the media reference.
        candidates = {self.rendered_fields(i)[:3]: duplicate_key(i) for i in items}
        return {candidates[prefix] for raw in self.col.db.list(
            "select flds from notes where mid=?", self.model["id"])
            if (prefix := tuple(raw.split(chr(31))[:3])) in candidates}

    def write_epoch(self):
        # Anki serializes CollectionOps. Also detect intervening changes on
        # this connection or by a second SQLite writer without scanning notes.
        return tuple(self.col.db.first("select total_changes(), data_version from pragma_data_version"))

    def require_write(self):
        if self.write_access and (not self.write_access() or self._review_epoch != self.write_epoch()):
            raise WriteInterrupted("学习库或权限已变化，已停止写入。")

    def wrote_note(self):
        if self.write_access and self.write_access():
            self._review_epoch = self.write_epoch()

    def begin(self):
        self.undo_id = self.col.add_custom_undo_entry("AnkiForge · 保存笔记")
        self.undo_warning = ""
        self._pending_undo = 0

    def before_change(self):
        # Anki 26.9.3 evicts the initial step after 30 further operations.
        # Merge well before that point, keeping one target across edits and adds.
        if self.undo_id is None:
            return
        if self._pending_undo >= 12:
            self.finish()
            self._pending_undo = 0
        if self.undo_warning:
            raise Problem(self.undo_warning)
        self._pending_undo += 1

    def finish(self):
        from anki.collection import OpChanges
        from anki.errors import InvalidInput
        if not self.undo_warning:
            try:
                return self.col.merge_undo_entries(self.undo_id)
            except InvalidInput:
                # Losing the native undo target cannot undo a successful save.
                self.undo_warning = "本批未能合并为一次撤销。先核对逐项结果，再查看 Anki 撤销菜单。"
        return OpChanges(note=True, card=True, tag=True, browser_table=True,
                         browser_sidebar=True, note_text=True, study_queues=True, mtime=True)

    def write_media(self, item):
        if item.get("png"):
            self.require_write()
            name = _image_name(item)
            data = validate_png(item["png"])
            media = Path(self.col.media.dir()) / name
            if media.is_symlink() or (media.exists() and not self._media_matches(name, data)):
                raise Problem("图片文件名冲突，请检查媒体。")
            item["media_name"] = self.col.media.write_data(name, data)
            if item["media_name"] != name or not self._media_matches(name, data):
                raise Problem("图片文件名冲突，请检查媒体。")

    def create(self, item):
        note = self._note(item)
        self.before_change()
        self.write_media(item)
        self.require_write()
        self.col.add_note(note, self.deck_id)
        self.wrote_note()

    def _media_matches(self, name, data):
        media = Path(self.col.media.dir()) / name
        if media.is_symlink() or not media.is_file() or media.stat().st_size != len(data):
            return False
        with media.open("rb") as stream:
            return stream.read(len(data) + 1) == data

    def lookup(self, item):
        ids = self.col.find_notes("tag:" + item["marker"])
        if len(ids) != 1:
            return None
        note = self.col.get_note(ids[0])
        cards = sorted(note.cards(), key=lambda c: c.ord)
        if item.get("png"):
            # Only the content-addressed name we derived, never an incoming path.
            if not self._media_matches(_image_name(item), validate_png(item["png"])):
                return None
        expected = self._note(item)
        ords = self._ordinals(expected, item)
        card_ids = [c.id for c in cards]
        if (note.mid != self.model["id"] or list(note.fields) != list(expected.fields)
                or not cards or tuple(c.ord for c in cards) != ords
                or any(c.did != self.deck_id for c in cards)
                or item.get("note_id", ids[0]) != ids[0]
                or item.get("card_ids", card_ids) != card_ids):
            return None
        previous = item.get("edit_target")
        if previous and (previous["id"] != note.id or previous["guid"] != note.guid
                         or previous["card_ids"] != card_ids):
            return None
        item["receipt"] = dict(guid=note.guid, fields=digest(list(note.fields)),
                               layout=[self.plan.kind, *self.plan.roles],
                               model_id=note.mid, deck_id=self.deck_id)
        item["card_map"] = [{"ord": c.ord, "card_id": c.id} for c in cards]
        return ids[0], card_ids

    def observe(self, item, task):
        """Inspect the current collection by identity. Never invalidate a prior receipt."""
        nid = item["note_id"]
        if not self.col.db.scalar("select 1 from notes where id=?", nid):
            return {"state": "removed", "exists": False}
        note = self.col.get_note(nid)
        receipt = item.get("receipt", {})
        if receipt.get("guid") and note.guid != receipt["guid"]:
            return {"state": "replaced", "exists": False}
        cards = note.cards()
        actual_ids = sorted(int(c.id) for c in cards)
        flags = []
        original = receipt.get("fields") or digest(list(fields(item)))  # 0.17 journal
        if digest(list(note.fields)) != original:
            flags.append("edited")
        if item.get("png") and not self._media_matches(_image_name(item), validate_png(item["png"])):
            flags.append("media_changed")
        mapped = item.get("card_map")
        if (note.mid != task["model_id"] or actual_ids != sorted(item["card_ids"])
                or (mapped and sorted((c.ord, c.id) for c in cards)
                    != sorted((m["ord"], m["card_id"]) for m in mapped))):
            flags.append("cards_changed")
        if any(c.did != task["deck_id"] for c in cards):
            flags.append("moved")
        if item["marker"] not in note.tags:
            flags.append("tracking_removed")
        return {"state": flags[0] if flags else "unchanged", "exists": True,
                "changes": flags, "card_ids": actual_ids}
