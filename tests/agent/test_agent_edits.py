"""Unpublished edits never leave the profile, even while a peer revises a task."""
from pathlib import Path
import tempfile
import unittest

from ankiforge_ai.agent.edits import checkpoint, local_delta, patches, rebase
from ankiforge_ai.agent.service import Service, Problem
from tests.agent.test_agent_service import Target, submission


class EditorTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.db = Path(root.name) / "test.sqlite3"
        self.target = Target()
        self.svc = Service(self.db, self.target, "live")
        req = submission()
        self.start = self.svc.request(req)
        self.patch = dict(op="revise", id=req["id"], version=1, session="live")

    def buffer(self, **changes):
        data = local_delta(self.start, [dict(self.start["items"][0], **changes)])
        checkpoint(self.db, self.start["id"], self.target.identity, data)
        return data

    def test_compatible_unsaved_and_published_fields_across_restart(self):
        pending = self.buffer(back="用户的私有改动")
        other = self.svc.request(dict(self.patch, changes=[dict(id="one", front="缓存要怎样恢复？")]))
        self.assertNotIn("私有改动", str(Service.public(dict(other, _local_edits=pending))))
        restarted = Service(self.db, self.target, "reconnected")
        items, conflicts = rebase(other, restarted.local_edits(other))
        self.assertEqual(conflicts, [])
        self.assertEqual(items[0]["front"], "缓存要怎样恢复？")
        self.assertEqual(items[0]["back"], "用户的私有改动")
        final = restarted.request(dict(self.patch, version=2, session="reconnected", changes=patches(other, items)))
        self.assertIn("私有改动", final["items"][0]["answer_html"])
        with self.assertRaises(Problem):
            restarted.commit(other)
        created, _ = restarted.commit(final)
        self.assertEqual(created["version"], 3)
        self.assertEqual(created["items"][0]["front"], "缓存要怎样恢复？")
        self.assertEqual(restarted.local_edits(created), {})

    def test_same_field_keeps_both_sides_until_choice_and_remembers_other_edits(self):
        pending = self.buffer(back="我的说法", extra="我的解释")
        incoming = self.svc.request(dict(self.patch, changes=[dict(id="one", back="外部说法")]))
        items, conflicts = rebase(incoming, pending)
        self.assertEqual(items[0]["extra"], "我的解释")
        self.assertEqual(items[0]["back"], "外部说法")
        self.assertEqual(conflicts[0]["value"], "我的说法")
        saved = local_delta(incoming, items, conflicts)
        self.assertEqual(rebase(incoming, saved), (items, conflicts))
        self.assertEqual(patches(incoming, items), [dict(id="one", extra="我的解释")])
        self.svc.cancel(incoming)
        checkpoint(self.db, incoming["id"], self.target.identity, saved)
        self.assertEqual(self.svc.local_edits(incoming), {})

    def test_source_choice_keeps_selected_binding_with_identical_quote(self):
        from ankiforge_ai.agent.edits import choose_local
        req = submission()
        req.update(id="conflicting_source", source="abc\nabc")
        req["items"][0].update(quote="abc", locator="材料")
        first = self.svc.request(req)
        base = first["items"][0]
        ref = dict(base["evidence"][0], url="https://example.org/first")
        data = local_delta(first, [dict(base, evidence=[ref])])
        update = dict(self.patch, id=req["id"], changes=[dict(id="one", quote="abc")], source="abc\nxyz")
        second = self.svc.request(update)
        self.assertNotEqual(ref["version"], second["items"][0]["evidence"][0]["version"])
        rows, conflicts = rebase(second, data)
        choose_local(rows[0], conflicts[0])
        revision = dict(self.patch, id=req["id"], version=2, changes=patches(second, rows))
        with self.assertRaises(Problem):
            self.svc.request(revision)
        third = self.svc.request(revision, origin="editor")
        self.assertEqual(third["items"][0]["evidence"], [ref])

    def test_short_patch_preserves_uncertainty_and_link(self):
        req = submission()
        req.update(id="short_patch", source="abc\nabc")
        req["items"] = [dict(front="例题", back="回答", id="one", evidence=[dict(
            quote="abc", kind="uncertain", locator="材料", url="https://example.org/first")])]
        original = self.svc.request(req)["items"][0]["evidence"][0]
        for patch in (dict(quote="xyz", offset=4), dict(offset=4)):
            revision = dict(self.patch, id=req["id"], changes=[dict(id="one", **patch)], source="abc\nxyz")
            # For offset-only edits send the original source again.
            if "quote" not in patch:
                revision.update(version=2, source="xyz\nxyz", changes=[dict(id="one", offset=0)])
            saved = self.svc.request(revision)["items"][0]["evidence"][0]
            self.assertEqual(saved["kind"], "uncertain")
            self.assertEqual(saved["url"], original["url"])
            self.assertEqual(saved["offset"], revision["changes"][0]["offset"])

    def test_equal_concurrent_change_needs_no_decision(self):
        pending = self.buffer(selected=False)
        incoming = self.svc.request(dict(self.patch, changes=[dict(id="one", selected=False)]))
        items, conflicts = rebase(incoming, pending)
        self.assertEqual(conflicts, [])
        self.assertEqual(patches(incoming, items), [])
