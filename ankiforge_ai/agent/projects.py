"""Persistent, library-local material, plan and progress behind both entry points.

Only a native request may import a path, select additional local sections,
grant a handoff, or clean a project. The wire never carries a local path.
Bodies are separate from the index so polling never loads a book or its PNGs.
"""
from __future__ import annotations

import json
import secrets
from pathlib import Path
import time

from .collection import Problem, digest, validate_png
from .inputs import _keys, _identifier
from .preferences import overlay, parse
from . import guidance, handoffs, learning_library, personal, study_plan
from .study_plan import count, value

_COMMON = ("op", "action", "id", "session")
_META = ("title", "goal", "budget", "method", "preferences", "exclude", "notes")
_ACCESS = "此学习任务没有向本次连接开放。请在 Anki 打开任务，核对所选范围后重新交给 Agent。"
_STALE = "学习计划已更新，请先查看最新进度。保留原有草稿，只继续未完成的部分。"


def schema(db):
    db.execute("CREATE TABLE IF NOT EXISTS learning(id TEXT PRIMARY KEY, library TEXT, updated INTEGER, body TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS material(project TEXT, section TEXT, text TEXT, image TEXT,"
               "PRIMARY KEY(project,section))")
    db.execute("CREATE TABLE IF NOT EXISTS input_buffer(library TEXT PRIMARY KEY, body TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS project_edits(project TEXT PRIMARY KEY, body TEXT)")


def unsent(db, library, ident, data=None):
    """One local-only, not-yet-applied form per project, tied to a plan version."""
    load(db, ident, library)
    if data is not None:
        if not isinstance(data, dict) or len(dump(data)) > 700000:
            raise Problem("未保存的计划内容太长，请缩短后再试。")
        db.execute("DELETE FROM project_edits WHERE project=?", (ident,))
        if data:
            db.execute("INSERT INTO project_edits VALUES(?,?)", (ident, dump(data)))
    row = db.execute("SELECT body FROM project_edits WHERE project=?", (ident,)).fetchone()
    return json.loads(row[0]) if row else {}


def dump(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def input_buffer(db, library, data):
    if data is not None:
        _keys(data, (), ("source", *_META, "profile", "current", "mode", "file", "practice"))
        for k, v in data.items():
            if k == "budget":
                count(v)
            elif k == "preferences":
                parse(v)
            elif k == "practice":
                guidance.controls(v)
            else:
                value(v, 300000 if k == "source" else 1000, optional=True)
        db.execute("DELETE FROM input_buffer WHERE library=?", (library,))
        if data:
            db.execute("INSERT INTO input_buffer VALUES (?,?)", (library, dump(data)))
    row = db.execute("SELECT body FROM input_buffer WHERE library=?", (library,)).fetchone()
    return json.loads(row[0]) if row else {}


def inherited_goals(db, library):
    """The title list needs one narrow read, no section text or private rules."""
    goals = dict(db.execute("SELECT id,json_extract(options,'$.goal') FROM learning_profiles "
                            "WHERE library=? AND enabled=1", (library,)))
    general = goals.get("") or learning_library.DEFAULT["goal"]
    goals[""] = general
    return {k: v or general for k, v in goals.items()}


def recent(db, library, *, session=None):
    """Only project headers are needed for the list. Never expose a stale wait."""
    projects = []
    goals = inherited_goals(db, library)
    for key, title, goal, version, updated, count, waiting, course, paused, access, until, inherits in db.execute(
            "SELECT id,json_extract(body,'$.title'),json_extract(body,'$.goal'),"
            "json_extract(body,'$.version'),updated,json_array_length(body,'$.batches'),"
            "json_extract(body,'$.waiting'),json_extract(body,'$._course'),json_extract(body,'$.paused'),"
            "json_extract(body,'$._access.key'),json_extract(body,'$._access.until'),"
            "json_type(body,'$._overrides')='object' AND json_type(body,'$._overrides.goal') IS NULL "
            "FROM learning WHERE library=? AND body IS NOT NULL ORDER BY updated DESC LIMIT 100", (library,)):
        if inherits:
            goal = goals.get(course or "", goal)
        shared = bool(session and (until or 0) > time.time() and access == digest([session, library, key]))
        projects.append(dict(id=key, title=title, goal=goal, version=version, updated=updated,
                             count=count, shared=shared, waiting=bool(waiting and shared),
                             course=course or "", paused=bool(paused)))
    return projects


def load(db, key, library, *, optional=False):
    row = db.execute("SELECT library,body FROM learning WHERE id=?", (key,)).fetchone()
    if not row and optional:
        return None
    if not row or not row[1] or row[0] != library:
        raise Problem("找不到本学习库的学习任务。清理后的编号不能复用。")
    return json.loads(row[1])


def save(db, p):
    handoffs.retire(db, "project", p["id"], p["version"] if p["waiting"] else None)
    db.execute("INSERT INTO learning VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
               "body=excluded.body,updated=excluded.updated", (p["id"], p["library"], time.time_ns(), dump(p)))


def grant(db, p, session, *, omit_guidance=False):
    # Bind the lease to this library and generation. Pre-upgrade grants
    # lack this boundary and require a fresh desktop handoff.
    trial, _ = personal.trial(db, p["library"], session, p.get("_deck"))
    skipped = personal.skipped(db, p["library"], session, p.get("_deck"), p.get("_course", ""), p["method"])
    p["_access"] = dict(key=digest([session, p["library"], p["id"]]), until=time.time() + 1800,
                        nonce=secrets.token_hex(12), omit_guidance=omit_guidance,
                        trial=trial["id"] if trial else "", skipped=skipped)
    p["waiting"] = True


def allowed(p, session):
    a = p.get("_access", {})
    return a.get("until", 0) > time.time() and a["key"] == digest([session, p["library"], p["id"]])


def revoke(p):
    p.pop("_access", None)
    p["waiting"] = False


def _file(path, *, pages=None, expected_version=None):
    try:
        from ..document.learning_source import from_file
        return from_file(Path(path), pages=pages, expected_version=expected_version)
    except (OSError, ValueError) as exc:
        raise Problem(str(exc) if isinstance(exc, ValueError) else "原文件不可用，请检查后重新选择。") from None


def _document(req):
    native = [k for k in ("file", "source", "document", "image") if k in req]
    if len(native) != 1:
        raise Problem("每次请提供一份材料。图片与文字可分次添加。")
    if "file" in req:
        return _file(req["file"], pages=req.get("pages"), expected_version=req.get("expected_version"))
    if "pages" in req or "expected_version" in req:
        raise Problem("页码范围只适用于本机文件。")
    if "document" in req:  # parsed in a desktop background operation
        return req["document"]
    if "image" in req:
        from .images import normalize_image, ImageError
        try:
            png = normalize_image(req["image"])
        except ImageError as exc:
            raise Problem(str(exc)) from None
        key = digest(png)
        return dict(title="随附图片", version=key, format="image", warnings=["待查看原图，未自动识别图片内容。"],
                    sections=[dict(id="s"+key[:16], title="随附图片", locator="图 1", selected=True,
                                   text="", image=png, reason="")])
    try:
        from ..document.learning_source import from_text
        doc = from_text(req["source"], req.get("material_title", ""))
        if req.get("question_only"):
            # A question starting with "#" or "第一章" is still one prompt.
            # Do not split it into chapters or interpret inline markup.
            doc["sections"] = [dict(id="s" + doc["version"][:16], title="我的问题（待核对）",
                                    locator="我的问题", selected=True, text=req["source"], reason="")]
        return doc
    except (ValueError, TypeError, AttributeError) as exc:
        raise Problem(str(exc) if isinstance(exc, ValueError) else "请提供有效的文字材料。") from None


def _append(db, p, req):
    if req.get("reference") and "file" not in req:
        raise Problem("只有本机原文件可以按引用保存。")
    doc = _document(req)
    if len(p["sections"]) + len(doc["sections"]) > 300:
        raise Problem("一个任务最多 300 节，建议按主题另建任务。")
    mode = "reference" if req.get("reference") else "copy"
    index = len(p["materials"])
    info = dict(title=doc["title"], version=doc["version"], format=doc["format"], mode=mode,
                warnings=doc["warnings"])
    if doc.get("_explicit_title"):
        info["_explicit_title"] = True
    if "pages" in doc:
        info["pages"] = doc["pages"]
    if mode == "reference":
        info["_path"] = str(Path(req["file"]).resolve(strict=True))
    p["materials"].append(info)
    seen = {s["id"] for s in p["sections"]}
    content = {s["stamp"] for s in p["sections"]}
    for item in doc["sections"]:
        sid = _identifier(item["id"])
        text, image = item["text"], item.get("image", "")
        stamp = digest([text, image])
        if image:
            validate_png(image)
        if sid in seen:
            sid = "s" + digest([index, sid])[:20]
        if sid in seen:
            raise Problem("章节编号重复。")
        seen.add(sid)
        meta = dict(id=sid, material=index, source_id=item["id"], title=item["title"], locator=item["locator"],
                    chars=len(text), has_image=bool(image), bytes=len(image), selected=item["selected"],
                    reason=item["reason"], stamp=stamp, duplicate=stamp in content)
        for key in ("page", "review"):
            if key in item:
                meta[key] = item[key]
        if mode == "copy":
            db.execute("INSERT INTO material VALUES(?,?,?,?)", (p["id"], sid, text, image))
            if item.get("outline"):
                meta["outline"] = item["outline"][:3]
        content.add(stamp)
        p["sections"].append(meta)
    if sum(s["chars"] for s in p["sections"]) > 600000 or sum(s["bytes"] for s in p["sections"]) > 32*1024**2:
        raise Problem("本任务文字或图片过多，请按主题另建任务。")


def content(db, p, sid, *, local=False, cache=None, image=False):
    part = next((s for s in p["sections"] if s["id"] == sid and (local or s["selected"])), None)
    if not part:
        raise Problem("请指定本次开放范围内的章节。")
    info = p["materials"][part["material"]]
    if info["mode"] == "reference":
        cache = cache if cache is not None else {}
        page = part.get("page")
        if page is not None and page not in info.get("pages", ()):
            raise Problem("当前页不在原导入范围内，请重新核对。")
        key = part["material"], page
        if key not in cache:
            data = _file(info["_path"], pages=[page] if page else info.get("pages"),
                         expected_version=info["version"])
            # Duplicate sequence numbers depend on which pages were loaded.
            # Match a page fragment by its locator and verify the whole stamp below.
            cache[key] = {r["locator"] if page else r["id"]: r for r in data["sections"]}
        row = cache[key].get(part["locator"] if page else part["source_id"], {})
        text, png = row.get("text", ""), row.get("image", "")
        if digest([text, png]) != part["stamp"]:
            raise Problem("原文件章节已变化，请重新核对。")
        return png if image else text
    column = "image" if image else "text"
    record = db.execute(f"SELECT {column} FROM material WHERE project=? AND section=?", (p["id"], sid)).fetchone()
    if not record:
        raise Problem("未找到保存的材料，不能用摘录代替原文。")
    return record[0]


def _fields(p, req):
    if "title" in req:
        p["_explicit_title"] = True
    for k, limit in (("goal", 300), ("title", 100), ("exclude", 300), ("notes", 500)):
        if k in req:
            p[k] = value(req[k], limit, optional=k in ("exclude", "notes"))
    if "method" in req:
        if req["method"] not in study_plan.ROUTES:
            raise Problem("请选择概念、公式、语言或读图。")
        p["method"] = req["method"]
    if "budget" in req:
        p["budget"] = count(req["budget"])
    if "preferences" in req:
        p["preferences"] = overlay(p["preferences"], parse(req["preferences"]))
    if "selected" in req:
        parts = req["selected"]
        possible = {s["id"] for s in p["sections"] if s["chars"] or s["has_image"]}
        if (not isinstance(parts, list) or not parts or not all(isinstance(i, str) and i in possible for i in parts)
                or len(set(parts)) != len(parts)):
            raise Problem("请至少选择一节有效材料。")
        for s in p["sections"]:
            s["selected"] = s["id"] in parts


def _title_visible(p, index):
    """Older snapshots lack provenance. Treat their document labels as inferred."""
    material = p["materials"][index]
    sections = [s for s in p["sections"] if s["material"] == index]
    return (any(s["selected"] for s in sections) and
            (material.get("_explicit_title") or all(s["selected"] for s in sections)
             or any(s["selected"] and s["title"] == material["title"] for s in sections)))


def public_title(p):
    # A distinct title on an older project was supplied or renamed explicitly.
    if (p.get("_explicit_title") or p["title"] != p["materials"][0]["title"][:100]
            or _title_visible(p, 0)):
        return p["title"]
    return "学习任务"


def summary(p, session, *, local=False, offset=0, limit=25):
    """Never return paths, unrelated chapters, material bodies or lease keys."""
    hidden = {"library", "materials", "sections", "plan", "_access", "request_hash", "_profile"}
    result = {k: v for k, v in p.items() if k not in hidden and not k.startswith("_")}
    expose = [s for s in p["sections"] if local or s["selected"]]
    active = {s["id"] for s in expose}
    plan = [r for r in p["plan"] if r["section"] in active and set(r["also"]) <= active]
    # Do not rewrite a manually arranged or retried point. Show why it is
    # currently on hold, including to the assistant that will submit it.
    by_id = {s["id"]: s for s in expose}
    for i, row in enumerate(plan):
        if row["state"] == "pending" and (note := study_plan.hold(p, by_id[row["section"]])):
            plan[i] = dict(row, state="skip", attention=(note + " " + row.get("attention", "")).strip())
    if not local:
        result["title"] = public_title(p)
        result["batches"] = [b for b in result["batches"] if set(b["points"]) <= {r["id"] for r in plan}]
    result["shared"] = allowed(p, session)
    if local:
        result["course"] = p.get("_course", "")
        if "_question_section" in p:
            result["question_section"] = p["_question_section"]
        result["omitted_points"] = len(p.get("_omitted", []))
        if result["shared"]:
            result["expires_in"] = max(0, p["_access"]["until"] - time.time())
            h = p["_access"].get("handoff")
            if h and result["waiting"] and h["version"] == p["version"]:
                result["handoff"] = dict(h)
    result["waiting"] = result["waiting"] and result["shared"]
    result["total_sections"] = len(expose)
    result["total_points"] = len(plan)
    result["planned"] = sum(map(study_plan.cost, plan))
    result["remaining"] = p["budget"] - sum(study_plan.cost(r) for r in p["plan"] if r.get("batch"))
    result["pending"] = sum(r["state"] == "pending" for r in plan)
    result["failed"] = sum(r["state"] == "failed" for r in plan)
    result["plan"] = plan[offset:offset + limit]
    result["sections"] = [{k: v for k, v in s.items() if k not in ("stamp", "source_id", "outline", "bytes")
                           and (k != "supplement_for" or local or v in active)}
                          for s in expose[offset:offset + limit]]
    result["materials"] = [dict(index=i, **{k: v for k, v in m.items()
                                if not k.startswith("_") and (local or k not in ("warnings", "pages"))})
                           for i, m in enumerate(p["materials"]) if local or any(s["material"] == i for s in expose)]
    if not local:
        for material in result["materials"]:
            if not _title_visible(p, material["index"]):
                material["title"] = "学习材料"
    result["next_offset"] = offset + limit if offset + limit < max(len(expose), len(plan)) else None
    return result


def _details(service, db, p, session, req, local):
    result = summary(p, session, local=local, offset=count(req.get("offset", 0), 0, 300),
                     limit=300 if local else count(req.get("limit", 25), 1, 40))
    return guidance.project_response(service, db, p, req, local, result)


def _create(service, db, req, local):
    ident = req["id"]
    fingerprint = digest({k: v for k, v in req.items() if k not in ("session", "known_versions", "stamp")})
    old = load(db, ident, service.target.identity, optional=True)
    if old:
        if old["request_hash"] != fingerprint or not local and not allowed(old, service.session):
            raise Problem("这个编号已使用，请查看原任务。")
        return old
    prefs = guidance.setup(service, db, req, local)
    p = dict(id=ident, library=service.target.identity, request_hash=fingerprint,
             version=1, title="学习任务", **prefs, materials=[], sections=[],
             plan=[], batches=[], paused=False, waiting=False)
    if "question_only" in req:
        if (not local or req["question_only"] is not True
                or req.get("source") != "我的问题（待核对）\n" + p["goal"]):
            raise Problem("请核对本次问题与学习目标。")
    _append(db, p, req)
    if req.get("question_only"):
        p["_question_section"] = p["sections"][0]["id"]
    p["title"] = p["materials"][0]["title"][:100] or p["title"]
    _fields(p, {k: v for k, v in req.items() if k in ("title", "selected")})
    p["plan"] = study_plan.suggest(p)
    p["plan_version"] = 1
    if not local:
        grant(db, p, service.session)
    save(db, p)
    return p


def _connect_evidence(rows, section, extra):
    """Add evidence to unissued points. Existing batches retain their original bindings."""
    for row in rows:
        if section not in (row["section"], *row["also"]):
            continue
        if row.get("batch"):
            note = "本节已补证，原批次未改动。请对照新材料核对。"
        elif extra in row["also"]:
            continue
        elif len(row["also"]) < 8:
            row["also"].append(extra)
            note = "本节已补证，请核对新增依据。"
        else:
            note = "本节已补证，关联材料已满。请在计划中调整依据。"
        previous = row.get("attention", "")
        if note not in previous:
            row["attention"] = (previous + " " + note).strip()


def _supplement(p, target, start):
    if len(p["sections"]) != start + 1 or p["materials"][-1]["format"] not in ("text", "markdown", "image"):
        raise Problem("每次只能补充一段文字或一张截图。")
    extra = p["sections"][start]
    if not extra["chars"] and not extra["has_image"]:
        raise Problem("请提供可核对的补充材料。")
    extra["supplement_for"] = target["id"]
    extra["selected"] = True
    extra["title"] = p["materials"][-1]["title"] = "补充页图" if extra["has_image"] else "补充说明"
    if target["selected"]:
        _connect_evidence(p["plan"], target["id"], extra["id"])
        _connect_evidence([row for _, row in p.get("_omitted", [])], target["id"], extra["id"])
    else:
        # An omitted or unreadable original stays private. Its replacement can
        # stand alone without granting access to the old text or image.
        p["plan"] = study_plan.suggest(dict(p, sections=[extra]), previous=p["plan"])


def _complete_plan(p):
    """Reinsert only the hidden rows and edges. Visible edits and batch state stay authoritative."""
    plan = list(p["plan"])
    if not p.get("_omitted"):
        return plan
    for i, row in enumerate(plan):
        links = p["_omitted_links"].get(row["id"])
        if links:
            after = list(row["after"])
            for index, key in links:
                after.insert(index, key)
            plan[i] = dict(row, after=after)
    for position, row in p["_omitted"]:
        plan.insert(position, row)
    seen = set()
    for row in plan:
        if (row["id"] in seen or len(row["after"]) > 8 or not set(row["after"]) <= seen
                or len(plan) > 300):
            raise Problem("计划编号、顺序、数量或前置关系冲突。请先在本机恢复暂存章节再调整计划。")
        seen.add(row["id"])
    return plan


def _select_plan(p, sections):
    # Never expose a partial point (including its free-form title and practice
    # text) when one of its evidence sections has been excluded.
    plan = _complete_plan(p)
    omitted = [(i, row) for i, row in enumerate(plan) if not {row["section"], *row["also"]} <= sections]
    hidden = {row["id"] for _, row in omitted}
    visible, links = [], {}
    for row in plan:
        if row["id"] in hidden:
            continue
        missing = [(i, key) for i, key in enumerate(row["after"]) if key in hidden]
        if missing:
            links[row["id"]] = missing
            row = dict(row, after=[key for key in row["after"] if key not in hidden])
        if not row.get("batch"):
            row.setdefault("attention", "已保留手动计划，请核对新要求与取舍。")
        visible.append(row)
    if sum(map(study_plan.cost, visible)) > p["budget"]:
        raise Problem("低于手动计划的卡数。请提高上限或先把次要学习点改为回访。")
    p["plan"] = visible
    p["_omitted"], p["_omitted_links"] = omitted, links


def _plan_inputs(p):
    prefs = p["preferences"]
    return (p["goal"], p["method"], p["budget"], p["exclude"],
            *(prefs.get(k) for k in ("known", "focus", "level", "direction")))


def _automatic(p, *, inherited=False):
    """Recompute only machine suggestions. Keep issued points and failed retries."""
    sections = {s["id"] for s in p["sections"] if s["selected"]}
    linked = {s["id"]: s["supplement_for"] for s in p["sections"]
              if s["selected"] and s.get("supplement_for") in sections}
    tail = set(p.get("_suggested_sections", ())) if p.get("custom_plan") else None
    if tail is not None and not tail:
        return
    fixed = [r for r in p["plan"] if r.get("batch") or
             (r["state"] == "failed" and r["section"] in sections) or
             (tail is not None and r["section"] not in tail)]
    scope = [s for s in p["sections"] if s["id"] not in linked and (tail is None or s["id"] in tail)]
    updated = study_plan.suggest(dict(p, sections=scope), previous=fixed)
    generated = updated[len(fixed):]
    for extra, original in linked.items():
        _connect_evidence(generated, original, extra)
    if inherited:
        positions = {r["id"]: i for i, r in enumerate(p["plan"])}
        updated.sort(key=lambda r: positions.get(r["id"], len(positions)))
        # A prerequisite cannot point forward after restoring historical order.
        seen = set()
        suggestions = {row["id"] for row in generated}
        for row in updated:
            if row["id"] in suggestions:
                row["after"] = [key for key in row["after"] if key in seen]
            seen.add(row["id"])
    p["plan"] = updated


def _refresh_inherited(service, db, p):
    # This is a projection on the loaded object. A status read never writes
    # a plan, touches Recents, extends a grant or changes the saved version.
    if "_overrides" not in p:
        return
    try:
        guidance.require_project(db, dict(p, _route=""))
    except Problem as exc:
        if str(exc) != guidance.ROUTE_LOST:
            raise
        return
    previous = _plan_inputs(p)
    p.update(guidance.inherited(db, p, service._profile(db)))
    guidance.apply_mode(p, p.get("_choices", {}))
    if _plan_inputs(p) != previous:
        _automatic(p, inherited=True)


def _change(p, req, *, service=None, db=None):
    if "replace_languages" in req:
        if req["replace_languages"] is not True:
            raise Problem("请核对本次制卡语言。")
        # Desktop-only. Empty role fields deliberately fall back to the
        # current course, without changing any previously submitted batch.
        p.get("_overrides", {}).get("preferences", {}).pop("languages", None)
        p.get("_choices", {}).pop("languages", None)
        p["preferences"].pop("languages", None)
        base = learning_library.resolve(db, p["library"], p.get("_course", ""),
                                        dict(preferences=service._profile(db)))
        if "_overrides" in p and "languages" in base["preferences"]:
            p["preferences"]["languages"] = base["preferences"]["languages"]
    if "selected" in req:
        locked = {sid for r in p["plan"] if r.get("batch") for sid in [r["section"], *r["also"]]}
        if not isinstance(req["selected"], list) or any(k not in req["selected"] for k in locked):
            raise Problem("这节已有草稿，先在审核里排除不需要的卡片。已引用的章节会保留来源。")
    current = p["goal"]
    old = _plan_inputs(p)
    _fields(p, req)
    if "_overrides" in p:
        for k in learning_library.DEFAULT:
            if k in req:
                p["_overrides"][k] = (overlay(p["_overrides"].get(k, {}), req[k]) if k == "preferences" else req[k])
    if "deck_id" in req:
        guidance.retarget(service, p, req["deck_id"])
    if "practice" in req:
        previous = p.get("_choices", {})
        p["_choices"] = guidance.controls(req["practice"])
        if previous and service:
            # Removing a mode must restore the course's prior detail/direction.
            base = learning_library.resolve(db, p["library"], p.get("_course", ""),
                                            dict(preferences=service._profile(db)), p.get("_overrides", {}))
            for option, key in (("purpose", "detail"), ("direction", "direction"), ("languages", "languages")):
                if option in previous:
                    p["preferences"].pop(key, None)
                    if key in base["preferences"]:
                        p["preferences"][key] = base["preferences"][key]
        guidance.apply_mode(p, p["_choices"])
    issued = [r for r in p["plan"] if r.get("batch")]
    if sum(map(study_plan.cost, issued)) > p["budget"]:
        raise Problem("预算低于已有批次分配的张数。请先核对已生成批次。")
    if current != p["goal"]:
        for r in issued:
            r["attention"] = "学习目标已变，已生成内容保留。请按新目标核对。"
    if "selected" not in req and old == _plan_inputs(p):
        return
    sections = {s["id"] for s in p["sections"] if s["selected"]}
    if p.get("custom_plan"):
        _select_plan(p, sections)
    _automatic(p)


def request(service, db, req, *, local):
    """A single project operation, in the same transaction as any new draft."""
    from . import project_drafts
    action = req.get("action")
    ident = _identifier(req.get("id"), task=True)
    session = service.session
    base = (*_COMMON, "version")
    sources = ("source", "material_title", "image")
    if local:
        sources += ("document", "file", "reference", "pages", "expected_version")
    if action == "create":
        extra = ("course", "selected", "deck_id", "question_only") if local else ("known_versions", "stamp", "deck_id")
        _keys(req, _COMMON, (*sources, *_META, *extra, "practice"))
        p = _create(service, db, req, local)
        project_drafts.attach_progress(db, p)
        _refresh_inherited(service, db, p)
        return _details(service, db, p, session, req, local)
    p = load(db, ident, service.target.identity)
    if not local and not allowed(p, session):
        raise Problem(_ACCESS)
    if not local:
        guidance.require_project(db, p)
    project_drafts.attach_progress(db, p)
    if action not in ("read", "image", "clean"):
        _refresh_inherited(service, db, p)
    if action == "draft":
        return project_drafts.draft(service, db, p, req)
    if action == "status":
        _keys(req, _COMMON, ("offset", "limit", "known_versions", "stamp", "practice"))
        return _details(service, db, p, session, req, local)
    if action in ("coverage", "read", "image") and "version" in req:
        if count(req["version"], 1, 2**31) != p["version"]:
            raise Problem(_STALE)
    if action == "coverage":
        _keys(req, _COMMON, ("offset", "limit", "version"))
        return project_drafts.coverage(db, p, count(req.get("offset", 0), 0, 300),
                                       count(req.get("limit", 25), 1, 40))
    if action == "read" and "sections" in req:
        _keys(req, (*_COMMON, "sections"), ("version",))
        ids = req["sections"]
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 10 or
                not all(isinstance(k, str) for k in ids) or len(set(ids)) != len(ids)):
            raise Problem("每次可合读 1–10 节不重复的文字，图片请按节单独获取。")
        cache, rows, size = {}, [], 0
        for sid in ids:
            text = content(db, p, sid, local=local, cache=cache)
            size += len(text)
            if size > 60000:
                raise Problem("合读文字超过 6 万字，请减少节数，或用 section 单读一节。")
            rows.append(dict(section=sid, text=text))
        return dict(id=ident, version=p["version"], phase="read", sections=rows)
    if action in ("read", "image"):
        _keys(req, (*_COMMON, "section"), ("version",))
        val = content(db, p, req["section"], local=local, image=action == "image")
        result = dict(id=ident, section=req["section"], version=p["version"], phase=action)
        if action == "image":
            if not val:
                raise Problem("这节没有可供核对的图片。")
            result["image_png"] = val
        else:
            result["text"] = val
        return result
    if type(req.get("version")) is not int or req["version"] != p["version"]:
        raise Problem(_STALE)
    if action == "clean" and local:
        _keys(req, base)
        handoffs.retire(db, "project", ident)
        db.execute("DELETE FROM project_edits WHERE project=?", (ident,))
        db.execute("DELETE FROM material WHERE project=?", (ident,))
        db.execute("UPDATE learning SET body=NULL WHERE id=?", (ident,))
        db.execute("DELETE FROM phone_receipts WHERE library=? AND project=?", (service.target.identity, ident))
        return dict(id=ident, cleaned=True)
    if action in ("share", "revoke") and local:
        _keys(req, base, ("discover", "preview", "omit_guidance") if action == "share" else ())
        if action == "share":
            if p["paused"] or not any(s["selected"] for s in p["sections"]):
                raise Problem("请先恢复任务并选择需要开放的章节。")
            # Local re-sharing is an explicit project grant, independent of the default deck.
            guidance.require_project(db, dict(p, _route=""))
            omit = req.get("omit_guidance", False)
            if type(omit) is not bool:
                raise Problem("请确认本次是否附带偏好和方法。")
            if "preview" in req or guidance.legacy_preferences(p) or omit:
                preview = guidance.preview(service, db, p)
                if req.get("preview") != preview:
                    raise Problem("交接内容已变化，请刷新后核对本次分享。")
            p["_route"] = ""
            grant(db, p, session, omit_guidance=omit)
            access = p["_access"]
            access["handoff"] = handoffs.issue(db, service, "project", ident, p["version"] + 1,
                                               access["until"], req.get("discover", False))
        else:
            revoke(p)
    elif action in ("pause", "resume"):
        _keys(req, base)
        p["paused"] = action == "pause"
        p["waiting"] = False
    elif p["paused"]:
        raise Problem("任务已暂停，请先继续。")
    elif action in ("append", "change", "plan"):
        if action == "append":
            _keys(req, base, (*sources, "supplement_for") if local else sources)
            start = len(p["sections"])
            if "supplement_for" in req:
                target = next((s for s in p["sections"] if s["id"] == req["supplement_for"]), None)
                if not target or target.get("supplement_for") or req.get("reference"):
                    raise Problem("请选择原材料中的一节，再补充文字或可见页面截图。")
            _append(db, p, req)
            if "supplement_for" in req:
                _supplement(p, target, start)
            else:
                p["plan"] = study_plan.suggest(dict(p, sections=p["sections"][start:]), previous=p["plan"])
            if p.get("custom_plan"):
                p.setdefault("_suggested_sections", []).extend(s["id"] for s in p["sections"][start:])
        elif action == "change":
            _keys(req, base, (*_META, "selected", "practice", "deck_id", "replace_languages") if local else _META)
            if not local and isinstance(req.get("preferences"), dict) and "languages" in req["preferences"]:
                raise Problem("请在 Anki 中更改已交接任务的制卡语言。")
            _change(p, req, service=service, db=db)
            if "goal" in req:
                project_drafts.update_goal(db, service, p)
        else:
            _keys(req, (*base, "plan"))
            issued = [r for r in p["plan"] if r.get("batch")]
            p["plan"] = study_plan.checked_plan(p, req["plan"], previous=issued)
            p["custom_plan"] = True
            p.pop("_suggested_sections", None)
        if action in ("append", "plan") and p.get("_omitted"):
            _complete_plan(p)  # Reject conflicting edits before saving either side.
            active = {row["id"] for row in p["plan"]}
            p["_omitted_links"] = {k: v for k, v in p["_omitted_links"].items() if k in active}
        p["plan_version"] += 1
        if local:
            revoke(p)
    elif action in ("fail", "retry"):
        _keys(req, (*base, "points", "error") if action == "fail" else base, ("points",))
        want = "pending" if action == "fail" else "failed"
        index = {r["id"]: r for r in p["plan"] if r["state"] == want}
        ids = req.get("points", list(index))
        if (not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i in index for i in ids)
                or len(set(ids)) != len(ids)):
            raise Problem("请选择对应的未完成学习点，已送审和已保留内容不会重做。")
        for key in ids:
            if action == "fail":
                index[key].update(state="failed", error=value(req["error"], 250))
            else:
                index[key].pop("error")
                index[key]["state"] = "pending"
        p["waiting"] = False
    else:
        raise Problem("不支持此学习任务操作。")
    p["version"] += 1
    save(db, p)
    return _details(service, db, p, session, {}, local)
