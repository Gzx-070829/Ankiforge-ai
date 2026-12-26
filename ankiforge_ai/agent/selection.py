"""One chosen subset and version per local batch-edit request."""
from datetime import datetime, timezone
import secrets
import time

from .collection import Problem, digest
from .inputs import _identifier, _keys
from .study_plan import value

REASONS = ("题意不清", "能猜对", "理由没懂", "太长", "已经会了", "自定义意见")
ACTIONS = ("trial", "shorten", "condition", "beginner", "advanced", "direction", "regenerate")
_EXPIRED = "选中项修订请求已变更或过期。请回到本版审核重新选择。"


def issue(task, session, ids, action, requirements, *, issues=None):
    known = {row["id"] for row in task["items"]}
    if (task["state"] != "draft" or not isinstance(ids, list) or not ids or action not in ACTIONS or
            not all(isinstance(i, str) and i in known for i in ids) or len(set(ids)) != len(ids)):
        raise Problem("请在当前草稿勾选需要修改的条目。")
    requirements = value(requirements, 500)
    notes = {}
    for ident, issue in (issues or {}).items():
        if ident not in ids or issue.get("reason") not in REASONS:
            raise Problem("请先核对本次选择的试学标记。")
        notes[ident] = dict(reason=issue["reason"], detail=value(issue.get("detail", ""), 12000, optional=True))
    task["version"] += 1
    task.pop("_last_review", None)
    task.pop("_comparison", None)
    task["_batch_request"] = dict(ids=ids, action=action, requirements=requirements, issues=notes,
                                  session=digest(session), until=int(time.time()) + 600,
                                  version=task["version"], selection="edit_" + secrets.token_hex(14))


def active(task, session):
    entry = task.get("_batch_request")
    if (entry and entry["version"] == task["version"] and task["state"] == "draft"
            and entry["session"] == digest(session) and entry["until"] > time.time()):
        return entry
    return None


def describe(task, session):
    entry = active(task, session)
    if entry:
        end = datetime.fromtimestamp(entry["until"], timezone.utc).isoformat(timespec="seconds")
        selected = set(entry["ids"])
        return dict(count=len(entry["ids"]), action=entry["action"], requirements=entry["requirements"],
                    positions=[i for i, row in enumerate(task["items"], 1) if row["id"] in selected],
                    expires_at=end)


def read(task, session, req):
    _keys(req, ("op", "session", "id", "action", "version"))
    entry = active(task, session)
    if not entry or type(req["version"]) is not int or req["version"] != entry["version"]:
        raise Problem(_EXPIRED)
    allowed = ("id", "front", "back", "extra", "evidence", "practice", "point", "sections", "caption")
    selected = [{k: row[k] for k in allowed if k in row} | {"has_image": bool(row.get("png"))}
                for row in task["items"] if row["id"] in entry["ids"]]
    for row in selected:
        if row["id"] in entry.get("issues", {}):
            row["trial_issue"] = entry["issues"][row["id"]]
    languages = task.get("preferences", {}).get("languages")
    return dict(describe(task, session), id=task["id"], version=task["version"], goal=task["goal"],
                **({"languages": languages} if languages else {}),
                kind=task.get("kind", "basic"), method=task["method"], selection=entry["selection"],
                project_id=task.get("project", {}).get("id"), selected=selected,
                fields=["front", "back"], guidance="仅修订已选内容，保留补充、依据、媒体和实际卡数。")


def enforce(task, session, req):
    entry = active(task, session)
    if not entry:
        # Expiry must not broaden a limited edit into a whole-batch edit.
        # The learner can reissue the request or edit locally.
        if "selection" in req or task.get("_batch_request"):
            raise Problem(_EXPIRED)
        return
    if req.get("selection") != entry["selection"]:
        raise Problem("用户已限定修订范围。请先用 project 的 selection 读取选择，并原样带回 selection。")
    if ("goal" in req or "source" in req or req.get("review_fix") or not isinstance(req["changes"], list)):
        raise Problem("本次只能调整选中的问题和核心答案。")
    for change in req["changes"]:
        if isinstance(change, dict) and "extra" in change:
            raise Problem("这次只改选中题的正面和答案。请保留补充与助记，去掉 extra 后重试。")
        _keys(change, ("id",), ("front", "back"))
        if _identifier(change["id"]) not in entry["ids"]:
            raise Problem("请只改用户勾选的条目。")
