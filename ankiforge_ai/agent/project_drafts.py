"""Turn only covered plan points into ordinary, individually editable tasks."""
from __future__ import annotations

import re

from . import guidance, inputs, projects, set_quality
from .collection import Problem, digest
from .study_plan import checked_plan, cost, count, hold, value

_REQUIRED = ("op", "action", "session", "id", "version", "batch", "deck_id", "model_id", "items")


def _locator(section, ref):
    name = section["title"]
    if name != section["locator"]:
        name = f'{name} · {section["locator"]}'
    label = re.sub(r"[\n\r/\\:]", " ", name)[:60]
    if ref.get("location"):
        label += " · " + value(ref["location"], 35)
    return label


def _row(db, project, row, plan, cache):
    inputs._keys(row, ("id", "point", "front", "back", "refs"), ("extra", "caption", "reverse", "occlusions"))
    pid = inputs._identifier(row["point"])
    r = plan.get(pid)
    if not r or r["state"] != "pending":
        raise Problem("只能使用待出卡的学习点。已经送审的卡片请按原编号修订。")
    parts = {s["id"]: s for s in project["sections"] if s["selected"] and
             s["id"] in (r["section"], *r["also"])}
    # A saved manual plan and an inline plan both preserve their wording.
    # Neither is permission to ignore a newly excluded chapter.
    if r["section"] in parts and (notice := hold(project, parts[r["section"]])):
        raise Problem(notice)
    if not isinstance(row["refs"], list) or not 1 <= len(row["refs"]) <= 8:
        raise Problem("请为每条卡附 1 至 8 处来自所选章节的依据。")
    card = {k: v for k, v in row.items() if k not in ("point", "refs")}
    refs, text, images, bound, sections = [], [], {}, [], []
    for raw in row["refs"]:
        inputs._keys(raw, ("section",), ("location", "quote", "kind", "roi", "practice_crop", "offset"))
        sec = inputs._identifier(raw["section"])
        if sec not in parts:
            raise Problem("依据超出了这个学习点的来源范围。请先在计划中关联所需章节。")
        s = parts[sec]
        ref = {k: v for k, v in raw.items() if k not in ("section", "location")}
        ref["locator"] = _locator(s, raw)
        if ref.get("kind") == "image":
            if not s["has_image"] or images and sec not in images:
                raise Problem("每张卡只使用一张已提供的原图。")
            if sec not in images:
                images[sec] = projects.content(db, project, sec, image=True, cache=cache)
            card["png"] = images[sec]
            bound.append(None)
        else:
            original = projects.content(db, project, sec, cache=cache)
            # Validate against this specific source. Never allow a quote to
            # match in a neighbouring section of the same task by accident.
            entry, = inputs._evidence(dict(evidence=[ref]), original, "project", [])
            bound.append(entry)
            # Each span was verified against its whole section above. Avoid
            # concatenating hundreds of thousands of unrelated characters
            # just to pass the general note shape validator.
            text.append(entry["quote"])
            ref.pop("offset", None)
        sections.append(sec)
        refs.append(ref)
    if r["section"] not in sections:
        raise Problem("至少要有一处依据来自学习点所在的章节。")
    card["evidence"] = refs
    return card, text, bound, dict(point=pid, section_title=parts[r["section"]]["title"], sections=sections,
                                    practice=r["practice"], allocation=r["cards"], point_title=r["title"])


def local_excerpts(service, task_id, version, item_id):
    """Local back-side lookup only. Never return context to CLI or persist it."""
    import hashlib
    with service._transaction() as db:
        task = service._load(db, task_id)
        if (task["collection"] != service.target.identity or task["version"] != version
                or task["state"] != "draft" or not task.get("project")):
            raise Problem("这份草稿已变化，请重新打开。")
        service._check_scope(task)
        item = next((r for r in task["items"] if r["id"] == item_id), None)
        if not item:
            raise Problem("未找到这道题。")
        p = projects.load(db, task["project"]["id"], task["collection"])
        sections = item.get("sections", [])
        cache, result = {}, []
        for index, ref in enumerate(item.get("evidence", [])):
            if ref["kind"] == "image":
                continue
            note = dict(index=index, unavailable=True)
            result.append(note)
            if index >= len(sections) or ref.get("origin") != "project":
                continue
            try:
                source = projects.content(db, p, sections[index], cache=cache)
            except (OSError, ValueError, Problem):
                continue
            begin, quote = ref.get("offset"), ref.get("quote")
            if (type(begin) is not int or not quote or begin < 0 or not source.startswith(quote, begin)
                    or hashlib.sha256(source.encode()).hexdigest() != ref.get("version")):
                continue
            end = begin + len(quote)
            note.update(unavailable=False, before=("…" if begin > 140 else "") + source[max(0, begin-140):begin],
                        quote=quote, after=source[end:end+140] + ("…" if end+140 < len(source) else ""))
        return result


def _fingerprint(req):
    return digest({k: v for k, v in req.items() if k not in ("session", "compact", "defer_open")})


def draft(service, db, p, req):
    inputs._keys(req, _REQUIRED, ("defer_open", "compact", "checks", "require_display", "plan", "matches", "use", "set_check"))
    key = inputs._identifier(req["batch"], task=True)
    existing = service._load(db, key, optional=True)
    if existing:
        if existing.get("request_hash") != _fingerprint(req):
            raise Problem("批次编号已用，请查询原批次，不能换内容重复提交。")
        service._target(existing)
        if existing["state"] not in ("draft", "cancelled"):
            service._reconcile(existing)
            service._store(db, existing)
        return service._published_view(existing, db)
    if type(req["version"]) is not int or req["version"] != p["version"] or p["paused"]:
        raise Problem("计划已变化或暂停。请先核对任务进度。")
    origin_rules, prepared = guidance.for_submit(service, db, req, p)
    if "plan" in req:
        # The fast path may replace the automatically suggested outline only.
        # A saved decision, including a failed point, needs a deliberate edit.
        if p.get("custom_plan") or p["batches"] or any(row["state"] == "failed" for row in p["plan"]):
            raise Problem("已有计划调整、未重试项或批次。请沿用现有学习点，或单独调整未生成的计划。")
        p["plan"] = checked_plan(p, req["plan"])
        p["custom_plan"] = True
        p["plan_version"] += 1
    rows = req["items"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 30:
        raise Problem("每批请提交 1–30 条笔记。")
    did, mid = (count(req[k], 1, 2**63-1) for k in ("deck_id", "model_id"))
    deck, model, signature = service.target.inspect(did, mid)
    template = getattr(service.target, "plan", None)
    kind = getattr(template, "kind", "basic")
    inputs.check_display(req, template)
    remaining = p["budget"] - sum(cost(r) for r in p["plan"] if r.get("batch"))
    plan = {r["id"]: r for r in p["plan"]}
    cards, sources, details, points, cache = [], {}, [], [], {}
    for row in rows:
        card, originals, bound, meta = _row(db, p, row, plan, cache)
        pid = meta["point"]
        if plan[pid]["kind"] != kind:
            raise Problem("模板与计划卡型不一致，请按卡型分批或先调整计划。")
        points.append(pid)
        cards.append(card)
        sources.update(dict.fromkeys(originals))
        details.append((bound, meta))
    if len(set(points)) != len(points):
        raise Problem("同一学习点只能分配给一条笔记。多个问题请在计划中拆分学习点。")
    payload = dict(items=cards)
    if sources:
        payload["source"] = "\n".join(sources)
    items = inputs.new_cards(payload, "project", kind == "cloze", kind=kind)
    for item, (bound, meta) in zip(items, details):
        item.update(meta)
        item["evidence"] = [s or current for s, current in zip(bound, item["evidence"])]
        item["locator"] = inputs.location(item["evidence"][0])
    if "matches" in req:
        from . import incremental
        incremental.attach(service, db, req, items)
    p["version"] += 1
    task = dict(id=key, version=1, request_hash=_fingerprint(req), state="draft",
                schema=2, kind=kind, origin="project", collection=service.target.identity, deck=deck,
                deck_id=did, model=model, model_id=mid, signature=signature, goal=p["goal"], method=p["method"],
                preferences=inputs_options(dict(p, preferences=prepared), remaining),
                items=items, project=dict(
                    id=p["id"], title=projects.public_title(p), version=p["version"], plan_version=p["plan_version"],
                    remaining=remaining, budget=p["budget"], allocated=sum(plan[i]["cards"] for i in points)))
    guidance.remember_origin(service, db, task, origin_rules, p)
    set_quality.record(task, req)
    if "checks" in req:
        from .review import check_batch
        check_batch(task, req["checks"])
    view = service._published_view(task, db, save=True)
    if any(x["preview_cards"] != x["allocation"] for x in view["items"]):
        raise Problem("实际卡数与计划不符，请先核对双向、挖空或遮挡数量，调整计划再送审。")
    for point in points:
        plan[point].update(batch=key, state="draft")
    p["batches"].append(dict(id=key, points=points, state="draft", planned=task["project"]["allocated"]))
    p["waiting"] = False
    projects.save(db, p)
    return view


def inputs_options(p, remaining):
    from .preferences import task_options
    return dict(task_options(p["preferences"]), budget=remaining)


def _index(db, batch):
    return db.execute(
        "SELECT json_extract(j.value,'$.point'),json_extract(j.value,'$.id'),"
        "json_extract(j.value,'$.selected'),json_extract(j.value,'$.status'),"
        "json_array_length(j.value,'$.card_ids'),json_extract(j.value,'$.front') "
        "FROM tasks t,json_each(t.body,'$.items') j WHERE t.id=? AND t.body IS NOT NULL",
        (batch["id"],)).fetchall()


def attach_progress(db, p):
    """Refresh projections from the existing journal, never infer completion."""
    plan = {r["id"]: r for r in p["plan"]}
    for batch in p["batches"]:
        state = db.execute("SELECT json_extract(body,'$.state'),json_extract(body,'$.version') "
                           "FROM tasks WHERE id=?", (batch["id"],)).fetchone()
        if not state or not state[0]:
            batch["state"] = "cleaned"
        else:
            batch["state"], batch["version"] = state
        for key in batch["points"]:
            if key in plan:
                plan[key]["state"] = batch["state"]
        if batch["state"] == "cleaned":
            continue
        batch["written"] = 0
        for key, ident, selected, status, cards, _ in _index(db, batch):
            if key not in plan:
                continue
            row = plan[key]
            row["item"] = ident
            if batch["state"] == "cancelled" or (batch["state"] in ("done", "partial") and status == "skipped"):
                row["settled"] = 0
            elif status in ("created", "updated") and cards:
                row["settled"] = cards
            if batch["state"] != "cancelled" and (not selected or status == "skipped"):
                row["state"] = "excluded"
            elif status in ("created", "updated"):
                row["state"] = "done"
                batch["written"] += cards or 0
            elif status in ("failed", "uncertain"):
                # Never reissue writing failures as new drafts.
                row["state"] = "uncertain"


def before_clean(db, task):
    """Keep budget history after the ordinary receipt body is erased."""
    key = task.get("project", {}).get("id")
    if not key:
        return
    try:
        p = projects.load(db, key, task["collection"])
    except Problem:
        return  # user already removed the materials
    attach_progress(db, p)
    for row in p["plan"]:
        if row.get("batch") == task["id"] and task["state"] == "draft":
            row["settled"] = 0
    projects.save(db, p)


def coverage(db, p, offset, limit):
    """Expose brief prompts for cross-batch comparisons, never answers or pictures."""
    selected = {s["id"] for s in p["sections"] if s["selected"]}
    plan = {r["id"]: r for r in p["plan"] if {r["section"], *r["also"]} <= selected}
    items = []
    for b in p["batches"]:
        for key, item_id, _, _, _, front in _index(db, b):
            if key in plan:
                row = plan[key]
                items.append(dict(point=key, id=item_id, batch=b["id"], state=row["state"],
                                  section=row["section"], front=front[:240]))
    return dict(id=p["id"], version=p["version"], goal=p["goal"], items=items[offset:offset+limit],
                next_offset=offset+limit if offset+limit < len(items) else None)


def update_goal(db, service, p):
    for batch in p["batches"]:
        if batch["state"] != "draft":
            continue
        task = service._load(db, batch["id"])
        if task["goal"] == p["goal"]:
            continue
        inputs.revise(task, dict(changes=[], goal=p["goal"]))
        task.pop("_comparison", None)
        task.pop("_last_review", None)
        task.pop("_batch_request", None)
        service._store(db, task)
