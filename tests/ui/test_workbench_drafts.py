"""Coverage of workbench saves, independent of Qt and an Anki installation."""

import unittest

from ankiforge_ai.ui.workbench_drafts import WorkbenchDrafts, candidate_key, input_key


class WorkbenchDraftTests(unittest.TestCase):
    def setUp(self):
        self.empty = input_key("", "", 1, None, False, None, "exam")
        self.inputs = input_key("private text", "goal", 1, None, False, None, "exam")
        self.state = WorkbenchDrafts(self.empty)
        self.card = candidate_key("front", "back", "source", "keep", {})

    def test_save_is_not_effective_until_acknowledged_and_covers_only_its_input(self):
        self.assertFalse(self.state.unsaved(self.empty, {}))
        self.assertTrue(self.state.unsaved(self.inputs, {}))
        cards = {"a": self.card}
        accepted = self.state.on_saved(self.inputs, cards)
        self.assertTrue(self.state.unsaved(self.inputs, cards))
        cards["a"] = candidate_key("front", "edited", "source", "keep", {})
        accepted()
        self.assertTrue(self.state.unsaved(self.inputs, cards))
        self.assertFalse(self.state.unsaved(self.inputs, {"a": self.card}))
        for i, replacement in enumerate(("changed", "other", 3, 34, True, 5, "core")):
            values = ["private text", "goal", 1, None, False, None, "exam"]
            values[i] = replacement
            self.assertTrue(self.state.unsaved(input_key(*values), {"a": self.card}))
        self.assertNotIn("private text", repr(vars(self.state)))

    def test_other_batches_skipped_and_manual_edits_are_independent(self):
        visible = {"a": self.card, "b": self.card, "manual": self.card}
        for key in ("a", "b", "manual"):
            self.assertTrue(self.state.unsaved(self.inputs, visible))
            self.state.on_saved(self.inputs, {key: self.card})()
        self.assertFalse(self.state.unsaved(self.inputs, visible))
        for key, new in (
            ("a", candidate_key("front", "back", "source", "skip_for_now", {})),
            ("b", candidate_key("front", "back", "source", "keep", {"image": "changed"})),
            ("manual", candidate_key("front", "back", "source", "keep", {"caption": "new"})),
        ):
            self.assertTrue(self.state.unsaved(self.inputs, {**visible, key: new}))

    def test_changed_goal_not_submitted_with_older_generation_is_still_unsaved(self):
        shown = {"a": self.card}
        self.state.on_saved(None, shown)()
        self.assertTrue(self.state.unsaved(self.inputs, shown))
