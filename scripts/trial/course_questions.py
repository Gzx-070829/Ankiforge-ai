"""One offline family for the optional overnight collection.

The full product accepts free-form agent instructions. This launcher can apply
two explicit questioning strategies and an exact user-supplied reminder. It
never interprets arbitrary preferences as code or sends anything to a model.
"""
from __future__ import annotations

import random
import re
from secrets import token_hex

TOPIC = "离散卷积"
COURSE = "信号与系统"
GOAL = "离散卷积 · 对齐两列下标"
# These are stored rule signatures. Keep them separate from question copy.
PROMPTS = {
    "pair": ("先列下标对", "先按输入下标递增列出配对和各项乘积，再给总和。"),
    "miss": ("找出零贡献", "再找出一个非零输入，说明它为什么没有贡献。"),
}
REMINDER = "题末自问 / "
LIMIT = 68
CONDITION = "只在离散线性卷积中使用。"
CODE = re.compile(r"night_(base|pair|miss)_([a-f0-9]{16})")
_UNSPECIFIED = object()


def trace(numbers, letter):
    return "，".join(rf"\({letter}[{k}]={v}\)" for k, v in sorted(numbers.items()))


def data(seed):
    rng = random.Random(int(seed, 16))
    pick = lambda: rng.choice((-4, -3, -2, -1, 1, 2, 3, 4))
    # Vary whether the term count changes on the neighbouring sample.
    # A single product or an unaligned row-by-row sum must not pass.
    equal_count = bool(int(seed, 16) & (1 << 63))
    for _ in range(200):
        xs = sorted(rng.sample(range(-4, 5), 4))
        n = rng.choice((-2, -1, 0, 1, 2))
        x = {i: pick() for i in xs}
        h = {j: pick() for j in sorted(rng.sample(range(n-3, n+5), 4))}
        a, b = (terms(t, x, h) for t in (n, n+1))
        unaligned = sum(v * w for v, w in zip(x.values(), h.values()))
        if (2 <= len(a) <= 3 and 2 <= len(b) <= 3 and (len(a) == len(b)) == equal_count
                and sum(a.values()) != sum(b.values())
                and all(sum(v.values()) not in v.values() and sum(v.values()) != unaligned for v in (a, b))):
            return n, x, h
    if equal_count:
        return 1, {-2: -3, -1: -4, 0: 4, 3: 1}, {-1: 4, 1: 3, 3: -2, 5: -1}
    return -2, {-3: -4, -2: -2, 2: 4, 3: 2}, {-5: 4, -3: -1, 0: 3, 1: -3}


def terms(n, x, h):
    return {(i, n-i): x[i]*h[n-i] for i in sorted(x) if n-i in h}


def validate_reminder(reminder):
    if (not isinstance(reminder, str) or len(reminder) > LIMIT or reminder.strip() != reminder
            or re.search(r"[\x00-\x1f{}<>\\]", reminder)):
        from ankiforge_ai.agent.collection import Problem
        raise Problem("提醒请写一句普通文字，比较符号可用 ≤、≥。")
    if reminder:
        from ankiforge_ai.agent.inputs import _text
        _text("front", reminder)


def requirement(style):
    prompt = "列出乘积不为零的下标对（x 在前）"
    if style == "pair":
        return "按 x 的下标递增，" + prompt + "，写出各项乘积，再求和。"
    return prompt + "、各项乘积和总和。" + (PROMPTS["miss"][1] if style == "miss" else "")


def check_line(pairs):
    """One authored step on the reverse. Each pair and product wraps as a unit."""
    pairs_and_products = " ".join(rf"\(({i}, {j})\to {v}\)" for (i, j), v in pairs.items())
    addition = "".join(f"{v:+d}" for v in pairs.values()).lstrip("+")
    return pairs_and_products + rf"\[{addition}={sum(pairs.values())}\]"


def sample(key, reminder="", variant=None):
    style, seed = CODE.fullmatch(key).groups()
    n, x, h = data(seed)
    if variant == 0:
        n += 1
    if variant == 1:
        # Transfer to an LTI output. Avoid reuse of the first result.
        old = sum(terms(n, x, h).values())
        for offset in range(1, 50):
            candidate = data(f"{int(seed, 16)+offset:x}")
            if sum(terms(*candidate).values()) != old:
                n, x, h = candidate
                break
        else:
            raise ValueError("未生成有区分度的新题，请再试一次。")
    validate_reminder(reminder)
    source = trace(x, "x") + "\n" + trace(h, "h") + "\n其余样本均为零。"
    if variant == 1:
        title = rf"离散线性时不变系统的 \(y[{n}]\) 是多少？"
        title += "\n" + r"\(x\) 为输入，\(h\) 为单位脉冲响应。"
        explanation = "先把输出写成输入与单位脉冲响应的卷积。演算用的是另一组数据。"
    else:
        title = rf"求离散线性卷积 \((x\ast h)[{n}]\)。"
        explanation = "时刻增加了一个采样间隔，参与相乘的样本也要重找。"
    pairs = terms(n, x, h)
    missing = next(k for k in x if n-k not in h)
    first = rf"\((x\ast h)[{n}]={sum(pairs.values())}\)。"
    summary = check_line(pairs)
    if style == "miss":
        summary += rf"零贡献示例　\(x[{missing}]\) 对应 \(h[{n-missing}]=0\)。"
    rows = [rf"用 \(i+j={n}\) 找配对。先定 \(i\)，再查 \(h[{n}-i]\)。"]
    for (i, j), v in pairs.items():
        factor = str(h[j]) if h[j] > 0 else f"({h[j]})"
        rows.append(rf"\(x[{i}]\,h[{j}]\) \(={x[i]}\times {factor}={v}\)")
    prompt = requirement(style)
    front = title + "\n" + source + "\n" + prompt + ("\n我的提醒　" + reminder if reminder else "")
    return dict(front=front, back="\n".join([first, summary, *rows]), explanation=explanation, quote=source)


def init(s, deck):
    course = s.learning_library("save", course=None, name=COURSE, enabled=True,
                                options=dict(method="formula", goal=GOAL))
    s.learning_library("bind", course=course["id"], deck_id=deck, enabled=True, share=False)
    return course["id"]


def _route(s, db, meta):
    """Only an explicitly confirmed replacement can supersede the launch marker."""
    root = meta.get("original_course", meta["course"])
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='night_course'").fetchone():
        row = db.execute("SELECT course, nonce FROM night_course WHERE library=? AND deck=? AND original=?",
                         (s.target.identity, meta["deck"], root)).fetchone()
        if row:
            return dict(meta, original_course=root, course=row[0], route_nonce=row[1])
    return {**{k: v for k, v in meta.items() if k not in ("original_course", "route_nonce")}, "course": root}


def routed(s, meta):
    with s._guarded() as db:
        return _route(s, db, meta)


def _recovery(s, db, meta, *, previous=None):
    from ankiforge_ai.agent import personal
    from ankiforge_ai.agent.collection import digest
    lib, did = s.target.identity, meta["deck"]
    state = personal.state(db, lib, s.target)
    profiles = {p["id"]: p for p in state["profiles"]}
    deck = next((d for d in state["decks"] if d["id"] == did), None)
    if not deck or meta != _route(s, db, meta) or (previous is None and meta["course"] in profiles):
        return None
    link = db.execute("SELECT course, enabled, share, nonce FROM course_decks WHERE library=? AND deck=?",
                      (lib, did)).fetchone()
    # Do not turn a paused course, unrelated profile or same-name profile into a default.
    if link and (not link[1] or link[2] or not profiles.get(link[0], {}).get("enabled")):
        return None
    cid = link[0] if link else ""
    if cid:
        name = profiles[cid]["name"]
    else:
        used = {p["name"] for p in profiles.values()}
        name = COURSE
        count = 1
        while name in used:
            name = f"{COURSE} · 本机 {count}"
            count += 1
    identity = digest([lib, s.session, meta, deck, link, previous, profiles.get(cid), personal.epoch(db, lib, cid)])
    return dict(course=cid, name=name, deck=deck["name"], identity=identity)


def recovery(s, meta):
    with s._guarded() as db:
        return _recovery(s, db, meta)


def _set_route(s, db, meta, course):
    root = meta.get("original_course", meta["course"])
    key = (s.target.identity, meta["deck"], root)
    db.execute("CREATE TABLE IF NOT EXISTS night_course(library TEXT, deck INTEGER, original TEXT, "
               "course TEXT, nonce TEXT, PRIMARY KEY(library,deck,original))")
    if course == root:
        db.execute("DELETE FROM night_course WHERE library=? AND deck=? AND original=?", key)
    else:
        db.execute("INSERT OR REPLACE INTO night_course VALUES(?,?,?,?,?)", (*key, course, token_hex(12)))
    return _route(s, db, meta)


def recover(s, meta, shown):
    """Replace a missing 02 route only. No draft migration, no sharing or name matching."""
    from ankiforge_ai.agent import personal
    from ankiforge_ai.agent.collection import Problem
    with s._guarded() as db:
        current = _recovery(s, db, meta)
        if not current or current != shown:
            raise Problem("课程或牌组已变化，请重新核对。")
        cid = current["course"]
        if not cid:
            cid = personal.local(s, db, "save", course=None, name=current["name"], enabled=True,
                                 options=dict(method="formula", goal=GOAL))["id"]
            personal.local(s, db, "bind", course=cid, deck_id=meta["deck"], enabled=True, share=False)
        updated = _set_route(s, db, meta, cid)
        checked = _recovery(s, db, updated, previous=meta["course"])
        if not checked or checked["course"] != cid:
            raise Problem("课程或牌组已变化，请重新核对。")
        return dict(action="recover", previous=meta["course"], meta=updated, checked=checked)


def supported(pack, link):
    """Only the two exact local signatures and their original conditions are executable."""
    if (not pack.get("personal") or pack["method"] != "formula" or pack["scope"] != TOPIC
            or pack["exceptions"] != CONDITION or pack["direction"] != "application"
            or pack["topic"] != TOPIC or link["topic"] != TOPIC or link["direction"] != "application"):
        return None
    found = unpack(pack["instructions"])
    if found and pack["name"] == PROMPTS[found[0]][0]:
        return found
    return None


def _previous(state, course, *, active=None):
    from ankiforge_ai.agent.collection import Problem
    rules = []
    for link in state["assignments"]:
        if link["course"] != course:
            continue
        for p in state["packages"]:
            if p["id"] == link["id"] and p["version"] == link["version"] and (found := supported(p, link)):
                rules.append(dict(id=link["id"], version=link["version"], enabled=link["enabled"],
                                  style=found[0], reminder=found[1]))
    if len(rules) > 1:
        candidates = [r for r in rules if r["enabled"]]
        if len(candidates) == 1:
            return candidates[0]
        if active is not None:
            # A one-off selection or an explicit skip may mask other enabled rules.
            used = {(r["id"], r["version"]) for r in active if r["scope"] == "course"}
            candidates = [r for r in candidates if (r["id"], r["version"]) in used]
        if not candidates:
            return {}  # Several paused versions are not a request to resume one.
        if len(candidates) == 1:
            return candidates[0]
        raise Problem("本课同时启用了多条卷积问法，请核对生效项。")
    return rules[0] if rules else {}


def previous(s, course):
    return _previous(s.learning_library("state"), course)


def unpack(text):
    for style, (_, instruction) in PROMPTS.items():
        if text == instruction:
            return style, ""
        prefix = instruction + REMINDER
        if text.startswith(prefix) and len(prefix) < len(text) <= len(prefix)+LIMIT:
            from ankiforge_ai.agent.collection import Problem
            try:
                validate_reminder(text[len(prefix):])
            except Problem:
                return None
            return style, text[len(prefix):]
    return None


def _local_guidance(s, db, meta):
    from ankiforge_ai.agent import guidance, personal
    _check(_route(s, db, meta), meta)
    decks = personal.decks(s.target)
    context, record = guidance.quick(s, db, dict(deck_id=meta["deck"], method="formula",
                                              direction="application", topic=TOPIC),
                                     caps=decks, local_course=meta["course"])
    name = next(d["name"] for d in decks["decks"] if d["id"] == meta["deck"])
    return context, record, name


def _snapshot(s, db, meta):
    """The same live route, version and skip as a real submit. Local only."""
    from ankiforge_ai.agent import personal
    from ankiforge_ai.agent.collection import Problem
    deck, course = meta["deck"], meta["course"]
    lib = s.target.identity
    g, record, deck_name = _local_guidance(s, db, meta)
    state = personal.state(db, lib, s.target)
    rule = _previous(state, course, active=record["active"])
    title = next(p["name"] for p in state["profiles"] if p["id"] == course)
    active = g["methods"]
    if len(active) > 1:
        raise Problem("本机一次只用一种卷积问法，请先核对启用项。")
    style, reminder = "base", ""
    if active:
        item = active[0]
        if item["scope"] == "once":
            pending, cid = personal.trial(db, lib, s.session, deck)
            if (cid != course or not pending or pending["id"] != item["id"]
                    or not pending.get("_solo")):
                raise Problem("这条临时问法不适用于本课，请先核对。")
            style, reminder = _trial_style(pending)
        elif (item["scope"] == "course" and rule and rule["enabled"] and rule["id"] == item["id"]
              and rule["version"] == item["version"]):
            style, reminder = rule["style"], rule["reminder"]
        else:
            raise Problem("本机只支持「先列下标对」和「找出零贡献」，请核对其他生效项。")
    return dict(rule=rule, title=title, deck_name=deck_name, use=g["use"], route=meta.get("route_nonce"),
                enabled=bool(active), style=style, reminder=reminder,
                once=bool(active and active[0]["scope"] == "once"), paused=bool(rule and not rule["enabled"]),
                skipped=bool(rule and any(item["id"] == rule["id"] for item in record["paused"])))


def summary(s, meta):
    with s._guarded() as db:
        return _snapshot(s, db, meta)


def _check(current, shown):
    from ankiforge_ai.agent.collection import Problem
    if current != shown:
        raise Problem("课程或问法已变化，请重新打开核对。")


def _trial_style(pack):
    from ankiforge_ai.agent.collection import Problem
    parsed = unpack(pack["instructions"])
    if (not parsed or not pack.get("_solo") or pack["name"] != PROMPTS[parsed[0]][0]
            or pack["method"] != "formula" or pack["scope"] != TOPIC or pack["topic"] != TOPIC
            or pack["direction"] != "application" or pack["exceptions"] != CONDITION):
        raise Problem("本机只能保留完整的两种卷积问法。请选择问法并单独填写提醒。")
    return parsed


def _source(s, db, meta, shown, adopt):
    """Read the saved draft, not text or a course supplied by a dialog."""
    from ankiforge_ai.agent import personal, workshop
    from ankiforge_ai.agent.collection import Problem
    task = s._load(db, shown["id"])
    origin = task.get("origin_rules", {})
    if (not CODE.fullmatch(task["id"]) or task["state"] != "draft"
            or task["collection"] != s.target.identity or task["collection"] != shown.get("collection")
            or task["version"] != shown.get("version") or not origin.get("local_lesson")
            or origin["course"] != meta["course"] or task["deck_id"] != meta["deck"]
            or task["model_id"] != meta["model"] or task["method"] != "formula"
            or len(task["items"]) != 1 or task["items"][0]["id"] != "signal"):
        raise Problem("原题或课程已变化，请重新核对最新版。")
    s._target(task)
    s._check_scope(task)
    s._checked_view(task, db, shown["snapshot"], "题目已变化，请重新核对。", approving=True)
    source = {k: shown[k] for k in ("id", "version", "collection", "snapshot")}
    if adopt:
        pack, course = personal.trial(db, s.target.identity, s.session, meta["deck"], applied_to=task["id"])
        if (not pack or course != meta["course"] or origin["active"] != [
                dict(id=pack["id"], name=pack["name"], version=pack["version"], scope="once")]):
            raise Problem("这次试用已结束或已被替换。请回到试学重新选择问法。")
        style, reminder = _trial_style(pack)
        item = task["items"][0]
        generated = sample(task["id"], reminder)
        if (CODE.fullmatch(task["id"])[1] != style or item.get("extra")
                or any(item[k] != generated[k] for k in ("front", "back"))):
            raise Problem("这道题后来有修改。请从「调整问法」重新选择，原题不变。")
        return dict(source, adopt=True, style=style, reminder=reminder, trial=pack["id"])
    # A free-form edit stays on the original question. Never turn its
    # numbers, expression, answer or source into a new rule by guessing.
    diff = workshop._diff(task, "signal")
    return dict(source, adopt=False, fields=[r["field"] for r in diff])


def prepare(s, meta, shown, *, adopt):
    with s._guarded() as db:
        source = _source(s, db, meta, shown, adopt)
        return dict(_snapshot(s, db, meta), source=source)


def choose(s, meta, shown, action, style="", reminder="", *, key=None, activate=_UNSPECIFIED):
    """Never install a pending rule before a question actually exists."""
    from ankiforge_ai.agent import personal
    from ankiforge_ai.agent.collection import Problem
    course = meta["course"]
    source = shown.get("source")
    if activate is _UNSPECIFIED:
        activate = action != "course" or not shown["paused"]
    if (action not in ("once", "course", "pause", "resume") or (source and action != "course")
            or type(activate) is not bool or (not activate and (action != "course" or not shown["paused"]))):
        raise Problem("请选择这次要怎样使用问法。")
    if action in ("once", "course"):
        if style not in PROMPTS:
            raise Problem("请先选一种问法。")
        validate_reminder(reminder)
        name, instruction = PROMPTS[style]
        rule = dict(course=course, direction="application", topic=TOPIC, scope=TOPIC, name=name,
                    instructions=instruction + (REMINDER + reminder if reminder else ""),
                    exceptions=CONDITION)
    if action == "once":
        return create(s, meta, shown, trial=rule, key=key)
    with s._guarded() as db:
        if source:
            _check(_source(s, db, meta, source, source["adopt"]), source)
        before = _snapshot(s, db, meta)
        _check(before, {k: v for k, v in shown.items() if k != "source"})
        current = before["rule"]
        if before["once"]:
            raise Problem("有一条问法等待试用。请先出题，或在「本次要求」中取消。")
        same = current and (style, reminder) == (current["style"], current["reminder"])
        lib = s.target.identity
        if action in ("pause", "resume") or same:
            enabled = action != "pause" and activate
            if not current or current["enabled"] == enabled:
                raise Problem("本课问法已变化，请重新打开核对。")
            personal.assign(db, lib, course=course, id=current["id"], version=current["version"], enabled=enabled)
        else:
            edit = dict(previous=current["id"], version=current["version"]) if current else {}
            saved = personal.remember(db, lib, s, lifetime="course", method="formula", **rule, **edit)
            if not activate:
                personal.assign(db, lib, course=course, id=saved["id"], version=saved["version"], enabled=False)
        if source and source["adopt"]:
            personal.cancel_trial(db, lib, deck_id=meta["deck"])
        after = _snapshot(s, db, meta)
        return dict(before=before, after=after, action=action)


def _linked(s, db, meta):
    """Join the effective rules to their exact version, including global fallbacks."""
    from ankiforge_ai.agent import personal
    from ankiforge_ai.agent.collection import digest
    lib, cid = s.target.identity, meta["course"]
    g, record, deck_name = _local_guidance(s, db, meta)
    state = personal.state(db, lib, s.target)
    course = next(c["name"] for c in state["profiles"] if c["id"] == cid)
    packs = {(p["id"], p["version"]): p for p in state["packages"]}
    links = {r["id"]: r for r in state["assignments"] if r["course"] == cid}
    rows = []
    for item in record["active"]:
        origin = item["scope"]
        key = item["id"], item["version"]
        if origin == "once":
            pack, _ = personal.trial(db, lib, s.session, meta["deck"])
            if not pack:
                continue
            link = dict(course=cid, id=key[0], version=key[1], enabled=True,
                        topic=pack["topic"], direction=pack["direction"])
        else:
            pack = packs[key]
            link = (links[item["id"]] if origin == "course" else
                    dict(course=cid, id=key[0], version=key[1], enabled=True, topic="", direction=""))
        rows.append(dict(link, title=course, deck_name=deck_name, active=True, origin=origin,
                         supported=bool(supported(pack, link)),
                         **{k: pack[k] for k in ("name", "scope", "instructions", "exceptions")},
                         identity=digest([lib, meta, deck_name, g["use"], item, pack, link])))
    return rows


def conflicts(s, meta):
    from ankiforge_ai.agent.collection import Problem
    with s._guarded() as db:
        try:
            _snapshot(s, db, meta)
        except Problem:
            return _linked(s, db, meta)
    return []


def _repair_check(s, db, meta, shown):
    from ankiforge_ai.agent import personal
    from ankiforge_ai.agent.collection import digest
    g, _, deck_name = _local_guidance(s, db, meta)
    return digest([shown, meta, deck_name, g["use"], personal.assignments(db, s.target.identity, meta["course"])])


def pause_conflict(s, meta, shown):
    """Pause only the exact displayed link. Preserve every installed method and every old draft."""
    from ankiforge_ai.agent import personal
    from ankiforge_ai.agent.collection import Problem
    with s._guarded() as db:
        if not shown.get("active") or not shown.get("enabled"):
            raise Problem("请选择当前生效的那一条。")
        try:
            _snapshot(s, db, meta)
        except Problem:
            if shown not in _linked(s, db, meta):
                raise Problem("这条方法的内容、版本或适用课已变化。请重新核对。")
            if shown["origin"] == "once":
                raise Problem("请在原题的「本次要求」中取消临时问法，或等它过期。")
            # A disabled course assignment shadows the global copy, only in this course.
            personal.assign(db, s.target.identity, course=meta["course"], id=shown["id"], version=shown["version"],
                            enabled=False, direction=shown["direction"], topic=shown["topic"])
            return dict(action="repair", link=shown, checked=_repair_check(s, db, meta, shown))
        raise Problem("本课已能出题，请回到课程确认。")


def undo(s, meta, receipt):
    """Undo just this course change. Do not touch old drafts or another course."""
    from ankiforge_ai.agent import personal
    from ankiforge_ai.agent.collection import Problem
    with s._guarded() as db:
        if receipt.get("action") == "recover":
            _check(meta, receipt["meta"])
            _check(_recovery(s, db, meta, previous=receipt["previous"]), receipt["checked"])
            return dict(meta=_set_route(s, db, meta, receipt["previous"]))
        if receipt.get("action") == "repair":
            link = receipt["link"]
            _check(_repair_check(s, db, meta, link), receipt["checked"])
            if link["origin"] == "global":
                return personal.unassign(db, s.target.identity, course=meta["course"], id=link["id"])
            return personal.assign(db, s.target.identity, course=meta["course"], id=link["id"],
                                   version=link["version"], enabled=True, direction=link["direction"],
                                   topic=link["topic"])
        _check(_snapshot(s, db, meta), receipt["after"])
        old, new = (receipt[k]["rule"] for k in ("before", "after"))
        lib, course = s.target.identity, meta["course"]
        if old:
            personal.assign(db, lib, course=course, id=old["id"], version=old["version"], enabled=old["enabled"])
        if not old or new["version"] != old["version"]:
            shared = any(r["course"] != course and (r["id"], r["version"]) == (new["id"], new["version"])
                         for r in personal.assignments(db, lib))
            if shared:
                raise Problem("另一门课也在使用这个版本，未撤销。请在「课程与方法」中调整。")
            personal.local(s, db, "remove", id=new["id"], version=new["version"])
        return _snapshot(s, db, meta)


def create(s, meta, shown=None, *, trial=None, key=None):
    from ankiforge_ai.agent.collection import Problem
    live = summary(s, meta)
    if shown is not None:
        _check(live, shown)
    if trial:
        style, reminder = _trial_style(dict(trial, method="formula", _solo=True))
    else:
        style, reminder = live["style"], live["reminder"]
    key = key or "night_" + style + "_" + token_hex(8)
    if not CODE.fullmatch(key) or CODE.fullmatch(key)[1] != style:
        raise Problem("本次问法已变化，请重新核对。")
    row = sample(key, reminder)
    n, x, _ = data(CODE.fullmatch(key)[2])
    goal = f"离散卷积 · 时刻 {n} · x[{min(x)}]={x[min(x)]}"
    return s.request(dict(op="submit", id=key, session=s.session, method="formula", goal=goal,
              source=row["quote"], model_id=meta["model"], deck_id=meta["deck"], use=live["use"],
              items=[dict(id="signal", quote=row["quote"], locator="本机练习", front=row["front"], back=row["back"])]),
              local_trial=trial, local_course=meta["course"])


def repeat(s, meta):
    prior = next((k for k, state, _ in s.workspace()["tasks"] if CODE.fullmatch(k) and state == "draft"), "")
    if prior:
        return s.request(dict(op="open", session=s.session, id=prior))


class Transfer:
    """Regenerate only an unedited mathematical prompt. Never guess edits."""
    dynamic = True

    def reminder(self, view):
        key = view.get("task_id", "")
        if (view.get("origin") != "draft" or view.get("state") != "local"
                or not CODE.fullmatch(key) or view.get("item_id") != "signal"):
            return None
        original = view["original"]
        base = sample(key)
        front = original["front"]
        if original["back"] != base["back"] or not front.startswith(base["front"]):
            return None
        suffix = front[len(base["front"]):]
        if not suffix:
            return ""
        prefix = "\n我的提醒　"
        if (suffix.startswith(prefix) and suffix.count("\n") == 1 and
                len(suffix) <= LIMIT+len(prefix) and not re.search(r"[{}<>\\]", suffix)):
            return suffix[len(prefix):]
        return None

    def supports(self, view):
        return self.reminder(view) is not None

    def open(self, service, ident, index):
        from ankiforge_ai.agent import variations as v
        from ankiforge_ai.agent.collection import Problem
        from ankiforge_ai.agent.inputs import _text
        from ankiforge_ai.ui.variation import local_view
        with service._transaction() as db:
            record = v._load(db, service, ident)
            original = v._detail(service, db, record)
            reminder = self.reminder(original)
            if index not in (0, 1) or reminder is None:
                raise Problem("原题已变，请回到本课生成新题。")
            task, item, _ = v._source(service, db, record)
            answer = sample(original["task_id"], reminder, index)
            record.update(reply={k: _text(k, answer[k]) for k in ("front", "back")},
                          explanation=_text("goal", answer["explanation"]), state="ready",
                          version=record["version"] + 1, methods=False, media=False)
            service._view(v._practice(service, db, record, task, item, {}), db=db)
            v._save(db, record)
        return local_view(service, "get", id=ident)
