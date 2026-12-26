"""A single review/commit protocol. No client operation grants approval."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import time
from contextlib import closing, contextmanager
from copy import deepcopy
from functools import wraps

from ..pipeline.card_quality import evaluate_card_quality
from .collection import Problem, WriteInterrupted, digest, duplicate_key
from .dependencies import for_display
from .inputs import _identifier, _keys, _text, check_display, new_cards, revise
from .preferences import overlay, parse, task_options
from .quality import assess
from . import feedback, guidance, handoffs, incremental, learning_library, personal, projects, review, selection
from . import home_preview, set_quality, variations

METHODS = ("concept", "formula", "language", "visual")


def build_info():
    from .. import __version__
    try:
        info = json.loads((Path(__file__).resolve().parents[1] / "build_info.json").read_text("utf-8"))
        return {key: info.get(key) for key in ("state", "commit", "runtime_sha256")} | {"version": __version__}
    except (AttributeError, OSError, ValueError):
        return {"state": "source", "version": __version__}


def _legacy_counts(db, row):
    """Recover pre-count snapshots without loading notes, rendered faces or editor text."""
    ident = row["id"]
    cursor, seen, revisit = db.execute(
        "SELECT json_extract(body,'$.trial.cursor'),json_extract(body,'$.trial.seen'),"
        "json_extract(body,'$.trial.revisit') FROM editor WHERE id=?", (ident,)).fetchone()
    if seen is None or revisit is None:
        return None, None
    if row["total"] == 1 and cursor:
        active = {cursor}
    else:
        active = {key for key, in db.execute(
            "SELECT f.key FROM editor e,json_each(e.body,'$.trial.faces') f WHERE e.id=?", (ident,))}
        if len(active) > row["total"] and row["prior"] == row["version"]:
            selected = {key for key, in db.execute(
                "SELECT json_extract(i.value,'$.id') FROM tasks t,json_each(t.body,'$.items') i "
                "WHERE t.id=? AND json_extract(i.value,'$.selected') "
                "AND NOT coalesce(json_extract(i.value,'$.duplicate'),0)", (ident,))}
            active = {key for key in active if key.rpartition("/")[0] in selected}
    # Older drafts did not persist all duplicate decisions. Never guess which faces were active.
    if len(active) != row["total"] or (cursor and cursor not in active):
        return None, None
    return len(active.intersection(json.loads(seen or "[]"))), len(active.intersection(json.loads(revisit or "[]")))


def _exclusive(action):
    """A separate SQLite lease spans all journal commits and dies with the process."""
    @wraps(action)
    def run(self, *args, **kwargs):
        with closing(sqlite3.connect(str(self.path) + ".lock", timeout=1)) as lease:
            try:
                lease.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError:
                raise Problem("正在处理另一请求，请稍后用原编号查询。") from None
            return action(self, *args, **kwargs)
    return run


class Service:
    def __init__(self, path, target, session, allowed_deck=None, *, review_grant=None):
        self._allowed_deck = allowed_deck
        self._review_grant = review_grant
        self.path, self.target, self.session = path, target, session
        with self._transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, body TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, value TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS editor(id TEXT PRIMARY KEY, body TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS course_window(library TEXT PRIMARY KEY, context TEXT, token TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS note_refs(nid INTEGER, task TEXT, PRIMARY KEY(nid,task))")
            db.execute("CREATE TABLE IF NOT EXISTS picture_originals(task TEXT, item TEXT, png TEXT NOT NULL,"
                       " PRIMARY KEY(task,item))")
            # Local desktop acknowledgements only. Never keep note text, a file
            # name or a project handoff here, even if the app exits mid-reply.
            db.execute("CREATE TABLE IF NOT EXISTS phone_receipts(library TEXT, original TEXT, course TEXT,"
                       " ref TEXT, project TEXT, PRIMARY KEY(library,original,course))")
            projects.schema(db)
            handoffs.schema(db)
            variations.schema(db)
            learning_library.schema(db)
            personal.schema(db)
            personal.purge_expired(db)

    def learning_library(self, action="state", **kwargs):
        with self._transaction() as db:
            return personal.local(self, db, action, **kwargs)

    @_exclusive
    def import_capture(self, fields, *, destination=None, course="", copy_ref=None, shown=None):
        from .mobile_capture import import_task
        with self._guarded() as db:
            return import_task(self, db, fields, destination=destination, course=course,
                               copy_ref=copy_ref, shown=shown)

    def capture_received(self, library, ref):
        """Only the UI that received this exact reply can release the retry slot."""
        with self._guarded() as db:
            if library == self.target.identity:
                db.execute("DELETE FROM phone_receipts WHERE library=? AND ref=?", (library, ref))

    @_exclusive
    def teaching(self, shown, *, item=None, save=None, skip=None, cancel_trial=False, adopt=False):
        """Desktop only. Compare a saved edit or inspect the rules behind this particular draft."""
        from . import workshop
        with self._transaction() as db:
            task = self._load(db, shown["id"])
            if (shown.get("collection") != self.target.identity or task["collection"] != self.target.identity
                    or shown.get("version") != task["version"] or task["state"] != "draft"):
                raise Problem("请回到原学习库，核对最新版的草稿。")
            self._check_scope(task)
            return workshop.open_edit(self, db, task, item, save, skip, cancel_trial, adopt)

    @_exclusive
    def issue_batch(self, shown, ids, action, requirements, *, issues=None, discover=False):
        with self._guarded() as db:
            task = self._load(db, shown["id"])
            self._target(task)
            self._check_scope(task)
            self._checked_view(task, db, shown.get("snapshot"), "草稿已变化，请先核对本版。")
            # Observe once more before changing the handoff. Only eligibility
            # may survive a failure. Render this same result after the change.
            collisions = self._published_view(task, db, observe_only=True)
            selection.issue(task, self._selection_session(task), ids, action, requirements, issues=issues)
            guidance.bind_selection(self, db, task)
            entry = task["_batch_request"]
            entry["handoff"] = handoffs.issue(db, self, "selection", task["id"], task["version"],
                                              entry["until"], discover, scoped=True)
            self._store(db, task)
            result = self._view(task, db=db, collisions=collisions)
            self._target(task)
            if not selection.active(task, self._selection_session(task)):
                raise Problem(selection._EXPIRED)
            return result

    @_exclusive
    def withdraw_batch(self, shown):
        """Local only. Never let a late patch replace the version the user kept."""
        with self._guarded() as db:
            task = self._load(db, shown["id"])
            self._target(task)
            self._check_scope(task)
            reason = "修订请求已失效或已有新版本，请重新打开草稿核对。"
            if not selection.active(task, self._selection_session(task)):
                raise Problem(reason)
            self._checked_view(task, db, shown.get("snapshot"), reason)
            # Observe once more before changing the handoff. Only eligibility
            # may survive a failure. Render this same result after the change.
            collisions = self._published_view(task, db, observe_only=True)
            withdrawn = task.pop("_batch_request")
            task.pop("_comparison", None)
            task["version"] += 1
            self._store(db, task)
            result = self._view(task, db=db, collisions=collisions)
            self._target(task)
            if withdrawn["until"] <= time.time():
                raise Problem(reason)
            return result

    @_exclusive
    def variation(self, action="list", **kwargs):
        with self._guarded() as db:
            return variations.local(self, db, action, kwargs)

    def projects(self):
        with self._transaction() as db:
            return projects.recent(db, self.target.identity, session=self.session)

    def input_buffer(self, data=None):
        with self._transaction() as db:
            return projects.input_buffer(db, self.target.identity, data)

    def project_buffer(self, ident, data=None):
        with self._transaction() as db:
            return projects.unsent(db, self.target.identity, ident, data)

    @staticmethod
    def _recent_tasks(db, library):
        # Rank by the same local activity used on the landing page before applying its cap.
        return db.execute(
            "SELECT t.id,json_extract(t.body,'$.state'),json_extract(t.body,'$.goal') FROM tasks t "
            "LEFT JOIN editor e ON e.id=t.id AND json_extract(t.body,'$.state')='draft' "
            "WHERE t.body IS NOT NULL AND json_extract(t.body,'$.collection')=? AND "
            "(json_extract(t.body,'$.project.id') IS NULL OR NOT EXISTS (SELECT 1 FROM learning l "
            "WHERE l.id=json_extract(t.body,'$.project.id') AND l.library=? AND l.body IS NOT NULL)) "
            "ORDER BY json_extract(t.body,'$.state') IN ('uncertain','writing','partial') DESC,"
            "max(coalesce(json_extract(t.body,'$._touched'),t.rowid),"
            "coalesce(json_extract(e.body,'$.touched'),0)) DESC,t.rowid DESC LIMIT 40",
            (library, library)).fetchall()

    def workspace(self, *, course="", initial=False, headline=False):
        """Local index. Only the home screen requests the current question."""
        with self._transaction() as db:
            library = self.target.identity
            history = self._recent_tasks(db, library)
            data = projects.input_buffer(db, library, None) if initial else {}
            catalog = learning_library.catalog(db, library)
            key = data.get("profile", course)
            if initial and not course and "profile" not in data and catalog:
                key = personal.local_default(db, library, personal.decks(self.target)["deck_id"])
            if key not in {c["id"] for c in catalog}:
                key = ""
            base = learning_library.resolve(db, library, key, dict(preferences=self._profile(db)))
            entries = projects.recent(db, library, session=self.session)
            resume = self._resume(db, library, entries, history)
            extra = {}
            if headline:
                pair = home_preview.priority_pair(entries, resume)
                extra["priority_pair"] = pair
                extra["opening"] = home_preview.opening(db, library, pair, resume)
                extra["next_study"] = home_preview.course_action(db, self, pair, resume, desktop=True)
                if resume.get(pair, {}).get("state") == "done":
                    extra["receipt_presence"] = self._home_receipt(db, resume[pair])
                if "course_check" not in extra["next_study"]:
                    db.execute("DELETE FROM course_window WHERE library=?", (library,))
            copies = db.execute("SELECT original, course, ref FROM phone_receipts WHERE library=?", (library,)).fetchall()
            return dict(identity=library, projects=entries, tasks=history, data=data,
                        resume=resume, variations=variations.recent(self, db), defaults=base, courses=catalog, course=key,
                        **extra, **({"unconfirmed_copies": copies} if copies else {}))

    def _home_receipt(self, db, row):
        """Check only the featured receipt, without loading fields or changing its state."""
        observe = getattr(self.target, "receipt_presence", None)
        if not observe:
            return "unknown"
        items = db.execute(
            "SELECT json_extract(i.value,'$.note_id'),json_extract(i.value,'$.receipt.guid'),"
            "json_extract(i.value,'$.status'),json_type(i.value,'$.edit_target'),"
            "json_type(i.value,'$.match'),json_extract(t.body,'$._practice_source.origin') "
            "FROM tasks t,json_each(t.body,'$.items') i WHERE t.id=? "
            "AND json_extract(t.body,'$.collection')=? AND json_extract(t.body,'$.state')='done'",
            (row["id"], self.target.identity))
        originals = []
        for nid, guid, status, edit, match, origin in items:
            # Leave scoped reviews and updates to the full receipt. An undone
            # update can leave the note in place with the same ID and GUID.
            if edit or match or origin == "review" or status == "updated":
                return "unknown"
            if status == "created":
                originals.append((nid, guid))
        try:
            return observe(originals)
        except Exception:
            # A failed observation is never evidence of removal or permission to retry.
            return "unknown"

    @staticmethod
    def _resume(db, library, entries, history):
        """A local projection. Keep draft text, learner answers and ticket data out."""
        focus = {}
        eligible = {r["id"] for r in entries}
        tasks = {key for key, _, _ in history}
        for (key, pid, state, touched, edited, position, total, version, prior, revisits,
             course, deck, count, seen, edits, continued_from) in db.execute(
            "SELECT t.id,json_extract(t.body,'$.project.id'),json_extract(t.body,'$.state'),"
            "coalesce(json_extract(t.body,'$._touched'),t.rowid),json_extract(e.body,'$.touched'),"
            "json_extract(e.body,'$.trial.position'),json_extract(e.body,'$.trial.total'),"
            "json_extract(t.body,'$.version'),json_extract(e.body,'$.version'),"
            "json_extract(e.body,'$.trial.active_revisit'),coalesce(json_extract(t.body,'$.origin_rules.course'),"
            "json_extract(t.body,'$._practice_course')),"
            "json_extract(t.body,'$.deck_id'),json_array_length(t.body,'$.items'),"
            "json_extract(e.body,'$.trial.active_seen'),json_array_length(e.body,'$.edits'),"
            "json_extract(t.body,'$.origin_rules.continued_from') "
            "FROM tasks t LEFT JOIN editor e ON t.id=e.id "
            "WHERE t.body IS NOT NULL AND json_extract(t.body,'$.collection')=? "
            "AND (t.id IN (SELECT value FROM json_each(?)) OR "
            "json_extract(t.body,'$.project.id') IN (SELECT value FROM json_each(?))) ORDER BY t.rowid DESC",
            (library, json.dumps(list(tasks)), json.dumps(list(eligible)))):
            updated = max(touched, edited or 0)
            group = (True, pid) if pid in eligible else (False, key)
            previous = focus.get(group)
            row = dict(id=key, state=state, updated=updated, position=position, total=total,
                       changed=bool(revisits or prior and version != prior),
                       course=course or "", deck_id=deck, count=count, seen=seen,
                       version=version, prior=prior, changed_count=revisits,
                       conflict=bool(edits and prior and version != prior))
            if previous and (home_preview.priority(previous), previous["updated"]) >= (home_preview.priority(row), updated):
                continue
            if continued_from and state == "draft":
                row["continued_from"] = continued_from
            focus[group] = row
        # Resolve legacy checkpoints only for the visible rows and only after grouping.
        for row in focus.values():
            total = row["total"]
            if not total or row["state"] != "draft":
                row.update(seen=0, changed_count=0)
            elif row["prior"] and row["prior"] != row["version"]:
                row.update(seen=None, changed_count=None)
            elif row["seen"] is None or row["changed_count"] is None:
                seen, revisits = _legacy_counts(db, row)
                row.update(seen=seen, changed_count=revisits, changed=row["changed"] or bool(revisits))
        return focus

    def local_edits(self, view):
        if view["collection"] != self.target.identity:
            raise Problem("请回原学习库继续编辑。")
        with self._transaction() as db:
            row = db.execute("SELECT body FROM editor WHERE id=?", (view["id"],)).fetchone()
            buffer = json.loads(row[0]) if row else {}
            saved = db.execute("SELECT json_extract(body,'$._previous') FROM tasks WHERE id=? "
                               "AND json_extract(body,'$.version')=? AND json_extract(body,'$.state')='draft'",
                               (view["id"], view["version"])).fetchone()
            if saved and saved[0]:
                buffer["previous"] = json.loads(saved[0])
            if saved and personal.trial_applied(db, self.session, view):
                buffer["trial_applied"] = True
            return buffer

    def local_batch(self, request, origin, restart_from=None):
        """Workbench-only choice to start over. Never an operation on the wire.

        Derive a successor from each terminal ID, so two opens and a restart
        converge on the same new draft. Tombstones stay valid for old clients.
        """
        if (origin not in ("workbench", "excerpt") or request.get("op") != "submit"
                or not request["id"].startswith("local_") or request["session"] != self.session):
            raise Problem("请从工作台提交本批。")
        ident = request["id"]
        with self._transaction() as db:
            while True:
                row = db.execute(
                    "SELECT body IS NULL, json_extract(body,'$.collection') FROM tasks WHERE id=?",
                    (ident,)).fetchone()
                if row is None:
                    break
                if not row[0] and row[1] != self.target.identity:
                    raise Problem("学习库已变化，请回原学习库核对。")
                successor = "local_" + digest([ident, self.target.identity, "restart"])[:48]
                if not db.execute("SELECT 1 FROM tasks WHERE id=?", (successor,)).fetchone():
                    break
                ident = successor
        if row is None:
            return self.request(dict(request, id=ident), origin=origin)
        previous = None
        why = "上次的记录正文已经清除。"
        if not row[0]:
            previous = self.request(dict(request, id=ident), origin=origin)
            if previous["state"] == "cancelled":
                why = "上次的草稿已经取消。"
            elif previous["state"] == "done":
                written = [i for i in previous["items"] if i["status"] in ("created", "updated")]
                if not written or any(i.get("current", {}).get("state") != "removed" for i in written):
                    return previous
                why = "上次写入的笔记已全部撤销或删除。"
            else:
                return previous
        if restart_from != ident:
            return dict(restart_from=ident, message=why, previous=previous)
        return self.request(dict(request, id=successor), origin=origin)

    @contextmanager
    def _transaction(self):
        with closing(sqlite3.connect(self.path, timeout=4)) as db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            with db:
                yield db

    def still_current(self):
        """The desktop also checks its live session, collection and grant generation."""
        return True

    @contextmanager
    def _guarded(self):
        # The same deck can be revoked and granted again while rendering. The
        # output and the journal entry must both belong to the original grant.
        owner, scope = handoffs._owner(self), handoffs._scope(self)
        with self._transaction() as db:
            if not self.still_current():
                raise Problem("连接或牌组权限已变化，请核对原任务。")
            try:
                yield db
            except home_preview.RouteChanged as stale:
                # Never commit a draft, a one-off method or any other change
                # on failure. Only retire the exact check we observed.
                db.rollback()
                db.execute("DELETE FROM course_window WHERE library=? AND token=?", (stale.library, stale.check))
                db.commit()
                raise
            if (owner != handoffs._owner(self) or scope != handoffs._scope(self)
                    or not self.still_current()):
                raise Problem("连接或牌组权限已变化，请核对原任务。")

    def preferences(self, value=None):
        with self._transaction() as db:
            if value is not None:
                if len(value) > 500:
                    raise Problem("偏好最多 500 字。")
                if self._instructions(db) != value:
                    personal.invalidate_general(db, self.target.identity)
                db.execute("INSERT OR REPLACE INTO settings VALUES (1,?)", (value,))
            return self._instructions(db)

    @staticmethod
    def _instructions(db):
        row = db.execute("SELECT value FROM settings WHERE id=1").fetchone()
        return row[0] if row else ""

    @property
    def allowed_deck(self):
        return self._allowed_deck() if callable(self._allowed_deck) else self._allowed_deck

    def save_defaults(self, data, instructions):
        if not isinstance(instructions, str) or len(instructions) > 500:
            raise Problem("补充说明最多 500 字。")
        profile = parse(data)
        with self._transaction() as db:
            if self._instructions(db) != instructions or self._profile(db) != profile:
                personal.invalidate_general(db, self.target.identity)
            db.execute("INSERT OR REPLACE INTO settings VALUES (1,?)", (instructions,))
            db.execute("INSERT OR REPLACE INTO settings VALUES (2,?)",
                       (json.dumps(profile, ensure_ascii=False),))

    def profile(self, value=None):
        with self._transaction() as db:
            if value is not None:
                profile = parse(value)
                if self._profile(db) != profile:
                    personal.invalidate_general(db, self.target.identity)
                db.execute("INSERT OR REPLACE INTO settings VALUES (2,?)",
                           (json.dumps(profile, ensure_ascii=False),))
            return self._profile(db)

    @staticmethod
    def _profile(db):
        row = db.execute("SELECT value FROM settings WHERE id=2").fetchone()
        return parse(json.loads(row[0])) if row else {}

    def recent(self):
        with self._transaction() as db:
            # Do not send another collection's titles to the new profile, or
            # materialise every base64 image just to display three text columns.
            return db.execute(
                "SELECT id, json_extract(body, '$.state'), json_extract(body, '$.goal') "
                "FROM tasks WHERE body IS NOT NULL AND json_extract(body, '$.collection')=? "
                "ORDER BY rowid DESC", (self.target.identity,)
            ).fetchall()

    @staticmethod
    def _load(db, ident, optional=False):
        row = db.execute("SELECT body FROM tasks WHERE id=?", (ident,)).fetchone()
        if row is None and optional:
            return None
        if row is None or row[0] is None:
            raise Problem("任务不存在或已清理。清理过的编号不能复用。")
        return json.loads(row[0])

    @staticmethod
    def _store(db, task):
        if task.get("state") != "draft":
            task.pop("_previous", None)
            task.pop("_scope_checked", None)
            for row in task["items"]:
                row.pop("_selection_epoch", None)
                row.pop("_separate_check", None)
                row.pop("_requires_selection", None)
                row.pop("_reference_blocked", None)
        handoffs.retire(db, "selection", task["id"], task.get("version") if task.get("state") == "draft" else None)
        db.execute("INSERT INTO tasks VALUES (?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",
                   (task["id"], json.dumps(dict(task, _touched=time.time_ns()), ensure_ascii=False)))
        for item in task["items"]:
            if item.get("receipt") and item.get("note_id"):
                db.execute("INSERT OR IGNORE INTO note_refs VALUES (?,?)", (item["note_id"], task["id"]))

    def _target(self, task):
        if task["collection"] != self.target.identity:
            raise Problem("学习库已变化，禁止跨库继续。")
        deck, model, signature = self.target.inspect(task["deck_id"], task["model_id"])
        if ("schema" not in task and getattr(self.target, "legacy_signature", None) == task["signature"]
                and getattr(self.target.plan, "kind", "") == "basic"):
            signature = task["signature"]
        if (deck, model, signature) != (task["deck"], task["model"], task["signature"]):
            raise Problem("目标牌组或模板已变化，需重新选择目标并预览。")

    @_exclusive
    def request(self, req, *, origin="agent", wire=False, editor_snapshot=None, local_trial=None, local_course=None):
        op = req.get("op")
        if local_course is not None and (wire or op != "submit" or not local_course or not req.get("use")
                                          or not isinstance(req.get("items"), list) or len(req["items"]) != 1):
            raise Problem("本机课程只接受本机确认的单题练习。")
        if local_trial is not None and (wire or op != "submit" or not isinstance(req.get("items"), list)
                                         or len(req["items"]) != 1):
            raise Problem("临时问法仅供本机单题草稿使用。")
        # Native status also refreshes open editors. Only the remote read path
        # may omit the complete render and its approval snapshot.
        summary = wire and op == "status"
        if op == "capabilities":
            _keys(req, ("op",), ("code", "prepare"))
            if "code" in req and "prepare" in req:
                raise Problem("接手已有任务时按交接的课程取要求，请勿同时指定新任务。")
            caps = self.target.capabilities()
            with self._guarded() as db:
                if "prepare" in req:
                    lookup = dict(deck_id=caps.get("deck_id"), decks=caps.get("decks") or [dict(id=caps.get("deck_id"), name="")])
                    prepare = req["prepare"]
                    if isinstance(prepare, dict) and "course_check" in prepare:
                        # A lesson check does not pick up material or advertise other requests.
                        info = home_preview.continue_course(db, self, prepare, lookup)
                        return dict(session=self.session, library=self.target.identity[:16],
                                    guidance_version=1, guidance=info, approval="Anki Desktop",
                                    **{k: caps[k] for k in ("deck_id", "model_id", "models") if k in caps})
                    caps["guidance"], _ = guidance.quick(self, db, prepare, caps=lookup)
                choices = handoffs.available(db, self, req)
            if "code" in req:
                # A code identifies a specific lease. Do not attach unrelated
                # deck names, global study history or free-form preferences.
                result = dict(session=self.session, library=self.target.identity[:16], handoffs=choices,
                              guidance_version=1, variation_version=1, approval="Anki Desktop")
                if any(h["kind"] == "project" for h in choices):
                    result.update({k: caps[k] for k in ("model_id", "models", "deck_id") if k in caps})
                return result
            return dict(caps, session=self.session, guidance_version=1, variation_version=1, detail_batch=10,
                        handoffs=choices,
                        library=self.target.identity[:16], preferences=self.preferences(),
                        profile=self.profile(), read_deck_id=self.allowed_deck, build=build_info(),
                        methods=list(METHODS), operations=["submit", "revise", "status", "open", "search", "review", "project"],
                        approval="Anki Desktop", media=["png", "jpeg"], max_items=30)
        if req.get("session") != self.session:
            raise Problem("连接已变化，请重新获取 capabilities 并核实目标。")
        if "handoff_code" in req and op not in ("project", "review"):
            raise Problem("交接短码仅用于读取本次请求。")
        if op in ("status", "open", "submit", "revise") or (
                op in ("project", "review") and req.get("action") in ("draft", "quick", "record")):
            if type(req.get("compact", False)) is not bool or type(req.get("defer_open", False)) is not bool:
                raise Problem("请明确是否需要简要回执或稍后打开。")
            req = dict(req)
            req.pop("compact", None)
        only = req.pop("only", None) if op in ("status", "open") else None
        if op == "project":
            if req.get("action") in variations._ACTIONS:
                with self._guarded() as db:
                    return variations.request(self, db, req)
            if req.get("action") == "feedback":
                return feedback.read(self, req)
            with self._guarded() as db:
                req = handoffs.resolve(db, self, req)
                if req.get("action") == "selection":
                    task = self._load(db, _identifier(req.get("id"), task=True))
                    self._target(task)
                    self._check_scope(task)
                    if wire:
                        self._check_wire_notes(task, db)
                    response = selection.read(task, self._selection_session(task), req)
                    if task.get("origin_rules"):
                        context = guidance.for_selection(self, db, task)
                        if context:
                            response["teaching"] = context
                    if not selection.active(task, self._selection_session(task)):
                        raise Problem(selection._EXPIRED)
                    return response
                local = origin == "desktop" and not wire
                result = projects.request(self, db, req, local=local)
                if not local:
                    current = projects.load(db, req["id"], self.target.identity)
                    if not projects.allowed(current, self.session):
                        raise Problem(projects._ACCESS)
                    if wire and req.get("action") == "draft":
                        self._check_wire_notes(self._load(db, req["batch"]))
                return result
        if op == "search":
            from .existing import search
            _keys(req, ("op", "session", "deck_id", "query"), ("offset", "limit", "view", "note_id", "note_ids"))
            if wire:
                if req.get("view", "summary") not in ("summary", "detail"):
                    raise Problem("先查 summary，再按需取 detail。")
                req = dict(req, view=req.get("view", "summary"))
            with self._guarded() as db:
                return search(self.target, req, self.allowed_deck, db)
        ident = _identifier(req.get("id"), task=True)
        base = ("op", "session", "id")
        if type(req.get("defer_open", False)) is not bool:
            raise Problem("请注明是否稍后在 Anki 打开草稿。")
        with self._guarded() as db:
            req = handoffs.resolve(db, self, req)
            task = self._load(db, ident, optional=op == "submit")
            publish = False
            continuation = None
            reply_guard = None
            baseline = None
            expiry = []
            if task and wire:
                self._check_wire_notes(task, db)
            if op == "submit":
                _keys(req, (*base, "deck_id", "model_id", "goal", "method", "items"),
                      ("source", "preferences", "defer_open", "feedback", "checks", "require_display", "matches", "use", "set_check"))
                if "matches" in req and "feedback" in req:
                    raise Problem("旧卡反馈只接受本次选择，请分开比较其他题目。")
                fingerprint = digest({k: v for k, v in req.items() if k not in ("session", "defer_open")})
                if local_trial is not None:
                    fingerprint = digest([fingerprint, local_trial])
                if task:
                    if task["request_hash"] != fingerprint:
                        raise Problem("编号已用，请查询原任务或按版本修订。")
                else:
                    if (req["method"] not in METHODS
                            or any(type(req[k]) is not int or not 0 < req[k] < 2**63
                                   for k in ("deck_id", "model_id"))):
                        raise Problem("请使用 capabilities 列出的目标与方法。")
                    deck, model, signature = self.target.inspect(req["deck_id"], req["model_id"])
                    check_display(req, getattr(self.target, "plan", None))
                    details = feedback.validate(self, db, req, expiry=expiry) if "feedback" in req else None
                    kind = getattr(getattr(self.target, "plan", None), "kind", "basic")
                    prefs = parse(req.get("preferences", {}))
                    caps = personal.decks(self.target) if req.get("use") else None
                    origin_rules, prepared = guidance.for_submit(self, db, req, local_course=local_course, caps=caps)
                    if origin_rules and origin_rules.get("continued_from"):
                        continuation = next(d.copy() for d in caps["decks"] if d["id"] == req["deck_id"])
                    if local_trial is not None:
                        origin_rules = guidance.local_trial(self, db, req, origin_rules, local_trial)
                    prefs = overlay(self._profile(db), prepared, prefs)

                    def load_existing(nid, revision):
                        from .existing import load
                        return load(self.target, nid, revision, self.allowed_deck, db)

                    items = new_cards(req, origin, kind == "cloze", load_existing, kind=kind)
                    incremental.attach(self, db, req, items)
                    task = dict(id=ident, version=1, request_hash=fingerprint, state="draft",
                                schema=2, kind=kind, preferences=task_options(prefs), origin=origin,
                                collection=self.target.identity, deck=deck, model=model, signature=signature,
                                deck_id=req["deck_id"], model_id=req["model_id"],
                                goal=_text("goal", req["goal"]), method=req["method"], items=items)
                    guidance.remember_origin(self, db, task, origin_rules)
                    set_quality.record(task, req)
                    if details:
                        task["feedback"] = details
                    if "checks" in req:
                        review.check_batch(task, req["checks"])
                    publish = True
            elif op == "review":
                self._target(task)
                self._check_scope(task)
                if req.get("action") in ("quick", "record") and selection.active(task, self._selection_session(task)):
                    raise Problem("当前已有勾选项修订请求，请先按选择完成修改，再记录复核。")
                grant = self._review_grant
                if grant and not grant.permits(task, self.session):
                    grant = None
                if req.get("action") in ("record", "quick"):
                    if db.total_changes:
                        raise RuntimeError("必须在修改前核对草稿。")
                    if self._requires_scope(task):
                        self._published_view(task, db, observe_only=True)
                    baseline = self._begin_revision(task, db)
                    publish = True
                response = review.run(task, req, grant)
                if req["action"] == "compare":
                    self._store(db, task)
                if response is not None:
                    return response
            elif op == "revise":
                _keys(req, (*base, "version", "changes"), ("source", "goal", "review_fix", "defer_open", "selection"))
                if type(req["version"]) is not int or task["state"] != "draft" or req["version"] != task["version"]:
                    raise Problem("任务已更新或结束，请查询最新状态。")
                self._target(task)
                self._check_scope(task)
                if wire or origin == "agent":
                    selection.enforce(task, self._selection_session(task), req)
                if task.get("project") and "goal" in req:
                    raise Problem("请在学习任务里修改目标，让相关批次一起获得新的核对提示。")
                review.limit_repair(task, req)
                if task.get("feedback") and origin == "agent":
                    feedback.validate_revision(req)
                if db.total_changes:
                    raise RuntimeError("必须在修改前核对草稿。")
                if editor_snapshot is not None:
                    reason = "勾选范围或授权已变。请核对当前题目后重新选择。"
                    if wire or origin != "editor":
                        raise Problem(reason)
                    self._checked_view(task, db, editor_snapshot, reason)
                elif not wire and origin != "agent" and not self._text_only(task, req):
                    self._published_view(task, db, observe_only=True)
                if wire or origin == "agent":
                    # A reply may rename the colliding front or fail validation.
                    # Persist only the pre-edit observation while _exclusive
                    # holds the task lease. Keep the entire patch atomic.
                    original_grant = self._selection_session(task)
                    before = self._published_view(task, db, observe_only="selection" not in req)
                    if original_grant != self._selection_session(task):
                        raise Problem("连接或牌组权限已变化，请核对原任务。")
                    self._check_scope(task)
                    selection.enforce(task, self._selection_session(task), req)
                baseline = self._begin_revision(task, db)
                if wire or origin == "agent":
                    reply_guard = baseline[0]
                # Keep only the prior values for actual content edits. A check
                # mark, version bump or reconnect must not displace the diff.
                fields = ("front", "back", "extra", "caption", "evidence", "reverse", "occlusions", "png")
                old_values = [{k: row.get(k) for k in fields} for row in baseline[0]["items"]]
                cut = None
                if not wire and origin == "editor" and editor_snapshot is not None:
                    from .picture_cut import prepare
                    req, cut = prepare(db, task, req)
                if (wire or origin == "agent") and isinstance(req.get("changes"), list):
                    cropped = {row["id"] for row in task["items"] if row.get("_cut_from")}
                    if any(isinstance(c, dict) and "image" in c and isinstance(c.get("id"), str)
                           and c["id"] in cropped for c in req["changes"]):
                        raise Problem("题图由本人在本机裁出。请在 Anki 中核对后换图。")
                # prepare_revision translates a local reload into a selection
                # change. Remember the explicit decision before translation.
                checked_reference = None
                if not wire and origin == "editor" and isinstance(req.get("changes"), list):
                    checked_reference = next((c.get("id") for c in req["changes"]
                                              if isinstance(c, dict) and c.get("old_card")), None)
                incremental.prepare_revision(self, db, task, req, local=not wire and origin == "editor")
                protected = {i["id"]: i["selected"] for i in task["items"] if i.get("variation_explanation")}
                previously_selected = {i["id"] for i in task["items"] if i["selected"]}
                revise(task, req, origin, task.get("kind") == "cloze")
                if cut:
                    row, proof = cut
                    row.pop("_cut_reference", None)
                    row["_cut_from"] = proof
                    row.update(_requires_selection="user", pending_selection=True)
                for row in task["items"]:
                    if row.get("_cut_from") and row["_cut_from"]["result"] != digest(row.get("png")):
                        row.pop("_cut_from")
                        db.execute("DELETE FROM picture_originals WHERE task=? AND item=?", (task["id"], row["id"]))
                if (wire or origin == "agent") and any(
                        i["id"] in protected and i["selected"] != protected[i["id"]] for i in task["items"]):
                    raise Problem("换题候选只能由本人在 Anki 中勾选或取消勾选。")
                for row, old in zip(task["items"], old_values):
                    if not row["selected"] or row["id"] == checked_reference:
                        row.pop("_reference_blocked", None)
                    if (row["id"] in previously_selected) != row["selected"]:
                        # Invalidate an older autosaved yes even after a yes/no cycle.
                        # Keep the parity reserved for duplicate eligibility.
                        row["_selection_epoch"] = row.get("_selection_epoch", 0) + 2
                    if origin == "editor" and not wire and row["id"] in previously_selected and not row["selected"]:
                        row["_requires_selection"] = "user"
                    if row.get("_requires_selection") and row["selected"]:
                        if (wire or origin != "editor"
                                or row["_requires_selection"] == "renamed" and editor_snapshot is None):
                            raise Problem("这条候选需要本人查看后在 Anki 中重新勾选。")
                        # Retain the separate scope even when upgrading a 0.25.2 draft.
                        if row["_requires_selection"] in ("renamed", "changed"):
                            row["_separate_check"] = row["_requires_selection"]
                        row.pop("_requires_selection")
                        row.pop("pending_selection", None)
                    delta = {k: v for k, v in old.items() if row.get(k) != v}
                    if delta:
                        task.setdefault("_previous", {})[row["id"]] = delta
                task.pop("_batch_request", None)
                if req.get("review_fix"):
                    changed = {c["id"] for c in req["changes"]}
                    for item in task["items"]:
                        if item["id"] in changed:
                            state = item.get("review", {})
                            if state.get("state") != "stale":
                                raise Problem("复核修订没有改变学习内容，请保留原卡。")
                            state["reasons"].insert(0, "已按建议修改，请复核新答案、条件和复习负担。")
                task.pop("_comparison", None)
                task.pop("_last_review", None)
                publish = True
            elif op in ("status", "open"):
                _keys(req, base)
                if only is not None and (not isinstance(only, list) or not only or
                        any(not isinstance(k, str) or k not in {r["id"] for r in task["items"]} for k in only)
                        or len(only) != len(set(only))):
                    raise Problem("请提供要查看的本批条目编号。")
            else:
                raise Problem("不支持此操作。")
            try:
                self._target(task)
            except Problem:
                if (continuation is not None or local_trial is not None or op not in ("submit", "status", "open")
                        or task["collection"] != self.target.identity):
                    raise
                # Never render a changed template, or claim old receipts are current.
                if publish:
                    self._store(db, task)
                return self._view(task, db=db, unavailable=True, summary=summary)
            if task["state"] not in ("draft", "cancelled"):
                previous = deepcopy(task)
                self._reconcile(task)
                if task != previous:
                    self._store(db, task)
            result = self._published_view(task, db, summary=summary, save=publish, baseline=baseline)
            if continuation is not None:
                home_preview.after_preview(db, self, task, continuation)
            if ((local_trial is not None or local_course is not None) and publish and
                    (result["preview_cards"] != 1 or result["problems"] or result.get("scope_closed"))):
                # Draft, receipt and temporary instruction are one transaction.
                raise Problem("这道题重复或无法完整试答。请换一道，原来的问法未改变。")
            if expiry and time.time() >= expiry[0]:
                raise Problem(feedback._EXPIRED)
            if wire:
                self._check_wire_notes(task)
            if reply_guard is not None:
                if "selection" in req and any(
                        a["directions"] != b["directions"] for a, b in zip(before["items"], result["items"])):
                    raise Problem("本次只允许调整问答文字。改变挖空或实际卡数请单独列出方案。")
                # A slow preview can outlive the request or a grant. Raising
                # here rolls back the revised draft, not the earlier observation.
                self._check_scope(reply_guard)
                selection.enforce(reply_guard, self._selection_session(reply_guard), req)
            return result

    @staticmethod
    def _text_only(task, req):
        # Back-only edits cannot rename a key, change its priority or stage
        # a picture. Do a single live read immediately before the preview.
        edits = req.get("changes")
        return (task.get("_scope_checked") and task.get("kind") == "basic"
                and not any(i.get("edit_target") or i.get("match") for i in task["items"])
                and isinstance(edits, list) and edits
                and all(isinstance(i, dict) and set(i) <= {"id", "back", "extra"}
                        and all(isinstance(v, str) and v.strip() for v in i.values()) for i in edits))

    @staticmethod
    def _begin_revision(task, db):
        # Nothing from the proposal (including other tables) can cross the
        # checkpoint. A savepoint lets us discard it without losing the lock.
        db.execute("SAVEPOINT draft_body")
        return deepcopy(task), db.total_changes

    @staticmethod
    def _retitles(task):
        return [i for i in task["items"] if i["selected"] and i.get("edit_target")
                and digest(duplicate_key(i)) != i["edit_target"]["key"]]

    @staticmethod
    def _blocked_destinations(changes, taken):
        """Native originals win, then the first proposal in list order."""
        blocked, claimed = set(), set(taken)
        for item in changes:
            key = duplicate_key(item)
            if key in claimed:
                blocked.add(item["id"])
            claimed.add(key)
        return blocked

    def _collisions(self, task, scope_closed=False, *, external=None, published=None, taken=None):
        """Use the same precedence for live previews and pre-upgrade drafts."""
        if scope_closed:
            return set(), {}
        new_items = [i for i in task["items"] if not i.get("edit_target")]
        seen = set()
        edits = [i for i in task["items"] if i.get("edit_target") and i["selected"]]
        conflicts = {}
        changed = []
        if edits:
            changed = self._retitles(task)
            if taken is None:
                taken = self.target.existing(changed, scoped=True) if changed else set()
            for ident in self._blocked_destinations(changed, taken):
                conflicts[ident] = "修改后的题面与目标牌组的已有笔记或本批修改重复。请调整，若需交换题面请分批改名。"
            # An in-place edit takes priority over every new row, including
            # when the new row came first in the request.
            seen.update(duplicate_key(item) for item in edits)
        previous_keys = []
        if published:
            # Read both keys in *one* query if an item is being renamed or
            # cropped. A rejected rename still needs to protect the old key.
            live = {i["id"]: i for i in new_items}
            for row in published["items"]:
                if row.get("edit_target"):
                    continue
                current = live.get(row["id"])
                if not current or any(row.get(k) != current.get(k) for k in ("front", "png", "occlusions")):
                    previous_keys.append(row)
        if new_items or previous_keys:
            # A selected rename frees its old key only if no other note still
            # uses it. Commit evaluates that dependency before adding a note.
            options = {"exclude_ids": [i["edit_target"]["id"] for i in changed]} if changed else {}
            found = self.target.existing(new_items + previous_keys, **options)
            if external is not None:
                external.update(found)
            seen.update(found)
        duplicates = set()
        for item in new_items:
            key = duplicate_key(item)
            if key in seen:
                duplicates.add(item["id"])
            if item["selected"]:
                seen.add(key)
        return duplicates, conflicts

    @staticmethod
    def _eligibility(row, duplicate):
        # Even generations are available, odd ones are disabled. A previously
        # cached "yes" must not survive a complete duplicate -> available cycle.
        epoch = row.get("_selection_epoch", 0)
        if bool(epoch % 2) != duplicate:
            epoch += 1
        row["_selection_epoch"] = epoch
        if duplicate:
            row.update(selected=False, _requires_selection="duplicate")

    @staticmethod
    def _observe_row(row, reason):
        """Keep the live conflict inspectable, but permanently retire the old yes."""
        prior = row.get("_reference_blocked")
        if reason:
            if prior:
                return False
            row["_selection_epoch"] = row.get("_selection_epoch", 0) + 2
            row["_reference_blocked"] = reason
        elif prior:
            row.pop("_reference_blocked")
            # Pre-0.25.2 journals used True when an original changed.
            reason = "renamed" if prior == "renamed" else "changed"
            row.update(selected=False, _requires_selection=reason, _separate_check=reason)
        else:
            return False
        return True

    def _observe_references(self, task, checkpoint, proposal=None):
        """Validate the recorded selection before preview, even on a failing edit.

        A retitle has two independent constraints: the original note and the
        destination. Never clear a block by checking only one. The second
        lookup on an edit covers both the old and proposed destinations.
        """
        from . import existing
        changed = False
        valid_renames = []
        for item in task["items"]:
            if not item["selected"] or not (item.get("edit_target") or item.get("match")):
                continue
            try:
                if item.get("edit_target"):
                    existing.checked_origin(self.target, item, self.allowed_deck)
                else:
                    match = item["match"]
                    existing._read(self.target, match["note_id"], match["revision"], self.allowed_deck)
            except Problem:
                changed |= self._observe_row(item, "changed")
            else:
                if item.get("edit_target") and digest(duplicate_key(item)) != item["edit_target"]["key"]:
                    valid_renames.append(item)
                else:
                    changed |= self._observe_row(item, None)
        # A failed second query cannot roll back the first observation.
        if changed:
            checkpoint()
        keys = {duplicate_key(i): i for i in valid_renames}
        if proposal:
            keys.update((duplicate_key(i), i) for i in self._retitles(proposal))
        taken = self.target.existing(list(keys.values()), scoped=True) if keys else set()
        changed = False
        blocked = self._blocked_destinations(valid_renames, taken)
        for row in valid_renames:
            changed |= self._observe_row(row, "renamed" if row["id"] in blocked else None)
        if changed:
            checkpoint()
        if proposal:
            # Editing the name or removing a competing row can fix a
            # conflict, but neither action renews the old write decision.
            blocked = self._blocked_destinations(self._retitles(proposal), taken)
            for row in proposal["items"]:
                if row.get("_reference_blocked") == "renamed" and row["id"] not in blocked:
                    self._observe_row(row, None)
        return taken

    def _upgrade_scope(self, task, collisions=None):
        if task.get("_scope_checked"):
            return
        # Older builds persisted an implicit True even for duplicates against
        # *external* notes. Those notes may already have changed or disappeared.
        duplicates, _ = collisions if collisions is not None else self._collisions(task)
        for row in task["items"]:
            if row.get("edit_target"):
                continue
            if row["selected"] and "_selection_epoch" not in row:
                row.update(selected=False, _requires_selection="upgrade", pending_selection=True)
            self._eligibility(row, row["id"] in duplicates)
        task["_scope_checked"] = True

    @staticmethod
    def _checkpoint_scope(task, db, *, clean):
        body = json.dumps(task, ensure_ascii=False)
        changed = db.execute("UPDATE tasks SET body=? WHERE id=? AND body IS NOT NULL",
                             (body, task["id"]))
        if changed.rowcount != 1:
            raise Problem("草稿已变化，请先核对本版。")
        if clean:
            # The exclusive lease spans both transactions. This UPDATE is
            # the only pending write. No edits, handoffs or settings here.
            db.commit()
            db.execute("BEGIN IMMEDIATE")
            # The service lease protects cooperating writers. Also reject a
            # changed row after a restart, e.g. a newer external migration.
            if db.execute("SELECT body FROM tasks WHERE id=?", (task["id"],)).fetchone() != (body,):
                raise Problem("草稿已变化，请先核对本版。")

    def _published_view(self, task, db, *, summary=False, save=False, observe_only=False, baseline=None):
        """Record only observed constraints. Reading status must not move a task in Recents."""
        draft = task["state"] == "draft"
        writable = draft and (not self._requires_scope(task) or self.allowed_deck == task["deck_id"])
        changed = False
        clean = not db.total_changes
        prior = baseline[0] if baseline else task
        taken = None
        if writable and (not save or baseline) and self._requires_scope(prior):
            def checkpoint():
                if baseline:
                    # Only the published draft may survive. Discard text,
                    # staged pictures, review records and handoff changes.
                    db.execute("ROLLBACK TO draft_body")
                self._checkpoint_scope(prior, db, clean=clean or bool(baseline))
                if baseline:
                    raise Problem("旧题或重复状态已变化，请核对草稿后重新修改。")
            taken = self._observe_references(prior, checkpoint, task if baseline else None)
        external = set() if baseline else None
        collisions = self._collisions(task, external=external, taken=taken,
                                      published=baseline[0] if baseline else None) if writable else None
        if external:
            # A second lookup can reveal a real external collision even
            # when the first one did not. Only invalidate the matching old
            # key, never a collision introduced by the proposed text.
            previous, changes = baseline
            invalidated = set()
            for row in previous["items"]:
                # Even an unchecked row can have a cached local yes.
                if (not row.get("edit_target") and row.get("_selection_epoch", 0) % 2 == 0
                        and duplicate_key(row) in external):
                    self._eligibility(row, True)
                    invalidated.add(row["id"])
            if invalidated:
                if db.total_changes != changes:
                    # Keep the writer lock until the exclusion is durable.
                    # A failed next BEGIN must not resurrect a cached yes.
                    db.execute("ROLLBACK TO draft_body")
                    self._checkpoint_scope(previous, db, clean=True)
                    raise Problem("重复状态已变化，请核对草稿后重新修改。")
                self._checkpoint_scope(previous, db, clean=True)
                for row in task["items"]:
                    if row["id"] in invalidated and row["selected"] and not row.get("edit_target"):
                        self._eligibility(row, True)
        if writable and not task.get("_scope_checked"):
            if save and task["version"] == 1:
                task["_scope_checked"] = True
            else:
                self._upgrade_scope(task, collisions)
            changed = True
        # Resolve eligibility before rendering. The same collision set drives
        # the display, and a failed preview must not revive an earlier "yes".
        if writable:
            for row in task["items"]:
                if row.get("edit_target"):
                    # Also remember collisions already present at creation
                    # or after an explicit reload, only if this draft saves.
                    if save and row["id"] in collisions[1]:
                        self._observe_row(row, "renamed")
                else:
                    previous = row.get("_selection_epoch")
                    self._eligibility(row, row["id"] in collisions[0])
                    changed |= previous != row["_selection_epoch"]
        if changed and not save:
            self._checkpoint_scope(task, db, clean=clean)
        if observe_only:
            return collisions
        view = self._view(task, db=db, summary=summary, collisions=collisions)
        if save:
            if draft and task["version"] == 1:
                # Consume atomically, including when a different new draft
                # supersedes the source. Cleaning it must not revive old links.
                db.execute("DELETE FROM course_window WHERE library=?", (task["collection"],))
            self._store(db, task)
        return view

    def _checked_view(self, task, db, expected, reason, *, approving=False):
        """First step of a local action, before any edit, handoff or write intent."""
        if db.total_changes:
            raise RuntimeError("必须在修改前核对草稿。")
        fresh = self._published_view(task, db)
        problems = fresh["problems"] if approving else ()
        if problems or fresh["snapshot"] != expected:
            # A duplicate may disappear before the next status call. Remember
            # only this observation even when the requested action is rejected.
            raise Problem(next(iter(problems), reason))
        return fresh

    @staticmethod
    def _requires_scope(task):
        return (task.get("_practice_source", {}).get("origin") == "review"
                or any(i.get("edit_target") or i.get("match") for i in task["items"]))

    def _selection_session(self, task):
        # Regranting the same deck must not reactivate a previous selection.
        return digest([self.session, handoffs._scope(self)])

    def _check_scope(self, task):
        if self.allowed_deck != task["deck_id"] and self._requires_scope(task):
            raise Problem("请在草稿与 Agent 窗口允许本次连接读取目标牌组，或改用 Anki 编辑器。")

    def _check_wire_notes(self, task, db=None):
        # Closed scopes are reduced to counters in public(). When open,
        # an old grant on a deck cannot follow a note into another deck.
        if not self._requires_scope(task) or self.allowed_deck != task["deck_id"]:
            return
        ids = {i["edit_target"]["id"] for i in task["items"] if i.get("edit_target")}
        ids.update(i["match"]["note_id"] for i in task["items"] if i.get("match"))
        if task.get("_practice_source", {}).get("origin") == "review":
            ids.add(task["_practice_source"]["note_id"])
        contains = getattr(self.target, "contains_notes", None)
        if ids and contains and not contains(ids, task["deck_id"]):
            if db is not None and task["state"] == "draft" and not db.total_changes:
                # Fail closed without reading the fields of a moved note.
                # Only a failed batch check needs to identify affected rows.
                missing = {nid for nid in ids if len(ids) == 1 or not contains({nid}, task["deck_id"])}
                changed = False
                for item in task["items"]:
                    nid = item.get("edit_target", {}).get("id") or item.get("match", {}).get("note_id")
                    if item["selected"] and nid in missing:
                        changed |= self._observe_row(item, "changed")
                if changed:
                    self._checkpoint_scope(task, db, clean=True)
            raise Problem("旧题不在当前可读范围内。请回到 Anki 核对。")

    def _view(self, task, unavailable=False, *, summary=False, db=None, collisions=None):
        view = deepcopy(task)
        view.pop("_scope_checked", None)
        view.pop("_practice_source", None)
        view.pop("_previous", None)
        view.pop("_touched", None)
        view.pop("_batch_request", None)
        waiting = selection.describe(task, self._selection_session(task))
        if waiting:
            view["waiting_edit"] = waiting
        view.pop("_comparison", None)
        view.pop("_last_review", None)
        draft = task["state"] == "draft" and not unavailable
        plan = getattr(self.target, "plan", None)
        view["template_warnings"] = list(plan.warnings) if plan and not unavailable else []
        view["preview_cards"] = 0
        view["problems"] = []
        if unavailable:
            view["previous_state"] = task["state"]
            view["state"] = "unavailable"
        if self._requires_scope(task):
            view["scope_closed"] = self.allowed_deck != task["deck_id"]
        if not draft or view.get("scope_closed"):
            duplicates, conflicts = set(), {}
        else:
            duplicates, conflicts = collisions if collisions is not None else self._collisions(task)
        view["problems"].extend(conflicts.values())
        weight = total = 0
        ids = []
        counts = dict(created=0, failed=0, skipped=0, uncertain=0, pending=0)
        updating = incremental.edited_notes(task) if draft else set()
        if any(i.get("edit_target") for i in task["items"]):
            counts["updated"] = 0
        for item in view["items"]:
            item.pop("_reference_blocked", None)
            if draft and not item.get("edit_target"):
                item["duplicate"] = item["id"] in duplicates
                if not view.get("scope_closed"):
                    self._eligibility(item, item["duplicate"])
            if (draft and not view.get("scope_closed") and db is not None and item["selected"]
                    and (task.get("_practice_source") or item.get("variation_explanation"))):
                try:
                    variations.verify_candidate(self, db, task, item)
                except Problem as exc:
                    item["conflict"] = str(exc)
                    view["problems"].append(str(exc))
            if not draft or summary:
                item.pop("_requires_selection", None)
                item.pop("_separate_check", None)
                item.pop("_selection_epoch", None)
            item.pop("_practice_project", None)
            item.pop("_practice_sections", None)
            item.pop("_paired_picture", None)
            item.pop("_crossed_picture", None)
            item.pop("_pending_parts", None)
            item["review"] = for_display(task, item)
            if item["id"] in conflicts:
                item["conflict"] = conflicts[item["id"]]
                item["_retitle"] = True
            if draft and item.get("match") and not item.get("edit_target"):
                if view.get("scope_closed"):
                    item["match"].update(stale=True, exact=False, decision="pending")
                    item["selected"] = False
                else:
                    incremental.check_match(self, item, updating)
                if item["match"].get("stale") and item["selected"]:
                    item["conflict"] = "旧题已变化，请重新查旧题或排除此题。"
                    view["problems"].append(f'{item["id"]} · {item["conflict"]}')
            if item.get("edit_target"):
                from .existing import diff, verify
                item["target_note_id"] = item["edit_target"]["id"]
                # Verification needs this even in a wire summary, to account
                # for a replaced original image and its preview budget.
                item["diff"] = diff(item)
                if draft and item["selected"] and not view.get("scope_closed"):
                    try:
                        verify(self.target, item, self.allowed_deck, preview=True)
                        weight += len(item["edit_target"].get("old_image", ""))
                    except Problem as exc:
                        item.pop("_retitle", None)
                        item["conflict"] = str(exc)
                        view["problems"].append(f'{item["id"]} · {exc}')
            item.setdefault("duplicate", False)
            item["assessment"] = assess(item, task["method"], task["goal"])
            item["warnings"] = [hint for area in item["assessment"].values() for hint in area["hints"]]
            if item.get("normalization"):
                item["warnings"].append(f'Anki 会按当前设置规范化第 {item["normalization"]} 个字段的字符组合，显示通常不变。')
            if item.get("dependency_failed"):
                item["warnings"].append("依赖的题面未确认改名成功，为避免重复，未新增这一条。请先核对原笔记。")
            excerpts = "\n".join(r["quote"] for r in item.get("evidence", [])) or item.get("quote", "")
            quality = evaluate_card_quality(item["front"], item["back"], source_text=excerpts)
            for issue in quality.issues:
                if issue.warning_id in {"source_value_mismatch", "answer_contains_prompt_artifact",
                                        "generic_front", "long_back", "too_many_bullets"}:
                    item["warnings"].append(issue.user_message("zh") + "。" + issue.suggestion("zh"))
            if not unavailable:
                if summary and hasattr(self.target, "status_faces"):
                    faces = self.target.status_faces(item)
                elif hasattr(self.target, "previews"):
                    faces = self.target.previews(item)
                else:
                    question, answer = self.target.preview(item)
                    faces = [dict(ord=0, direction="forward", question=question, answer=answer)]
                total += len(faces)
                weight += len(faces) * len(item.get("png", ""))
                if total > (30 if task.get("kind") == "occlusion" else 60) or weight > 16 * 1024**2:
                    raise Problem("本次预览卡片或图片太多，请拆成较小批次。")
                item.update(preview_cards=len(faces), directions=[{k: f[k] for k in ("ord", "direction")}
                                                                 for f in faces])
                if not summary:
                    item.update(faces=faces, question_html=faces[0]["question"], answer_html=faces[0]["answer"])
                if item["selected"] and not item["duplicate"]:
                    view["preview_cards"] += len(faces)
            if item.get("png"):
                item["image_hash"] = digest(item["png"])
            item.setdefault("card_ids", [])
            if item["status"] == "uncertain":
                item["reconcile_query"] = "tag:" + item["marker"]
                if item.get("note_id"):
                    item["reconcile_query"] += " or nid:" + str(item["note_id"])
            if item.get("png") and item["status"] in {"failed", "uncertain"} and not item.get("not_attempted"):
                item["warnings"].append("附图可能未被引用，请先核对笔记，再用 Anki 检查媒体。")
            counts[item["status"]] += 1
            if item["status"] in ("created", "updated"):
                try:
                    item["current"] = ({"state": "unverified", "exists": None} if view.get("scope_closed")
                                       else self.target.observe(item, task))
                except Exception:
                    item["current"] = {"state": "unverified", "exists": None}
                if item["current"]["exists"]:
                    ids.append(str(item["note_id"]))
                elif item["current"]["exists"] is None:
                    item["reconcile_query"] = "nid:" + str(item["note_id"])
        view["problems"] = list(dict.fromkeys(view["problems"]))
        budget = task.get("preferences", {}).get("budget")
        if draft and task.get("project") and view["preview_cards"] > task["project"]["allocated"]:
            view["problems"].append(f'本批已分配 {task["project"]["allocated"]} 张，实际为 {view["preview_cards"]} 张。'
                                     "请去掉未选内容或恢复原计划的出卡方向。")
        if draft and budget and view["preview_cards"] > budget:
            view["budget_notice"] = (f'预计 {view["preview_cards"]} 张，超过本批偏好的 {budget} 张。'
                                     "可减少选中项或调整出卡方向。")
        view.update(counts=counts, cards=sum(len(i["card_ids"]) for i in view["items"]
                                              if i["status"] in ("created", "updated")),
                    search="nid:" + ",".join(ids) if ids else "", sync="unknown")
        if draft and not view.get("scope_closed") and task.get("kind", "basic") == "basic":
            hints = set_quality.current(view) + set_quality.assess_set(view["items"])
            if hints:
                view["set_hints"] = hints
        view.pop("_set_check", None)
        fallback = view.pop("_practice_course", "")
        view["course_id"] = course = task.get("origin_rules", {}).get("course", fallback)
        title = db.execute("SELECT name FROM learning_profiles WHERE library=? AND id=?",
                           (self.target.identity, course)).fetchone() if db is not None and course else None
        view["course_title"] = title[0] if title else ""
        if summary:
            return view
        # Bind approved HTML without serializing large data URIs a second time.
        compact = dict(view, items=[])
        if draft and self._requires_scope(task):
            compact["permission"] = self._selection_session(task)
        # Issuing, withdrawing and applying a request each change the version.
        # The clock or a disconnect alone only expires access to the selection.
        compact.pop("waiting_edit", None)
        compact.pop("course_id", None)
        compact.pop("course_title", None)
        for item in view["items"]:
            entry = {k: v for k, v in item.items() if k not in ("faces", "question_html", "answer_html", "png")}
            entry["rendered"] = [digest(f) for f in item.get("faces", [])]
            if draft:
                item["_selection_basis"] = digest([task["collection"], task["id"], task["goal"],
                                                   compact.get("permission"), entry["rendered"],
                                                   {k: entry.get(k) for k in ("id", "_selection_epoch", "match",
                                                     "edit_target", "image_hash", "evidence", "conflict")}])
            compact["items"].append(entry)
        content = digest(compact)
        if draft and not self._requires_scope(task):
            # Unshared offline practice may continue on the identical face.
            # This local key can never be used to approve a write or an edit.
            view["_rehearsal"] = content
        view["snapshot"] = digest([content, self.session, handoffs._scope(self)]) if draft else content
        if waiting and not view.get("scope_closed") and "handoff" in task["_batch_request"]:
            view["handoff"] = dict(task["_batch_request"]["handoff"])
        return view

    @staticmethod
    def public(view, request=None):
        if "items" not in view:
            return view
        request = request or {}
        if view.get("scope_closed"):
            out = {k: view[k] for k in ("id", "version", "state", "counts", "scope_closed") if k in view}
            out["items"] = [{k: row[k] for k in ("id", "status") if k in row} for row in view["items"]
                            if "only" not in request or row["id"] in request["only"]]
            return out
        hidden = {"_separate_check", "_selection_epoch", "_selection_basis", "_requires_selection", "_practice_basis", "variation_explanation", "course_id", "course_title", "collection", "signature",
                  "snapshot", "_rehearsal", "request_hash", "marker", "png",
                  "question_html", "answer_html", "receipt", "_local_edits", "faces", "edit_target",
                  "media_name", "diff", "approval", "handoff", "waiting_edit", "match", "conflict", "origin_rules",
                  "_cut_from", "_cut_reference", "_retitle"}
        # The desktop still needs the complete version for preview and write
        # validation. A scoped patch should return just the rows it touched.
        scoped = request.get("op") == "revise" and "selection" in request
        wanted = ({row["id"] for row in request.get("changes", [])} if scoped
                  else request.get("only"))
        if scoped:
            hidden.update(("preferences", "feedback"))
        if wanted is not None:
            hidden.add("set_hints")
        data = {k: v for k, v in view.items() if k not in hidden and k != "items"}
        if isinstance(data.get("preferences"), dict):
            data["preferences"] = task_options(data["preferences"])
        data["items"] = [{k: v for k, v in x.items() if k not in hidden} for x in view["items"]]
        if data.get("project"):
            # Old cached task titles could have been taken from a section
            # outside the shared scope. The project endpoint owns its title.
            data["project"] = {k: v for k, v in data["project"].items() if k != "title"}
        if wanted is not None:
            data["items"] = [x for x in data["items"] if x["id"] in wanted]
            data["total_items"] = len(view["items"])
        if request.get("compact"):
            data.pop("preferences", None)
            data["approval"] = "Anki Desktop"
            for item in data["items"]:
                for name in ("front", "back", "extra", "caption", "evidence", "quote", "locator",
                             "assessment", "occlusions", "directions", "section_title", "point_title", "practice"):
                    item.pop(name, None)
                if "review" in item:
                    record = item["review"].get("record", {})
                    item["review"] = dict(state=item["review"]["state"],
                                          **{k: record[k] for k in ("decision", "category", "uncovered") if k in record})
                if "check" in item:
                    item["check"] = {k: item["check"][k] for k in ("decision", "category", "uncovered")}
        return data

    @_exclusive
    def cancel(self, shown):
        with self._transaction() as db:
            task = self._load(db, shown["id"])
            if task["state"] != "draft" or task["version"] != shown["version"]:
                raise Problem("当前任务已变化。")
            self._target(task)
            # Cancellation must remain possible after access expires. Never
            # carry forward a stale claim of coverage or read a revoked deck.
            shown_rows = {i["id"]: i for i in shown.get("items", ())}
            updating = incremental.edited_notes(task)
            for item in task["items"]:
                prior = shown_rows.get(item["id"], {})
                item.pop("_requires_selection", None)
                if prior.get("duplicate"):
                    item.update(duplicate=True, selected=False)
                if item.get("match") and not item.get("edit_target"):
                    if self.allowed_deck != task["deck_id"] or prior.get("match", {}).get("stale"):
                        item["match"].update(stale=True, exact=False, decision="pending")
                    else:
                        incremental.check_match(self, item, updating)
                    if item["match"].get("stale"):
                        item["selected"] = False
            task["state"] = "cancelled"
            task.pop("_comparison", None)
            db.execute("DELETE FROM editor WHERE id=?", (task["id"],))
            for item in task["items"]:
                item["status"] = "skipped"
            self._store(db, task)
            return self._view(task, db=db)

    @_exclusive
    def clean(self, shown):
        with self._transaction() as db:
            task = self._load(db, shown["id"])
            if (task["version"] != shown["version"] or task["collection"] != self.target.identity
                    or shown.get("previous_state", shown["state"]) != task["state"]):
                raise Problem("请刷新任务后清理。")
            from .project_drafts import before_clean
            before_clean(db, task)
            db.execute("DELETE FROM note_refs WHERE task=?", (task["id"],))
            db.execute("DELETE FROM picture_originals WHERE task=?", (task["id"],))
            db.execute("UPDATE tasks SET body=NULL WHERE id=?", (task["id"],))
            handoffs.retire(db, "selection", task["id"])
            db.execute("DELETE FROM editor WHERE id=?", (task["id"],))

    @staticmethod
    def _record(item, result):
        item.update(status="updated" if item.get("edit_target") else "created",
                    note_id=result[0], card_ids=list(result[1]))

    def _reconcile(self, task, check=None):
        closed = self._requires_scope(task) and self.allowed_deck != task["deck_id"]
        for item in task["items"]:
            if item["status"] == "pending":
                item.update(status="failed", not_attempted=True)  # No intent was recorded for this item.
            if item["status"] != "uncertain" or closed:
                continue
            # 0.17 could mark completed rows uncertain after later user edits.
            # It only saved both sets of IDs after a successful readback.
            if item.get("note_id") and item.get("card_ids"):
                item["status"] = "created"
                continue
            if check:
                check()
            try:
                result = self.target.lookup(item)
            except Exception:
                result = None
            if result:
                self._record(item, result)
            else:
                item["status"] = "uncertain"
        states = {item["status"] for item in task["items"]}
        task["state"] = "uncertain" if "uncertain" in states else "partial" if "failed" in states else "done"
        if "schema" not in task and not closed:
            # Older receipts predate GUID and role snapshots. On reopening an
            # intact 0.17 task, bind them only from a fresh, exact readback
            # (original tag, IDs, fields, media, template and deck).
            for item in task["items"]:
                if item["status"] == "created" and not item.get("receipt"):
                    if check:
                        check()
                    try:
                        self.target.lookup(item)
                    except Exception:
                        pass  # Keep the historical receipt, without granting editing.

    @_exclusive
    def commit(self, shown):
        """Only the native dialog supplies its immutable, rendered view. Never a wire operation."""
        owner, scope = handoffs._owner(self), handoffs._scope(self)
        target = self.target
        stopped = "学习库或权限已变化，已停止写入。请核对本批结果，不要重复提交。"

        def permitted():
            return (self.target is target and self.still_current() and owner == handoffs._owner(self)
                    and scope == handoffs._scope(self))

        def check():
            if not permitted():
                raise Problem(stopped)

        with self._guarded() as db:
            task = self._load(db, shown["id"])
            self._target(task)
            if task["state"] != "draft":
                raise Problem("任务已经处理，请刷新结果。")
            self._check_scope(task)
            native = hasattr(target, "write_epoch")
            if native:
                target._review_epoch = target.write_epoch()
            fresh = self._checked_view(task, db, shown.get("snapshot"),
                                       "内容、目标或重复状态有变化，请重新查看任务。", approving=True)
            for item, preview in zip(task["items"], fresh["items"]):
                item.pop("_requires_selection", None)
                item["duplicate"] = preview["duplicate"]
                item["selected"] = preview["selected"]
                if "match" in preview:
                    # Freeze the decision actually reviewed, including a stale
                    # reference downgraded to pending. Replays only read it.
                    item["match"] = deepcopy(preview["match"])
                if not item["selected"] or item["duplicate"]:
                    item["status"] = "skipped"
            if not any(i["status"] == "pending" for i in task["items"]):
                raise Problem("没有需要添加的笔记。")
            task["state"] = "writing"
            task.pop("_comparison", None)
            db.execute("DELETE FROM editor WHERE id=?", (task["id"],))
            task["approval"] = fresh["snapshot"]
            self._store(db, task)
        interrupted = False
        check()
        target.begin()
        if native:
            target.write_access = permitted
        try:
            # Commit renamed notes first. A failed or ambiguous rename never
            # licenses inserting a duplicate under its previous front.
            updates = [i for i in task["items"] if i.get("edit_target") and i["status"] == "pending"]
            additions = [i for i in task["items"] if not i.get("edit_target") and i["status"] == "pending"]
            for item in updates + additions:
                if not permitted():
                    interrupted = True
                    break
                if not item.get("edit_target") and updates:
                    key_hash = digest(duplicate_key(item))
                    if any(i["edit_target"]["key"] == key_hash and i["status"] != "updated" for i in updates):
                        item.update(status="failed", dependency_failed=True, not_attempted=True)
                        continue
                # Durable intent before touching Anki. Absence of a receipt is never a retry licence.
                item["status"] = "uncertain"
                with self._transaction() as db:
                    self._store(db, task)
                if not permitted():
                    item.update(status="failed", not_attempted=True)
                    interrupted = True
                    break
                try:
                    if native:
                        target.require_write()
                    if item.get("edit_target"):
                        from .existing import update
                        update(self.target, item, self.allowed_deck)
                    else:
                        self.target.create(item)
                except WriteInterrupted:
                    item.update(status="failed", not_attempted=True)
                    interrupted = True
                    break
                except Problem:
                    item["status"] = "failed"
                except Exception:
                    pass  # The add may have succeeded. Resolve by unique tag AND exact fields/IDs.
                if not permitted():
                    interrupted = True
                    break
                if item["status"] == "uncertain":
                    try:
                        result = target.lookup(item)
                        if result:
                            self._record(item, result)
                    except Exception:
                        pass
                with self._transaction() as db:
                    self._store(db, task)
        finally:
            if native:
                target.write_access = None
            changes = target.finish()
        if interrupted or not permitted():
            # Do not look up any more fields on a revoked grant. Preserve
            # ambiguous writes for reconciliation, never retry them.
            for row in task["items"]:
                if row["status"] == "pending":
                    row.update(status="failed", not_attempted=True)
            task["state"] = "uncertain" if any(r["status"] == "uncertain" for r in task["items"]) else "partial"
            with self._transaction() as db:
                self._store(db, task)
            raise Problem(stopped)
        with self._guarded() as db:
            check()
            if getattr(self.target, "undo_warning", ""):
                task["undo_warning"] = self.target.undo_warning
            self._reconcile(task, check)
            check()
            self._store(db, task)
            check()
            view = self._view(task, db=db)
            check()
            return view, changes
