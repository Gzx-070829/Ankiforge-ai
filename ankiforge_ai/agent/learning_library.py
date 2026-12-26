"""Collection-scoped preferences and opt-in, data-only teaching methods.

The desktop owns all mutations. Resolving a task reads only its selected layers.
Transactions and the current collection identity come from Service.
"""
from __future__ import annotations

import json
import re
import secrets

from .collection import Problem
from .preferences import language_codes, overlay, parse
from .study_plan import ROUTES, count, value

VERSION = "1.4.0"
MAX_JSON = 32 * 1024
LIMITS = dict(name=60, source=160, scope=160, inputs=160, instructions=700, example=260,
              avoid=260, check=200, exceptions=160)
DEFAULT = dict(goal="理解关键关系并能独立回忆", budget=8, method="concept",
               notes="", exclude="", preferences={})


def _sample(method, name, scope, inputs, instructions, example, avoid, check, exceptions):
    return dict(schema=1, id="forge." + method, name=name, method=method, version=VERSION,
                source=f"AnkiForge · ankiforge-{method} · MIT", scope=scope, inputs=inputs,
                instructions=instructions, example=example, avoid=avoid, check=check, exceptions=exceptions)


BUILTINS = (
    _sample("concept", "用反例区分概念", "理解条件、因果和易混项", "原文、比较对象、已学内容",
            "选一个会影响决定的事实。若混淆两条规则也能答对，改问各自适用的对象，或换一个结果会分开的情境。",
            "蓝绿证均可入馆，只有蓝证可外借。想带书回家，办哪种证？答蓝证。",
            "蓝绿证均可入馆，只有蓝证可外借。问两种证能否入馆，区分不出外借权限。",
            "把两种权限对调再答。只猜一个结论就能过整组时，改问具体选择或最少缺项。",
            "只记名称时直接问。允许多解，原文不足时说明缺口。"),
    _sample("formula", "把选式和计算分开", "数学与工程应用", "已知量、单位、适用条件、求解目标",
            "选式时只给情境事实。试一次易混算法，若同值，换一个能区分的数据或问关键中间量。答案保留条件和单位。",
            "长方形长 3 米、宽 2 米，求面积。答 6 平方米。把两边相加会得到 5，能看出错误。",
            "长宽都是 2 米，只问面积的数字，相加也得 4。",
            "用原式反代并核对量纲、参照和起点。检查别题是否直接给出了所求量。",
            "只练默写可直接问公式。接受等价推导，缺已知量不硬算。"),
    _sample("language", "按交际意图练习", "语境理解或主动表达", "上下文、说话双方、语气、目标方向",
            "理解题留原句，问意图或限制。表达题给角色和意图，隐藏措辞，等价说法放补充。",
            "想请同学明天中午前答复，用英语怎么问？可答 Could you let me know by noon tomorrow?",
            "请用 Could you let me know by noon tomorrow 开头提问。题面已把整句给出。",
            "替换说法后核对对象、时间和承诺。另一题给了原句时，按目标选一种方向或换情境。",
            "指定默写时可要求原句。没有音频只练书面对话。"),
    _sample("visual", "用原图核对读数", "读图、区域定位与比较", "可用原图、轴与单位、任务要求",
            "在原图中找到对象、刻度和图例，保留必要参照。比较时分清逐项或累计，缺测先看上下界。",
            "一组已记 8 次，另一天缺测。另一组共 8 次。前组可能更少吗？答至少持平，缺测的次数非负。",
            "一组已记 8 次，另一天缺测。另一组共 8 次。直接判为平手，把缺测当成零。",
            "遮住图，能否靠图注或邻题答对？换图后重新定位。",
            "无原图、刻度不清或图文冲突时说明缺口，不从图名推断读数。"),
)


# Older databases stored the version and enabled flag, without a copy of the
# built-in text. Preserve the exact advice the learner chose until they switch.
_V13 = tuple(dict(pack, version="1.3.0") for pack in (
    _sample("concept", "用反例区分概念", "理解条件、因果和易混项", "原文、比较对象、已学内容",
            "先列判断成立的条件。用改变一个条件的情境提问，答案说明判断和最短理由。初学者给参照，熟练者优先练边界。",
            "馆内阅览证只能馆内使用。问能否借书回家，答不能，证件只授权馆内阅读。",
            "只背两种证件的名字，或者把允许申请写成已经批准。",
            "换掉一条前提，检查答案是否也要改。多个答案成立时保留分歧。",
            "仅凭名称猜不出用途时先回查原文。"),
    _sample("formula", "把选式和计算分开", "数学与工程应用", "已知量、单位、适用条件、求解目标",
            "先决定考选式、推导还是代入。选式题保留决定适用性的事实。计算题写出换算和单位，结果旁补一句物理含义。",
            "每段时长 0.8 秒，连续五段共 4 秒。答案可接受 4000 毫秒。",
            "用末速度乘以全程用时求变速运动的路程。",
            "核对参照对象和起算点，再查量纲、零分母和边界，代回验证数量级。",
            "关键条件缺失时说明还需哪些量，避免补造已知数。"),
    _sample("language", "按交际意图练习", "语境理解或主动表达", "上下文、说话双方、语气、目标方向",
            "理解题给原句，问对象、态度和限制。表达题给身份、意图和必要条件，隐藏目标短语。非默写题允许符合语境的等价说法。",
            "同学道谢时，用英语回应一句，给一种即可。可答 You're welcome. 或 No problem.",
            "把多个自然答法中的一句当成唯一标准，默认再做一张反向卡。",
            "把答案放回对话，核对人物、时间和语气。",
            "没有音频时不能声称练过听辨。"),
    _sample("visual", "用原图核对读数", "读图、区域定位与比较", "可用原图、轴与单位、任务要求",
            "先不看图注，独立读取对象、坐标、单位、图例和位置，再选读数、比较或遮挡。保留图证，图像改变后重新定位。",
            "问折线在哪一段不变。按两个相邻点的横坐标回答，并指出纵坐标相同。",
            "图例与文字冲突时仅凭图注决定颜色，或根据示意图推断精确长度。",
            "核对图中区域和原始比例尺。说清逐项还是累计，确认标签没有提前给出答案。",
            "拿不到原图或刻度模糊时标记待核对。"),
))


def schema(db):
    # 0.24 reads its profile JSON strictly. Keep the optional codes outside it.
    db.execute("CREATE TABLE IF NOT EXISTS learning_languages("
               "library TEXT, id TEXT, codes TEXT, PRIMARY KEY(library,id))")
    db.execute("CREATE TABLE IF NOT EXISTS learning_profiles("
               "library TEXT, id TEXT, name TEXT, enabled INTEGER, options TEXT,"
               "PRIMARY KEY(library,id), UNIQUE(library,name))")
    db.execute("CREATE TABLE IF NOT EXISTS learning_methods("
               "library TEXT, id TEXT, version TEXT, enabled INTEGER, body TEXT,"
               "PRIMARY KEY(library,id,version))")


def _options(data):
    if not isinstance(data, dict) or set(data) - DEFAULT.keys():
        raise Problem("只接受学习目标、卡数、方法、偏好、排除范围和说明。")
    result = {}
    for key, limit in (("goal", 300), ("exclude", 300), ("notes", 500)):
        if key in data:
            result[key] = value(data[key], limit, optional=key != "goal")
    if "method" in data:
        if data["method"] not in ROUTES:
            raise Problem("请选择概念、公式、语言或读图。")
        result["method"] = data["method"]
    prefs = parse(data.get("preferences", {}))
    old_budget = prefs.pop("budget", None)
    if "budget" in data or old_budget:
        result["budget"] = count(data.get("budget", old_budget))
    if prefs:
        result["preferences"] = prefs
    return result


def with_feedback(options, reason):
    """Preview only. The learner chooses a scope and explicitly applies or saves."""
    result = _options(options)
    note = value(reason, 500)
    result["notes"] = value("\n".join(filter(None, (result.get("notes"), note))), 500)
    return result


def _suggestion_courses(db, library, project):
    """Only the linked course, or a choice of courses for an unbound draft."""
    from . import projects

    bound = projects.load(db, project, library).get("_course", "") if project else ""
    return dict(bound=bound, courses=[
        dict(id=k, name=name, notes=json.loads(options).get("notes", ""))
        for k, name, options in db.execute(
            "SELECT id,name,options FROM learning_profiles WHERE library=? AND enabled=1 "
            "AND id<>'' AND (?='' OR id=?) ORDER BY name", (library, bound, bound))
    ])


def _append_suggestion(db, library, project, preview, suggestion):
    # The service runs this entire operation in one immediate transaction.
    if preview not in _suggestion_courses(db, library, project)["courses"]:
        raise Problem("课程或补充说明已变化，请重新打开建议核对。")
    row = _get(db, library, preview["id"])
    if suggestion in preview["notes"].splitlines():
        raise Problem("课程中已有这条建议。")
    options = with_feedback(row["options"], suggestion)
    return _save(db, library, row["id"], row["name"], options, row["enabled"])


def catalog(db, library):
    return [dict(id=k, name=n, enabled=bool(e)) for k, n, e in db.execute(
        "SELECT id,name,enabled FROM learning_profiles WHERE library=? AND id<>'' ORDER BY name", (library,))]


def _get(db, library, course):
    row = db.execute("SELECT name,enabled,options FROM learning_profiles WHERE library=? AND id=?",
                     (library, course)).fetchone()
    if not row:
        if course:
            raise Problem("当前学习库没有这门课程，请重新选择。")
        return dict(id="", name="通用偏好", enabled=True, options={})
    options = json.loads(row[2])
    extra = db.execute("SELECT codes FROM learning_languages WHERE library=? AND id=?",
                       (library, course)).fetchone()
    if extra:
        options.setdefault("preferences", {})["languages"] = language_codes(json.loads(extra[0]))
    return dict(id=course, name=row[0], enabled=bool(row[1]), options=options)


def resolve(db, library, course="", defaults=None, overrides=None):
    result = dict(DEFAULT, preferences={})
    layers = [{} if defaults is None else defaults]
    for key in (("", course) if course else ("",)):
        row = _get(db, library, key)
        if row["enabled"]:
            layers.append(row["options"])
    layers.append({} if overrides is None else overrides)
    for layer in layers:
        data = _options(layer)
        result["preferences"] = overlay(result["preferences"], data.pop("preferences", {}))
        result.update(data)
    return result


def _save(db, library, course, name, options, enabled):
    if type(enabled) is not bool:
        raise Problem("请选择是否启用偏好。")
    if course is None:
        course = "c" + secrets.token_hex(9)
    else:
        _get(db, library, course)
    name = value(name, 50) if course else "通用偏好"
    if (course and name == "通用偏好" or "\n" in name or
            db.execute("SELECT 1 FROM learning_profiles WHERE library=? AND name=? AND id<>?",
                       (library, name, course)).fetchone()):
        raise Problem("请使用不同的课程名称。")
    data = _options(options)
    codes = data.get("preferences", {}).pop("languages", None)
    if codes:
        db.execute("INSERT OR REPLACE INTO learning_languages VALUES(?,?,?)",
                   (library, course, json.dumps(codes)))
        if not data["preferences"]:
            data.pop("preferences")
    else:
        db.execute("DELETE FROM learning_languages WHERE library=? AND id=?", (library, course))
    body = json.dumps(data, ensure_ascii=False)
    db.execute("INSERT INTO learning_profiles VALUES (?,?,?,?,?) ON CONFLICT(library,id) DO UPDATE SET "
               "name=excluded.name,enabled=excluded.enabled,options=excluded.options",
               (library, course, name, enabled, body))
    return _get(db, library, course)


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise Problem("方法包中有重复字段。")
    return dict(pairs)


def decode(text):
    """One small JSON object, exact keys and scalar values. No paths, plug-ins or handlers."""
    if not isinstance(text, str) or len(text) > MAX_JSON or len(text.encode("utf-8", "replace")) > MAX_JSON:
        raise Problem("请导入 32 KiB 以内的 JSON 方法包。")
    try:
        data = json.loads(text, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise Problem("方法包内容无效，请参考导出的 JSON 样例。") from None
    if not isinstance(data, dict) or set(data) != set(BUILTINS[0]) or type(data["schema"]) is not int or data["schema"] != 1:
        raise Problem("方法包字段或格式版本不符。请从内置方法导出样例，保留全部字段。")
    if not isinstance(data["id"], str) or not re.fullmatch(r"[a-z][a-z0-9_.-]{1,47}", data["id"]):
        raise Problem("方法编号请使用 2 至 48 个小写英文字母、数字、点或短横线，以字母开头。")
    if not isinstance(data["version"], str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,3})(?:\.(?:0|[1-9][0-9]{0,3})){2}", data["version"]):
        raise Problem("版本号请使用 1.0.0 这样的三段数字。")
    if data["method"] not in ROUTES:
        raise Problem("方法适用范围应为 concept、formula、language 或 visual。")
    for key, limit in LIMITS.items():
        data[key] = value(data[key], limit)
        if not all(c.isprintable() or c == "\n" for c in data[key]):
            raise Problem("方法包含有不可见控制字符。")
    if any(c in data["name"] for c in "<>\n"):
        raise Problem("方法名称请用单行纯文字。")
    return data


def _packs(db, library, *, active=False):
    rows = db.execute("SELECT id,version,enabled,body FROM learning_methods WHERE library=? "
                      "AND (?=0 OR enabled=1) ORDER BY rowid", (library, active))
    records = {(k, v): (bool(e), body) for k, v, e, body in rows}
    for sample in BUILTINS:
        enabled, _ = records.get((sample["id"], sample["version"]), (False, None))
        if enabled or not active:
            yield dict(sample, enabled=enabled, builtin=True)
    for (k, v), (enabled, body) in records.items():
        if body:
            yield dict(json.loads(body), enabled=enabled, builtin=False)
        elif v == "1.3.0":
            for old in _V13:
                if old["id"] == k:
                    yield dict(old, enabled=enabled, builtin=True)


def methods(db, library, method, known_versions=None):
    """Only the applicable delta. Examples and provenance stay in the local editor."""
    if method not in ROUTES:
        raise Problem("不支持此制卡方法。")
    known = {} if known_versions is None else known_versions
    if (not isinstance(known, dict) or len(known) > 128 or
            not all(isinstance(v, str) and len(v) <= 32 for v in known.values())):
        raise Problem("请用方法编号与版本号的对应表说明已读方法。")
    return [dict(id=p["id"], name=p["name"], version=p["version"],
                 instructions=f'适用于{p["scope"]}。{p["instructions"]}\n检查：{p["check"]}\n限制：{p["exceptions"]}')
            for p in _packs(db, library, active=True)
            if p["method"] == method and known.get(p["id"]) != p["version"]]


def _install(db, library, text):
    pack = decode(text)
    if pack["id"].startswith("forge."):
        raise Problem("内置方法保留原编号。自定义副本请使用其他编号。")
    existing = list(_packs(db, library))
    if sum(not p["builtin"] for p in existing) >= 64:
        raise Problem("已有 64 个本地方法版本，请移除不再需要的版本。")
    for old in existing:
        if old["id"] == pack["id"]:
            if old["version"] == pack["version"]:
                raise Problem("这一版本已存在。请更新版本号或更换编号。")
            if old["method"] != pack["method"]:
                raise Problem("同一方法的适用类别应保持一致。")
    db.execute("INSERT INTO learning_methods VALUES(?,?,?,0,?)",
               (library, pack["id"], pack["version"], json.dumps(pack, ensure_ascii=False)))
    return dict(pack, builtin=False, enabled=False)


def _package(db, library, action, id, version, enabled=None):
    selected = next((p for p in _packs(db, library) if p["id"] == id and p["version"] == version), None)
    # A saved choice may name the previous built-in before this library has
    # used it. An explicit activation makes it visible, never catalog lookup.
    if not selected and action == "enable" and enabled is True:
        selected = next((p for p in _V13 if p["id"] == id and p["version"] == version), None)
    if not selected:
        raise Problem("找不到所选方法版本，请刷新后再试。")
    if action == "export":
        return json.dumps({k: selected[k] for k in BUILTINS[0]}, ensure_ascii=False, indent=2)
    if action == "remove" and not selected["builtin"]:
        db.execute("DELETE FROM learning_methods WHERE library=? AND id=? AND version=?", (library, id, version))
        return
    if action != "enable" or type(enabled) is not bool:
        raise Problem("请选择启用或停用。内置方法不能移除。")
    if enabled:
        db.execute("UPDATE learning_methods SET enabled=0 WHERE library=? AND id=?", (library, id))
    db.execute("INSERT INTO learning_methods VALUES(?,?,?,?,NULL) ON CONFLICT(library,id,version) "
               "DO UPDATE SET enabled=excluded.enabled", (library, id, version, enabled))


def local(db, library, action="state", **kwargs):
    """Desktop-only API. Never forward a wire action directly to this dispatcher."""
    if action == "suggestion_courses":
        return _suggestion_courses(db, library, **kwargs)
    if action == "append_suggestion":
        return _append_suggestion(db, library, **kwargs)
    if action == "catalog":
        return catalog(db, library)
    if action == "resolve":
        return resolve(db, library, **kwargs)
    if action == "state":
        profiles = [_get(db, library, "")] + [_get(db, library, r["id"]) for r in catalog(db, library)]
        return dict(profiles=profiles, packages=list(_packs(db, library)))
    if action == "save":
        return _save(db, library, **kwargs)
    if action == "delete":
        db.execute("DELETE FROM learning_languages WHERE library=? AND id=?", (library, kwargs["course"]))
        db.execute("DELETE FROM learning_profiles WHERE library=? AND id=?", (library, kwargs["course"]))
        return
    if action == "import":
        return _install(db, library, **kwargs)
    if action in ("enable", "export", "remove"):
        return _package(db, library, action, **kwargs)
    raise Problem("请选择本地偏好或方法操作。")
