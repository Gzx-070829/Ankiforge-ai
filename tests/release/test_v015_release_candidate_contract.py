from pathlib import Path
import unittest


VERSION = "0.15.0"


class V015ReleaseCandidateContractTests(unittest.TestCase):
    def test_historical_candidate_documents_preserve_the_v015_claim(self):
        for path in (
            "docs/release_notes_v0_15.md",
            "docs/ankiweb_description_v0_15.md",
        ):
            with self.subTest(path=path):
                self.assertIn(VERSION, self.read(path))

    def test_release_notes_describe_the_completed_train_without_overclaiming(self):
        notes = self.read("docs/release_notes_v0_15.md").casefold()
        draft = self.read("docs/ankiweb_description_v0_15.md").casefold()

        for required in (
            "workbench application core",
            "ready / review / blocked",
            "source evidence",
            "near-duplicate",
            "non-sensitive preferences",
            "warm charcoal",
            "soft orange",
            "manual review",
            "final confirmation",
        ):
            self.assertIn(required, notes)
        for required in (
            "not a shared deck",
            "1227582295",
            "api key",
            "session-only",
            "pdf",
            "fallback",
            "human review",
        ):
            self.assertIn(required, draft)
        for forbidden in (
            "semantic deduplication",
            "factually correct",
            "automatic write",
            "full undo",
            "built-in ocr",
        ):
            self.assertNotIn(forbidden, notes + draft)

    @staticmethod
    def root():
        return Path(__file__).parents[2]

    def read(self, path):
        return (self.root() / path).read_text(encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
