"""Parse one untrusted phone note, then import a reviewed local selection."""
from __future__ import annotations

from html import unescape
import json
import os
from pathlib import Path
import re
import stat
import unicodedata
from urllib.parse import unquote

from .collection import Problem, digest

_LIMIT = 65536
_ERROR = "请选择本机的手机待办 JSON（UTF-8，最多 64 KiB），仅含版本、学科、目标和纯文字。"
_PLAIN = "请移除链接、媒体和标记。比较符两侧留空格，或写成“小于”“大于”。"
_CHANGED = "目标任务或共享状态已变化。请刷新后重新核对。"
_COURSE = "课程已停用或已变化。请重新选择课程。"
_RESOURCE = re.compile(
    r"[/\\]{2}|www\.|(?<![a-z0-9])(?:https?|ftps?|file|data|javascript|anki(?:mobile)?|shortcuts|mailto):"
    r"|\b[a-z][a-z0-9+.-]*:[/\\]"
    r"|\[\s*(?:sound\s*:|anki\s*:|/?(?:latex|\${1,2})\])|!\[|\]\s*\(|\]\s*\["
    r"|^\s*(?:\[[^\]\n]+\]:|#{1,6}\s|~{3}|\x60{3}|---$)"
    r"|<\s*(?:img|audio|video|script|iframe|svg|object|embed)\b", re.I | re.M)
_TAG_START = re.compile(r"<\s*(?:[/!?]|[^\W\d_])")
# Only exempt the sign in a spaced pair, never a tag. NFKC on the
# inspection copy turns x₁, β² and the full-width comma into x1, β2 and ','.
_TERM = r"[+−-]?(?:[a-zA-ZΑ-Ωα-ω](?:[_^]?[0-9]{1,3})?|[\u3400-\u4dbf\u4e00-\u9fff]{1,8}|[0-9]+(?:\.[0-9]+)?)"
_JOIN = r"(?:并且|且|或|与|和|and|or)"
_COMPARISONS = re.compile(
    rf"(?<![a-zA-ZΑ-Ωα-ω0-9_]){_TERM} +< +{_TERM} *(?:[,;] *(?:{_JOIN})?|{_JOIN}) *"
    rf"{_TERM} +[>≥] +{_TERM}(?![a-zA-ZΑ-Ωα-ω0-9_])", re.I | re.ASCII)


class ExistingCapture(Problem):
    """A row exists or was cleaned. The original request is accounted for."""


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise Problem(_ERROR)
    return obj


def _plain(value, limit):
    if not isinstance(value, str):
        raise Problem(_ERROR)
    value = unicodedata.normalize("NFC", value.replace("\r\n", "\n"))
    if any(unicodedata.category(ch) in ("Cc", "Cf", "Cs") and ch != "\n" for ch in value):
        raise Problem(_ERROR)
    value = value.strip()
    if not value or len(value) > limit or (limit <= 300 and len(value.splitlines()) != 1):
        raise Problem(_ERROR)
    from .portable_fields import validate_text, PortableError
    # Check both the actual text and decoded equivalents. Never store the
    # decoded form or turn a tag into a permitted comparison by decoding it.
    check = unicodedata.normalize("NFKC", value)
    for _ in range(4):
        scan = _COMPARISONS.sub(lambda m: m[0].replace("<", " "), check)
        # A quoted '<' inside an attribute must not hide the outer tag.
        if _RESOURCE.search(scan) or _TAG_START.search(scan, 0, max(0, scan.rfind(">"))):
            raise Problem(_PLAIN)
        try:
            validate_text(check)
        except PortableError as exc:
            raise Problem(str(exc) if "凭证" in str(exc) else _PLAIN) from None
        decoded = unicodedata.normalize("NFKC", unescape(unquote(check)))
        if decoded == check:
            return value
        check = decoded
    raise Problem(_PLAIN)


def parse_capture(raw: bytes) -> dict:
    if not isinstance(raw, bytes) or len(raw) > _LIMIT:
        raise Problem(_ERROR)
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise Problem(_ERROR) from None
    if (not isinstance(obj, dict) or set(obj) != {"format", "subject", "goal", "text"}
            or obj["format"] != "ankiforge.capture.1"):
        raise Problem(_ERROR)
    task = dict(title=_plain(obj["subject"], 100), goal=_plain(obj["goal"], 300),
                source=_plain(obj["text"], 10000))
    return dict(task, id="capture_" + digest(task)[:48])


def read_capture(path) -> dict:
    try:
        name = os.fspath(path)
        if not isinstance(name, str) or name.replace("\\", "/").startswith("//"):
            raise Problem(_ERROR)
        file = Path(name)
        if (not file.is_absolute() or file.suffix.lower() != ".json"
                or ":" in name[len(file.drive):] or ".." in file.parts
                or (hasattr(os.path, "isreserved") and os.path.isreserved(name))):
            raise Problem(_ERROR)
        if os.name == "nt":
            import ctypes
            if ctypes.windll.kernel32.GetDriveTypeW(file.anchor) not in (2, 3, 6):
                raise Problem(_ERROR)
        # Walk from the root so lstat never follows a nested redirect first.
        for parent in reversed(file.parents):
            info = parent.lstat()
            if (not stat.S_ISDIR(info.st_mode) or
                    getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise Problem(_ERROR)
        info = file.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > _LIMIT
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise Problem(_ERROR)
        with file.open("rb") as stream:
            if not os.path.samestat(info, os.fstat(stream.fileno())):
                raise Problem(_ERROR)
            raw = stream.read(_LIMIT + 1)
        if len(raw) != info.st_size:
            raise Problem(_ERROR)
    except (OSError, ValueError, TypeError, OverflowError):
        raise Problem(_ERROR) from None
    return parse_capture(raw)


def original_id(library, fields):
    return "capture_" + digest([library, fields["id"]])[:48]


def selection_snapshot(library, fields, course, name, *, copy_ref=None, project=None):
    """Desktop receipt for an exact destination. No phone or wire input."""
    return dict(library=library, note=fields["id"], course=course, name=name, copy_ref=copy_ref,
                project=None if project is None else {
                    k: project[k] for k in ("id", "version", "title", "goal", "shared")})


def import_task(service, db, fields, *, destination=None, course="", copy_ref=None, shown=None):
    """Import the exact text shown by the desktop. Never grant access."""
    import hashlib
    from . import learning_library, projects
    from .inputs import _identifier

    if (not isinstance(fields, dict) or set(fields) != {"title", "goal", "source", "id"}
            or not all(isinstance(v, str) for v in fields.values()) or not isinstance(course, str)):
        raise Problem(_ERROR)
    try:
        raw = json.dumps(dict(format="ankiforge.capture.1", subject=fields["title"],
                              goal=fields["goal"], text=fields["source"]), ensure_ascii=False).encode()
    except UnicodeError:
        raise Problem(_ERROR) from None
    if parse_capture(raw) != fields:
        raise Problem(_ERROR)
    library = service.target.identity
    key = original_id(library, fields)
    target = key
    if destination is not None:
        if (not isinstance(destination, (tuple, list)) or len(destination) != 2
                or type(destination[1]) is not int or destination[1] < 1 or copy_ref is not None):
            raise Problem(_ERROR)
        target = _identifier(destination[0], task=True)
    elif copy_ref is not None:
        if not isinstance(copy_ref, str) or not re.fullmatch("[0-9a-f]{32}", copy_ref):
            raise Problem(_ERROR)
        # Reusing a request with a different file/course must hit the same
        # row and fail. Clearing the row leaves this id reserved forever.
        target = "capture_" + digest(["local-copy", library, copy_ref])[:48]
    if db.execute("SELECT 1 FROM learning WHERE id=? AND library=? AND body IS NULL",
                  (target, library)).fetchone():
        raise ExistingCapture("原任务已清理。请选择“另存独立副本”，旧编号不会复用。")
    base = dict(op="project", id=target, session=service.session)
    prior = projects.load(db, target, library, optional=True)
    if prior and prior.get("paused"):
        raise ExistingCapture("原任务已暂停。请先恢复或另存独立副本。")
    if destination:
        if not prior or course and course != prior.get("_course", ""):
            raise Problem(_CHANGED)
        course = prior.get("_course", "")
    name = ""
    if course:
        entry = next((item for item in learning_library.catalog(db, library) if item["id"] == course), None)
        if not entry or not entry["enabled"]:
            raise Problem(_COURSE)
        name = entry["name"]
    if shown is not None and (not isinstance(shown, dict) or shown.get("library") != library
                              or shown.get("course") != course or shown.get("name") != name):
        raise Problem(_COURSE)

    def existing():
        return projects.request(service, db, dict(base, action="status"), local=True), False

    if destination:
        # A lost reply may replay exactly the last append at its original
        # version. Any intervening edit, grant or revoke invalidates that replay.
        receipt = digest([key, destination, shown])
        if prior["version"] != destination[1]:
            if (prior["version"] == destination[1] + 1 and prior.get("_phone_append") == receipt
                    and not projects.allowed(prior, service.session)):
                return existing()
            raise Problem(_CHANGED)
        project = dict(prior, shared=projects.allowed(prior, service.session))
        if "_overrides" in prior and "goal" not in prior["_overrides"]:
            project["goal"] = projects.inherited_goals(db, library)[course]
        if shown is not None and shown != selection_snapshot(library, fields, course, name, project=project):
            raise Problem(_CHANGED)
        # An append keeps the project's own goal. Changing just the incoming
        # subject or goal must not add the same source again or revoke access.
        version = hashlib.sha256(fields["source"].encode()).hexdigest()
        if (prior.get("_phone") == key or key in prior.get("_captures", ())
                or any(m["mode"] == "copy" and m["version"] == version for m in prior["materials"])):
            return existing()
        action = dict(action="append", version=destination[1],
                      source=fields["source"], material_title=fields["title"])
    else:
        if shown is not None and shown != selection_snapshot(library, fields, course, name, copy_ref=copy_ref):
            raise Problem(_CHANGED)
        if prior:
            if prior.get("_phone") != key:
                raise ExistingCapture(_CHANGED if copy_ref else "已有同名任务，请改用追加。")
            if prior.get("_course", "") != course:
                raise ExistingCapture("这份待办已存入其他课程。可另存独立副本，原任务和共享状态不变。")
            if projects.allowed(prior, service.session):
                raise ExistingCapture("原任务仍在共享。可先撤回共享，或另存独立副本。")
            if prior["title"] != fields["title"] or prior["goal"] != fields["goal"]:
                raise ExistingCapture(_CHANGED)
            return existing()
        if copy_ref and shown is not None:
            # Bound to the reviewed desktop action. A second stale window cannot
            # issue a different request while the first reply is unconfirmed.
            row = db.execute("SELECT ref FROM phone_receipts WHERE library=? AND original=? AND course=?",
                             (library, key, course)).fetchone()
            if row and row[0] != copy_ref:
                raise Problem("有一份副本尚未确认，请刷新后重试。")
            db.execute("INSERT OR REPLACE INTO phone_receipts VALUES (?,?,?,?,?)",
                       (library, key, course, copy_ref, target))
        action = dict(action="create", title=fields["title"], goal=fields["goal"],
                      source=fields["source"], material_title=fields["title"], course=course)
    result = projects.request(service, db, dict(base, **action), local=True)
    saved = projects.load(db, target, library)
    if destination:
        saved["_phone_append"] = receipt
    else:
        saved["_phone"] = key
    projects.save(db, saved)
    return result, True
