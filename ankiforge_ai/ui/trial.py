"""A private reading position, independent of Anki scheduling and approval.

An item's ID and the native template ordinal survive list reordering and gapped
cloze numbers. The editor saves hashes and intent only. Scratch answers live in
the widget for this open window and are never part of a request or checkpoint.
"""
from __future__ import annotations

from .ui_locale import ui
from dataclasses import dataclass
import re

from ..agent.collection import digest
from ..agent.selection import REASONS


@dataclass(frozen=True)
class Face:
    note: int
    side: int
    ident: str
    ord: int
    direction: str

    @property
    def display_label(self):
        # Keep label stable in stored review requests.
        return ui(self.label, {"cloze": f"Cloze c{self.ord + 1}", "occlusion": f"Mask {self.ord + 1}",
                               "reverse": "Reverse", "forward": "Forward"}.get(self.direction, "Basic"))

    @property
    def key(self):
        return f"{self.ident}/{self.ord}"

    @property
    def label(self):
        return {"cloze": f"挖空 c{self.ord + 1}", "occlusion": f"遮挡 {self.ord + 1}",
                "reverse": "反向", "forward": "正向"}.get(self.direction, "问答")


class Progress:
    def __init__(self, rows, saved=None):
        self.queue = []
        self.all = {}
        self.targets = {}
        self.sources = {}
        self.index = 0
        self.back = False
        saved = saved or {}
        # The checklist is navigated by note, independently of face order
        # and of which rows are selected. Only remember an existing id.
        cursor = saved.get("list_cursor")
        self.list_cursor = cursor if cursor and any(r["id"] == cursor for r in rows) else None
        for n, row in enumerate(rows):
            # The native rendering can stay identical when a citation or its
            # highlighted region changes. Retain only a short, private digest.
            source = digest([row.get("image_hash"), row.get("evidence") or [], row.get("quote")])
            for i, item in enumerate(row.get("faces", ())):
                face = Face(n, i, row["id"], item["ord"], item["direction"])
                self.all[face.key] = digest(item)
                self.sources[face.key] = source
                # Adding one's mnemonic changes what to re-read but does not
                # fix an ambiguous question. Retire marks only on core edits.
                self.targets[face.key] = (digest([row.get(k) for k in
                    ("front", "back", "image_hash", "occlusions", "reverse")])
                    if "front" in row else self.all[face.key])
                if row["selected"] and not row.get("duplicate"):
                    self.queue.append(face)
        # Space sibling faces through the run without changing ords within
        # a note or the order of equally sized notes. A lone note stays native.
        self.queue.sort(key=lambda face: (face.side + 0.5) / len(rows[face.note]["faces"]))
        prior = saved.get("faces", {})
        refs = saved.get("sources", {})
        self.changed = {k for k, v in self.all.items() if (k in prior and prior[k] != v)
                        or (k in refs and refs[k] != self.sources[k])}
        self._seen = (set(saved.get("seen", [])) & prior.keys() & self.all.keys()) - self.changed
        self._revisit = ((set(saved.get("revisit", [])) & self.all.keys()) | self.changed) - self._seen
        self._marked = {k: dict(v) for k, v in saved.get("marked", {}).items()
                        if k in self.all and v.get("reason") in REASONS
                        and saved.get("targets", prior).get(k) == self.targets[k]}
        self._active = {face.key for face in self.queue}
        # Editing a checklist is not navigation. Keep the last study position
        # through an empty queue and through a series of partial re-selections.
        anchor = saved.get("bookmark") or saved.get("cursor")
        suspended = not self.queue or saved.get("total") == 0 or saved.get("bookmark") != saved.get("cursor")
        self._bookmark = anchor if anchor in self._active or (suspended and anchor in self.all) else None
        self.index = next((i for i, face in enumerate(self.queue) if face.key == self._bookmark), 0)

    @property
    def visited(self):
        return self._seen & self._active

    @property
    def revisit(self):
        return self._revisit & self._active

    @property
    def current(self):
        return self.queue[self.index] if self.queue else None

    @property
    def issues(self):
        """Marks are per face. An edit applies to the whole underlying note."""
        grouped = {}
        for face in self.queue:
            if face.key in self._marked:
                grouped.setdefault(face.ident, []).append((face, self._marked[face.key]))
        issues = {}
        for ident, flagged in grouped.items():
            if len(flagged) == 1 and flagged[0][0].direction == "forward" and not any(
                    f.ident == ident and f.ord != flagged[0][0].ord for f in self.queue):
                issues[ident] = dict(flagged[0][1])
            else:
                details = [f"{f.label} · {v['reason']}" + ("，" + v["detail"] if v["detail"] else "")
                           for f, v in flagged]
                issues[ident] = dict(reason=flagged[0][1]["reason"] if len(flagged) == 1 else "自定义意见",
                                     detail="\n".join(details))
        return issues

    def issue(self, face):
        return self._marked.get(face.key)

    def snapshot(self):
        return dict(position=self.index + 1 if self.queue else None, total=len(self.queue),
                    **({"list_cursor": self.list_cursor} if self.list_cursor else {}),
                    faces=dict(self.all), targets=dict(self.targets), sources=dict(self.sources),
                    cursor=self.current.key if self.current else self._bookmark,
                    bookmark=self._bookmark or (self.current.key if self.current else None),
                    # Keep inactive history for re-selection. Home only needs counts for this queue.
                    active_seen=len(self.visited), active_revisit=len(self.revisit),
                    seen=sorted(self._seen), revisit=sorted(self._revisit),
                    marked={k: dict(v) for k, v in self._marked.items()})

    def checkpoint(self, rows):
        """Project pending selections even when the autosave beats re-preview."""
        return Progress(rows, self.snapshot()).snapshot()

    def move(self, index):
        if 0 <= index < len(self.queue):
            self.index = index
            self._bookmark = self.current.key
            self.back = False

    def flip(self):
        if self.current:
            self._bookmark = self.current.key
            self.back = not self.back
            if self.back:
                self._seen.add(self.current.key)
                self._revisit.discard(self.current.key)

    def flag(self, reason, detail=""):
        if reason is None:
            self._marked.pop(self.current.key, None)
        elif reason in REASONS:
            self._marked[self.current.key] = dict(reason=reason, detail=detail.strip())

    def unmark_note(self, ident):
        for face in self.queue:
            if face.ident == ident:
                self._marked.pop(face.key, None)


def navigation_name(progress, face, row, method, aliases):
    """Never use document text in the rail. Reveal personal aliases only after a full pass."""
    if face.key in progress.visited:
        if len(progress.visited) == len(progress.queue) and aliases.get(face.key):
            return aliases[face.key]
        if row.get("png"):
            pages = {m[1] for r in row.get("evidence", ()) if r.get("kind") == "image"
                     for m in re.finditer(r"第\s*([1-9][0-9]{0,3})\s*页", r.get("locator", ""))}
            if len(pages) == 1:
                page = pages.pop()
                return ui(f"图 · {page} 页", f"Image · p. {page}")
    if len(row["faces"]) > 1 or face.direction != "forward":
        return face.display_label
    if row.get("png"):
        return ui("看图练习", "Image practice")
    return {"formula": ui("公式练习", "Formula"), "language": ui("语境练习", "Context"),
            "concept": ui("概念练习", "Concept"), "visual": ui("读图练习", "Read a chart")}.get(method, ui("问答练习", "Question"))
