"""Exact evidence in the active 01/02 sources and the opt-in portable fields."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from ankiforge_ai.agent import collection, templates
from scripts.trial import sample_lesson as fixed
from scripts.trial import course_questions as night
from scripts.checks import check_exercise_math as audit
from tests.cards.test_pocket_guide import Models


class FixedCards(TestCase):
    @classmethod
    def setUpClass(cls):
        col = SimpleNamespace(models=Models())
        cls.plan = templates.analyze(templates.create_basic(col, study=True, study_version=8))

    def fields(self, key):
        return collection.fields(dict(fixed.CARDS[key], schema=4), plan=self.plan)[:2]

    def test_fixed_pairs_visible_without_expanding_proof(self):
        for key in ("S1", "S2", "S3", "D1", "D2", "D3"):
            with self.subTest(key=key):
                front, back = self.fields(key)
                first = "g" if key == "S3" else "x"
                self.assertIn(f"列出乘积不为零的下标对（{first} 在前）", front)
                self.assertNotIn(r"\to", front)
                self.assertNotIn(r"\[", front)
                evidence, folded = back.split('<details class="af-follow">')
                proof = fixed.CARDS[key]["back"].splitlines()[1]
                self.assertEqual(evidence.count('class="af-pair"'), proof.count(r"\to"))
                self.assertIn(proof[proof.index(r"\["):], evidence)
                self.assertIn(r"\times", folded)

    def test_probability_before_variance_and_no_repeated_solution(self):
        front, back = self.fields("F2")
        visible = back.partition("<details")[0]
        self.assertEqual(back.count("10/3"), 1)
        self.assertNotIn("10/3", front)
        terms = ["P(X=0,Y=0)=1/3", "P(X=0)P(Y=0)=1/9", r"\mathrm{Var}(2X-Y)",
                 r"-4\mathrm{Cov}(X,Y)", "10/3"]
        offsets = [visible.index(term) for term in terms]
        self.assertEqual(offsets, sorted(offsets))

    def test_spoken_evidence_does_not_infer_a_missing_test(self):
        a, b = (fixed.CARDS[key] for key in ("E1", "E4"))
        self.assertEqual(a["front"].splitlines()[0], b["front"].splitlines()[0])
        self.assertIn("direct comparison", a["back"].splitlines()[0])
        self.assertIn("是否做过", a["back"])
        self.assertIn("0.10 to 0.48", b["front"])
        self.assertIn("above zero", b["back"].splitlines()[0])
        for key in ("E1", "E4"):
            front, back = self.fields(key)
            self.assertNotIn("自查", front)
            self.assertIn(fixed.CARDS[key]["back"].splitlines()[0], back.partition("<details")[0])

    def test_only_exact_new_drafts_use_fixed_variations(self):
        original = {f: fixed.CARDS["S1"][f] for f in ("front", "back")}
        view = dict(item_id="S1", origin="draft", state="local", task_id=fixed.MAIN, original=original)
        lesson = fixed.Rehearsal({})
        self.assertTrue(lesson.supports(view))
        for change in ("我的改写", "先列出所有非零下标对（x 在前），写出各项乘积和总和。"):
            changed = dict(original, front=original["front"].rsplit("\n", 1)[0] + "\n" + change)
            self.assertFalse(lesson.supports(dict(view, original=changed)))


class ReasoningEvidence(TestCase):
    def test_exact_holdout_and_named_counterexamples(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            audit.run(out)
            results = json.loads((out / "audit.json").read_text(encoding="utf8"))["candidate"]
            rows = (out / "holdout.jsonl").read_bytes()
        self.assertEqual(sha256(rows).hexdigest(), audit.ROWS_SHA)
        self.assertEqual(len(rows.splitlines()), 640)
        self.assertEqual(results["holdout"]["unique"], dict(
            instants=640, same_total=78, same_multiset=32, same_product_order=22,
            with_zero_index=298, with_00=32, zero_total=37, single_product_equals_total=0))
        self.assertEqual(results["holdout"]["terms_per_instant"], {"2": 471, "3": 169})
        self.assertEqual(results["holdout"]["same_terms_count_neighbors"], 163)
        self.assertEqual((results["holdout_faces_checked"], results["transfer_checked"]), (1920, 960))
        first, second, tie = results["examples"]
        self.assertEqual((first["t"], first["terms"], first["total"]), (1, [[0, 1, -2], [1, 0, -6]], -8))
        self.assertEqual((second["t"], second["terms"], second["total"]), (0, [[-2, 2, 2], [0, 0, -8]], -6))
        self.assertEqual((tie["t"], tie["terms"], tie["total"]), (1, [[-1, 2, 4], [3, -2, -16]], -12))
        self.assertEqual([r[-1] for r in tie["collisions"]["reverse"]], [2, 6, -8, -12])
        self.assertEqual(results["fixed"]["probability"]["F2"], dict(
            covariance="0", independent=False, joint="1/3", marginal_product="1/9",
            variance="10/3", independent_guess_variance="10/3"))

    def test_reject_wrong_pairs_even_with_identical_products_and_total(self):
        card = night.sample("night_pair_4083ad86b97cf82a", variant=0)
        for target, bad in [(r"(0, 1)\to -2", r"(1, 0)\to -2"),
                            (r"x[1]\,h[0]", r"x[0]\,h[1]"),
                            (r"-2-6=-8", r"-6-2=-8")]:
            with self.subTest(target=target):
                self.assertIn(target, card["back"])
                changed = dict(card, back=card["back"].replace(target, bad))
                self.assertRaises(AssertionError, audit.check_card, changed)
        self.assertEqual(audit.enumerate_terms(0, {0: -2, 1: 3}, {0: 4, -1: 0}), [[0, 0, -8]])

    def test_unrecognized_exercise_and_changed_fixture_refused(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            fake = folder / "sample_lesson.py"
            fake.write_text('raise AssertionError("unexpected source executed")', encoding="utf8")
            for old in (True, False):
                self.assertRaises(ValueError, audit.load, folder, fake.name, old=old)
            self.assertRaises(AssertionError, audit.run, folder / "audit", fixture=fake)
            self.assertFalse((folder / "audit").exists())
