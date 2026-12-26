"""Local drafts stay off the transport until the editor explicitly publishes them."""

from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import json
import sqlite3
import time

from .collection import digest

EDITABLE = ("front", "back", "extra", "selected", "caption", "png", "evidence", "reverse", "occlusions")
MEDIA = ("png", "caption", "occlusions")


def _has_image_ref(row):
    return any(ref.get("kind") == "image" for ref in row.get("evidence") or ())


def media_value(row, *, evidence=False):
    keys = MEDIA + ("evidence",) if evidence else MEDIA
    return {key: row.get(key) for key in keys}


def choose_local(row, op):
    if op["field"] != "media":
        row[op["field"]] = deepcopy(op["value"])
        return
    for key, value in op["value"].items():
        if value is None:
            row.pop(key, None)
        else:
            row[key] = deepcopy(value)


def local_delta(task, items, conflicts=()):
    """Merge by hash. Keep the previous wording in this private editor buffer only."""
    unresolved = {(op["id"], op["field"]): op for op in conflicts}
    changes = []
    by_id = {item["id"]: item for item in task["items"]}
    for row in items:
        before = by_id[row["id"]]
        # A caption or mask describes a particular picture. Keep a coherent
        # local copy across restarts even if a peer removes that picture.
        existing = unresolved.get((row["id"], "media"))
        # If a citation points at the pixels, its locator must move with the
        # picture. Keep text-only references independent when possible.
        grouped = ((_has_image_ref(before) or _has_image_ref(row) or media_value(before) != media_value(row))
                   and (row["id"], "evidence") not in unresolved)
        if existing:
            changes.append(existing)
            grouped = "evidence" in existing["value"]
        elif media_value(before, evidence=grouped) != media_value(row, evidence=grouped):
            local = media_value(row, evidence=grouped)
            changes.append(dict(id=row["id"], field="media",
                                base={k: digest(before.get(k)) for k in local},
                                value=deepcopy(local)))
        for key in EDITABLE:
            if key in MEDIA or (key == "evidence" and grouped):
                continue
            existing = unresolved.get((row["id"], key))
            if existing:
                changes.append(existing)
            elif row.get(key) != before.get(key):
                op = dict(id=row["id"], field=key, base=digest(before.get(key)),
                          value=deepcopy(row.get(key)))
                if key == "selected" and op["value"]:
                    op["selection_basis"] = before.get("_selection_basis")
                if key in ("front", "back", "extra") and isinstance(before.get(key), str):
                    op["original"] = before[key]
                changes.append(op)
    return {"version": task["version"], "edits": changes}


def rebase(task, buffer):
    """Apply compatible local fields. Keep both values of every conflict."""
    items = deepcopy(task["items"])
    rows = {i["id"]: i for i in items}
    conflicts = []
    for op in buffer.get("edits", ()):
        row = rows[op["id"]]
        key = op["field"]
        if key == "media":
            local, base = op["value"], op["base"]
            remote = media_value(row, evidence="evidence" in local)
            if remote == local:
                continue
            mine = {k for k in local if digest(local[k]) != base[k]}
            theirs = {k for k in local if digest(remote[k]) != base[k]}
            bound = set(MEDIA)
            if _has_image_ref(local) or _has_image_ref(remote):
                bound.add("evidence")
            different_picture = remote["png"] != local["png"]
            if (any(remote[k] != local[k] for k in mine & theirs)
                    or (different_picture and mine & bound and theirs & bound)):
                # Do not throw away independent edits while choosing between
                # pictures. For the same picture resolve only contested fields.
                choice = dict(local)
                new_base = dict(base)
                for k in theirs - mine:
                    if not different_picture or k not in bound:
                        choice[k] = remote[k]
                        # This value is now the peer's baseline, not our edit.
                        # On the next rebase it may have been retracted.
                        new_base[k] = digest(remote[k])
                # A choice concerning one field must not undo compatible
                # edits when the reviewer chooses the other version.
                independent = {k: local[k] for k in mine - theirs if not different_picture or k not in bound}
                choose_local(row, dict(op, value=independent))
                conflicts.append(dict(op, base=new_base, value=choice))
            else:
                choose_local(row, dict(op, value={k: local[k] for k in mine}))
            continue
        if key not in EDITABLE:
            raise ValueError("本地编辑格式不受支持。")
        if row.get(key) == op["value"]:
            continue
        if key == "selected" and op["value"] and row.get("duplicate"):
            # A disabled checkbox cannot be selected, including via autosave.
            continue
        if (key == "selected" and op["value"]
                and (not row.get("_selection_basis") or op.get("selection_basis") != row["_selection_basis"])):
            # A cached yes predating a duplicate is not explicit reselection.
            conflicts.append(op)
        elif digest(row.get(key)) != op["base"]:
            conflicts.append(op)
        else:
            row[key] = deepcopy(op["value"])
    return items, conflicts


def _editor_ref(ref):
    visible = {k: ref[k] for k in ("quote", "locator", "url", "kind", "offset", "roi", "practice_crop") if k in ref}
    if ref.get("kind") != "image" and "version" in ref and "offset" in ref and "line" in ref:
        visible["_binding"] = {k: ref[k] for k in ("origin", "version", "line", "offset", "multiple", "first")
                               if k in ref}
    return visible


def patches(task, items):
    before = {i["id"]: i for i in task["items"]}
    changes = []
    for item in items:
        row = {"id": item["id"]}
        original = before[item["id"]]
        reaffirm = set()
        if original.get("png") and item.get("png") and original["png"] != item["png"]:
            if _has_image_ref(item):
                reaffirm.add("evidence")
            if original.get("caption"):
                reaffirm.add("caption")
            if original.get("occlusions"):
                reaffirm.add("occlusions")
        for field in EDITABLE:
            value = item.get(field)
            if value == original.get(field) and field not in reaffirm:
                continue
            if field == "evidence":
                value = [_editor_ref(ref) for ref in value]
            row["image" if field == "png" else field] = value
        if len(row) > 1:
            changes.append(row)
    return changes


def checkpoint(path, ident, collection, buffer):
    """SQLite only, safe for the single background checkpoint worker."""
    with closing(sqlite3.connect(path, timeout=4)) as db, db:
        db.execute("PRAGMA secure_delete=ON")
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT body FROM tasks WHERE id=?", (ident,)).fetchone()
        if not row or not row[0]:
            return
        task = json.loads(row[0])
        if task["collection"] != collection or task["state"] != "draft":
            return
        if buffer.get("edits") or buffer.get("trial"):
            db.execute("INSERT OR REPLACE INTO editor VALUES (?,?)",
                       (ident, json.dumps(dict(buffer, touched=time.time_ns()), ensure_ascii=False)))
        else:
            db.execute("DELETE FROM editor WHERE id=?", (ident,))
