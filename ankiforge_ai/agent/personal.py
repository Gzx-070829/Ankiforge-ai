"""Anki-only choices. Deck routing, reading notes and sharing a project are separate."""
from __future__ import annotations

import json
import secrets
import time

from . import learning_library as ll
from .collection import Problem, digest
from .preferences import parse
from .study_plan import count, value


def schema(db):
    db.execute("CREATE TABLE IF NOT EXISTS course_decks("
               "library TEXT, deck INTEGER, course TEXT, enabled INTEGER, share INTEGER, nonce TEXT,"
               "PRIMARY KEY(library,deck))")
    db.execute("CREATE TABLE IF NOT EXISTS course_methods("
               "library TEXT, course TEXT, id TEXT, version TEXT, enabled INTEGER, direction TEXT, topic TEXT,"
               "PRIMARY KEY(library,course,id))")
    db.execute("CREATE TABLE IF NOT EXISTS local_rules("
               "library TEXT, id TEXT, version TEXT, direction TEXT, topic TEXT,"
               "PRIMARY KEY(library,id,version))")
    db.execute("CREATE TABLE IF NOT EXISTS removed_rule_revision("
               "library TEXT, id TEXT, revision INTEGER, PRIMARY KEY(library,id))")
    db.execute("CREATE TABLE IF NOT EXISTS method_epoch("
               "library TEXT, course TEXT, nonce TEXT, PRIMARY KEY(library,course))")
    db.execute("CREATE TABLE IF NOT EXISTS skip_next("
               "library TEXT, deck INTEGER, course TEXT, method TEXT, lease TEXT, expires REAL, body TEXT,"
               "PRIMARY KEY(library,deck,course,method))")
    db.execute("CREATE TABLE IF NOT EXISTS try_method("
               "library TEXT, deck INTEGER, lease TEXT, expires REAL, course TEXT, body TEXT,"
               "PRIMARY KEY(library,deck))")


def bump(db, library, course=""):
    db.execute("INSERT OR REPLACE INTO method_epoch VALUES(?,?,?)", (library, course, secrets.token_hex(12)))


def _withdraw(db, library, course="", *, route_deck=None):
    """Retire affected grants atomically. Keep plans, project versions and drafts intact."""
    from . import handoffs
    where = "library=? AND json_type(body, '$._access')='object'"
    args = [library]
    if route_deck is not None:
        where += " AND json_extract(body, '$._deck')=? AND json_extract(body, '$._route')<>''"
        args.append(route_deck)
    elif course:
        where += " AND json_extract(body, '$._course')=?"
        args.append(course)
    else:
        # Agent-created projects follow connection-wide defaults. A desktop
        # grant is limited to the brief that the learner actually saw.
        where += " AND json_type(body, '$._access.handoff')='object'"
    for ident, in db.execute("SELECT id FROM learning WHERE " + where, args).fetchall():
        handoffs.retire(db, "project", ident)
        db.execute("UPDATE learning SET body=json_set(json_remove(body,'$._access'),"
                   "'$.waiting',json('false')) WHERE id=?", (ident,))


def invalidate_general(db, library):
    bump(db, library)
    _withdraw(db, library)


def epoch(db, library, course):
    return [row[0] for row in db.execute(
        "SELECT nonce FROM method_epoch WHERE library=? AND course IN ('',?) ORDER BY course", (library, course))]


def decks(target):
    if hasattr(target, "deck_choices"):
        return target.deck_choices()
    caps = target.capabilities() if hasattr(target, "capabilities") else {}
    return dict(deck_id=caps.get("deck_id"), decks=caps.get("decks") or
                ([dict(id=caps["deck_id"], name=getattr(target, "deck", "当前牌组"))] if caps.get("deck_id") else []))


def deck_number(options, caps):
    if "deck" in options and "deck_id" in options:
        raise Problem("只指定一次目标牌组，请用牌组名或 deck_id。")
    if "deck" in options:
        name = value(options["deck"], 300)
        found = [d["id"] for d in caps["decks"] if d["name"] == name]
        if len(found) != 1:
            raise Problem("未找到唯一匹配的普通牌组。用 capabilities 查看牌组全名与编号。")
        return found[0]
    did = count(options.get("deck_id", caps.get("deck_id")), 1, 2**63-1)
    if not any(d["id"] == did for d in caps["decks"]):
        raise Problem("牌组已变更，请重新选择普通牌组。")
    return did


def local_default(db, library, did):
    # Local preselection never authorizes the assistant to inspect a course.
    row = db.execute("SELECT b.course FROM course_decks b JOIN learning_profiles p "
                     "ON p.library=b.library AND p.id=b.course WHERE b.library=? AND b.deck=? "
                     "AND b.enabled AND p.enabled", (library, did)).fetchone()
    return row[0] if row else ""


def binding(db, library, did):
    row = db.execute("SELECT course,enabled,share,nonce FROM course_decks WHERE library=? AND deck=?",
                     (library, did)).fetchone()
    if row and row[1] and row[2] and ll._get(db, library, row[0])["enabled"]:
        return row[0], row[3]
    return "", ""


def bind(db, library, target, *, deck_id, course, enabled, share):
    did = count(deck_id, 1, 2**63-1)
    if type(enabled) is not bool or type(share) is not bool:
        raise Problem("请单独确认课程的使用范围与分享许可。")
    if course:
        deck_number(dict(deck_id=did), decks(target))
        ll._get(db, library, course)
        db.execute("INSERT OR REPLACE INTO course_decks VALUES (?,?,?,?,?,?)",
                   (library, did, course, enabled, share, secrets.token_hex(12)))
    else:
        db.execute("DELETE FROM course_decks WHERE library=? AND deck=?", (library, did))
    _withdraw(db, library, route_deck=did)
    db.execute("DELETE FROM try_method WHERE library=? AND deck=?", (library, did))
    db.execute("DELETE FROM skip_next WHERE library=? AND deck=?", (library, did))
    return dict(deck_id=did, course=course, enabled=enabled, share=share)


def assignments(db, library, course=None):
    return [dict(course=c, id=k, version=v, enabled=bool(e), direction=d, topic=t)
            for c, k, v, e, d, t in db.execute(
                "SELECT course,id,version,enabled,direction,topic FROM course_methods"
                " WHERE library=? AND (? IS NULL OR course=?) ORDER BY rowid", (library, course, course))]


def assign(db, library, *, course, id, version, enabled, direction=None, topic=None):
    if not course or type(enabled) is not bool:
        raise Problem("请先选择一门课，再决定启用范围。")
    ll._get(db, library, course)
    if not any(p["id"] == id and p["version"] == version for p in ll._packs(db, library)):
        raise Problem("方法版本已变化，请刷新后重试。")
    saved = db.execute("SELECT direction,topic FROM local_rules WHERE library=? AND id=? AND version=?",
                       (library, id, version)).fetchone()
    if not saved:
        saved = db.execute("SELECT direction,topic FROM course_methods WHERE library=? AND course=? AND id=?",
                           (library, course, id)).fetchone() or ("", "")
    direction = parse(dict(direction=saved[0] if direction is None else direction))["direction"]
    topic = value(saved[1] if topic is None else topic, 60, optional=True)
    db.execute("INSERT OR REPLACE INTO course_methods VALUES(?,?,?,?,?,?,?)",
               (library, course, id, version, enabled, direction, topic))
    bump(db, library, course)
    _withdraw(db, library, course)
    return dict(course=course, id=id, version=version, enabled=enabled, direction=direction, topic=topic)


def unassign(db, library, *, course, id):
    db.execute("DELETE FROM course_methods WHERE library=? AND course=? AND id=?", (library, course, id))
    bump(db, library, course)
    _withdraw(db, library, course)


def state(db, library, target):
    data = ll.local(db, library)
    owned = {(i, v): (d, t) for i, v, d, t in db.execute(
        "SELECT id,version,direction,topic FROM local_rules WHERE library=?", (library,))}
    for pack in data["packages"]:
        if (pack["id"], pack["version"]) in owned:
            direction, topic = owned[pack["id"], pack["version"]]
            pack.update(personal=True, direction=direction, topic=topic)
    links = [dict(deck_id=d, course=c, enabled=bool(e), share=bool(s)) for d, c, e, s in db.execute(
        "SELECT deck,course,enabled,share FROM course_decks WHERE library=? ORDER BY deck", (library,))]
    return dict(data, **decks(target), bindings=links, assignments=assignments(db, library))


def skipped(db, library, session, did, course, method):
    row = db.execute("SELECT body FROM skip_next WHERE library=? AND deck=? AND course=? AND method=? "
                     "AND lease=? AND expires>?", (library, did, course, method, digest(session), time.time())).fetchone()
    return json.loads(row[0]) if row else []


def skip_next(db, library, session, did, course, method, keys):
    db.execute("DELETE FROM skip_next WHERE library=? AND deck=? AND course=? AND method=?",
               (library, did, course, method))
    if keys:
        db.execute("INSERT INTO skip_next VALUES(?,?,?,?,?,?,?)",
                   (library, did, course, method, digest(session), time.time() + 600, json.dumps(keys)))


def trial(db, library, session, deck_id, *, applied_to=""):
    row = db.execute("SELECT body,course FROM try_method WHERE library=? AND deck=? AND lease=? AND expires>?",
                     (library, deck_id, digest(session), time.time())).fetchone()
    if row:
        package = json.loads(row[0])
        if package.pop("_applied_to", "") == applied_to:
            return package, row[1]
    return None, ""


def mark_tried(db, library, session, task, *, applied_to=""):
    # One accepted draft spends the trial. The same connection can still
    # promote that particular rule until the original ten minute deadline.
    pack, _ = trial(db, library, session, task["deck_id"], applied_to=applied_to)
    if pack:
        pack["_applied_to"] = task["id"]
        db.execute("UPDATE try_method SET body=? WHERE library=? AND deck=? AND lease=?",
                   (json.dumps(pack, ensure_ascii=False), library, task["deck_id"], digest(session)))


def trial_applied(db, session, task):
    if not any(r["scope"] == "once" for r in task.get("origin_rules", {}).get("active", [])):
        return None
    result, _ = trial(db, task["collection"], session, task["deck_id"], applied_to=task["id"])
    return result


def purge_expired(db):
    now = time.time()
    for table in ("try_method", "skip_next"):
        db.execute(f"DELETE FROM {table} WHERE expires<=?", (now,))


def cancel_trial(db, library, *, deck_id):
    db.execute("DELETE FROM try_method WHERE library=? AND deck=?", (library, deck_id))


def remember(db, library, service, *, lifetime, name, method, scope, instructions, exceptions, course="",
             deck_id=None, previous="", version="", direction="", topic="", example=None, solo=False):
    """Only the reviewed rule is persisted. No implicit use of a draft, reason or source."""
    if lifetime not in ("course", "once") or (lifetime == "course" and not course):
        raise Problem("请先选课程，或只试用一次。")
    if course and not ll._get(db, library, course)["enabled"]:
        raise Problem("这门课已暂停，请先启用或选择另一门课。")
    direction = parse(dict(direction=direction))["direction"]
    topic = value(topic, 60, optional=True)
    key, current = "mine." + secrets.token_hex(9), "1.0.0"
    if previous:
        if (lifetime != "course" or not db.execute(
                "SELECT 1 FROM local_rules WHERE library=? AND id=? AND version=?",
                (library, previous, version)).fetchone()):
            raise Problem("请从本人确认的课程方法开始编辑。")
        key = previous
        if example is None:
            example = next((p["example"] for p in ll._packs(db, library)
                            if (p["id"], p["version"]) == (previous, version)), "")
        versions = db.execute("SELECT version FROM learning_methods WHERE library=? AND id=?",
                              (library, key))
        last = max(int(r[0].split(".")[-1]) for r in versions)
        retired = db.execute("SELECT revision FROM removed_rule_revision WHERE library=? AND id=?",
                             (library, key)).fetchone()
        current = f"1.0.{max(last, retired[0] if retired else 0) + 1}"
    pack = ll.decode(json.dumps(dict(
        schema=1, id=key, name=name, version=current, method=method, scope=scope, instructions=instructions,
        source="本人在本机确认的出题方法" if lifetime == "course" else "本次试用",
        inputs="本次学习目标与允许使用的材料", exceptions=exceptions,
        avoid="跳过学习者指定的关键一步", example=example or "未留示例",
        check="换一个同类情境，判断能否区分原先的误解。"), ensure_ascii=False))
    if lifetime == "once":
        deck_number(dict(deck_id=deck_id), decks(service.target))
        if solo:
            # One pending choice per deck. Don't silently replace an unspent
            # rule. The learner can cancel it from the existing rules view.
            pending, _ = trial(db, library, service.session, deck_id)
            if pending:
                raise Problem("已有待试的问法，请先用完或在「本次要求」中取消。")
            pack["_solo"] = True
        # A short-lived invitation to use this one rule on the next request for this deck.
        # It does not grant access to any course, old notes or underlying material.
        pack.update(direction=direction, topic=topic)
        db.execute("DELETE FROM try_method WHERE library=? AND (expires<=? OR lease<>?)",
                   (library, time.time(), digest(service.session)))
        db.execute("INSERT OR REPLACE INTO try_method VALUES(?,?,?,?,?,?)",
                   (library, deck_id, digest(service.session), time.time() + 600, course,
                    json.dumps(pack, ensure_ascii=False)))
        return dict(pack, lifetime="once", deck_id=deck_id)
    ll._install(db, library, json.dumps(pack, ensure_ascii=False))
    db.execute("INSERT INTO local_rules VALUES(?,?,?,?,?)", (library, key, current, direction, topic))
    assign(db, library, course=course, id=key, version=current, enabled=True, direction=direction, topic=topic)
    return dict(pack, lifetime="course", personal=True, course=course)


def local(service, db, action, **kw):
    library = service.target.identity
    if action == "state":
        return state(db, library, service.target)
    if action == "bind":
        return bind(db, library, service.target, **kw)
    if action == "remember":
        return remember(db, library, service, **kw)
    if action in ("assign", "unassign", "cancel_trial"):
        return {"assign": assign, "unassign": unassign, "cancel_trial": cancel_trial}[action](db, library, **kw)
    if action == "enable" and kw.get("enabled") and db.execute(
            "SELECT 1 FROM local_rules WHERE library=? AND id=? AND version=?",
            (library, kw["id"], kw["version"])).fetchone():
        raise Problem("本人保存的经验只对所选课程生效。请在本课启用。")
    prior = ll._get(db, library, kw["course"]) if action == "save" and kw["course"] is not None else None
    if action == "remove":
        for course, in db.execute("SELECT DISTINCT course FROM course_methods WHERE library=? AND id=? AND version=?",
                                  (library, kw["id"], kw["version"])).fetchall():
            _withdraw(db, library, course)
    result = ll.local(db, library, action, **kw)
    if action == "delete":
        for table in ("course_decks", "course_methods", "try_method", "skip_next"):
            db.execute(f"DELETE FROM {table} WHERE library=? AND course=?", (library, kw["course"]))
    if action == "remove":
        # Skip receipts and old drafts use (id, version). Keep a high water
        # mark for editable methods, never a copy of the deleted instructions.
        params = (library, kw["id"], kw["version"])
        removed = db.execute("DELETE FROM local_rules WHERE library=? AND id=? AND version=?", params)
        if removed.rowcount:
            if db.execute("SELECT 1 FROM local_rules WHERE library=? AND id=?", params[:2]).fetchone():
                db.execute("INSERT INTO removed_rule_revision VALUES (?,?,?) ON CONFLICT(library,id) "
                           "DO UPDATE SET revision=max(revision,excluded.revision)",
                           (*params[:2], int(kw["version"].split(".")[-1])))
            else:
                db.execute("DELETE FROM removed_rule_revision WHERE library=? AND id=?", params[:2])
        db.execute("DELETE FROM course_methods WHERE library=? AND id=? AND version=?", params)
        # A later local import can have the same public id and version. Its
        # next use must not consume a skip meant for the removed rule.
        for rowid, body in db.execute("SELECT rowid,body FROM skip_next WHERE library=?", (library,)).fetchall():
            keys = json.loads(body)
            if list(params[1:]) in keys:
                keys.remove(list(params[1:]))
                if keys:
                    db.execute("UPDATE skip_next SET body=? WHERE rowid=?", (json.dumps(keys), rowid))
                else:
                    db.execute("DELETE FROM skip_next WHERE rowid=?", (rowid,))
    if action in ("save", "append_suggestion", "enable", "remove", "delete"):
        course = result["id"] if action in ("save", "append_suggestion") else kw.get("course", "")
        # A temporary pause blocks pickup, without extending a lease. Changing
        # content (even during a pause) permanently retires that grant.
        if not course:
            invalidate_general(db, library)
        else:
            bump(db, library, course)
            if action != "save" or prior and (prior["name"], prior["options"]) != (result["name"], result["options"]):
                _withdraw(db, library, course)
    return result
