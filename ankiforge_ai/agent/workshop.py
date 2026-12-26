"""Local-only comparison of one learner-selected draft. Nothing here is an Agent operation."""
from __future__ import annotations

import re

from . import guidance, learning_library as library, personal
from .collection import Problem
from .inputs import _keys
from .study_plan import value


def propose(changes):
    """Offer a new, explicit instruction clause; never copy the entire problem or infer a diagnosis."""
    for change in changes:
        if change["field"] != "front":
            continue
        before, after = [re.sub(r"[\W_\d]+", "", change[k]) for k in ("before", "after")]
        if len(after) < len(before) + 5:
            continue
        parts = re.split(r"[。？！!?；;：:\n]", change["after"])
        for part in parts:
            # This is a preview, not a saved rule. Skip bare calculations, identifiers and prose.
            m = re.search(r"(?:^|[，,]\s*)((?:请|先|分别|再|用自己的话|写出|说出|判断|指出|解释|给出|列出|说明).{5,80})$", part.strip())
            if m and not re.search(r"[\d@/\\=]", m[1]) and m[1] not in change["before"]:
                return m[1].strip(" ，,") + "。"
    return ""


def explicit_request(reason):
    """Locally separate an explicit 'next time' instruction from an optional private reason."""
    text = " ".join(reason.strip().splitlines())
    match = re.search(r"(?:^|[，,。！!；;]\s*)(?:下次|今后|以后|我希望|请)(.+)", text)
    if not match:
        return ""
    clause = re.sub(r"^(?:请)?(?:让我|让我自己|先让我自己|先让我)", "先", match[1].strip())
    return clause[:700]


def _diff(task, key):
    row = next((r for r in task["items"] if r["id"] == key), None)
    if not row:
        raise Problem("请重新选择改过的题。")
    old = task.get("_previous", {}).get(key) or row.get("edit_target", {}).get("before", {})
    diff = [dict(field=f, before=old.get(f) or "", after=row.get(f) or "") for f in ("front", "back", "extra")
            if f in old and (old[f] or "") != (row.get(f) or "")]
    if not diff:
        raise Problem("请先保存对这道题的问答修改。")
    return diff


def open_edit(service, db, task, key, save, skip, cancel_trial, adopt):
    lib, did, method = task["collection"], task["deck_id"], task["method"]
    if save is not None and task.get("origin_rules", {}).get("local_lesson"):
        # The local lesson has a closed set of strategies. A stale generic
        # editor must never append its free-form method to this course.
        raise Problem("本机课只支持两种问法。请回到这道题，在「调整问法」中选择并确认。")
    ctx = guidance.inspect_current(service, db, task)
    course = ctx["course"]
    if skip is not None:
        known = {r["id"]: r["version"] for r in ctx["current"] + ctx["paused"]}
        if (not ctx["available"] or task.get("project") or not isinstance(skip, list) or
                any(k not in known for k in skip)):
            raise Problem("可用方法已变，请重新打开本次要求。项目方法请在课程任务中调整。")
        personal.skip_next(db, lib, service.session, did, course, method, [[k, known[k]] for k in skip])
        ctx = guidance.inspect_current(service, db, task)
    if cancel_trial:
        personal.cancel_trial(db, lib, deck_id=did)
        ctx = guidance.inspect_current(service, db, task)
    courses = [r for r in library.catalog(db, lib) if r["enabled"]]
    bound = personal.local_default(db, lib, did)
    shared = personal.binding(db, lib, did)[0]
    ctx.update(courses=courses, bound=bound, shared=shared, deck=task["deck"], method=method,
               direction=task.get("preferences", {}).get("direction", ""), project=bool(task.get("project")))
    if key is None and save is None:
        return ctx
    if adopt:
        tried = personal.trial_applied(db, service.session, task)
        row = next((r for r in task["items"] if r["id"] == key), None)
        if not tried or not row:
            raise Problem("试用期已结束或已保存，不再保留临时要求。")
        if save is None:
            return dict(ctx, tried=tried, proposal=tried["instructions"], direction=tried["direction"],
                        diff=[dict(field="front", before=tried["scope"], after=row["front"])])
    else:
        changes = _diff(task, key)
        if save is None:
            return dict(ctx, diff=changes, proposal=propose(changes))
    _keys(save, ("lifetime", "course", "instructions", "scope", "exceptions", "topic", "direction"),
          ("new_course", "authorize", "expected_binding", "example"))
    cid = save["course"]
    scope = value(save["scope"], 160)
    direction = {"application": "应用", "recognition": "理解", "expression": "表达",
                 "recall": "回忆"}.get(save["direction"], "我的问法")
    rule = dict(method=method, name=scope[:48] + " · " + direction, scope=scope,
                example=value(save.get("example", ""), 260, optional=True),
                instructions=value(save["instructions"], 700), exceptions=value(save["exceptions"], 160),
                direction=save["direction"], topic=save["topic"])
    if save["lifetime"] == "once":
        if save.get("new_course") or save.get("authorize"):
            raise Problem("试用不改变课程或默认授权。")
        if "expected_binding" in save and save["expected_binding"] != [bound, shared]:
            raise Problem("默认课或授权已变，请重新打开后确认。")
        return personal.remember(db, lib, service, lifetime="once", solo=True, deck_id=did, course=shared, **rule)
    if save["lifetime"] != "course":
        raise Problem("请选择本次试用或保存到课程。")
    if not cid and save.get("new_course"):
        cid = personal.local(service, db, "save", course=None, name=save["new_course"],
                             options=dict(method=method), enabled=True)["id"]
    result = personal.remember(db, lib, service, course=cid, lifetime="course", **rule)
    if save.get("authorize") is True:
        if save.get("expected_binding") != [bound, shared]:
            raise Problem("默认课或授权已变，请重新打开后确认。")
        personal.bind(db, lib, service.target, deck_id=did, course=cid, share=True, enabled=True)
    personal.cancel_trial(db, lib, deck_id=did)
    return dict(result, shared=personal.binding(db, lib, did)[0] == cid)
