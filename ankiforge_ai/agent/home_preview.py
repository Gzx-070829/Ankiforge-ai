"""One local headline for the workbench. No transport, document or collection access."""
from __future__ import annotations

import re
import secrets

from .collection import Problem, digest


STALE = "接续目标或问法已变化。请保留文字，回到 Anki 重新核对课程与牌组。"


class RouteChanged(Problem):
    """The observed target changed. Retire this check even when the draft rolls back."""
    def __init__(self, library, check):
        super().__init__(STALE)
        self.library, self.check = library, check


def _headline(text):
    # This is an orientation cue, never an alternative renderer. Only
    # simplify unambiguous inline delimiters and a few common operators.
    if not text or "{{" in text or "[sound:" in text.lower():
        return ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    first = lines[0]
    if len(first) < 11 and not first.endswith(("?", "？")) and len(lines) > 1:
        first += " " + lines[1]
    first = re.split(r"(?<=[？?])", first, maxsplit=1)[0]
    for token, readable in ((r"\(", ""), (r"\)", ""), (r"\[", ""), (r"\]", ""),
                            (r"\ast ", " ∗ "), (r"\times ", " × "), (r"\cdot ", " · ")):
        first = first.replace(token, readable)
    if "\\" in first:
        first = first.split("\\", 1)[0].rstrip(" ({=")
        if len(first) < 5:
            return ""
        first += "…"
    return " ".join(first.split())[:140]


def completed(item):
    # Position is the cursor, not an answer. Old or incomplete receipts may
    # be displayed, but must not be used to advance the learner.
    total = item.get("total")
    position = item.get("position")
    return (item.get("state") == "draft" and type(total) is int and total > 0
            and type(position) is int and 1 <= position <= total
            and type(item.get("seen")) is int and item["seen"] == total
            and type(item.get("prior")) is int and item["prior"] > 0
            and item.get("prior") == item.get("version") and item.get("changed_count") == 0
            and item.get("conflict") is False and item.get("changed") is False)


def can_continue(row):
    """A write receipt can start new work, never resume the old trial."""
    return row.get("state") == "done" or completed(row)


def priority(row):
    if row["state"] in ("uncertain", "writing", "partial"):
        return 4
    if row["state"] != "draft":
        return 0
    if row["conflict"] or row["changed"]:
        return 3
    return 1 if completed(row) else 2


def priority_pair(entries, resume):
    """The workbench, the question preview and the wire check use one ordering."""
    plans = {(True, row["id"]): row for row in entries}

    def rank(key):
        row = resume[key]
        return priority(row), max(row["updated"], plans.get(key, {}).get("updated", 0))

    active = max(resume, key=rank, default=None)
    if active and rank(active)[0]:
        return active
    pending = next((k for k in plans if k not in resume and not plans[k]["paused"]), None)
    return pending or max((k for k in resume if resume[k]["state"] == "done"), key=rank, default=None)


def opening(db, library, key, resume):
    """Use the same activity order as the studio. Fetch a single bounded fragment."""
    if key in resume:
        row = resume[key]
        if row["state"] != "draft" or row["changed"] or row["total"] == 0:
            return {}
        ident = row["id"]
        # Reverse, cloze and mask questions cannot safely use their raw
        # front as a prompt. Never select an answer, image, memo or citation.
        cursor = db.execute("SELECT json_extract(body,'$.trial.cursor') FROM editor WHERE id=?", (ident,)).fetchone()
        item, _, side = ((cursor[0] if cursor else "") or "").rpartition("/")
        if side and side != "0":
            return {}
        match = db.execute(
            "SELECT json_extract(i.value,'$.id'), substr(json_extract(i.value,'$.front'),1,280) "
            "FROM tasks t, json_each(t.body,'$.items') i WHERE t.id=? "
            "AND json_extract(t.body,'$.collection')=? AND json_extract(t.body,'$.version')=? "
            "AND json_extract(t.body,'$.state')='draft' AND json_extract(t.body,'$.kind') "
            "IN ('basic','reverse','optional_reverse') AND (?='' OR json_extract(i.value,'$.id')=?) "
            "AND json_extract(i.value,'$.selected') AND NOT coalesce(json_extract(i.value,'$.duplicate'),0) "
            "LIMIT 1", (ident, library, row["version"], item, item)).fetchone()
        if not match:
            return {}
        edits = dict(db.execute(
            "SELECT json_extract(o.value,'$.field'),substr(json_extract(o.value,'$.value'),1,280) "
            "FROM editor e,json_each(e.body,'$.edits') o "
            "WHERE e.id=? AND json_extract(e.body,'$.version')=? AND json_extract(o.value,'$.id')=? "
            "AND json_extract(o.value,'$.field') IN ('front','selected') LIMIT 2",
            (ident, row["version"], match[0])))
        if edits.get("selected") == "0":
            return {}
        return dict(pair=key, text=_headline(edits.get("front", match[1])))

    if not key:
        return {}
    # Never reopen an external reference or show an omitted section.
    material = db.execute(
        "SELECT substr(m.text,1,280) FROM learning l, json_each(l.body,'$.sections') s "
        "JOIN material m ON m.project=l.id AND m.section=json_extract(s.value,'$.id') "
        "WHERE l.library=? AND l.id=? AND json_extract(s.value,'$.selected') AND m.text<>'' LIMIT 1",
        (library, key[1])).fetchone()
    return dict(pair=key, text=_headline(material[0]) if material else "")


def _selected(target, decks, deck):
    # Ordinary preparation can offer a fallback when the learner selects a
    # filtered deck. A continuation requires the actual desktop selection.
    active = getattr(target, "active_deck_id", None)
    return decks["deck_id"] == deck and (active is None or active() == deck)


def course_action(db, service, pair, resume, *, decks=None, desktop=False):
    """Local navigation only. Never reuse a previous grant, topic or rule body in a new chat."""
    from . import guidance, handoffs, learning_library, personal

    row = resume.get(pair)
    if not row or row["state"] not in ("draft", "done") or not row["course"]:
        return {}
    library, deck = service.target.identity, row["deck_id"]
    if not deck or personal.binding(db, library, deck)[0] != row["course"]:
        return dict(status="access", pair=pair)
    # Resolve new work for exactly this deck. A plan's grant and task
    # overrides do not authorize a future batch or its source material.
    values = db.execute(
        "SELECT json_extract(body,'$.method'),json_extract(body,'$.origin_rules.options.direction'),"
        "json_extract(body,'$.origin_rules.options.topic') FROM tasks WHERE id=? "
        "AND json_extract(body,'$.collection')=?", (row["id"], library)).fetchone()
    if not values:
        return {}
    method, direction, topic = values
    opts = {"deck_id": deck, "method": method}
    if direction:
        opts["direction"] = direction
    if topic:
        opts["topic"] = topic
    decks = decks or personal.decks(service.target)
    if not _selected(service.target, decks, deck):
        return dict(status="deck", pair=pair)
    try:
        current, record = guidance.quick(service, db, opts, caps=decks)
    except Problem:
        return dict(status="access", pair=pair)
    scopes = {item["scope"] for item in current["active"]}
    if "once" in scopes:
        status = "once"
    elif "course" in scopes:
        status = "active"
    elif record["paused"]:
        status = "skip"
    elif any(not r["enabled"] for r in personal.assignments(db, library, row["course"])):
        status = "check"
    else:
        status = "ordinary"
    result = dict(pair=pair, status=status, method=method, stamp=current["use"]["stamp"])
    eligible = status in ("active", "once") or (status == "ordinary" and row["state"] == "done")
    if eligible and can_continue(row):
        deck_name = next(d["name"] for d in decks["decks"] if d["id"] == deck)
        course_name = learning_library._get(db, library, row["course"])["name"]
        # Keep one local comparison value, never a material grant. Only the
        # desktop can renew it after an observed change or a new draft.
        context = digest([result, row, handoffs._scope(service), course_name, deck_name])
        saved = db.execute("SELECT token FROM course_window WHERE library=? AND context=?",
                           (library, context)).fetchone()
        if not saved and not desktop:
            return result
        check = saved[0] if saved else secrets.token_hex(8)
        if not saved:
            db.execute("INSERT OR REPLACE INTO course_window VALUES(?,?,?)", (library, context, check))
        result.update(deck_id=deck, deck_name=deck_name, course_name=course_name, course_check=check,
                      rules=[(r["id"], r["version"], r["scope"]) for r in current["active"]])
    return result


def _current(db, service, decks):
    from . import projects

    library = service.target.identity
    entries = projects.recent(db, library, session=service.session)
    rows = service._resume(db, library, entries, service._recent_tasks(db, library))
    live = course_action(db, service, priority_pair(entries, rows), rows, decks=decks)
    if "course_check" not in live:
        saved = db.execute("SELECT token FROM course_window WHERE library=?", (library,)).fetchone()
        if saved:
            raise RouteChanged(library, saved[0])
        raise Problem(STALE)
    return live


def _bind_use(live, result):
    if (set(result["use"]) - {"stamp", "direction", "topic"}
            or not result["course_applied"] or result["deck_id"] != live["deck_id"]
            or result["method"] != live["method"] or
            [(r["id"], r["version"], r["scope"]) for r in result["active"]] != live["rules"]):
        raise Problem(STALE)
    # Same wire shape as ordinary prepare, but stripping fields or changing a
    # topic cannot turn this receipt into a reusable ordinary submission.
    result["use"]["stamp"] = digest(["continuation", live["course_check"], result["use"]["stamp"]])


def continue_course(db, service, data, decks):
    """Match the current lesson without sharing any task text or identifiers."""
    from . import guidance
    from .inputs import _keys

    _keys(data, ("deck_id", "course_check"), ("method", "direction", "topic"))
    check = data["course_check"]
    if type(data["deck_id"]) is not int or not isinstance(check, str) or not re.fullmatch("[a-f0-9]{16}", check):
        raise Problem(STALE)
    live = _current(db, service, decks)
    if (check != live["course_check"] or data["deck_id"] != live["deck_id"]
            or data.get("method", live["method"]) != live["method"]):
        raise Problem(STALE)
    # Resolve with the caller's own topic. Never put the old task's topic,
    # goal or materials into the new tool response.
    args = {k: v for k, v in data.items() if k != "course_check"}
    args["method"] = live["method"]
    result, _ = guidance.quick(service, db, args, caps=decks)
    _bind_use(live, result)
    result["continuation_version"] = 1
    return result


def recheck(db, service, decks, context):
    """Reconstruct a checked use in the same transaction that will store the new draft."""
    live = _current(db, service, decks)
    _bind_use(live, context)
    return live["course_check"]


def after_preview(db, service, task, checked_deck):
    """SQLite protects source edits. The active deck and a trial timer can still change."""
    from . import personal

    decks = personal.decks(service.target)
    rules = task["origin_rules"]
    once = any(r["scope"] == "once" for r in rules["active"])
    if (not _selected(service.target, decks, task["deck_id"]) or checked_deck not in decks["decks"]
            or once and not personal.trial_applied(db, service.session, task)):
        raise RouteChanged(task["collection"], rules["continued_from"])
