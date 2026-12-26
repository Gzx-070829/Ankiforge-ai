"""Short-lived selection for a native, in-place revision. No search or approval."""
from __future__ import annotations

import json
import secrets
import time

from . import existing, handoffs
from .collection import Problem, digest
from .inputs import _identifier, _keys, _text

REASONS = ("题意不清", "答案太长", "条件遗漏", "依据过时", "难度不合适", "其他")
_EXPIRED = "请求已过期、已用于创建草稿或授权已变化。请查看原草稿，或重新选中笔记。"
_STRUCTURE = ("原位修改只调整题面、答案或补充。若要改变卡型、增减反向卡或挖空编号，"
              "请另列结构变更方案，注明预计卡数和可能影响的复习记录。")
_FIELDS = {"front", "back", "extra"}


def _key(service, ident):
    return digest([_identifier(ident, task=True), service.session, service.target.identity,
                   service.allowed_deck, getattr(service, "feedback_epoch", 0)])


def _selected(service, db, ids):
    """Read by selected ID only, under the same restrictions as in-place editing."""
    target, did = service.target, service.allowed_deck
    if type(did) is not int or not 0 < did < 2**63:
        raise Problem("请先在“连接与模板”中允许本次连接查询目标牌组。")
    mid, rows = None, []
    for nid in ids:
        if not target.col.db.scalar("SELECT 1 FROM cards WHERE nid=? AND did=? AND odid=0", nid, did):
            raise Problem("选中内容不在获准牌组内。请只选择同一普通牌组的笔记。")
        note = target.col.get_note(nid)
        cards = existing._ordered(note, did)
        if mid is None:
            mid = note.mid
            target.inspect(did, mid)
        if mid != note.mid:
            raise Problem("请按笔记类型分批修改，每批只选一种模板。")
        values = existing._decode(db, note, target.plan, target.identity)
        existing._media(target, values)
        refs = [{k: ref[k] for k in ("kind", "locator", "quote") if k in ref}
                for ref in values.get("evidence", [])]
        state = ("excerpt" if any(r.get("quote") for r in refs)
                 else "image_reference" if refs else "missing")
        rows.append(dict(note_id=nid, revision=existing._signature(note, cards, target.model),
                         front=values["front"], back=values["back"], extra=values.get("extra", ""),
                         evidence=refs, source_state=state, has_image=bool(values.get("png")),
                         card_count=len(cards)))
    return mid, rows


def _table(db):
    db.execute("CREATE TABLE IF NOT EXISTS feedback_grants("
               "key TEXT PRIMARY KEY, expires INTEGER, body TEXT)")


def _check_ids(ids):
    if (not isinstance(ids, (list, tuple)) or not 1 <= len(ids) <= 10
            or any(type(n) is not int or not 0 < n < 2**63 for n in ids) or len(set(ids)) != len(ids)):
        raise Problem("请选中 1 至 10 条不同的笔记。")


def overview(service, ids):
    """Only for the local dialog. Bind its short summary to what will be shared."""
    _check_ids(ids)
    with service._transaction() as db:
        _, rows = _selected(service, db, ids)
        ticket = _pending(service, db, rows)
    return dict(ticket=ticket, fronts=[r["front"] for r in rows], versions=[r["revision"] for r in rows],
                excerpts=sum(r["source_state"] == "excerpt" for r in rows),
                cards=sum(r["card_count"] for r in rows))


def _pending(service, db, rows):
    """Resume a local handoff for exactly these notes, even after closing its dialog."""
    _table(db)
    target = {r["note_id"]: r["revision"] for r in rows}
    for ident, end, discover, code in db.execute(
            "SELECT id,expires,discover,code FROM handoffs WHERE kind='feedback' AND owner=? "
            "AND scope=? AND expires>? ORDER BY rowid DESC",
            (handoffs._owner(service), handoffs._scope(service), time.time())):
        saved = db.execute("SELECT body FROM feedback_grants WHERE key=?", (_key(service, ident),)).fetchone()
        if not saved:
            continue
        record = json.loads(saved[0])
        if dict(record["targets"]) == target:
            return dict(id=ident, note=record["note"], reason=record["reason"], expires_at=end,
                        handoff=handoffs.ticket("feedback", ident, None, end, bool(discover), code))


def issue(service, ids, reason, note="", *, versions=None, discover=False):
    """Called only by the local user action. Never persist a copy of card content."""
    _check_ids(ids)
    if reason not in REASONS:
        raise Problem("请选择需要改进的方面。")
    note = _text("goal", note, True)
    ident = "fb_" + secrets.token_hex(16)
    key = _key(service, ident)
    with service._transaction() as db:
        mid, rows = _selected(service, db, ids)
        if key != _key(service, ident):
            raise Problem(_EXPIRED)
        if versions is not None and versions != [r["revision"] for r in rows]:
            raise Problem("所选笔记已有变化，请刷新后核对。")
        if versions is not None and _pending(service, db, rows):
            raise Problem("这些笔记已有请求，请先核对现有反馈。")
        now = int(time.time())
        expires = now + 600
        record = dict(deck_id=service.allowed_deck, model_id=mid, reason=reason, note=note,
                      targets=[[r["note_id"], r["revision"]] for r in rows])
        _table(db)
        db.execute("DELETE FROM feedback_grants WHERE expires<=?", (now,))
        db.execute("INSERT INTO feedback_grants VALUES (?,?,?)", (key, expires, json.dumps(record)))
        h = handoffs.issue(db, service, "feedback", ident, None, expires, discover, scoped=True)
    return dict(id=ident, count=len(rows), deck_id=record["deck_id"], model_id=mid,
                reason=reason, note=note, expires_at=expires, handoff=h)


def revoke(service, ident):
    with service._transaction() as db:
        _table(db)
        removed = db.execute("DELETE FROM feedback_grants WHERE key=?", (_key(service, ident),)).rowcount
        if removed:
            handoffs.retire(db, "feedback", ident)
        return bool(removed)


def _current(service, db, ident, session):
    if service.session != session or not service.allowed_deck:
        raise Problem(_EXPIRED)
    key = _key(service, ident)
    _table(db)
    saved = db.execute("SELECT expires,body FROM feedback_grants WHERE key=?", (key,)).fetchone()
    if not saved or saved[0] <= time.time():
        raise Problem(_EXPIRED)
    record = json.loads(saved[1])
    mid, rows = _selected(service, db, [n for n, _ in record["targets"]])
    if (mid != record["model_id"] or record["targets"] != [[r["note_id"], r["revision"]] for r in rows]
            or service.allowed_deck != record["deck_id"] or _key(service, ident) != key
            or time.time() >= saved[0]):
        raise Problem("笔记、模板或授权已变化。请重新选中并核对原卡。")
    return key, record, rows, saved[0]


def read(service, req):
    if req["op"] != "project" or req["action"] != "feedback":
        raise Problem("请选择改进原卡请求。")
    with service._guarded() as db:
        req = handoffs.resolve(db, service, req)
        _keys(req, ("op", "action", "id", "session"))
        _, record, rows, expires = _current(service, db, req["id"], req["session"])
    record.pop("targets")
    return dict(record, id=req["id"], selected=rows, expires_at=expires, kind=service.target.plan.kind,
                guidance="只提供现有文字和摘录，未核实原件或图片。来源缺失时注明需核对，保留用户助记。"
                         "提交时带 feedback 编号、原 note_id 和 revision。" + _STRUCTURE)


def _check_changes(req, key, allowed):
    changes = req.get(key)
    if "source" in req or "project" in req or not isinstance(changes, list):
        raise Problem(_STRUCTURE)
    for patch in changes:
        if not isinstance(patch, dict) or patch.keys() - allowed:
            raise Problem(_STRUCTURE)
    return changes


def validate_revision(req):
    _check_changes(req, "changes", _FIELDS | {"id", "selected"})


def validate(service, db, req, *, expiry=None):
    """Consume inside submit's transaction. A failed submit retains the grant."""
    key, record, _, until = _current(service, db, req["feedback"], req["session"])
    if expiry is not None:
        expiry.append(until)
    changes = _check_changes(req, "items", _FIELDS | {"id", "note_id", "revision"})
    if not changes or any(req.get(k) != record[k] for k in ("deck_id", "model_id")):
        raise Problem("请保留原笔记类型和牌组，并只提交选中的笔记。")
    remaining = dict(record["targets"])
    for patch in changes:
        nid = patch.get("note_id")
        if (type(nid) is not int or nid not in remaining or remaining.pop(nid) != patch.get("revision")
                or not (_FIELDS & patch.keys())):
            raise Problem("请仅对选中笔记的当前版本提交一次最小修改，保留原 note_id 和 revision。")
    db.execute("DELETE FROM feedback_grants WHERE key=?", (key,))
    handoffs.retire(db, "feedback", req["feedback"])
    return dict(reason=record["reason"], note=record["note"], count=len(changes))
