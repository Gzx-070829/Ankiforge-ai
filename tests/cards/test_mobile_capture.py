import json
from pathlib import Path
import tempfile
import unittest

from ankiforge_ai.agent.mobile_capture import parse_capture, read_capture
from ankiforge_ai.agent.collection import Problem
from tests.agent.test_learning_projects import ProjectCase


SAMPLE = Path(__file__).resolve().parents[2] / "examples" / "phone" / "excerpt.json"


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.fields = dict(format="ankiforge.capture.1", subject="英语", goal="比较表达", text="Café\ncoffee")

    def test_mapping(self):
        data = read_capture(SAMPLE)
        self.assertEqual(set(data), {"title", "goal", "source", "id"})
        first = parse_capture(json.dumps(self.fields).encode())
        self.assertRegex(first["id"], r"^capture_[a-f0-9]{48}$")
        self.fields["text"] = " Cafe\u0301\r\ncoffee "
        self.assertEqual(parse_capture(json.dumps(dict(reversed(self.fields.items()))).encode()), first)
        for field in ("subject", "goal", "text"):
            self.assertNotEqual(first["id"], parse_capture(json.dumps({**self.fields, field: "新"}).encode())["id"])

    def test_strict_plain_text(self):
        candidates = [b"{}", b"null", b"\xff", b"[" * 5000, b" " * 65537,
                      b'{"text":"secret",' + json.dumps(self.fields).encode()[1:]]
        for key, values in [
            ("format", [1, "ankiforge.capture.2"]), ("approved", [False]), ("file", ["a.png"]),
            ("subject", [" ", "x"*101, "a\nb"]), ("goal", ["x"*301, {}, "a\t"]),
            ("text", [True, ["x"], "x"*10001, "x\x00", "x\ud800", "a\u202eb",
                      "![a](//x.com/a)", "ＨＴＴＰＳ：／／x.com", "www.test.example", "ftp://x",
                      "anki://addnote", "data:image/png,b", "<IMG SRC=x>", "[sound:x]", "file:/tmp/a",
                      r"\\server\share", "javascript:alert(1)", "请打开data:image/png,b", "hTTpS%3A%2F%2Fx"])]:
            candidates.extend(json.dumps({**self.fields, key: val}).encode() for val in values)
        for raw in candidates:
            with self.subTest(raw=raw[:20]), self.assertRaises(Problem) as error:
                parse_capture(raw)
            self.assertNotIn("secret", str(error.exception))

    def test_plain_math(self):
        task = parse_capture(json.dumps(dict(self.fields, text="x < y")).encode())
        self.assertEqual(task["source"], "x < y")

    def test_file_boundary(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "中文 Cafe\u0301.JSON"
            file.write_bytes(SAMPLE.read_bytes())
            self.assertEqual(read_capture(file), read_capture(SAMPLE))
            wrong = file.with_suffix(".txt")
            wrong.write_bytes(file.read_bytes())
            for path in (folder, wrong, "https://example.org/f.json", "//host/path/file.json",
                         r"\\host\share\file.json", "file:///a.json", file.with_name("missing.json")):
                with self.assertRaises(Problem):
                    read_capture(path)
            file.write_bytes(b"x" * 65537)
            with self.assertRaises(Problem):
                read_capture(file)


class CaptureProject(ProjectCase):
    def test_explicit_destination_stops_sharing_and_is_idempotent(self):
        fields = read_capture(SAMPLE)
        initial, added = self.s.import_capture(fields)
        self.assertTrue(added)
        self.assertFalse(initial["shared"])
        p = self.local("create", source="原先的学习内容", goal="原先的学习目标")
        active = self.local("share", version=p["version"])
        dest = (p["id"], active["version"])
        self.assertTrue(active["shared"])
        appended, added = self.s.import_capture(fields, destination=dest)
        self.assertTrue(added)
        self.assertEqual(appended["goal"], "原先的学习目标")
        self.assertEqual(len(appended["materials"]), 2)
        self.assertFalse(appended["shared"])
        with self.assertRaises(Problem):
            self.rpc("status")
        self.s = type(self.s)(self.path, self.col, "new_session")
        again, added = self.s.import_capture(fields, destination=dest)
        self.assertFalse(added)
        self.assertEqual(again["version"], appended["version"])
        self.assertEqual(self.s.import_capture(fields)[0]["id"], initial["id"])
        with self.assertRaises(Problem):
            self.s.import_capture(dict(fields, source="not shown"))

    def test_same_capture_after_restart_does_not_grant_or_duplicate(self):
        fields = read_capture(SAMPLE)
        self.pid = fields.pop("id")
        first = self.local("create", **fields)
        self.s = type(self.s)(self.path, self.col, "restart")
        again = self.local("create", **fields)
        self.assertEqual((first["id"], first["version"]), (again["id"], again["version"]))
        self.assertEqual(len(again["sections"]), 1)
        with self.assertRaises(Problem):
            self.rpc("status")
        with self.assertRaises(Problem):
            self.local("create", **dict(fields, source="未授权替换材料"))
