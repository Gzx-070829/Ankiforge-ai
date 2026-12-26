import json
from pathlib import Path
import sqlite3
import unittest

from ankiforge_ai.agent import learning_library as library
from ankiforge_ai.agent.set_quality import assess_set


def card(key, front, back, **flags):
    return dict(id=key, front=front, back=back, selected=True) | flags


class SetQualityTests(unittest.TestCase):
    def test_only_visible_text_and_included_questions_count(self):
        rows = [card("cue", "Where is the archive room?", "Upstairs."),
                card("target", "Where do we keep originals?", "archive room. Keep it locked."),
                card("other", "Another place?", "Downstairs.", extra="archive room")]
        hint, = assess_set(rows)
        self.assertEqual((hint["kind"], hint["ids"]), ("answer_visible", ["target", "cue"]))
        self.assertNotIn("archive", str(hint))
        rows[0]["selected"] = False
        self.assertEqual(assess_set(rows), [])
        rows[0].update(selected=True, front="What are archive rooms?")
        self.assertEqual(assess_set(rows), [])

    def test_distinct_reasons_can_follow_the_same_opening(self):
        rows = [card("a", "甲", "延后。等复核。"), card("b", "乙", "延后，待补齐。"),
                card("c", "丙", "延后。还没交接。"), card("d", "丁", "可办。")]
        hint, = assess_set(rows)
        self.assertEqual((hint["kind"], hint["ids"]), ("repeated_answer", ["a", "b", "c"]))
        rows[1]["duplicate"] = True
        self.assertEqual(assess_set(rows), [])
        self.assertFalse(assess_set([card(str(i), "读数", f"0.{i} m") for i in range(3)]))

    def test_upgrading_preserves_selected_builtin_until_explicit_switch(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        library.schema(db)
        db.execute("INSERT INTO learning_methods VALUES('A','forge.concept','1.3.0',1,NULL)")
        old, = library.methods(db, "A", "concept")
        self.assertEqual(old["version"], "1.3.0")
        self.assertIn("先列判断成立的条件", old["instructions"])
        for enabled in (True, False):
            library.local(db, "A", "enable", id=old["id"], version=library.VERSION, enabled=enabled)
            active = library.methods(db, "A", "concept")
            self.assertEqual([p["version"] for p in active], [library.VERSION] if enabled else [])

    def test_examples_are_opt_in_and_export_without_course_data(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        library.schema(db)
        library.local(db, "A", "save", course=None, name="私密课程", options={"goal": "私密目标"}, enabled=True)
        for filename in ("distinct-step", "independent-set"):
            path = Path(__file__).resolve().parents[2] / "examples" / "methods" / (filename + ".json")
            source = path.read_text(encoding="utf-8")
            p = library.local(db, "A", "import", text=source)
            self.assertFalse(p["enabled"])
            ident = dict(id=p["id"], version=p["version"])
            library.local(db, "A", "enable", enabled=True, **ident)
            method, = library.methods(db, "A", p["method"])
            self.assertIn(p["instructions"], method["instructions"])
            self.assertEqual(json.loads(library.local(db, "A", "export", **ident)), json.loads(source))
            library.local(db, "A", "enable", enabled=False, **ident)
            self.assertFalse(library.methods(db, "A", p["method"]))
