import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class V016ResearchContractTests(unittest.TestCase):
    def test_matrix_projects_sources_and_decisions_are_explicit(self):
        path = ROOT / "docs" / "research" / "github_ai_flashcard_lessons.md"
        text = path.read_text(encoding="utf-8")
        normalized = text.casefold()
        self.assertIn(
            "| project | active | main workflow | proven strength | user pain | borrow | do not copy |",
            normalized,
        )
        for project in (
            "raine/anki-llm",
            "a-sinkevich/book2anki",
            "2anki/2anki.net",
            "cortex",
            "ankisstant",
            "promtengineer/anki_flashcard_generator",
            "docling",
            "markitdown",
            "chonkie",
        ):
            self.assertIn(project, normalized)
        for heading in (
            "common successful patterns",
            "common failure patterns",
            "ankiforge decisions",
        ):
            self.assertIn(heading, normalized)
        for decision in ("adopt", "adapt", "reject", "defer"):
            self.assertIn(f"**{decision}**", normalized)
        self.assertGreaterEqual(normalized.count("https://github.com/"), 12)


if __name__ == "__main__":
    unittest.main()
