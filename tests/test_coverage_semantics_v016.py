import unittest

from ankiforge_ai.intelligence import CoverageStatus, assess_generation_coverage


POINT_ONE = "point-0000000000000001"
POINT_TWO = "point-0000000000000002"
POINT_THREE = "point-0000000000000003"
POINTS = (
    {"point_id": POINT_ONE, "priority": "essential", "section_id": "alpha", "desired_card_count": 1},
    {"point_id": POINT_TWO, "priority": "essential", "section_id": "beta", "desired_card_count": 2},
    {"point_id": POINT_THREE, "priority": "important", "section_id": "beta", "desired_card_count": 1},
)
CARDS = (
    {"candidate_id": "card-one", "point_id": POINT_ONE, "section_id": "alpha"},
    {"candidate_id": "card-two", "point_id": POINT_TWO, "section_id": "beta"},
)


class CoverageSemanticsV016Tests(unittest.TestCase):
    def test_zero_quota_point_remains_planned_without_missing_or_supplement(self):
        point = {
            "point_id": POINT_ONE,
            "priority": "essential",
            "section_id": "alpha",
            "desired_card_count": 0,
        }

        report = assess_generation_coverage(
            (point,),
            (),
            section_ids=("alpha",),
            max_cards=8,
        )

        self.assertIs(report.point(POINT_ONE).status, CoverageStatus.PLANNED)
        self.assertEqual(report.missing_high_priority_point_ids, ())
        self.assertFalse(report.supplement_recommended)
        summary = next(
            item
            for item in report.priority_summaries
            if item.priority.value == "essential"
        )
        self.assertEqual(summary.planned, 1)
        self.assertEqual(summary.missing, 0)

    def test_generation_and_review_keep_discard_transitions_are_distinct(self):
        generated = assess_generation_coverage(POINTS, CARDS, section_ids=("alpha", "beta"), max_cards=8)
        self.assertIs(generated.point(POINT_ONE).status, CoverageStatus.GENERATED)
        reviewed = assess_generation_coverage(
            POINTS, CARDS, section_ids=("alpha", "beta"), max_cards=8,
            review_decisions={"card-one": "discard", "card-two": "keep"},
        )
        self.assertIs(reviewed.point(POINT_ONE).status, CoverageStatus.DISCARDED)
        self.assertNotIn(POINT_ONE, reviewed.covered_point_ids)
        self.assertIs(reviewed.point(POINT_TWO).status, CoverageStatus.PARTIALLY_COVERED)

    def test_missing_and_blocked_are_truthful_final_states(self):
        missing = assess_generation_coverage(POINTS, (), section_ids=("alpha", "beta"), max_cards=8)
        self.assertIs(missing.point(POINT_ONE).status, CoverageStatus.MISSING)
        blocked = assess_generation_coverage(
            POINTS, CARDS, section_ids=("alpha", "beta"), max_cards=8,
            blocked_candidate_ids=("card-one",),
        )
        self.assertIs(blocked.point(POINT_ONE).status, CoverageStatus.BLOCKED)

    def test_priority_summary_counts_all_stages(self):
        report = assess_generation_coverage(
            POINTS, CARDS, section_ids=("alpha", "beta"), max_cards=8,
            review_decisions={"card-one": "discard", "card-two": "keep"},
        )
        summary = next(item for item in report.priority_summaries if item.priority.value == "essential")
        self.assertEqual((summary.planned, summary.generated, summary.reviewed_kept, summary.reviewed_discarded, summary.missing), (2, 2, 1, 1, 0))
