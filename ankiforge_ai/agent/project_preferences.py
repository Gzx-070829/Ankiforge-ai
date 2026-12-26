"""Turn a populated desktop form into explicit project edits, never a copy of defaults."""
from .preferences import LANG_ROLES


def changes(current, form):
    result = {k: v for k, v in form.items() if k != "preferences" and current.get(k, "") != v}
    before, after = current["preferences"], form.get("preferences", {})
    prefs = {k: v for k, v in after.items() if k != "languages" and before.get(k, "") != v}
    info = current.get("guidance", {})
    practice = dict(info.get("choices", {}))
    for key, option in (("detail", "purpose"), ("direction", "direction")):
        if key in prefs:
            practice.pop(option, None)

    old, new = before.get("languages", {}), after.get("languages", {})
    if new != old:
        # A changed role replaces its old practice pin. A blank role falls
        # back to the current course. Preserve all *other* explicit roles.
        result["replace_languages"] = True
        pins = set(info.get("pinned_languages", {})) | set(practice.pop("languages", {}))
        if current.get("legacy_preferences"):
            pins.update(old)
        roles = {k: new[k] for k in LANG_ROLES if k in new and (k in pins or old.get(k) != new[k])}
        if roles:
            prefs["languages"] = dict(v=1, **roles)
    if practice != info.get("choices", {}):
        result["practice"] = practice
    if prefs:
        result["preferences"] = prefs
    return result
