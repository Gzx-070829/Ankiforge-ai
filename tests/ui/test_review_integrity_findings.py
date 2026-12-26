"""Independent receipt and draft merge regression checks."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from ankiforge_ai.agent.collection import Target, digest
from ankiforge_ai.agent.edits import checkpoint, choose_local, local_delta, patches, rebase
from ankiforge_ai.agent.service import Service
from tests.agent.test_agent_recovery import _pixel
from tests.agent.test_agent_service import Target as DraftTarget, submission


class ReviewIntegrityTest(unittest.TestCase):
    def test_concurrent_image_removal_and_caption_edit_require_a_choice(self):
        for local_removal in (True, False):
            with self.subTest(local_removal=local_removal), TemporaryDirectory() as directory:
                path = Path(directory) / "review.db"
                target = DraftTarget()
                service = Service(path, target, "live")
                request = submission()
                request["items"][0]["png"] = _pixel(bytes([0, 0, 0]))
                original = service.request(request)
                local = dict(original["items"][0])
                if local_removal:
                    local.pop("png")
                    remote = dict(caption="new caption")
                else:
                    local["caption"] = "new caption"
                    remote = dict(image=None)
                checkpoint(path, original["id"], target.identity, local_delta(original, [local]))
                incoming = service.request(dict(op="revise", version=1, session="live",
                                                id=original["id"], changes=[dict(id="one", **remote)]))
                restored = Service(path, target, "live").local_edits(incoming)
                rows, conflicts = rebase(incoming, restored)
                self.assertTrue(conflicts, (bool(rows[0].get("png")), rows[0]["caption"]))
                self.assertEqual(rebase(incoming, local_delta(incoming, rows, conflicts)), (rows, conflicts))
                self.assertEqual(patches(incoming, rows), [])
                choose_local(rows[0], conflicts[0])
                self.assertEqual(patches(incoming, rows)[0]["caption"], "" if local_removal else "new caption")
                self.assertEqual(rows[0].get("png"), local.get("png"))

    def test_independent_caption_and_mask_edits_on_the_same_image_merge(self):
        original = dict(id="one", png="unchanged", caption="", occlusions=[dict(x=90)])
        v1 = dict(version=1, items=[original])
        buffer = local_delta(v1, [dict(original, caption="new")])
        v2 = dict(version=2, items=[dict(original, occlusions=[dict(x=110)])])
        items, conflicts = rebase(v2, buffer)
        self.assertFalse(conflicts)
        self.assertEqual(items[0]["occlusions"], [dict(x=110)])
        self.assertEqual(patches(v2, items), [dict(id="one", caption="new")])
        v3 = dict(version=3, items=[dict(original, png="new_image")])
        self.assertTrue(rebase(v3, buffer)[1])

    def test_swapped_reverse_card_ids_are_detected_even_with_same_id_set(self):
        cards = [SimpleNamespace(id=20, did=1, ord=0), SimpleNamespace(id=10, did=1, ord=1)]
        note = SimpleNamespace(guid="g", fields=["front", "back"], mid=2,
                               cards=lambda: cards, tags=["marker"])
        target = Target.__new__(Target)
        target.col = SimpleNamespace(db=SimpleNamespace(scalar=lambda *_: 1), get_note=lambda _: note)
        item = dict(note_id=100, marker="marker", card_ids=[10, 20],
                    card_map=[dict(ord=0, card_id=10), dict(ord=1, card_id=20)],
                    receipt=dict(guid="g", fields=digest(note.fields), deck_id=1, model_id=2))
        state = target.observe(item, dict(model_id=2, deck_id=1))
        self.assertIn("cards_changed", state["changes"])
