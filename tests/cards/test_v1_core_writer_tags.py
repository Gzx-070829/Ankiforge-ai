import unittest

from ankiforge_ai.anki_writer.minimal_write import (
    BeginnerWriteCardCommand,
    BeginnerWriteCommand,
)


class V1CoreWriterTagTests(unittest.TestCase):
    def test_command_rejects_non_normalized_or_sensitive_tags(self):
        for tags in (("Has Space",), ("../private",), ("bearer-token",)):
            with self.subTest(tags=tags):
                with self.assertRaises(ValueError):
                    self.command(tags=tags)

    def test_safe_command_views_contain_counts_not_card_content(self):
        command = self.command()
        rendered = repr(command) + str(command.to_safe_dict())

        self.assertIn("tag_count=4", repr(command))
        self.assertNotIn("private answer", rendered)
        self.assertEqual(command.to_safe_dict()["tag_count"], 4)

    @staticmethod
    def command(tags=("ankiforge", "ankiforge-ai", "mode-concept", "source-paste")):
        return BeginnerWriteCommand(
            snapshot_id="snapshot",
            deck_id=7,
            deck_name="Test",
            note_type_id=11,
            note_type_name="Basic",
            front_field="Front",
            back_field="Back",
            source_field="Extra",
            cards=(
                BeginnerWriteCardCommand(
                    candidate_id="candidate-1",
                    front="specific question",
                    back="private answer",
                    source="Pasted text",
                ),
            ),
            skipped_count=0,
            tags=tags,
        )


if __name__ == "__main__":
    unittest.main()
