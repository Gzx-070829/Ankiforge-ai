"""What changed in a candidate, separate from advice about its correctness.

Source text labels are presentation. Image labels can point at different
objects even when the file is unchanged. Personal selections and receipt
metadata must not change the content which a reviewer assessed.
"""
from __future__ import annotations

import hashlib
import base64

from .collection import digest

_LABELS = {"picture": "图片", "region": "图证位置", "source": "材料与摘录",
           "front": "题面", "back": "答案", "extra": "补充", "caption": "图注",
           "reverse": "出卡方向", "occlusions": "遮挡区域", "goal": "学习目标"}


def image_version(item):
    if item.get("png"):
        return hashlib.sha256(base64.b64decode(item["png"])).hexdigest()
    return ""


def components(item):
    refs = item.get("evidence") or []
    sources = [(r.get("kind"), r.get("version"), r.get("offset"), r.get("quote"),
                r.get("origin"), r.get("url")) for r in refs if r.get("kind") != "image"]
    if not refs and item.get("quote"):
        sources.append(("legacy", item["quote"]))
    regions = [(r.get("locator"), r.get("roi"), r.get("url")) + (("practice_crop",) if r.get("practice_crop") else ())
               for r in refs if r.get("kind") == "image"]
    return dict(picture=image_version(item), region=regions, source=sources,
                **{k: item.get(k) for k in ("front", "back", "extra", "caption", "reverse", "occlusions")})


def binding(task, item):
    """Bind advice to the exact semantics, not the mutable task version."""
    return digest([task["id"], item["id"], task["goal"], task["method"],
                   task.get("preferences", {}), task.get("kind"), components(item)])


def _reasons(changed, row, reverted, kind):
    multiline = (kind in ("cloze", "occlusion", "reverse") or
                 kind == "optional_reverse" and row.get("reverse"))
    if reverted:
        yield "已保留原图，但当前答案来自使用另一张图的修订。请核对答案与原图是否一致。"
    elif "picture" in changed:
        if not row.get("png"):
            yield "图片已移除，请确认题面和答案不再依赖原图。"
        elif multiline:
            yield "图片已变，请逐张核对题面和答案与当前图中位置。"
        elif "back" not in changed:
            yield "图片已变，答案沿用上一版。请按新图核对对象、方向和读数。"
        else:
            yield "图片与答案一起改过，请对照当前图核实标注和读数。"
    elif "region" in changed:
        yield "图证位置有变，请核对标记所指的对象与答案。"
    if "source" in changed:
        yield "材料或摘录已变，请按当前依据重查条件、数字和对象。"
    if "goal" in changed:
        yield "学习目标已改，请核对题面、提示强度和要回忆的内容。"
    if kind == "cloze" and "front" in changed:
        yield "挖空正文或答案已改，请核对各空与提示。"
    elif kind == "cloze" and "back" in changed:
        yield "挖空背面补充已改，请与正文核对。"
    elif multiline and changed.intersection({"front", "back"}):
        yield "内容已改，请逐张核对实际出题方向和答案。"
    elif "front" in changed and "back" not in changed:
        if "extra" in changed:
            yield "题面和补充已改，请核对原答案是否仍适用。"
        else:
            yield "题面已改，答案未改。请核对原答案是否仍适用。"
    if "occlusions" in changed or "reverse" in changed:
        yield "出题方式已变，请逐张检查遮挡或反向题面是否泄题。"
    if "caption" in changed and "picture" not in changed:
        yield "图注已改，请与图中位置和答案核对。"
    if "extra" in changed and "back" not in changed and ("front" not in changed or multiline):
        yield "补充已改，请核对解释与答案是否一致。"
    if not multiline and "back" in changed and not changed.intersection({"picture", "source", "region", "goal"}):
        yield "答案已改，请按当前题面和依据复核结论。"


def changed(item, before, *, goal_changed=False, kind="basic"):
    """Called at publication, including publication of an editor merge."""
    after = components(item)
    delta = {key for key in after if after[key] != before[key]}
    if goal_changed:
        delta.add("goal")
    if not delta:
        return
    item.pop("check", None)
    current = item.get("review", {})
    prior = item.get("_paired_picture", {})
    reverted = ("picture" in delta and "back" not in delta
                and bool(after["picture"]) and after["picture"] == prior.get("original")
                and before["picture"] == prior.get("replacement")
                and digest(after["back"]) == prior.get("answer"))
    if delta.intersection({"picture", "back"}):
        item.pop("_crossed_picture", None)
    if reverted:
        item["_crossed_picture"] = True
    if "picture" in delta:
        item.pop("_paired_picture", None)
        if "back" in delta and before["picture"] and after["picture"]:
            item["_paired_picture"] = dict(original=before["picture"], replacement=after["picture"],
                                           answer=digest(after["back"]))
    # An unrelated edit cannot quietly clear an unresolved material change.
    pending = set(item.get("_pending_parts", ())) | delta
    item["_pending_parts"] = sorted(pending)
    labels = [_LABELS[k] for k in _LABELS if k in pending]
    if kind == "cloze":
        labels = [{"题面": "挖空正文", "答案": "背面补充"}.get(k, k) for k in labels]
    crossed = item.get("_crossed_picture", False)
    reasons = list(_reasons(pending, item, crossed, kind))
    invalidated = current.get("record", {}).get("time", current.get("invalidated"))
    item["review"] = dict(state="stale", changes=labels, reasons=list(dict.fromkeys(reasons)))
    if invalidated:
        item["review"]["invalidated"] = invalidated


def for_display(task, item):
    review = item.get("review")
    if not review:
        return dict(state="unreviewed", reasons=[], changes=[])
    record = review.get("record")
    if record and record.get("binding") != binding(task, item):
        return dict(state="stale", changes=["内容"], reasons=["当前内容与上次复核不一致，请重新核对。"])
    return review
