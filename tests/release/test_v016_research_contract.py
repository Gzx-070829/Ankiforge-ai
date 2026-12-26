import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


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

    def test_each_matrix_project_has_dated_activity_and_pain_evidence(self):
        text = (
            ROOT / "docs" / "research" / "github_ai_flashcard_lessons.md"
        ).read_text(encoding="utf-8").casefold()
        evidence = {
            "raine/anki-llm": ("activity evidence:", "pain evidence:"),
            "a-sinkevich/book2anki": ("activity evidence:", "pain evidence:"),
            "2anki/2anki.net": ("activity evidence:", "pain evidence:"),
            "pndaman/cortex": ("activity evidence:", "pain evidence:"),
            "fleggabdog69/ankisstant": ("activity evidence:", "pain evidence:"),
            "promtengineer/anki_flashcard_generator": (
                "activity evidence:",
                "pain evidence:",
            ),
            "docling-project/docling": ("activity evidence:", "pain evidence:"),
            "microsoft/markitdown": ("activity evidence:", "pain evidence:"),
            "feyninc/chonkie": ("activity evidence:", "pain evidence:"),
        }
        for project, markers in evidence.items():
            start = text.index(project)
            row = text[start : text.index("\n", start)]
            for marker in markers:
                self.assertIn(marker, row, f"{project} missing {marker}")
            self.assertIn("https://github.com/", row, f"{project} missing source link")
            self.assertRegex(row, r"20\d{2}-\d{2}-\d{2}", f"{project} missing dated evidence")


if __name__ == "__main__":
    unittest.main()
