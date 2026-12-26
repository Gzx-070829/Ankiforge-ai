"""Small, version-bound deck comparisons. Only the regular commit can write."""
from __future__ import annotations

from . import dependencies, existing
from .collection import Problem
from .inputs import _identifier, _keys, _text


def same_question(item, original):
    return (not item.get("png") and not original.get("png")
            and all(item.get(key) == original.get(key) for key in ("front", "back", "reverse"))
            and (not item.get("extra") or item["extra"] == original.get("extra")))


def attach(service, db, req, items):
    if "matches" not in req:
        return
    rows = req["matches"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10:
        raise Problem("每批可比较 1–10 条旧题。")
    available = {row["id"]: row for row in items}
    for raw in rows:
        _keys(raw, ("id", "note_id", "revision", "decision", "reason"))
        item = available.pop(_identifier(raw["id"]), None)
        nid, decision = raw["note_id"], raw["decision"]
        if (not item or type(nid) is not int or not 0 < nid < 2**63
                or not isinstance(raw["revision"], str)
                or decision not in ("pending", "covered", "new", "update")):
            raise Problem("请逐条核对比较编号、旧题版本和建议。")
        edit = item.get("edit_target")
        if bool(edit) != (decision == "update") or edit and edit["id"] != nid:
            raise Problem("原位修订必须指向同一条旧笔记，单独列出要改的字段。")
        old = existing.load(service.target, nid, raw["revision"], service.allowed_deck, db)
        exact = same_question(item, old)
        if decision == "covered" and not exact:
            decision = "pending"
        item["match"] = dict(note_id=nid, revision=raw["revision"], front=old["front"][:120],
                             reason=_text("goal", raw["reason"]), decision=decision, exact=exact)
        if decision in ("covered", "pending"):
            item["selected"] = False


def edited_notes(task):
    """A sibling may invalidate a claim made against the pre-write version."""
    return {row["edit_target"]["id"] for row in task["items"]
            if row.get("edit_target") and row["selected"]}


def check_match(service, item, updating=()):
    """Recheck a read-only reference without bringing newer fields into the draft."""
    match = item["match"]
    try:
        existing._read(service.target, match["note_id"], match["revision"], service.allowed_deck)
    except Problem:
        match.update(stale=True, exact=False, decision="pending")
        return
    if match["note_id"] in updating:
        match["updating"] = True
        if match["decision"] == "covered":
            match.update(decision="pending", exact=False, manual=False,
                         reason="本批还会修改这条旧题，原先的覆盖判断暂不采用。")


def _reload(service, db, item):
    """Carry over only proposed text edits disjoint from intervening user edits."""
    target = service.target
    prior = item["edit_target"]
    nid = prior["id"]
    existing._require(target.deck_id, service.allowed_deck)
    if not target.col.db.scalar("select 1 from cards where nid=? and did=? and odid=0",
                                nid, target.deck_id):
        raise Problem(existing._CHANGED)
    note = target.col.get_note(nid)
    cards = existing._ordered(note, target.deck_id)
    if (note.guid != prior["guid"] or note.mid != target.model["id"]
            or [c.id for c in cards] != prior["card_ids"] or [c.ord for c in cards] != prior["ords"]):
        raise Problem(existing._CHANGED)
    revision = existing._signature(note, cards, target.model)
    latest = existing.load(target, nid, revision, service.allowed_deck, db)
    changes = {d["field"] for d in existing.diff(item)}
    if not changes <= {"front", "back", "extra"}:
        raise Problem("涉及图像、方向或来源，请先排除此条，再单独核对。")
    # In a same-field collision the human version wins. Never replay a stale answer.
    kept = {key: item[key] for key in changes if prior["before"][key] == latest[key]}
    if item.get("match"):
        item["match"].update(revision=revision, front=latest["front"][:120])
    item.pop("png", None)
    item.update(latest)
    item.update(kept)
    return bool(kept)


def _choose(service, db, task, item, action):
    if action == "reload" and item.get("edit_target"):
        return _reload(service, db, item)
    match = item.get("match")
    if not match or item.get("edit_target"):
        raise Problem("请仅对有旧题参考的新增候选作选择。")
    if action == "refresh":
        # A changed reference is never evidence for keeping or replacing a card.
        # Resolve only its original id, in the current authorised normal deck.
        target, nid = service.target, match["note_id"]
        existing._require(target.deck_id, service.allowed_deck)
        if not target.col.db.scalar("select 1 from cards where nid=? and did=? and odid=0",
                                    nid, target.deck_id):
            raise Problem("旧题已移出本牌组或删除。请排除此题，另查旧卡。")
        note = target.col.get_note(nid)
        cards = existing._ordered(note, target.deck_id)
        if note.mid != target.model["id"]:
            raise Problem(existing._CHANGED)
        revision = existing._signature(note, cards, target.model)
        latest = existing.load(target, nid, revision, service.allowed_deck, db)
        item["match"] = dict(note_id=nid, revision=revision, front=latest["front"][:120],
                             reason="已重新查询。请核对新版旧题。", decision="pending",
                             exact=same_question(item, latest))
        return False
    if action == "covered" and match["note_id"] in edited_notes(task):
        raise Problem("本批还会修改这条旧题，请取消该修改后再确认覆盖。")
    if action in ("covered", "update"):
        old = existing.load(service.target, match["note_id"], match["revision"], service.allowed_deck, db)
        if action == "update":
            if (task.get("project") or task.get("kind") != "basic" or item.get("png")
                    or old.get("png") or item["front"] != old["front"] or item["back"] == old["back"]
                    or item.get("extra") or old.get("reverse") or item.get("reverse")):
                raise Problem("仅同题面的普通文字问答可选择改答案，其他变化请另列修订方案。")
            targets = [i["edit_target"]["id"] for i in task["items"] if i.get("edit_target")]
            if match["note_id"] in targets or len(targets) >= 10:
                raise Problem("此旧题已列入修订，或本批已达 10 条上限。")
            answer = item["back"]
            item.update(old, back=answer)
    elif action not in ("pending", "new"):
        raise Problem("请重新选择如何处理这条旧题。")
    match.update(decision=action, manual=True)
    return action in ("new", "update")


def prepare_revision(service, db, task, req, *, local):
    """Translate a single desktop choice into a versioned normal draft revision."""
    changes = req.get("changes")
    if not isinstance(changes, list):
        return
    items = {item["id"]: item for item in task["items"]}
    if "goal" in req and req["goal"] != task.get("goal"):
        for item in items.values():
            if item.get("match") and not item.get("edit_target"):
                item["match"].update(manual=False, decision="new" if item["selected"] else "pending",
                                     reason="学习目标已改变，请重新核对旧题是否覆盖。")
    for patch in changes:
        if not isinstance(patch, dict) or not isinstance(patch.get("id"), str):
            continue
        item = items.get(patch["id"])
        if not item:
            continue
        if "old_card" in patch:
            if not local or len(changes) != 1:
                raise Problem("旧题选择仅可在 Anki 审核页逐条进行。")
            _keys(patch, ("id", "old_card"))
            before = dependencies.components(item)
            selected = _choose(service, db, task, item, patch["old_card"])
            dependencies.changed(item, before, kind=task.get("kind"))
            req["changes"] = [dict(id=item["id"], selected=selected)]
        elif item.get("match") and not item.get("edit_target"):
            match = item["match"]
            if set(patch) - {"id", "selected"}:
                match.update(exact=False, manual=False, decision="pending",
                             reason="候选内容已改，请按新版核对旧题。")
            if patch.get("selected", item["selected"]):
                match["decision"] = "new"
