"""Plan actual review cards over document sections before choosing a template.

These are editable allocation and prompt suggestions. Deciding whether a
statement follows from the reading is the reader's or the host Agent's job.
"""
from __future__ import annotations

import re

from .collection import Problem, digest
from .inputs import _identifier, _keys


ROUTES = ("concept", "formula", "language", "visual")
READING_ORDER = "按材料的章节顺序，先从这里选一个能独立回答的学习点。"
KINDS = ("basic", "reverse", "optional_reverse", "cloze", "occlusion")
STATES = {"pending": "待出卡", "failed": "待重试", "draft": "已送审", "done": "已写入",
          "visit": "回看原文", "explain": "仅作解释", "skip": "跳过", "partial": "部分完成",
          "uncertain": "待核对", "cancelled": "已取消", "writing": "写入待核对", "excluded": "已排除"}


def value(text, limit, *, optional=False):
    if (not isinstance(text, str) or len(text) > limit or not optional and not text.strip()
            or re.search(r"[\x00-\x08\x0b-\x1f\ud800-\udfff]", text.replace("\r\n", "\n"))):
        raise Problem(f"请检查学习任务中的文字，最多 {limit} 字。")
    return text.strip()


def count(n, lower=1, upper=60):
    if type(n) is not int or not lower <= n <= upper:
        raise Problem(f"请提供 {lower} 至 {upper} 的整数。")
    return n


def cost(row):
    """Reserve planned capacity while a draft can still be changed."""
    return row.get("settled", row["cards"])


def matches(words, title):
    phrases = re.split(r"[,，、;；\n]", words.casefold())
    return any(len(p.strip()) >= 2 and p.strip() in title.casefold() for p in phrases)


def practice(method, prefs, kind, has_image):
    direction = prefs.get("direction")
    early = prefs.get("level") == "beginner"
    if method == "language":
        if direction == "expression":
            return "情境表达 · 不给目标短语，允许自然等价说法"
        if direction == "recognition":
            return "语境理解 · 根据对话判断意图或搭配"
        return "语境回忆 · 用一句话补全对话"
    if method == "visual" or has_image and method != "formula":
        return ("读图辨认 · 找准图例、对象和单位" if early or direction == "recognition"
                else "读图应用 · 选定区域，比较读数并说明推断范围")
    if method == "formula" or kind == "formula":
        if direction == "application":
            return "条件应用 · 先选方法，再用单位解释计算结果"
        return ("概念理解 · 说清符号、单位和适用范围" if early
                else "方法选择 · 判断适用条件，给出关键步骤")
    if direction == "application":
        return "迁移应用 · 在新情境中判断边界并说明理由"
    if direction == "recognition":
        return "对比辨认 · 观察例子，指出判断依据"
    if early:
        return "基础理解 · 从直观例子回忆一个关键关系"
    return {"comparison": "辨析 · 说清两种情形的区别", "process": "顺序回忆 · 说明关键步骤和原因",
            "mistake": "纠错 · 找到错误成立所需的条件"}.get(kind, "主动回忆 · 解释关系并辨析一个边界")


def _exercise(project, section, clues, kind):
    """Conservative local prompts for recognisable structures, not generated facts."""
    prefs, method = project["preferences"], project["method"]
    default = practice(method, prefs, kind, section["has_image"] and not section["chars"])
    if prefs.get("direction") in ("expression", "recognition") or method == "language":
        return default
    if section.get("has_image") and not section["chars"]:
        return "图中哪些信息可用？ · 先核对图上的标注，指出能确认的条件和缺失的信息。"
    if "分栏" in section.get("review", ""):
        return "哪些条件要放在一起读？ · 对照原页，找出每组条件对应的结论，避免跨栏串读。"
    if method == "formula" or kind == "formula":
        if re.search(r"下标|索引|[a-zA-Z]\[[-a-zA-Z0-9]+\]", clues + project.get("goal", "")):
            return "下标怎么配才不会错？ · 选一个输出位置，先写出各项的下标配对，再代值计算。"
        return default
    if method != "concept":
        return default
    if re.search("二者选一|任选其一|任意一种|二选一|至少一项", clues):
        return "只满足其中一项够吗？ · 换一个只满足部分要求的例子，判断能否照办，再核对原文。"
    if re.search(r"只能|至多|上限|最多", clues) and re.search(r"提前|以前|之前|到期|之后", clues):
        return "期限和次数分别怎么判断？ · 分别试一个时间不合适、一个超过次数的例子。" if "次" in clues else (
            "什么时候会越过限制？ · 保持其他条件不变，只调整时间，判断是否仍然允许。")
    if re.search("到期|截止|提前|时限", clues):
        return "最晚要在什么时候完成？ · 说出规定的时间，再核对它约束的是哪一步。"
    if re.search("只有|必须|除非|至少|不得|仅当", clues):
        return "少了哪个条件就不成立？ · 保持其他条件不变，试着找出一个反例。"
    return default


def _reason(project, section, text, kind):
    """Explain only signals the local planner actually used or can observe."""
    goal = project.get("goal", "")
    name = section["title"].strip()
    if 2 <= len(name) <= 24 and name in goal:
        return f"你想练的目标里提到了「{name}」，这节可以直接用来练。"
    if section.get("has_image") and not section["chars"]:
        return "这一页只有图。先核对图里的标注，再决定能用哪些信息。"
    if "分栏" in section.get("review", ""):
        return "提取文字的次序可能有误。需要对照页图，看清每组条件的归属。"
    if kind == "formula" or project["method"] == "formula":
        return "同一个数值可能由不同算法得到。练习时要能选对条件和步骤。"
    if project["method"] == "language":
        return "同一句话换个对象或场合，意思和语气就可能变。"
    if kind == "comparison" or re.search(r"二者|区别|相比|不同|或者|二选一", text):
        return "这一段有容易混用的选项，适合放在同一情境里辨别。"
    if re.search(r"只能|不得|必须|条件|上限|至少|仅当", text):
        return "这里有限制条件。换一个条件再问，可以看出是否记住了边界。"
    if kind == "process":
        return "按顺序练一次，检查哪些步骤有先后要求。"
    return READING_ORDER


def _priority(project, section):
    """Identical matching for the outline and the gate on an actual question."""
    hint = ((section.get("outline") or [{}])[0].get("title") or "").strip()
    question = project.get("_question_section") == section["id"]
    keywords = project["goal"] if question else section["title"] + " " + hint
    prefs = project["preferences"]
    focused = matches(prefs.get("focus", ""), keywords)
    reason = ""
    if matches(project.get("exclude", ""), keywords):
        reason = "本次已排除"
    elif not focused and matches(prefs.get("known", ""), keywords):
        reason = "已掌握，保留原文供参考"
    return keywords, focused, reason


def hold(project, section):
    reason = _priority(project, section)[2]
    return reason + "。如需出题，请先调整本次偏好。" if reason else ""


def suggest(project, *, previous=()):
    """Assign scarce slots by stated priorities, then restore reading order."""
    prefs = project["preferences"]
    result = list(previous)
    used = {p["section"] for p in result}
    candidates = []
    for s in project["sections"]:
        if not s["selected"] or s["id"] in used:
            continue
        outline = s.get("outline") or [{}]
        label = s["title"]
        # The structural planner sometimes suggests a clipped paragraph.
        # Use the section heading for long suggestions, but retain the text
        # as a matching hint when the learner has specified priorities.
        hint = (outline[0].get("title") or "").strip()
        topic = (hint if hint and len(hint) <= 42 else label or hint)[:130]
        kind = outline[0].get("type", "concept")
        question = project.get("_question_section") == s["id"]
        keywords, focused, restriction = _priority(project, s)
        priority = 2 if focused else int(outline[0].get("priority") == "essential")
        if prefs.get("level") == "advanced" and kind in ("comparison", "process", "mistake"):
            priority += 1
        role = "card"
        why = "与你指定的重点相符，优先分配练习。" if focused else _reason(project, s, keywords, kind)
        if question:
            topic = s["title"]
            why = "这是本人提出的问题，题中信息有待核对。"
        if not s["chars"] and not s["has_image"]:
            role, why = "visit", "本段没有可核对的文字或图，需回看原文"
        elif restriction:
            role, why = "skip", restriction
        elif s.get("duplicate"):
            role, why = "visit", "已有内容相同的章节，先核对差异"
        pid = "p" + digest(s["id"])[:16]
        while any(row["id"] == pid for row in result):
            pid = "p" + digest(pid)[:16]
        action = ("先核对问题中的条件，再出一道练习。缺少依据时先追问。"
                  if question else _exercise(project, s, keywords, kind))
        entry = dict(id=pid, title=topic, section=s["id"], role=role, kind="basic",
                     why=why, practice=action,
                     cards=int(role == "card"), after=[], also=[], state="pending" if role == "card" else role)
        result.append(entry)
        if role == "card":
            candidates.append((-priority, len(result), entry))
    left = max(0, project["budget"] - sum(map(cost, previous)))
    for _, _, item in sorted(candidates)[left:]:
        item.update(role="visit", cards=0, state="visit", why="预算优先给重点或更早的前置内容")
    first = None
    for p in result:
        if p["role"] == "card":
            if first is None:
                first = p["id"]
            elif p["section"] not in used and prefs.get("level") == "beginner":
                p["after"] = [first]
    if len(result) > 300:
        raise Problem("学习点合计超过 300 个。请精简计划或新建学习任务。")
    return result


def checked_plan(project, rows, *, previous=()):
    """Accept typed, ordered suggestions for the unissued portion only."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= 300:
        raise Problem("请提供 1 至 300 个学习点，按学习顺序排列。")
    plan = list(previous)
    ids = {p["id"] for p in plan}
    selected = {s["id"]: s for s in project["sections"] if s["selected"]}

    def subset(keys, choices):
        return (isinstance(keys, list) and len(keys) <= 8 and all(isinstance(k, str) and k in choices
                for k in keys) and len(set(keys)) == len(keys))

    for r in rows:
        _keys(r, ("id", "title", "section", "practice", "why"),
              ("kind", "role", "cards", "after", "also"))
        pid, sec = _identifier(r["id"]), _identifier(r["section"])
        kind, role = r.get("kind", "basic"), r.get("role", "card")
        also, after = r.get("also", []), r.get("after", [])
        if pid in ids or sec not in selected or not subset(also, selected) or sec in also:
            raise Problem("请使用不重复的学习点编号，只引用本次所选章节。")
        if not subset(after, ids):
            raise Problem("前置知识只能引用前面已列出的学习点。")
        if kind not in KINDS or role not in ("card", "visit", "skip", "explain"):
            raise Problem("请核对卡型和学习点用途。")
        n = count(r.get("cards", 1 if role == "card" else 0), 0, 30)
        if role == "card":
            low, high = {"basic": (1, 1), "reverse": (2, 2), "optional_reverse": (1, 2),
                         "occlusion": (1, 6), "cloze": (1, 30)}[kind]
            if not low <= n <= high or kind == "occlusion" and not any(
                    selected[s]["has_image"] for s in [sec, *also]):
                raise Problem("请按实际卡数安排，双向为 2 张，遮挡必须有原图。")
        elif n:
            raise Problem("解释、回访和跳过的内容不计入卡数。")
        ids.add(pid)
        plan.append(dict(id=pid, title=value(r["title"], 140), section=sec, kind=kind, cards=n, after=after,
                         also=also, why=value(r["why"], 220), practice=value(r["practice"], 200),
                         role=role, state="pending" if n else role))
    if len(plan) > 300 or sum(map(cost, plan)) > project["budget"]:
        raise Problem("所选学习点超过任务卡数上限，请把次要内容改为原文回访。")
    return plan
