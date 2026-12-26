"""Run with -IB and two arguments, an unpacked 资料/桌面安装 and a new report directory.

Use the trusted package's 02 generator and SQLite service in two interpreters.
No Anki modules, user collection, assistant, GUI or clipboard are needed.
"""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import patch
from zipfile import ZipFile


ROUTES = ("course", "adopt", "edited")
STATES = ("active", "none", "stay", "enable")
EDGES = ("once-only", "cancel", "concurrent", "stale-edit", "expired", "retry-undo", "implicit-pause")
A, B = "提醒甲", "提醒乙。请核对每一对下标相加的结果。"
EDIT = "\n请先写出所有配对。"


def load(root):
    global n, Service, Problem, personal, fields
    assert __debug__ and sys.flags.isolated and sys.dont_write_bytecode
    addon = root / "ankiforge_ai.ankiaddon"
    with ZipFile(addon) as package:
        metadata = json.loads(package.read("manifest.json"))
    assert metadata["package"] == "ankiforge_ai"
    # The Anki archive has the package files at its root. Skip only its GUI entry point.
    module = ModuleType("ankiforge_ai")
    module.__path__ = [str(addon)]
    module.__version__ = metadata["version"]
    assert module.__name__ not in sys.modules
    sys.modules[module.__name__] = module
    sys.path.insert(0, str(root / "run"))
    if metadata["version"] == "0.25.4":
        import overnight_0252 as n
    else:
        import course_questions as n
    lesson = root / "run" / (n.__name__ + ".py")
    from ankiforge_ai.agent import personal, service
    from ankiforge_ai.agent.collection import Problem, fields
    Service = service.Service
    assert Path(n.__file__).resolve() == lesson
    assert Path(service.__file__).is_relative_to(addon)
    return dict(version=metadata["version"], addon_sha256=sha256(addon.read_bytes()).hexdigest(),
                lesson_sha256=sha256(lesson.read_bytes()).hexdigest())


class EmptyDeck:
    identity = "synthetic"

    def capabilities(self):
        return dict(deck_id=1, model_id=2, decks=[dict(id=1, name="合成课程")])

    def inspect(self, deck_id, model_id):
        assert (deck_id, model_id) == (1, 2)
        return "合成课程", "问答题", "v1"

    def preview(self, card):
        return fields(card, preview=True)

    def existing(self, cards):
        return set()

    def create(self, item):
        raise AssertionError("02 方法检查不允许写卡")


def snapshot(task):
    assert task["state"] == "draft" and task["origin_rules"]["local_lesson"]
    digest = json.dumps([task["items"], task["origin_rules"]], sort_keys=True).encode()
    return dict(id=task["id"], version=task["version"], sha256=sha256(digest).hexdigest(),
                front=task["items"][0]["front"], back=task["items"][0]["back"],
                methods=task["origin_rules"]["active"])


class Course:
    def __init__(self, folder, label, previous=None):
        self.label = label
        self.db = folder / (label + ".sqlite")
        assert self.db.is_file() == bool(previous)
        self.s = Service(self.db, EmptyDeck(), "return" if previous else "first")
        cid = previous["course"] if previous else n.init(self.s, 1)
        self.meta = dict(course=cid, deck=1, model=2)
        self.result = previous or dict(course=cid, drafts={}, blocked={})

    def state(self):
        lib = self.s.learning_library("state")
        binding, = lib["bindings"]
        assert binding["course"] == self.meta["course"] and not binding["share"]
        assert not self.s.allowed_deck
        rule = n.previous(self.s, self.meta["course"])
        assert len(lib["assignments"]) == int(bool(rule)), self.label
        if rule:
            link, = lib["assignments"]
            assert all(link[k] == rule[k] for k in ("id", "version", "enabled"))
        return rule

    def check_drafts(self):
        actual = {(key, state) for key, state, _ in self.s.workspace()["tasks"]}
        assert actual == {(row["id"], "draft") for row in self.result["drafts"].values()}, self.label
        for name, expected in self.result["drafts"].items():
            task = self.s.request(dict(op="open", session=self.s.session, id=expected["id"]))
            assert snapshot(task) == expected, (self.label, name)
            if self.s.session == "return":
                assert not self.s.local_edits(task).get("trial_applied"), (self.label, name)

    def save_snapshot(self, name, task):
        self.result["drafts"][name] = snapshot(task)

    def choose(self, action, *args, shown=None, **options):
        shown = shown or n.summary(self.s, self.meta)
        return n.choose(self.s, self.meta, shown, action, *args, **options)

    def start(self, state):
        assert not self.state()
        self.save_snapshot("old", n.create(self.s, self.meta, key="night_base_0000000000000003"))
        if state != "none":
            self.choose("course", "miss", A)
            if state in ("stay", "enable"):
                self.choose("pause")
        before = self.result["before"] = self.state()
        assert bool(before) == (state != "none")
        if before:
            assert before["reminder"] == A and before["enabled"] == (state == "active")
        trial = self.choose("once", "pair", B, key="night_pair_0000000000000004")
        assert self.s.local_edits(trial)["trial_applied"] and self.state() == before
        method, = trial["origin_rules"]["active"]
        assert method["scope"] == "once" and B in trial["items"][0]["front"]
        self.save_snapshot("current", trial)
        return trial

    def edit(self, trial):
        front = trial["items"][0]["front"] + EDIT
        task = self.s.request(dict(op="revise", session=self.s.session, id=trial["id"],
                                   version=trial["version"], changes=[dict(id="signal", front=front)]),
                              origin="editor", editor_snapshot=trial["snapshot"])
        assert task["version"] == trial["version"] + 1 and task["items"][0]["front"] == front
        assert task["items"][0]["back"] == trial["items"][0]["back"]
        assert task["origin_rules"] == trial["origin_rules"]
        self.result["before_edit"] = snapshot(trial)
        self.save_snapshot("current", task)
        return task

    def panel(self, route, task):
        if route == "course":
            return n.summary(self.s, self.meta)
        panel = n.prepare(self.s, self.meta, task, adopt=route == "adopt")
        source = panel["source"]
        if route == "adopt":
            assert source["adopt"] and (source["style"], source["reminder"]) == ("pair", B)
        else:
            assert not source["adopt"] and source["fields"] == ["front"]
            assert "reminder" not in source and "style" not in source
        return panel

    def block(self, label, action):
        before = self.state()
        try:
            action()
        except Problem as error:
            assert str(error)
            self.result["blocked"][label] = str(error)
        else:
            raise AssertionError((self.label, label, "应拒绝过期或失效请求"))
        assert self.state() == before
        self.check_drafts()

    def next_question(self, returning=False):
        rule = self.state()
        if returning:
            assert rule == self.result["after"]
        else:
            self.result["after"] = rule
        active = rule and rule["enabled"]
        style, reminder = (rule["style"], rule["reminder"]) if active else ("base", "")
        key = "night_" + style + ("_0000000000000006" if returning else "_0000000000000005")
        task = n.create(self.s, self.meta, key=key)
        item = task["items"][0]
        assert EDIT not in item["front"] and (A in item["front"]) == (reminder == A)
        assert (B in item["front"]) == (reminder == B)
        methods = task["origin_rules"]["active"]
        if active:
            method, = methods
            assert method["scope"] == "course" and all(method[k] == rule[k] for k in ("id", "version"))
        else:
            assert not methods
        self.save_snapshot("reopened" if returning else "next", task)
        assert rule == self.state()
        self.check_drafts()

    def matrix(self, route, state):
        task = self.start(state)
        if route == "edited":
            task = self.edit(task)
            self.block("edited_not_adoptable", lambda: self.panel("adopt", task))
        # Closing a preview has no write RPC. Re-open it and verify the same choice.
        panel = self.panel(route, task)
        assert panel == self.panel(route, task) and self.s.local_edits(task)["trial_applied"]
        before = self.result["before"]
        assert self.state() == before
        self.check_drafts()
        self.result["preview_discarded"] = True
        self.choose("course", "pair", B, shown=panel, activate=state != "stay")
        after = self.state()
        assert after["enabled"] == (state != "stay") and after["reminder"] == B and after["style"] == "pair"
        if before:
            assert before["id"] == after["id"] and before["version"] != after["version"]
        if route == "adopt":
            assert not self.s.local_edits(task).get("trial_applied")
        self.next_question()

    def edge(self, old):
        case = self.label
        task = self.start("stay" if case == "implicit-pause" else "active")
        panel = self.panel("adopt", task)
        before = self.result["before"]

        def promote():
            return self.choose("course", "pair", B, shown=panel)

        if case == "once-only":
            assert panel["source"]["reminder"] == B and self.state() == before
            assert self.s.local_edits(task)["trial_applied"]
        elif case == "cancel":
            self.s.teaching(task, cancel_trial=True)
            assert not self.s.local_edits(task).get("trial_applied")
            self.block("cancelled", promote)
            assert self.state() == before
        elif case == "concurrent":
            other = Service(self.db, EmptyDeck(), self.s.session)
            receipt = n.choose(other, self.meta, n.summary(other, self.meta), "pause")
            self.block("concurrent_pause", promote)
            assert self.state() == dict(before, enabled=False)
            self.choose("course", "pair", B, activate=False)
            self.block("stale_undo", lambda: n.undo(other, self.meta, receipt))
            assert not self.state()["enabled"] and self.state()["reminder"] == B
        elif case == "stale-edit":
            self.edit(task)
            self.block("draft_changed", promote)
            assert self.state() == before
        elif case == "expired":
            with patch.object(personal.time, "time", return_value=10**12):
                self.block("expired", promote)
                assert not self.s.local_edits(task).get("trial_applied")
                assert self.state() == before
                # Explicitly reselect only the method and the retained reminder.
                self.choose("course", "pair", panel["source"]["reminder"])
                assert self.state()["reminder"] == B
        elif case == "retry-undo":
            with patch.object(personal, "cancel_trial", side_effect=Problem("合成事务失败")) as fault:
                self.block("write_rollback", promote)
                fault.assert_called_once()
            assert self.s.local_edits(task)["trial_applied"] and self.state() == before
            receipt = promote()
            self.result["retried"] = self.state()
            assert self.state()["reminder"] == B and not self.s.local_edits(task).get("trial_applied")
            self.block("spent", promote)
            n.undo(self.s, self.meta, receipt)
            self.block("undo_twice", lambda: n.undo(self.s, self.meta, receipt))
            assert self.state() == before and not self.s.local_edits(task).get("trial_applied")
        elif case == "implicit-pause":
            # Compare the service default separately from the explicit 3 x 4 choices.
            promote()
            assert self.state()["reminder"] == B and self.state()["enabled"] == old
            self.result["enabled_without_explicit_activation"] = self.state()["enabled"]
        else:
            raise AssertionError(case)
        self.next_question()


def reopen():
    root, package, results = json.load(sys.stdin)
    folder = Path.cwd()
    assert folder.name.startswith("rc1-synthetic-")
    loaded = load(Path(root))
    assert loaded == package
    for label, report in results.items():
        case = Course(folder, label, report)
        case.check_drafts()
        case.next_question(returning=True)
    print(json.dumps(results))


def main():
    if len(sys.argv) != 3 or not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode):
        raise SystemExit("python -IB -X utf8 scripts/checks/check_course_paths.py DESKTOP NEW_OUT")
    root = Path(sys.argv[1]).resolve(strict=True)
    out = Path(sys.argv[2]).resolve()
    assert not out.exists() and not out.is_relative_to(root), "请在安装目录外使用新的报告目录"
    package = load(root)
    old = package["version"] == "0.25.4"
    results = {}
    with TemporaryDirectory(prefix="rc1-synthetic-") as tmp:
        for route in ROUTES:
            for state in STATES:
                case = Course(Path(tmp), route + "-" + state)
                case.matrix(route, state)
                results[case.label] = case.result
        for label in EDGES:
            case = Course(Path(tmp), label)
            case.edge(old)
            results[label] = case.result
        child = subprocess.run([sys.executable, "-IBS", "-X", "utf8", "-c",
                                'import sys,runpy;runpy.run_path(sys.argv[1])["reopen"]()', str(Path(__file__).resolve())],
                               cwd=tmp, input=json.dumps([str(root), package, results]), encoding="utf8",
                               stdout=subprocess.PIPE, check=True, timeout=90)
        returned = json.loads(child.stdout)
        assert returned.keys() == results.keys()
    assert not Path(tmp).exists()
    summary = dict(result="pass", package=package, matrix=len(ROUTES)*len(STATES), edges=len(EDGES),
                   reopened_and_verified=len(returned), probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                   processes=2, temporary_removed=True, gui=False, collection=False, assistant=False,
                   implicit_activation=returned["implicit-pause"]["enabled_without_explicit_activation"])
    out.mkdir(parents=True, exist_ok=False)
    with (out / "report.json").open("x", encoding="utf8") as report:
        json.dump(dict(summary, cases=returned), report, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
