"""Audit the actual 01 and 02 exercise files using integer and rational arithmetic."""
from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from random import Random
import re
from types import ModuleType


HERE = Path(__file__).resolve().parents[1] / "trial"
FIXTURE = HERE.parents[1] / "tests" / "fixtures" / "course_seeds.txt"
SEEDS_SHA = "f3cc2a9ea7e4db61942a1e43efa06de302c87b69a2a10bf50a313a05de1f0750"
# Original 0.25.4 review archive, 题目/输出/holdout.jsonl. Includes each shortcut's full rows.
ROWS_SHA = "d6f4d3cb4c064e3259422fedbd35838ef2bfc1ff9be4090255687695687e909e"
BASELINE = {
    "sample_lesson.py": "fcca20333072f8f930def447dec425ac776abc3500d03fe99fb19495ddf1db91",
    "course_questions.py": "e8f1985170f7382b28105067c146cb4e75f20ca5df05b3b580c299ab1a5a0a5a",
}
SAMPLES = re.compile(r"([xghz])\[(-?\d+)\]=(-?\d+)")
PAIR = re.compile(r"\\\(\((-?\d+), (-?\d+)\)\\to (-?\d+)\\\)")
FACTOR = re.compile(r"\(?(-?\d+)\)?\\times\s*\(?(-?\d+)\)?=(-?\d+)")


def normalized(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def load(folder, file, *, old):
    """Execute only the pinned old exercise or the current trusted source, never bytecode."""
    if file not in BASELINE:
        raise ValueError("Unknown exercise")
    source = {"sample_lesson.py": "lesson_025.py", "course_questions.py": "overnight_0252.py"}[file] if old else file
    if old and not (folder / source).is_file():
        raise ValueError("Original 0.25.4 source unavailable")
    raw = normalized(folder / source)
    expected = BASELINE[file] if old else sha256(normalized(HERE / file)).hexdigest()
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"Unrecognized source for {file}")
    module = ModuleType(file[:-3])
    module.__file__ = str(folder / file)
    exec(compile(raw, file, "exec"), module.__dict__)
    return module, expected


def enumerate_terms(t, x, h):
    """Use the full Cartesian product, independent of the lesson's t-i lookup."""
    return [[i, j, a*b] for (i, a), (j, b) in product(sorted(x.items()), sorted(h.items()))
            if i+j == t and a*b != 0]


def wrong_rules(t, x, h):
    left, right = sorted(x), sorted(h)
    assert len(left) == len(right)
    for label, indices in (("sorted", right), ("reverse", right[::-1]),
                           ("minus_t", [i-t for i in left]), ("plus_t", [i+t for i in left])):
        yield label, [[i, j, x[i]*h[j]] for i, j in zip(left, indices) if j in h]


def check_card(card, *, old=False, miss=False):
    """Recover time, samples, evidence and operation order from the two authored faces."""
    front, back = card["front"], card["back"]
    assert not any(token in front for token in (r"\to", r"\[", "零贡献示例", "自查"))
    when, *rest = front.splitlines()
    t = int(re.search(r"(?:(?:\)|y)\[|n=)(-?\d+)", when)[1])
    samples = SAMPLES.findall(front)
    names = ("g", "z") if samples[0][0] == "g" else ("x", "h")
    x, h = [{int(i): int(v) for s, i, v in samples if s == name} for name in names]
    assert x and h and len(x) + len(h) == len(samples)
    if not old:
        assert f"列出乘积不为零的下标对（{names[0]} 在前）" in rest[-1]
        assert "各项乘积" in rest[-1] and ("总和" in rest[-1] or "求和" in rest[-1])
    expected = enumerate_terms(t, x, h)
    assert expected
    result, proof, *steps = back.replace("−", "-").splitlines()
    total = sum(v for _, _, v in expected)
    assert result in (str(total), rf"\((x\ast h)[{t}]={total}\)。")
    terms, separator, tail = proof.partition(r"\[")
    assert separator and not PAIR.sub("", terms).strip()
    assert [list(map(int, row)) for row in PAIR.findall(terms)] == expected
    addition = "".join(f"{v:+d}" for _, _, v in expected).lstrip("+")
    calculation, separator, example = tail.partition(r"\]")
    assert separator and calculation == f"{addition}={total}"
    assert [tuple(map(int, values)) for values in FACTOR.findall(" ".join(steps))] == [
        (x[i], h[j], value) for i, j, value in expected]
    if when.startswith(("求离散线性卷积", "离散线性时不变系统")):
        assert [tuple(map(int, pair)) for pair in re.findall(r"x\[(-?\d+)\]\\,h\[(-?\d+)\]", " ".join(steps))] == [
            (i, j) for i, j, _ in expected]
    if miss:
        assert "没有贡献" in front
        zero = re.fullmatch(r"零贡献示例　\\\(x\[(-?\d+)\]\\\) 对应 \\\(h\[(-?\d+)\]=0\\\)。", example)
        assert zero
        i, j = map(int, zero.groups())
        assert i+j == t and x[i] != 0 and h.get(j, 0) == 0
    else:
        assert not example
    return t, x, h, expected, total


def case(night, seed, t, *, old=False):
    n, x, h = night.data(seed)
    assert t in (n, n+1)
    truth = enumerate_terms(t, x, h)
    assert [[i, j, v] for (i, j), v in night.terms(t, x, h).items()] == truth
    total = sum(v for _, _, v in truth)
    for style in ("base", "miss", "pair"):
        card = night.sample(f"night_{style}_{seed}", variant=None if t == n else 0)
        assert check_card(card, old=old, miss=style == "miss") == (t, x, h, truth, total)
    collisions = {rule: rows for rule, rows in wrong_rules(t, x, h) if sum(v for _, _, v in rows) == total}
    return dict(seed=seed, n=n, t=t, x=sorted(x.items()), h=sorted(h.items()),
                terms=truth, total=total, collisions=collisions)


def compare(rows):
    """Count each instant once, even when several wrong rules coincide."""
    groups = ("same_total", "same_multiset", "same_product_order")
    counts = Counter()
    by_rule = {rule: Counter(dict.fromkeys(groups, 0)) for rule in ("sorted", "reverse", "minus_t", "plus_t")}
    sizes = Counter()
    for row in rows:
        expected = row["terms"]
        sizes[len(expected)] += 1
        counts["instants"] += 1
        counts["with_zero_index"] += any(0 in pair[:2] for pair in expected)
        counts["with_00"] += any(pair[:2] == [0, 0] for pair in expected)
        products = [v for _, _, v in expected]
        counts["zero_total"] += row["total"] == 0
        counts["single_product_equals_total"] += row["total"] in products
        matches = set()
        for rule, attempt in row["collisions"].items():
            if attempt == expected:
                continue
            values = [v for _, _, v in attempt]
            hits = ["same_total"]
            if sorted(values) == sorted(products):
                hits.append("same_multiset")
            if values == products:
                hits.append("same_product_order")
            matches.update(hits)
            by_rule[rule].update(hits)
        counts.update(matches)
    return dict(unique=counts, by_rule=by_rule, terms_per_instant=sizes)


def fixed_checks(fixed, *, old):
    cards = fixed.CARDS
    assert len(cards) == 24 and set(cards) == set(fixed.OPTIONS).union(*fixed.OPTIONS.values())
    answers = {}
    for key in ("S1", "S2", "S3", "D1", "D2", "D3"):
        t, x, h, terms, total = check_card(cards[key], old=old)
        assert len(x) == len(h)
        written_order = sum(a*b for a, b in zip(x.values(), h.values()))
        answers[key] = dict(t=t, terms=terms, total=total, written_order=written_order)
    assert answers["S1"]["total"] == answers["S1"]["written_order"] == answers["S2"]["written_order"] == 21
    assert answers["S2"]["total"] == 5
    assert "320 ms" in cards["R2"]["front"] and cards["R2"]["back"].startswith("−6 μV")
    probabilities = {}
    for key in ("F2", "F3"):
        prompt, reply = cards[key]["front"], cards[key]["back"]
        domain = [int(v) for v in re.findall(r"-?\d+", prompt.split("上等可能")[0].replace("−", "-"))]
        assert domain == ([-1, 0, 1] if key == "F2" else [-1, 1])
        pairs = [(x, x*r) for x, r in product(domain, (-1, 1))]
        size = len(pairs)
        px, py = Counter(x for x, _ in pairs), Counter(y for _, y in pairs)
        assert px == py and sum(x for x, _ in pairs) == sum(y for _, y in pairs) == 0
        independent = all(pairs.count((x, y))*size == px[x]*py[y] for x, y in product(px, py))
        covariance = Fraction(sum(x*y for x, y in pairs), size)
        variance = Fraction(sum((2*x-y)**2 for x, y in pairs), size)
        without_cross_term = Fraction(sum(4*x*x + y*y for x, y in pairs), size)
        assert variance == without_cross_term - 4*covariance and not covariance
        assert independent == (key == "F3") and str(variance) in reply
        assert r"-4\mathrm{Cov}(X,Y)" in reply and "展开式" in prompt
        probabilities[key] = dict(independent=independent, covariance=str(covariance), variance=str(variance))
        if key == "F2":
            joint = Fraction(pairs.count((0, 0)), size)
            marginals = Fraction(px[0]*py[0], size**2)
            assert joint != marginals and variance == without_cross_term
            assert reply.startswith("同分布，不独立。")
            first = reply.index(f"P(X=0,Y=0)={joint}")
            second = reply.index(f"P(X=0)P(Y=0)={marginals}")
            assert first < second
            if not old:
                assert second < reply.index(r"-4\mathrm{Cov}(X,Y)") < reply.index(str(variance))
                assert reply.count(str(variance)) == 1
            probabilities[key].update(joint=str(joint), marginal_product=str(marginals),
                                      independent_guess_variance=str(without_cross_term))

    e1, e4 = (cards[key] for key in ("E1", "E4"))
    assert e1["front"].splitlines()[0] == e4["front"].splitlines()[0]
    assert "0.52 in cohort A" in e1["front"] and "0.46 in cohort B" in e1["front"]
    assert "95% CI" not in e1["front"] and "direct comparison" in e1["back"].splitlines()[0]
    assert "是否做过" in e1["back"] and "p 值" in e1["back"]
    assert "A minus B" in e4["front"] and "95% CI of 0.10 to 0.48" in e4["front"]
    assert "0.29" in e4["front"] and "0.29" in e4["back"].splitlines()[0]
    assert "above zero" in e4["back"].splitlines()[0]
    return dict(convolution=answers, probability=probabilities, english={
        key: dict(material=cards[key]["front"].splitlines()[1], spoken=cards[key]["back"].splitlines()[0])
        for key in ("E1", "E4")})


def audit(folder, seeds, *, old=False):
    fixed, source = load(folder, "sample_lesson.py", old=old)
    night, generator = load(folder, "course_questions.py", old=old)
    rows = []
    for seed in seeds:
        n, _, _ = night.data(seed)
        rows.extend(case(night, seed, t, old=old) for t in (n, n+1))
        # Transfer prompts have other inputs. Keep them out of the 640-instant denominator.
        for style in ("base", "miss", "pair"):
            card = night.sample(f"night_{style}_{seed}", variant=1)
            *_, total = check_card(card, old=old, miss=style == "miss")
            assert total != rows[-2]["total"]
    data = "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows).encode("ascii")
    assert sha256(data).hexdigest() == ROWS_SHA
    distribution = compare(rows)
    assert len(rows) == 2 * len(seeds)
    distribution["same_terms_count_neighbors"] = sum(
        len(a["terms"]) == len(b["terms"]) for a, b in zip(rows[::2], rows[1::2]))
    assert distribution["unique"]["same_total"] == 78 and distribution["unique"]["same_multiset"] == 32
    examples = [case(night, seed, t, old=old) for seed, t in (
        ("4083ad86b97cf82a", 1), ("bad274d99f0af098", 0), ("a7e9c623a704c9ee", 1))]
    return dict(sha256={"sample_lesson.py": source, "course_questions.py": generator},
                fixed=fixed_checks(fixed, old=old), holdout=distribution, examples=examples,
                transfer_checked=3*len(seeds), holdout_faces_checked=3*len(rows)), data


def run(out, folder=HERE, baseline=None, fixture=FIXTURE):
    if not __debug__:
        raise ValueError("Assertions required. Run without -O.")
    raw = normalized(fixture)
    assert sha256(raw).hexdigest() == SEEDS_SHA
    seeds = raw.decode("ascii").splitlines()
    rng = Random(253)
    assert len(seeds) == len(set(seeds)) == 320
    assert not set(seeds).intersection(f"{rng.getrandbits(64):016x}" for _ in range(240))
    candidate, rows = audit(folder, seeds)
    report = dict(seeds_sha256=SEEDS_SHA, rows_sha256=ROWS_SHA, candidate=candidate,
                  human=False, model_calls=0, gui=False)
    if baseline:
        before, old_rows = audit(baseline, seeds, old=True)
        assert old_rows == rows and before["fixed"]["convolution"] == candidate["fixed"]["convolution"]
        report.update(baseline=before, same_arithmetic=True)
    out.mkdir(parents=True, exist_ok=False)
    (out / "holdout.jsonl").write_bytes(rows)
    summary = json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True)
    (out / "audit.json").write_bytes((summary + "\n").encode("utf8"))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="New results directory")
    parser.add_argument("--run", type=Path, default=HERE, help="Candidate folder containing sample_lesson.py")
    parser.add_argument("--baseline-run", type=Path, help="Original 0.25.4 folder containing lesson_025.py")
    parser.add_argument("--fixture", type=Path, default=FIXTURE, help="The pinned 0.25.4 heldout.txt")
    args = parser.parse_args()
    result = run(args.out, args.run, args.baseline_run, args.fixture)
    print(json.dumps(result["candidate"]["holdout"], sort_keys=True))
