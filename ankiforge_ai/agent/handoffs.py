"""Local index of explicit handoffs. A code locates a lease, it never grants access."""
from datetime import datetime, timezone
import re
import secrets
import time

from .collection import Problem, digest

_EXPIRED = "交接已变更或失效，请在 Anki 重新选择。"


def schema(db):
    db.execute("CREATE TABLE IF NOT EXISTS handoffs("
               "kind TEXT, id TEXT, version INTEGER, owner TEXT, scope TEXT, expires REAL, "
               "code TEXT UNIQUE, discover INTEGER, PRIMARY KEY(kind,id))")


def _owner(service):
    return digest([service.session, service.target.identity])


def _scope(service):
    return digest([service.allowed_deck, getattr(service, "feedback_epoch", 0)])


def ticket(kind, ident, version, until, discover, code=None):
    if type(discover) is not bool:
        raise Problem("请明确是否允许本次连接发现请求。")
    result = dict(kind=kind, id=ident, discover=discover,
                  expires_at=datetime.fromtimestamp(until, timezone.utc).isoformat(timespec="seconds"),
                  code=code or "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6)))
    if version is not None:
        result["version"] = version
    return result


def issue(db, service, kind, ident, version, until, discover, *, scoped=False):
    db.execute("DELETE FROM handoffs WHERE expires<=? OR (kind=? AND id=?)", (time.time(), kind, ident))
    for _ in range(5):
        h = ticket(kind, ident, version, until, discover)
        if db.execute("INSERT OR IGNORE INTO handoffs VALUES(?,?,?,?,?,?,?,?)",
                      (kind, ident, version, _owner(service), _scope(service) if scoped else None,
                       until, h["code"], discover)).rowcount:
            return h
    raise Problem("未能分配短码，请重新交接。")


def retire(db, kind, ident, keep_version=None):
    if keep_version is None:
        db.execute("DELETE FROM handoffs WHERE kind=? AND id=?", (kind, ident))
    else:
        db.execute("DELETE FROM handoffs WHERE kind=? AND id=? AND version!=?", (kind, ident, keep_version))


def available(db, service, query):
    """No enumeration of projects, materials, tasks or notes on capability discovery."""
    code = query.get("code")
    if "code" in query and (not isinstance(code, str) or not re.fullmatch("[A-Z0-9]{6}", code)):
        raise Problem("短码为六位大写字母或数字。")
    rows = db.execute("SELECT kind,id,version,expires,discover,code FROM handoffs "
                      "WHERE owner=? AND expires>? AND (scope IS NULL OR scope=?) "
                      "AND ((? IS NULL AND discover=1) OR code=?)",
                      (_owner(service), time.time(), _scope(service), code, code))
    choices = []
    for kind, ident, version, end, discover, code in rows:
        if kind == "project":
            # Do not advertise suspended or pre-upgrade grants. Discovery
            # reads only the lease and course flag, never a full document.
            if not db.execute(
                    "SELECT 1 FROM learning l LEFT JOIN learning_profiles c "
                    "ON c.library=l.library AND c.id=json_extract(l.body,'$._course') "
                    "WHERE l.id=? AND l.library=? AND json_extract(l.body,'$.version')=? "
                    "AND json_extract(l.body,'$._access.key')=? AND json_extract(l.body,'$._access.handoff.code')=? "
                    "AND (coalesce(json_extract(l.body,'$._course'),'')='' OR c.enabled=1)",
                    (ident, service.target.identity, version, digest([service.session, service.target.identity, ident]),
                     code)).fetchone():
                continue
        choices.append(ticket(kind, ident, version, end, bool(discover), code))
    grant = service._review_grant
    if grant and grant.key[2:] == (service.target.identity, service.session) and time.monotonic() < grant.expires:
        h = grant.handoff
        if ((h["code"] == code if code else h["discover"]) and db.execute(
                "SELECT 1 FROM tasks WHERE id=? AND json_extract(body,'$.version')=? "
                "AND json_extract(body,'$.state')='draft'", grant.key[:2]).fetchone()):
            choices.append(dict(h))
    for h in choices:
        h.pop("discover")
    return choices


def resolve(db, service, req):
    """Run inside the same transaction as the ordinary scope and version checks."""
    if "handoff_code" not in req:
        return req
    hits = available(db, service, {"code": req["handoff_code"]})
    if len(hits) != 1:
        raise Problem(_EXPIRED)
    h = hits[0]
    routes = {"variation": ("project", ("variation",)),
              "project": ("project", ("status", "read")), "selection": ("project", ("selection",)),
              "feedback": ("project", ("feedback",)), "review": ("review", ("prepare",))}
    op, actions = routes[h["kind"]]
    if (req["op"] != op or req.get("action") not in actions or req.get("id") != h["id"]
            or req.get("version", h.get("version")) != h.get("version")
            or op == "review" and ("only" in req or "include_source" in req)):
        raise Problem(_EXPIRED)
    return {k: v for k, v in req.items() if k != "handoff_code"}
