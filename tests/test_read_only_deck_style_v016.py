import unittest
import threading

from ankiforge_ai.intelligence.deck_style import (
    DeckStyleProfile,
    build_deck_style_query,
)
from ankiforge_ai.ui.read_only_deck_style import (
    DeckStyleSamplingState,
    ReadOnlyDeckStyleSampler,
)


class FakeNote:
    def __init__(self, fields, *, tags=(), note_type_name="Basic"):
        self._fields = dict(fields)
        self.tags = list(tags)
        self._note_type_name = note_type_name

    def keys(self):
        return tuple(self._fields)

    def __getitem__(self, name):
        return self._fields[name]

    def note_type(self):
        return {"name": self._note_type_name}


class RecordingCollection:
    def __init__(self, note_ids, notes=None, *, find_error=None, read_error=None):
        self.selected_deck_note_ids = tuple(note_ids)
        self._notes = {} if notes is None else dict(notes)
        self._find_error = find_error
        self._read_error = read_error
        self.searches = []
        self.note_ids_read = []
        self.mutations = []

    def find_notes(self, query):
        self.searches.append(query)
        if self._find_error is not None:
            raise self._find_error
        return list(self.selected_deck_note_ids)

    def get_note(self, note_id):
        self.note_ids_read.append(note_id)
        if self._read_error is not None:
            raise self._read_error
        return self._notes[note_id]

    def _mutation(self, name):
        self.mutations.append(name)
        raise AssertionError(f"mutation forbidden: {name}")

    def add_note(self, *args, **kwargs):
        self._mutation("add_note")

    def update_note(self, *args, **kwargs):
        self._mutation("update_note")

    def remove_notes(self, *args, **kwargs):
        self._mutation("remove_notes")

    def save(self, *args, **kwargs):
        self._mutation("save")

    def sync(self, *args, **kwargs):
        self._mutation("sync")


def enabled_query(deck_id=123):
    return build_deck_style_query(
        enabled=True,
        selected_deck_id=deck_id,
        selected_deck_label="Biology",
        max_notes=20,
        enable_real_sampling=True,
    )


class ReadOnlyDeckStyleSamplerTests(unittest.TestCase):
    def test_reads_one_exact_selected_deck_query_and_at_most_twenty_notes(self):
        ids = tuple(range(40, 10, -1)) + (20, 19)
        notes = {
            note_id: FakeNote(
                {"Front": f"Question {note_id}?", "Back": f"Answer {note_id}"},
                tags=("biology",),
            )
            for note_id in set(ids)
        }
        collection = RecordingCollection(ids, notes)

        result = ReadOnlyDeckStyleSampler(collection).sample(enabled_query())

        self.assertTrue(result.success)
        self.assertEqual(tuple(collection.searches), ("did:123",))
        self.assertEqual(tuple(collection.note_ids_read), tuple(range(11, 31)))
        self.assertEqual(len(collection.note_ids_read), 20)
        self.assertTrue(
            all(
                note_id in collection.selected_deck_note_ids
                for note_id in collection.note_ids_read
            )
        )
        self.assertEqual(tuple(collection.mutations), ())
        self.assertEqual(result.profile.sampled_note_count, 20)

    def test_disabled_query_never_touches_collection(self):
        collection = RecordingCollection((), {})

        result = ReadOnlyDeckStyleSampler(collection).sample(
            build_deck_style_query()
        )

        self.assertIs(result.state, DeckStyleSamplingState.OFF)
        self.assertEqual(result.profile, DeckStyleProfile())
        self.assertEqual(collection.searches, [])
        self.assertEqual(collection.note_ids_read, [])

    def test_missing_deck_and_zero_usable_notes_are_failure_soft(self):
        missing = RecordingCollection((), {})
        missing_result = ReadOnlyDeckStyleSampler(missing).sample(enabled_query())
        self.assertIs(missing_result.state, DeckStyleSamplingState.UNAVAILABLE)
        self.assertEqual(missing_result.profile, DeckStyleProfile())
        self.assertEqual(missing.searches, ["did:123"])

        unusable = RecordingCollection(
            (1, 2),
            {
                1: FakeNote({"Front": "only one field"}),
                2: FakeNote({"Front": "", "Back": ""}),
            },
        )
        unusable_result = ReadOnlyDeckStyleSampler(unusable).sample(enabled_query())
        self.assertIs(unusable_result.state, DeckStyleSamplingState.UNAVAILABLE)
        self.assertEqual(unusable_result.profile, DeckStyleProfile())
        self.assertEqual(unusable.searches, ["did:123"])
        self.assertEqual(unusable.note_ids_read, [1, 2])
        self.assertEqual(unusable.mutations, [])

    def test_query_or_note_failure_returns_constant_safe_error(self):
        private = "PRIVATE OLD FRONT / PRIVATE OLD BACK"
        for collection in (
            RecordingCollection((), {}, find_error=RuntimeError(private)),
            RecordingCollection((1,), {1: FakeNote({"Front": private, "Back": private})}, read_error=RuntimeError(private)),
        ):
            with self.subTest(read_error=collection._read_error is not None):
                result = ReadOnlyDeckStyleSampler(collection).sample(enabled_query())
                rendered = repr(result)
                self.assertIs(result.state, DeckStyleSamplingState.ERROR)
                self.assertEqual(result.profile, DeckStyleProfile())
                self.assertEqual(result.message_code, "deck_style_sample_failed")
                self.assertNotIn(private, rendered)
                self.assertEqual(collection.searches, ["did:123"])
                self.assertEqual(collection.mutations, [])

    def test_hostile_ids_are_filtered_sorted_deduplicated_and_capped_before_reads(self):
        ids = tuple(range(100, 0, -1)) + (1, 2, True, -1, "3", None)
        notes = {
            note_id: FakeNote({"Front": "Q?", "Back": "A"})
            for note_id in range(1, 101)
        }
        collection = RecordingCollection(ids, notes)

        result = ReadOnlyDeckStyleSampler(collection).sample(enabled_query())

        self.assertTrue(result.success)
        self.assertEqual(collection.searches, ["did:123"])
        self.assertEqual(collection.note_ids_read, list(range(1, 21)))
        self.assertEqual(collection.mutations, [])

    def test_ordinary_worker_thread_cannot_touch_the_collection(self):
        collection = RecordingCollection(
            (1,),
            {1: FakeNote({"Front": "Q?", "Back": "A"})},
        )
        results = []
        worker = threading.Thread(
            target=lambda: results.append(
                ReadOnlyDeckStyleSampler(collection).sample(enabled_query())
            )
        )

        worker.start()
        worker.join()

        self.assertIs(results[0].state, DeckStyleSamplingState.ERROR)
        self.assertEqual(
            results[0].message_code,
            "deck_style_collection_context_required",
        )
        self.assertEqual(collection.searches, [])
        self.assertEqual(collection.note_ids_read, [])


if __name__ == "__main__":
    unittest.main()
