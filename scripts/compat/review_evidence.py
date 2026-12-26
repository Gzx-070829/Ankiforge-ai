"""Make anonymous two-stage review forms from the original study's synthetic material.

Consumes only the specified serial lab and the fixed set of course identifiers.
Do not pass a real user profile or a folder containing user-authored material.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path

CASES = ("chapter", "engineering", "recognition", "expression", "chart")
ROOT = Path(__file__).resolve().parents[2]
STUDY = ROOT / "docs" / "eval-020"
ACTIONS = {"create", "append", "plan", "change", "draft", "scope", "pause", "resume"}
KEYS = {"action", "id", "title", "goal", "budget", "method", "notes", "preferences",
        "exclude", "source", "material_title", "image_file", "items", "plan", "batch",
        "checks", "changes", "require_display", "selected", "sections", "reason"}


def load(path):
    return json.loads(path.read_text("utf-8-sig"))


def dump(path, doc):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")


def event(req):
    args = req["arguments"]
    if (req["name"] not in {"project", "revise", "submit"} or
            req["name"] == "project" and args.get("action") not in ACTIONS):
        raise ValueError("Unrecognized study message")
    e = {"op": req["name"], **{k: v for k, v in args.items() if k in KEYS}}
    if e.get("image_file") not in (None, "chart.png", "engineering.png"):
        raise ValueError("Expected one of the study images")
    return e


def for_reader(rows, case, reveal=False):
    output = []
    for num, row in enumerate(rows, 1):
        refs = row.get("refs", row.get("evidence", []))
        front = {"n": num, "front": row["front"]}
        if row.get("image_file") or any(r.get("kind") == "image" for r in refs):
            front["image"] = case + ".png"
        if reveal:
            front.update(back=row["back"], extra=row.get("extra", ""), evidence=[
                {**{k: r[k] for k in ("kind", "quote", "roi") if k in r},
                 "where": r.get("locator", r.get("location", ""))} for r in refs])
        output.append(front)
    return output


def stats(entries):
    rpc = [e["reply"] for e in entries if "rpc_ms" in e["reply"]]
    doc = {"rpc_calls": len(rpc), "rpc_ms": round(sum(r["rpc_ms"] for r in rpc), 3),
           "errors": sum(bool(r.get("isError")) for r in rpc),
           "schema_reads": sum("describe" in e["request"] for e in entries)}
    for kind in ("arguments", "structured"):
        for unit in ("bytes", "chars"):
            doc[kind+"_"+unit] = sum(r[kind+"_size"][unit] for r in rpc)
    if entries:
        doc["elapsed_s"] = round((datetime.fromisoformat(entries[-1]["end"]) -
                                  datetime.fromisoformat(entries[0]["start"])).total_seconds(), 3)
    return doc


def first_metrics(entries, batch):
    for i, step in enumerate(entries):
        rep = step["reply"]
        r = rep.get("review")
        if (isinstance(r, dict) and r.get("id") == batch and r.get("version") == 1
                and r.get("ready") and "review_ready_ms" in rep):
            return {**stats(entries[:i+1]), "ready_step": step["number"],
                    "visible_ms": rep["review_visible_ms"], "ready_ms": rep["review_ready_ms"]}
    raise ValueError("No observed ready first version: " + batch)


def trace(e):
    req, rep = e["request"], e["reply"]
    args = req.get("arguments", {})
    row = {k: e[k] for k in ("number", "start", "end", "elapsed_ms")}
    row.update(tool=req.get("name", req.get("ui", "describe")))
    if "action" in args:
        row["action"] = args["action"]
    row.update({k: rep[k] for k in ("rpc_ms", "arguments_size", "structured_size", "isError",
                                    "review_visible_ms", "review_ready_ms", "reused") if k in rep})
    if rep.get("isError"):
        row["error"] = {k: v for k, v in rep["data"].items() if k in ("error", "hint")}
    return row


def read_arm(folder, arm):
    steps = [load(file) for file in sorted(folder.glob("step-*.json"))]
    first = folder / "initial-start.json"
    ready = load(first if first.is_file() else folder / "ready.json")
    if ready.get("generation", 1) != 1:
        raise ValueError("Use the first archived measurement, not the restarted process")
    starts = [i for i, e in enumerate(steps) if e["request"].get("name") == "capabilities"][:5]
    if len(starts) != 5:
        raise ValueError("Missing author boundaries")
    out = {"host": {k: ready[k] for k in ("model", "native_ms", "total_ms", "sdk_init_ms",
                                          "server_sha256", "protocol")}, "cases": {}}
    for j, case in enumerate(CASES):
        batch = f"first_{case}_{arm}"
        limit = starts[j+1] if j+1 < len(starts) else len(steps)
        group = steps[starts[j]:limit]
        # Cut off administrative work after the author's last open / initial proof of receipt.
        finish = next(i for i, e in enumerate(group)
                      if e["request"].get("name") == "open" and
                      e["reply"].get("data", {}).get("version", 0) > 1)
        group = group[:finish+1]
        sends, reviews, rejected = [], [], []
        for step in group:
            req = step["request"]
            args = req.get("arguments", {})
            if req.get("name") in ("revise", "submit") or (
                    req.get("name") == "project" and args.get("action") in ACTIONS):
                target = rejected if step["reply"].get("isError") else sends
                target.append(event(req))
            if req.get("name") == "review" and args.get("action") in ("record", "compare", "quick"):
                reviews.append({k: args[k] for k in ("action", "version", "reports", "answers",
                                                     "method", "checks") if k in args})
        first = next(e for e in sends if "items" in e)
        if first.get("batch", first["id"]) != batch:
            raise ValueError("Unexpected batch")
        seen = first_metrics(group, batch)
        screen = next(e for e in group if e["request"].get("ui") == "capture")
        if screen["reply"]["review"]["version"] != 1 or screen["reply"]["review"]["id"] != batch:
            raise ValueError("Initial screenshot is not the received version")
        out["cases"][case] = dict(batch=batch, first=seen, count=len(first["items"]),
                                  actual_cards=screen["reply"]["review"]["preview_cards"],
                                  all_steps=stats(group), events=sends, rejected=rejected, checks=reviews,
                                  screenshot=screen["number"], trace=[trace(e) for e in group])
    return out


def form(arms, seed, swap=False):
    goals = load(STUDY / "materials" / "goals.json")
    mapping, questions, answers = {}, {}, {}
    for case in CASES:
        reverse = hashlib.sha256((seed+"/"+case).encode("utf-8")).digest()[0] % 2
        mapping[case] = dict(zip(("K", "L"), "ba" if bool(reverse) != swap else "ab"))
        questions[case] = {"brief": {k: v for k, v in goals[case].items()
                                     if k not in ("follow_up", "addendum", "method")}}
        answers[case] = {}
        for key, arm in mapping[case].items():
            events = arms[arm]["cases"][case]["events"]
            items = next(e["items"] for e in events if "items" in e)
            questions[case][key] = for_reader(items, case)
            answers[case][key] = for_reader(items, case, True)
    return mapping, questions, answers


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    arms = {key: read_arm(args.work / lab, key) for key, lab in (("a", "oldlab"), ("b", "newlab"))}
    args.out.mkdir(exist_ok=False)
    dump(args.out/"first.json", arms)
    secret = {}
    for reader in ("reader1", "reader2"):
        dest = args.out / reader
        dest.mkdir()
        seed = "paper-study-020/reader1"
        swap = reader == "reader2"
        mapping, questions, answers = form(arms, seed, swap)
        secret[reader] = {"seed": seed, "swap": swap, "map": mapping}
        dump(dest / "questions.json", questions)
        dump(dest / "answers.json", answers)
    dump(args.out/"allocation.json", secret)


if __name__ == "__main__":
    main()
