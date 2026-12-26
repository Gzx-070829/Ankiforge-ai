"""Versioned reports supplied by a host Agent. No provider or writer lives here.

Prepare omits the candidate answer. Compare records the independent attempt
before returning the candidate. Only record changes visible review metadata.
Independence and material access are declarations by the client.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import re
import secrets
import time

from .collection import Problem, digest
from . import handoffs
from .dependencies import binding, image_version
from .inputs import _identifier, _keys
from .preferences import task_options

_COMMON = ("op", "session", "id", "action", "version")
_DECISIONS = {
    "keep": {"correct"},
    "revise": {"fact", "condition", "unsupported", "citation", "off_topic", "goal", "burden"},
    "uncertain": {"uncertain", "unsupported", "condition"},
    "optional": {"optional"},
}
_METHODS = ("same_session", "separate_context")
_INVALID = "复核记录与本版不符，请重新读取题面，再提交独立作答。"


def matches_source(task, text):
    """Only the current, complete workbench input with matching text references."""
    if not text or task.get("origin") != "workbench" or len(text) > 100000:
        return False
    stamp = hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()
    refs = [ref for item in task["items"] if item["selected"] for ref in item.get("evidence", [])
            if ref.get("kind") != "image"]
    return bool(refs) and all(r.get("origin") == "workbench" and r.get("version") == stamp for r in refs)


def handoff_prompt(task, *, source=False, pictures=False):
    scope = "请取本版工作台原文" if source else "请仅按摘录复核文字"
    if task.get("project"):
        scope = "如已在学习任务中开放所需原文，请按节核对，否则仅按摘录复核文字"
    if pictures:
        scope += "，并取本版已选图片"
    return (f'请用 AnkiForge 复核任务 {task["id"]} 第 {task["version"]} 版的选中项。{scope}。'
            "先独立作答再对照候选，记录依据和未覆盖处。不要猜测没看到的内容。"
            "只给必要的最小修改建议，保留我的编辑。记录后在 Anki 打开审核，等我确认。")


class Handoff:
    """Explicit, in-memory disclosure. Never serialized or accepted in client input."""

    def __init__(self, task, session, *, source=None, pictures=False, discover=False):
        if task.get("state") != "draft" or task.get("scope_closed"):
            raise Problem("请重新打开可用草稿。")
        if source is not None and not matches_source(task, source):
            raise Problem("工作台材料已更换，或摘录并非来自当前全文。请只复核摘录。")
        self.source = source
        self.images = {i["id"]: image_version(i) for i in task["items"]
                       if pictures and i["selected"] and i.get("png")}
        self.key = (task["id"], task["version"], task["collection"], session)
        self.expires = time.monotonic() + 600
        self.handoff = handoffs.ticket("review", task["id"], task["version"], time.time() + 600, discover)

    def permits(self, task, session):
        return (time.monotonic() < self.expires and task["state"] == "draft" and
                self.key == (task["id"], task["version"], task["collection"], session))

    def matches_reply(self, reply, session):
        # Also check at the main-thread delivery boundary: consent can be
        # withdrawn while an Anki query is waiting or running.
        return (time.monotonic() < self.expires and session == self.key[3] and
                (reply.get("id"), reply.get("version")) == self.key[:2])

    def revoke(self):
        self.expires = 0
        self.source = None
        self.images = {}


def _text(value, maximum, label, *, empty=False):
    if (not isinstance(value, str) or len(value) > maximum or (not empty and not value.strip())
            or re.search(r"[\x00-\x08\x0b-\x1f\ud800-\udfff]", value.replace("\r\n", "\n"))):
        raise Problem(f"请提供{label}，最多 {maximum} 字，不能含控制字符。")
    return value.strip()


def _index(records, possible):
    if not isinstance(records, list) or not 1 <= len(records) <= len(possible):
        raise Problem("请指定本批需要复核的条目。")
    result = {}
    for r in records:
        if not isinstance(r, dict):
            raise Problem(_INVALID)
        key = _identifier(r.get("id"))
        if key not in possible or key in result:
            raise Problem(_INVALID)
        result[key] = r
    return result


def _question(item, kind):
    front = item["front"]
    if kind == "cloze":
        def hide(m):
            hint = m[2].partition("::")[2]
            return "[…"+ (" " + hint if hint else "") + "]"
        front = re.sub(r"\{\{c([0-9]{1,3})::([^{}]*)\}\}", hide, front)
    out = dict(id=item["id"], front=front, evidence=item.get("evidence", []),
               image_version=image_version(item), reverse=bool(item.get("reverse")))
    if item.get("occlusions"):
        out["occlusions"] = item["occlusions"]
    if not out["evidence"] and item.get("quote"):
        out["evidence"] = [dict(quote=item["quote"], locator=item["locator"])]
    return out


def _prepare(task, req, items, grant):
    _keys(req, _COMMON, ("only", "include_source"))
    only = req.get("only", [k for k, i in items.items() if i.get("selected")])
    if (not isinstance(only, list) or not 1 <= len(only) <= len(items)
            or not all(isinstance(k, str) and k in items for k in only)
            or len(set(only)) != len(only) or type(req.get("include_source", False)) is not bool):
        raise Problem("请指定当前任务中的一个或多个条目，不要重复。")
    goal = task["goal"]
    if (task.get("origin") == "workbench" and task.get("kind") == "cloze"
            and any(goal == i["front"][:300] for i in items.values())):
        # Existing picture-only workbench drafts used to copy the whole
        # front into an empty goal, including the hidden answer(s).
        goal = "根据随卡图完成挖空"
    result = dict(phase="prepare", id=task["id"], version=task["version"], goal=goal,
                  method=task["method"], kind=task.get("kind", "basic"),
                  questions=[_question(items[k], task.get("kind")) for k in only],
                  preferences=task_options(task.get("preferences", {})),
                  review_fix_available=not task.get("review_fixes"),
                  next="先看获准的材料与图独立作答，再用 compare 对照。摘录只能证明文字存在。")
    if grant:
        result["available"] = dict(source=bool(grant.source), images=[k for k in only if k in grant.images])
    if req.get("include_source"):
        if not grant or not grant.source:
            raise Problem("未开放本版工作台原文。请使用已获准的材料，或仅按摘录复核并注明范围。")
        result["source"] = grant.source
    if task.get("project"):
        result["project_id"] = task["project"]["id"]
        for q in result["questions"]:
            q["sections"] = list(dict.fromkeys(items[q["id"]].get("sections", ())))
    return result


def _compare(task, req, items):
    _keys(req, (*_COMMON, "method", "answers"))
    if req["method"] not in _METHODS:
        raise Problem("请注明原会话复查或独立上下文复核。")
    answers = _index(req["answers"], items)
    stored = {}
    for key, raw in answers.items():
        _keys(raw, ("id", "independent_answer", "text_access", "image_seen"))
        if (raw["text_access"] not in ("full", "excerpt", "none") or
                type(raw["image_seen"]) is not bool or raw["image_seen"] and not items[key].get("png")):
            raise Problem("请按实际情况说明看到的是全文、摘录还是没有原文，以及是否查看了随卡图。")
        stored[key] = dict(independent_answer=_text(raw["independent_answer"], 1500, "独立简答"),
                           text_access=raw["text_access"], image_seen=raw["image_seen"],
                           binding=binding(task, items[key]))
    # One pending comparison, not an ever-growing log of partial answers.
    comparison = secrets.token_hex(12)
    task["_comparison"] = dict(id=comparison, method=req["method"], version=task["version"],
                               session=digest(req["session"]), answers=stored)
    fields = ("id", "front", "back", "extra", "caption", "evidence", "occlusions", "reverse")
    candidates = []
    for key in stored:
        item = items[key]
        entry = {k: item[k] for k in fields if k in item}
        entry["image_version"] = image_version(item)
        entry["changes"] = item.get("review", {}).get("changes", [])
        entry["recheck"] = item.get("review", {}).get("reasons", [])
        candidates.append(entry)
    return dict(phase="compare", id=task["id"], version=task["version"],
                comparison=comparison, candidates=candidates,
                next="逐项对照，保留等价答案。用 record 说明依据、简短理由、最小建议和未覆盖处。")


def _record(item, raw, attempt, task, now):
    _keys(raw, ("id", "decision", "category", "reason", "evidence"), ("suggestion", "uncovered"))
    verdict, category = raw["decision"], raw["category"]
    if (not isinstance(verdict, str) or not isinstance(category, str) or
            category not in _DECISIONS.get(verdict, ())):
        raise Problem("请区分保留、必要修订、不确定与可选建议，并注明对应的问题类别。")
    answer = attempt["answers"][item["id"]]
    if binding(task, item) != answer["binding"]:
        raise Problem(_INVALID)
    why = _text(raw["reason"], 480, "简短理由")
    position = _text(raw["evidence"], 400, "支持或反证位置，缺失时注明缺什么依据")
    suggestion = _text(raw.get("suggestion", ""), 650, "最小修改建议", empty=verdict not in ("revise", "optional"))
    uncovered = _text(raw.get("uncovered", ""), 360, "未覆盖部分", empty=True)
    refs = item.get("evidence") or []
    gaps = []
    if item.get("png") and not answer["image_seen"]:
        gaps.append("未查看随卡原图。")
    text_needed = any(r.get("kind") != "image" for r in refs) or not item.get("png")
    if text_needed and answer["text_access"] != "full":
        gaps.append("仅对照摘录，未核实全文。" if answer["text_access"] == "excerpt" else "未取得材料全文。")
    # Without relevant evidence a client cannot turn a guess into an
    # automatic repair, even by explicitly requesting a factual correction.
    missing = (item.get("png") and not answer["image_seen"]) or (
        text_needed and answer["text_access"] == "none")
    if gaps and (verdict in ("keep", "optional") or (verdict == "revise" and missing)):
        verdict = category = "uncertain"
    if verdict == "uncertain" and not gaps and not uncovered:
        raise Problem("请在 uncovered 写明哪些部分无法判断。")
    return dict(**answer, method=attempt["method"], time=now, decision=verdict, category=category,
                evidence=position, reason=why, suggestion=suggestion, uncovered="".join([*gaps, uncovered]),
                materials=list(dict.fromkeys(r["version"] for r in refs
                                             if r.get("version") and r.get("kind") != "image")),
                image_version=image_version(item), content_version=task["version"],
                goal=task["goal"])


def check_batch(task, checks):
    """Self-reported pass over a subset. Never count it as independent work."""
    items = {i["id"]: i for i in task["items"]}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for key, raw in _index(checks, items).items():
        _keys(raw, ("id", "decision", "category", "reason", "text_access", "image_seen"), ("uncovered",))
        item = items[key]
        decision, category = raw["decision"], raw["category"]
        if not isinstance(decision, str) or not isinstance(category, str) or category not in _DECISIONS.get(decision, ()):
            raise Problem("请区分必要修改、无法判断和可选润色，并说明具体原因。")
        access, seen = raw["text_access"], raw["image_seen"]
        if access not in ("full", "excerpt", "none") or type(seen) is not bool:
            raise Problem("请按实际查看的材料记录检查范围。")
        if seen and not item.get("png"):
            raise Problem(f"条目 {key} 没有随卡图，image_seen 应为 false。看过课件页图可在检查理由中说明。")
        reason = _text(raw["reason"], 260, "本项检查理由")
        gap = _text(raw.get("uncovered", ""), 200, "未覆盖的内容", empty=True)
        needs_text = not item.get("png") or any(r.get("kind") != "image" for r in item.get("evidence", []))
        missing = []
        if needs_text and access == "none":
            missing.append("未取得文字依据。")
        if item.get("png") and not seen:
            missing.append("未查看随卡图片。")
        if missing or gap and decision in ("keep", "optional"):
            decision = category = "uncertain"
        if decision == "uncertain" and not (missing or gap):
            raise Problem("请在 uncovered 指出待判断的具体内容。")
        entry = dict(method="same_session", decision=decision, category=category, reason=reason, time=now,
                     text_access=access, image_seen=seen, uncovered="".join(missing) + gap,
                     content_version=task["version"], binding=binding(task, item))
        item["check"] = entry
        prior = item.get("review", {})
        if (prior.get("state") == "stale" and decision in ("keep", "optional") and not gap
                and (not needs_text or access == "full") and not item.get("_crossed_picture")):
            item["review"] = dict(state="unreviewed", changes=prior.get("changes", []), reasons=[])
            item.pop("_pending_parts", None)


def run(task, req, grant=None):
    """A None result asks Service for the complete, freshly rendered review."""
    action = req.get("action")
    if task["state"] != "draft" or type(req.get("version")) is not int:
        raise Problem("只有当前待审草稿可复核。")
    if action in ("record", "quick"):
        required = ("checks",) if action == "quick" else ("comparison", "reports")
        _keys(req, (*_COMMON, *required), ("defer_open",))
        if req["version"] == task["version"] - 1 and task.get("_last_review") == digest(req):
            return None  # identical retry after a lost response
    if req["version"] != task["version"]:
        raise Problem("任务已更新，请读取最新状态后复核。")
    items = {i["id"]: i for i in task["items"]}
    if action == "quick":
        check_batch(task, req["checks"])
        task["version"] += 1
        task["_last_review"] = digest(req)
        task.pop("_comparison", None)
        return None
    if action == "prepare":
        return _prepare(task, req, items, grant)
    if action == "image":
        _keys(req, (*_COMMON, "item_id"))
        key = _identifier(req["item_id"])
        item = items.get(key)
        if not grant or not item or not item.get("png") or grant.images.get(key) != image_version(item):
            raise Problem("未开放这张图。请在 Anki 的“请 Agent 复核”中选择本版图片，或说明未看到原图。")
        return dict(phase="image", id=task["id"], version=task["version"], item_id=key,
                    image_version=grant.images[key], image_png=item["png"])
    if action == "compare":
        return _compare(task, req, items)
    if action != "record":
        raise Problem("请使用 quick 批量检查，或 prepare、image、compare、record 增强复核。")
    attempt = task.get("_comparison")
    if (not attempt or req["comparison"] != attempt["id"] or attempt["version"] != task["version"]
            or attempt["session"] != digest(req["session"])):
        raise Problem(_INVALID)
    reports = _index(req["reports"], attempt["answers"])
    if reports.keys() != attempt["answers"].keys():
        raise Problem("请为每个独立作答提供一条判断，无法判断时注明范围。")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for key, raw in reports.items():
        item = items[key]
        record = _record(item, raw, attempt, task, now)
        previous = item.get("review", {})
        resolved = record["decision"] in ("keep", "optional") and not record["uncovered"]
        if resolved:
            item.pop("_crossed_picture", None)
            item.pop("_pending_parts", None)
        item["review"] = dict(state="recorded", changes=previous.get("changes", []),
                              reasons=[] if resolved else previous.get("reasons", []), record=record)
    task["version"] += 1
    task["_last_review"] = digest(req)
    del task["_comparison"]
    return None


def limit_repair(task, req):
    """One explicitly labelled automatic repair batch. Manual revisions stay open."""
    if type(req.get("review_fix", False)) is not bool:
        raise Problem("请注明是否为自动复核修订。")
    if not req.get("review_fix"):
        return
    if task.get("review_fixes"):
        raise Problem("本批自动复核修订已达上限。请保留疑点交给用户，不要自动循环修改。")
    eligible = {i["id"] for i in task["items"] if
                (i.get("review", {}).get("record") or i.get("check", {})).get("decision") == "revise"}
    changes = _index(req["changes"], eligible)
    if "goal" in req or any(set(c) & {"selected", "reverse"} for c in changes.values()):
        raise Problem("复核修订只改必要内容，不能自动改学习目标、选择或出卡方向。")
    task["review_fixes"] = 1
