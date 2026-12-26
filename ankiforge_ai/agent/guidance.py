"""One read-only teaching context. Never authorize collection search or material access here.

Only an explicit deck lookup or the desktop's project selection can select a course.
The use token is a consistency check, not a credential. Every request is resolved again.
"""
from __future__ import annotations

from . import learning_library as ll, personal
from .collection import Problem, digest
from .inputs import _keys
from .preferences import language_codes, overlay, parse
from .study_plan import value

PURPOSES = {
    "exam": ("考前速练", "short", "优先练适用条件、易混点和必要得分步骤。保留单位和前提。"),
    "understand": ("从头理解", "detailed", "从没懂的一步入手，交代符号含义和直觉。用改变一个条件的变式自查，保留必要前提。"),
}
OPTIONS = ("direction", "purpose", "omit", "topic", "languages")
TARGET = ("deck_id", "deck")
CACHE = ("known_versions", "stamp")
STALE = "本次出题要求或授权已变化。保留现稿，先重新获取本次要求，对照差异再决定是否重做。"
ROUTE_LOST = "这门课的授权或默认牌组已变化。请在 Anki 核对课程和材料，按本次需要重新交接。"


def controls(raw):
    """No caller-specified course identifier, example, note, document or library."""
    _keys(raw, (), OPTIONS)
    chosen = {}
    if "languages" in raw:
        chosen["languages"] = language_codes(raw["languages"])
    if "direction" in raw:
        chosen.update(parse(dict(direction=raw["direction"])))
    if "purpose" in raw:
        if raw["purpose"] not in tuple(PURPOSES):
            raise Problem("请选择考前速练或从头理解。")
        chosen["purpose"] = raw["purpose"]
    if "topic" in raw:
        chosen["topic"] = value(raw["topic"], 80, optional=True)
    if "omit" in raw:
        omit = raw["omit"]
        if not isinstance(omit, list) or len(omit) > 64 or not all(isinstance(k, str) and 1 <= len(k) <= 48 for k in omit):
            raise Problem("本次跳过的方法请用编号列表。")
        chosen["omit"] = sorted(set(omit))
    return chosen


def _pick(data, keys):
    return {k: data[k] for k in keys if k in data}


def apply_mode(settings, options):
    prefs = settings["preferences"]
    if "languages" in options:
        prefs.update(overlay(prefs, {"languages": options["languages"]}))
    if "direction" in options:
        prefs["direction"] = options["direction"]
    if "purpose" in options:
        prefs["detail"] = PURPOSES[options["purpose"]][1]


def _rules(db, library, course, method, direction, topic, omit, one_off, explicit_topic):
    packages = {(p["id"], p["version"]): p for p in ll._packs(db, library) if p["method"] == method}
    enabled = {k: (p, "global") for (k, _), p in packages.items() if p["enabled"]}

    needs = set()

    def suitable(row):
        # Let an assistant supply a missing dimension from the authorized prompt,
        # without disclosing which topics, directions or methods are on file.
        if row["id"] in omit or row["direction"] and direction and row["direction"] != direction:
            return False
        missing_topic = bool(row["topic"] and row["topic"].casefold() not in topic.casefold())
        if missing_topic and explicit_topic:
            return False
        missing_direction = bool(row["direction"] and not direction)
        if missing_direction:
            needs.add("direction")
        if missing_topic:
            needs.add("topic")
        return not (missing_direction or missing_topic)

    for row in personal.assignments(db, library, course) if course else ():
        ident = row["id"]
        enabled.pop(ident, None)  # explicit exclusion also overrides a global copy
        method_pack = packages.get((ident, row["version"]))
        if row["enabled"] and method_pack and suitable(row):
            enabled[ident] = method_pack, "course"
    if one_off and one_off["method"] == method and suitable(one_off):
        # An explicit one-question replacement must not combine two
        # competing instructions. Inapplicable trials stay pending.
        if one_off.get("_solo"):
            enabled.clear()
            needs.clear()
        enabled[one_off["id"]] = (one_off, "once")
    pairs = [(_pick(p, ("id", "name", "version")) | dict(scope=scope), p)
             for k, (p, scope) in enabled.items() if k not in omit]
    return pairs, sorted(needs)


def _instructions(pack):
    scope = pack["scope"].rstrip("。；")
    return (f'适用于{scope}。{pack["instructions"]}\n'
            f'检查：{pack["check"]}\n限制：{pack["exceptions"]}')


def _resolve(db, library, session, *, did=None, course="", nonce="", base=None,
             options=None, known=None, stamp=None, project="", legacy=False, access=None):
    options = controls(options or {})
    settings = {**base, "preferences": dict(base["preferences"])}
    apply_mode(settings, options)
    method = settings["method"]
    direction = settings["preferences"].get("direction", "")
    topic = options.get("topic") or settings["goal"]
    trial, bound = personal.trial(db, library, session, did)
    if (bound and bound != course) or (trial and access and trial["id"] != access.get("trial")):
        trial = None
    if access and access.get("omit_guidance"):
        pairs, needs = [], []
    else:
        pairs, needs = _rules(db, library, course, method, direction, topic, options.get("omit", ()),
                              trial, bool(options.get("topic")))
    skip = personal.skipped(db, library, session, did, course, method) if did else []
    paused = [short for short, _ in pairs if [short["id"], short["version"]] in skip]
    # Expiration of a skip may restore a rule for the next request, but
    # cannot broaden a project already shared without that rule.
    withheld = (access or {}).get("skipped", ())
    pairs = [(short, pack) for short, pack in pairs
             if short not in paused and [short["id"], short["version"]] not in withheld]
    active = [short for short, _ in pairs]
    # Never use a client-provided version number alone to skip a private rule.
    # A content fingerprint also catches delete+reimport of the same method version.
    if known is None:
        known = {}
    if (not isinstance(known, dict) or len(known) > 128 or
            not all(isinstance(v, str) and len(v) <= 32 for v in known.values())):
        raise Problem("请用方法编号与版本号的对应表说明已读方法。")
    signature = digest([library, did, course, nonce, personal.epoch(db, library, course),
                        settings, options, [(short, _instructions(p)) for short, p in pairs]])
    marker = digest([session, signature, project, trial["id"] if trial else "", skip])
    reusable = stamp == marker
    rules = [dict(short, instructions=_instructions(p)) for short, p in pairs
             if not ((reusable or legacy and short["scope"] == "global" and stamp is None)
                     and known.get(short["id"]) == short["version"])]
    out = dict(settings, deck_id=did, course_applied=bool(course), active=active, methods=rules,
               use=dict(stamp=marker, **options), cache_matched=reusable)
    if "languages" in settings["preferences"]:
        out["languages"] = settings["preferences"]["languages"]
        inherited = base["preferences"].get("languages", {})
        changes = [k for k, v in out["languages"].items() if k in inherited and inherited[k] != v]
        if changes:
            out["language_overrides"] = changes
    if needs:
        out["needs"] = needs
    if "purpose" in options:
        out["practice_hint"] = PURPOSES[options["purpose"]][2]
    # Keep provenance locally, without retaining rule bodies, examples or private reasons.
    record = dict(course=course, deck_id=did, active=active, method=method,
                  fingerprint=signature, options=options, paused=paused)
    return out, record


def quick(service, db, data, *, caps=None, local_course=None):
    _keys(data, (), (*TARGET, "method", *OPTIONS, *CACHE))
    did = personal.deck_number(data, caps or personal.decks(service.target))
    library = service.target.identity
    if local_course is None:
        course, nonce = personal.binding(db, library, did)
    else:
        # Only the offline desktop caller can opt into this route. Never
        # turn a local selection into a grant, even for a single request.
        course = personal.local_default(db, library, did)
        if not course or course != local_course:
            raise Problem("本机课程已暂停或牌组已更换，请在「课程与方法」核对。")
        token, = db.execute("SELECT nonce FROM course_decks WHERE library=? AND deck=? AND course=?",
                            (library, did, course)).fetchone()
        nonce = "desktop:" + token
    base = ll.resolve(db, library, course, dict(preferences=service._profile(db)), _pick(data, ("method",)))
    context, record = _resolve(db, library, service.session, did=did, course=course, nonce=nonce,
                               base=base, options=_pick(data, OPTIONS), known=data.get("known_versions"),
                               stamp=data.get("stamp"))
    if local_course is not None:
        record["local_lesson"] = True
    return context, record


def setup(service, db, req, local):
    """Resolve only once for the initial plan. Keep author overrides for later comparisons."""
    library = service.target.identity
    options = controls(req.get("practice", {}))
    did = None
    external = ""
    if local:
        course = req.get("course", "")
        if course and not ll._get(db, library, course)["enabled"]:
            raise Problem("本课已暂停。请重新启用或选择通用偏好。")
        caps = personal.decks(service.target)
        current = caps["deck_id"]
        if "deck_id" in req:
            did = personal.deck_number(_pick(req, TARGET), caps)
        elif current:
            once, link = personal.trial(db, library, service.session, current)
            if ((course and course == personal.local_default(db, library, current))
                    or (once and link == course)):
                did = current
    elif "deck_id" in req:
        did = personal.deck_number(_pick(req, TARGET), personal.decks(service.target))
        course, external = personal.binding(db, library, did)
    else:
        course = ""
    overrides = _pick(req, ll.DEFAULT)
    base = ll.resolve(db, library, course, dict(preferences=service._profile(db)), overrides)
    apply_mode(base, options)
    return dict(base, _course=course, _route=external, _deck=did, _choices=options,
                _overrides=overrides, _local_target=local, _field_edits=True)


def retarget(service, project, deck_id):
    if not project.get("_local_target") or project["batches"]:
        raise Problem("请在 Anki 发起的任务生成首批前选择目标牌组。")
    # The course is explicitly selected in Anki. A deck change must never
    # select a different course or grant any note access.
    project["_deck"] = (personal.deck_number(dict(deck_id=deck_id), personal.decks(service.target))
                        if deck_id is not None else None)


def legacy_preferences(p):
    # Older desktop forms submitted every populated field on a partial
    # edit. Even a stored override may have been inherited in that version.
    return "_overrides" not in p or bool(p.get("_local_target") and not p.get("_field_edits"))


def require_project(db, p):
    """A wire-created project cannot follow a deck into another course."""
    course = p.get("_course", "")
    if course:
        if not any(c["id"] == course and c["enabled"] for c in ll.catalog(db, p["library"])):
            raise Problem(ROUTE_LOST)
        if p.get("_route") and personal.binding(db, p["library"], p["_deck"]) != (course, p["_route"]):
            raise Problem(ROUTE_LOST)


def inherited(db, p, current):
    """Resolve the same inputs for local planning, sharing, and new batches.

    The template route and capacity belong to a saved plan. A task with no
    override metadata must retain its original fields. New defaults never
    alter an issued batch's goal or the learner's explicit choices.
    """
    settings = _pick(p, ll.DEFAULT)
    if "_overrides" in p:
        fresh = ll.resolve(db, p["library"], p.get("_course", ""),
                           dict(preferences=current or {}), p["_overrides"])
        settings.update(_pick(fresh, ("preferences", "notes", "exclude", "goal")))
    return settings


def project(db, p, session, *, req=None, current=None, include_omitted=False, previewing=False):
    """Return the current applicable rules, without changing saved questions or a plan."""
    req = req or {}
    library, course, did = p["library"], p.get("_course", ""), p.get("_deck")
    require_project(db, dict(p, _route="") if previewing else p)
    defaults = p.get("_choices", {})
    # A status query may narrow a shared brief. Only a local project edit can
    # remove an exclusion, replace a chosen topic or change an explicit direction.
    supplied = controls(req.get("practice", {}))
    options = supplied | defaults
    # Keep explicit learner choices per role. A narrower request may fill
    # gaps but cannot silently change the language of an approved project.
    pinned = p.get("_overrides", {}).get("preferences", {}).get("languages")
    if "languages" in supplied or "languages" in defaults:
        chosen = overlay(supplied, {"languages": pinned} if pinned else {}, defaults)["languages"]
        options["languages"] = chosen
    explicit = p.get("_overrides", {}).get("preferences", {}).get("direction")
    if explicit and "direction" not in defaults:
        options["direction"] = explicit
    if include_omitted:
        options.pop("omit", None)
    elif "omit" in options:
        options["omit"] = sorted(set(defaults.get("omit", ())) | set(supplied.get("omit", ())))
    settings = inherited(db, p, current)
    access = {} if previewing else p.get("_access", {})
    if access.get("omit_guidance"):
        settings.update(preferences={}, notes="", exclude="")
        course, defaults, options = "", {}, {}
    output, record = _resolve(db, library, session, did=did, course=course, nonce=p.get("_route", ""),
                              base=settings, options=options, known=req.get("known_versions"), stamp=req.get("stamp"),
                              project=[p["id"], p["version"], access.get("nonce")],
                              legacy=not p.get("_deck"), access=access)
    record["plan_choices"] = defaults
    requested = supplied.get("languages", {})
    blocked = [k for k, v in requested.items() if output.get("languages", {}).get(k) != v]
    if blocked and not access.get("omit_guidance"):
        output["language_overrides"] = sorted(set(output.get("language_overrides", [])) | set(blocked))
    return output, record


def _draft_context(service, db, p, task, *, previewing=False):
    # Keep a draft-specific clarification while the learner's plan is unchanged.
    # New batches do their own lookup and do not inherit an old topic.
    saved = task.get("origin_rules", {})
    same = saved.get("plan_choices") == p.get("_choices", {})
    req = dict(practice=saved["options"]) if same and "options" in saved else {}
    return project(db, p, service.session, req=req, current=service._profile(db), previewing=previewing)


def preview(service, db, p):
    brief, _ = project(db, p, service.session, current=service._profile(db), previewing=True)
    return brief["use"]["stamp"]


def project_response(service, db, p, req, local, result):
    """Agents see only what the project permits. Native UI may also show the local course."""
    try:
        output, record = project(db, p, service.session, req=req, current=service._profile(db), previewing=local)
    except Problem:
        if not local:
            raise
        result.pop("handoff", None)
        result["guidance_notice"] = ROUTE_LOST
        return result
    rules = output.pop("methods")
    result.update(_pick(output, ("goal", "notes", "preferences", "exclude")))
    info = _pick(output, ("active", "use", "cache_matched", "deck_id", "course_applied", "practice_hint",
                          "needs", "languages", "language_overrides"))
    info["changed"] = bool(p.get("_last_rules") and record["fingerprint"] != p["_last_rules"]["fingerprint"])
    if local:
        result["legacy_preferences"] = legacy_preferences(p)
        result["sharing_preview"] = info["use"]["stamp"]
        result["guidance_omitted"] = result["shared"] and bool(p["_access"].get("omit_guidance"))
        info["pinned_languages"] = p.get("_overrides", {}).get("preferences", {}).get("languages", {})
        if p.get("_local_target") or p.get("_deck"):
            decks = personal.decks(service.target)["decks"]
            info["deck_name"] = next((d["name"] for d in decks if d["id"] == p.get("_deck")), "")
            if p.get("_local_target") and not p.get("batches"):
                info["decks"] = decks
        info["previous"] = p.get("_last_rules", {}).get("active", [])
        info["choices"] = p.get("_choices", {})
        info["methods"] = rules
        info["previous_choices"] = p.get("_last_rules", {}).get("options", {})
        info["preferences"] = output["preferences"]
        info["course_name"] = (ll._get(db, p["library"], p["_course"])["name"]
                               if p.get("_course") else "")
        skipped = info["choices"].get("omit", [])
        info["skipped"] = []
        if skipped:
            full, _ = project(db, p, service.session, include_omitted=True, previewing=True,
                              current=service._profile(db))
            info["skipped"] = [r for r in full["active"] if r["id"] in skipped]
    else:
        result["methods"] = rules
    result["guidance"] = info
    return result


def _validate_use(raw):
    _keys(raw, ("stamp",), OPTIONS)
    if not isinstance(raw["stamp"], str) or len(raw["stamp"]) != 64:
        raise Problem(STALE)
    return controls(_pick(raw, OPTIONS))


def for_submit(service, db, req, project_data=None, *, local_course=None, caps=None):
    """Validate before constructing a task, after the idempotent retry branch."""
    if project_data and project_data.get("_deck") and project_data["_deck"] != req["deck_id"]:
        raise Problem("草稿牌组与本次取用的课程目标不同。请按新目标重新开始。")
    use = req.get("use")
    if use is None and "use" not in req:
        if project_data:
            # Legacy clients still inherit current settings. Record no method receipt.
            context, _ = project(db, project_data, service.session, current=service._profile(db))
            project_data["goal"] = context["goal"]
            return None, context["preferences"]
        return None, {}
    options = _validate_use(use)
    if project_data:
        context, record = project(db, project_data, service.session, req=dict(practice=options),
                                  current=service._profile(db))
    else:
        context, record = quick(service, db, dict(options, deck_id=req["deck_id"], method=req["method"]),
                                local_course=local_course, caps=caps)
        if local_course is None and context["use"] != use:
            # Ordinary receipts are independent of the workbench. A checked
            # receipt must match both the live course and its source lesson.
            from .home_preview import recheck
            record["continued_from"] = recheck(db, service, caps, context)
    prefs = req.get("preferences", {})
    if (context["use"] != use or (record["deck_id"] and record["deck_id"] != req["deck_id"])
            or ("languages" in prefs and overlay(context["preferences"], prefs).get("languages") != context.get("languages"))
            or ("direction" in prefs and context["preferences"].get("direction", "") != prefs["direction"])
            or ("purpose" in options and "detail" in prefs and prefs["detail"] != context["preferences"]["detail"])):
        raise Problem(STALE)
    if project_data:
        project_data["goal"] = context["goal"]
    record.update(confirmed=True)
    return record, context["preferences"]


def local_trial(service, db, req, checked, rule):
    """Attach a desktop-only replacement in the new draft's transaction.

    Validate the *displayed* course and stamp first. Resolve a second time
    with the new choice, before the draft and its receipt can be persisted.
    A failed render, stale grant or invalid question rolls everything back.
    """
    if not checked or not checked.get("course") or checked["course"] != rule.get("course"):
        raise Problem(STALE)
    _keys(rule, ("course", "scope", "name", "instructions", "exceptions", "direction", "topic"))
    pack = personal.remember(db, service.target.identity, service, lifetime="once", solo=True,
                             method=req["method"], deck_id=req["deck_id"], **rule)
    _, record = quick(service, db, dict(checked["options"], deck_id=req["deck_id"], method=req["method"]),
                      local_course=checked["course"] if checked.get("local_lesson") else None)
    if (record["course"] != checked["course"] or len(record["active"]) != 1
            or record["active"][0]["id"] != pack["id"] or record["active"][0]["scope"] != "once"):
        raise Problem(STALE)
    return dict(record, confirmed=True)


def remember_origin(service, db, task, record, project_data=None):
    if not record:
        return
    task["origin_rules"] = record
    if project_data is not None:
        project_data["_last_rules"] = record
    if record.get("paused"):
        personal.skip_next(db, service.target.identity, service.session, task["deck_id"],
                           record["course"], record["method"], [])
    if any(x["scope"] == "once" for x in record["active"]):
        personal.mark_tried(db, service.target.identity, service.session, task)


def inspect_current(service, db, task):
    """Local-only provenance. No fields are added to a wire status or a write snapshot."""
    saved = task.get("origin_rules", {})
    current, course = None, saved.get("course", "")
    try:
        if task.get("project"):
            from . import projects
            p = projects.load(db, task["project"]["id"], service.target.identity)
            course = p.get("_course", "")
            context, current = _draft_context(service, db, p, task, previewing=True)
        else:
            context, current = quick(service, db, dict(deck_id=task["deck_id"], method=task["method"],
                                                      **saved.get("options", {})),
                                     local_course=course if saved.get("local_lesson") else None)
            course = current["course"]
    except Problem:
        context = {}
    return dict(original=saved.get("active", []), confirmed=bool(saved.get("confirmed")),
                current=context.get("active", []), course=course,
                changed=bool(saved and (not current or current["fingerprint"] != saved["fingerprint"])),
                available=bool(current), methods=context.get("methods", []),
                paused=(current or {}).get("paused", []), previous=saved.get("course", ""),
                purpose=context.get("practice_hint", ""), notes=context.get("notes", ""))


def _selection_context(service, db, task):
    """Only a live selected request can see current instructions, never prior method data."""
    access = None
    if task.get("project"):
        from . import projects
        try:
            p = projects.load(db, task["project"]["id"], service.target.identity, optional=True)
            if not p or not projects.allowed(p, service.session):
                return None
            access = p["_access"]
            if access.get("omit_guidance"):
                return None
            out, record = _draft_context(service, db, p, task)
        except Problem:
            # The learner may still share this one saved question after cleaning
            # the source project or withdrawing its independent teaching grant.
            return None
    else:
        if not task.get("origin_rules"):
            return None
        original = task["origin_rules"]
        out, record = quick(service, db, dict(deck_id=task["deck_id"], method=task["method"],
                                             **original["options"]))
        if record["course"] != original["course"]:
            return None
    # A skipped rule must not reappear when revising the same batch after
    # its skip has been consumed. Do not add a new rule to an old draft.
    original = task["origin_rules"]
    active = [entry for entry in out["active"] if entry in original.get("active", ())]
    out["active"] = active
    out["methods"] = [method for method in out["methods"] if _pick(method, ("id", "name", "version", "scope")) in active]
    # Selection is scoped to two fields, not to the entire course profile.
    return digest([record["fingerprint"], access]), _pick(out, ("methods", "active", "practice_hint"))


def bind_selection(service, db, task):
    """Seal only a digest. Issuing a revision does not authorize later course edits."""
    if task.get("origin_rules"):
        context = _selection_context(service, db, task)
        if context:
            task["_batch_request"]["teaching_stamp"] = context[0]


def for_selection(service, db, task):
    stamp = task.get("_batch_request", {}).get("teaching_stamp")
    if stamp:
        context = _selection_context(service, db, task)
        if context and context[0] == stamp:
            return context[1]
    return None
