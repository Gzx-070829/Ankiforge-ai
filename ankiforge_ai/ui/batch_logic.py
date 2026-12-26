"""View-only search and counts. The service remains authoritative for card numbers."""
from __future__ import annotations

from .ui_locale import preference_label, ui
from datetime import datetime, timezone
import re

from ..agent.collection import duplicate_key
from .review_content import skip_reason, structure_change
from .review_summary import needs_attention, specific_hints


def omission(item):
    return skip_reason(item)


def separate_check(item):
    """A manual choice on a previously conflicting original survives both bulk actions."""
    reason = item.get("_separate_check") or item.get("_requires_selection")
    return reason if reason in ("renamed", "changed") else None


def write_alerts(rows):
    """One reason per note in the write list. Counts are independent of search."""
    groups = {"blocked": {}, "selected": {}, "excluded": {}}
    for index, item in enumerate(rows):
        if item.get("duplicate"):
            continue
        reason = item.get("conflict") or structure_change(item)
        if reason:
            group = "blocked"
        elif needs_attention(item):
            review = item.get("review") or {}
            record = review.get("record") if review.get("state") == "recorded" else None
            check = record or item.get("check") or {}
            reasons = list(review.get("reasons") or []) + specific_hints(item)
            if check.get("decision") in ("revise", "uncertain") and check.get("reason"):
                reasons.append(check["reason"])
            if check.get("uncovered"):
                reasons.append(ui("未核实：", "Unverified: ") + check["uncovered"])
            reason = " · ".join(dict.fromkeys(reasons)) or (
                ui("内容已变，上次复核已失效。", "Content changed. Previous review expired.") if review.get("state") == "stale" else ui("复核建议重新检查答案。", "Review suggests checking the answer."))
            group = "selected"
        else:
            continue
        groups[group if item["selected"] else "excluded"][index] = reason
    return groups


def concise_title(text):
    """Index shorthand only. The actual question uses its unchanged template."""
    def label(match):
        # A spacing command is not a reason to hide an entire line of values.
        formula = re.sub(r"\\(?:[\s,;:]|q?quad\b)", " ", match[1].strip()).replace(r"\!", "")
        formula = re.sub(r"\\(?:left|right)(?=[()\[\]|])", "", formula)
        formula = re.sub(r"\\(?:mathrm|text)\{([a-zA-Z0-9 /·%]+)\}", r"\1", formula)
        for sep, digits in (("_", "₀₁₂₃₄₅₆₇₈₉₋"), ("^", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")):
            formula = re.sub(re.escape(sep) + r"(?:\{(-?\d+)\}|(\d))",
                             lambda m: (m[1] or m[2]).translate(str.maketrans("0123456789-", digits)), formula)
        for cmd, symbol in (("times", "×"), ("cdot", "·"), ("ast", "∗"), ("leq", "≤"), ("geq", "≥"),
                            ("sum", "Σ"), ("to", "→"), ("pi", "π"), ("Delta", "Δ"), ("mu", "μ"),
                            ("pm", "±"), ("omega", "ω"), ("alpha", "α"), ("beta", "β")):
            formula = re.sub(r"\\" + cmd + r"(?![a-zA-Z])", symbol, formula)
        return ui("〔公式〕", "[formula]") if re.search(r"[\\{}^_]", formula) else formula
    return " ".join(re.sub(r"\\[\[(](.*?)\\[\])]", label, text, flags=re.DOTALL).split())


def changed(row):
    return bool(row.get("diff") or (row.get("review") or {}).get("changes"))


def matching(items, mode, query="", edited=()):
    needle = " ".join(query.split()).casefold()
    results = []
    for i, row in enumerate(items):
        if mode == "attention" and not needs_attention(row):
            continue
        if mode == "changed" and not (changed(row) or row["id"] in edited):
            continue
        if mode == "kept" and (not row["selected"] or row.get("duplicate")):
            continue
        if mode == "excluded" and (row["selected"] or omission(row) == "重复跳过"):
            continue
        if mode == "duplicate" and not row.get("duplicate"):
            continue
        fields = ("section_title", "point_title", "practice", "front", "back", "extra", "locator")
        if needle and not any(needle in " ".join(str(row.get(k) or "").split()).casefold() for k in fields):
            continue
        results.append(i)
    return results


def retain(items, indices, selected):
    """Produce a minimal inverse for this operation only, valid in this snapshot."""
    indices = set(indices)
    if not selected and any(row.get("duplicate") for row in items):
        # A disabled duplicate is visibly unchecked. Removing its earlier
        # namesake must not turn it into a checked replacement on re-preview.
        removed = {duplicate_key(items[i]) for i in indices if items[i].get("front")}
        indices.update(i for i, row in enumerate(items) if row.get("duplicate")
                       and row.get("front") and duplicate_key(row) in removed)
    inverse = {i: items[i]["selected"] for i in indices if items[i]["selected"] != selected}
    for i in inverse:
        items[i]["selected"] = selected
    return inverse


def restore(items, inverse):
    for i, selected in inverse.items():
        items[i]["selected"] = selected


def revision(previous, item):
    """Compare consecutive versions in this window, without storing another full task."""
    old = next((i for i in previous if i["id"] == item["id"]), None)
    if not old:
        return {}
    fields = ("front", "back", "extra", "caption", "evidence", "reverse", "occlusions", "png", "selected")
    changes = [dict(field=k, before=old.get(k), after=item.get(k)) for k in fields
               if old.get(k) != item.get(k)]
    if not changes:
        return {}
    return dict(before=old.get("preview_cards"), after=item.get("preview_cards"), changes=changes)


def only_checks(shown, received):
    """Only one quick-check update. Compare all targets, visible content and native renders."""
    if (shown["state"] != "draft" or received["version"] != shown["version"] + 1
            or "waiting_edit" in shown or len(shown["items"]) != len(received["items"])):
        return False

    def header(task):
        # A local rehearsal digest includes the review and version. Compare its
        # availability, then compare all actual faces and selection bases below.
        return {k: (True if k == "_rehearsal" else v) for k, v in task.items()
                if k not in ("version", "snapshot", "items", "_local_edits")}

    if header(shown) != header(received):
        return False
    updated = False
    for old, new in zip(shown["items"], received["items"]):
        if old == new:
            continue
        if not new.get("check") or new.get("check") == old.get("check"):
            return False
        if any(old.get(k) != new.get(k) for k in (old.keys() | new.keys()) - {"check", "review"}):
            return False
        updated = True
    return updated


def card_receipt(items):
    created = sum(len(i.get("card_ids", [])) for i in items if i.get("status") == "created")
    updated = sum(len(i.get("card_ids", [])) for i in items if i.get("status") == "updated")
    if updated:
        return ui(f"新增 {created} 张卡 · 原位保留 {updated} 张卡", f"New cards {created} · Retained in place {updated}")
    return ui(f"共 {created} 张卡片", f"Cards {created}")


def content_status(items):
    """Count only the notes actually created or updated in the receipt."""
    saved = [i for i in items if i.get("status") in {"created", "updated"}]
    recorded = {i["id"] for i in saved if (i.get("review") or {}).get("state") == "recorded"}
    light = sum(bool(i.get("check")) for i in saved)
    missing = sum(not i.get("check") and i["id"] not in recorded for i in saved)
    checks = ([ui(f"轻量 {light}", f"Basic {light}")] if light else []) + ([ui(f"增强 {len(recorded)}", f"Extended {len(recorded)}")] if recorded else [])
    if missing:
        checks.append(ui(f"无本版记录 {missing}", f"No record for this version {missing}"))
    attention = sum(needs_attention(i) for i in saved)
    if attention:
        checks.append(ui(f"待核对 {attention}", f"Verify {attention}"))
    return ui("内容复核    ", "Content review    ") + "  ·  ".join(checks) if saved else ""


def waiting_for_edit(task):
    pending = task.get("waiting_edit")
    if not pending:
        return False
    end = datetime.fromisoformat(pending["expires_at"].replace("Z", "+00:00"))
    return end.timestamp() > datetime.now(timezone.utc).timestamp()


def request_status(task, *, incoming=None):
    """Plain text for a learner's original request and the current handoff."""
    lines = []
    feedback = task.get("feedback")
    if feedback:
        reason = preference_label("feedback", feedback["reason"], feedback["reason"])
        note = ("　" + " ".join(feedback["note"].split())) if feedback.get("note") else ""
        lines.append(ui(f'原卡反馈 · {feedback["count"]} 条笔记 · {reason}{note}',
            f"Original feedback · Notes {feedback['count']} · {reason}{note}"))
    waiting = task.get("waiting_edit")
    if waiting:
        if incoming is not None:
            lines.append(ui(f"已收到第 {incoming} 版，请先查看最新预览。", f"Version {incoming} received. Check the latest preview."))
        elif waiting_for_edit(task):
            requirements = " ".join(waiting["requirements"].split())
            positions = waiting.get("positions", [])
            which = ui("、", ", ").join(map(str, positions))
            selected = ui(f"（第 {which} 条）", f" (notes {which})") if which and len(positions) <= 8 else ""
            lines.append(ui(f'等待 Agent 修订 {waiting["count"]} 条笔记{selected} · {requirements}\n'
                         '确认仅写入当前版。保存修改或确认后，本次修订请求作废。',
                f"Waiting for assistant · {waiting['count']} notes{selected} · {requirements}\nConfirmation writes only the current version. Saving edits or confirming invalidates this request."))
        else:
            lines.append(ui("上次修订请求已过期。可在批量整理中重新发起。", "The last request expired. Request edits again."))
    return "\n".join(lines)
