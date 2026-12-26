"""Real process and SQLite boundaries, simulated collection only."""

import base64
from concurrent.futures import ThreadPoolExecutor
import multiprocessing
import os
from pathlib import Path
import struct
import tempfile
import threading
import unittest
import zlib

from ankiforge_ai.agent.service import Problem, Service
from tests.agent.test_agent_service import Target, submission


def _pixel(rgb):
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(b"\x00" + rgb))
           + chunk(b"IEND", b""))
    return base64.b64encode(png).decode("ascii")


def _interrupt_writer(path, draft, pipe):
    """Persist a fake insertion to the parent, then die before journaling its ID."""
    target = Target()
    insert = target.create

    def interrupt(item):
        insert(item)
        pipe.send(target.notes)
        if pipe.poll(20) and pipe.recv() == "interrupt":
            os._exit(37)  # no finally blocks or SQLite connection cleanup
        raise SystemExit(38)

    target.create = interrupt
    Service(path, target, "live").commit(draft)


class AgentRecoveryTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "review.db"
        self.target = Target()
        self.first = Service(self.path, self.target, "live")
        self.second = Service(self.path, self.target, "live")
        self.req = submission()
        self.status = dict(op="status", session="live", id=self.req["id"])

    def test_two_instances_racing_submit_and_commit_create_once(self):
        start = threading.Barrier(2, timeout=10)
        calls = []
        insert = self.target.create

        def record(item):
            calls.append(item["id"])
            insert(item)

        def run(service):
            start.wait()
            shown = service.request(self.req)
            start.wait()
            try:
                service.commit(shown)
            except Problem:
                return shown["snapshot"], False
            return shown["snapshot"], True

        self.target.create = record
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(run, (self.first, self.second)))
        self.assertEqual(outcomes[0][0], outcomes[1][0])
        self.assertEqual(sum(ok for _, ok in outcomes), 1)
        self.assertEqual(calls, ["one"])
        self.assertEqual(self.second.request(self.req)["search"], "nid:101")
        with self.assertRaises(Problem):
            self.second.request(dict(self.req, goal="不同任务"))

    def test_live_writer_excludes_status_then_abrupt_exit_recovers_partial(self):
        first = self.req["items"][0]
        self.req["items"].append(dict(first, id="two", front="备份的用途？"))
        shown = self.first.request(self.req)
        ctx = multiprocessing.get_context("spawn")
        parent, child = ctx.Pipe()
        writer = ctx.Process(target=_interrupt_writer, args=(self.path, shown, child))
        writer.start()
        child.close()
        try:
            self.assertTrue(parent.poll(15), "writer did not reach simulated add")
            self.target.notes.update(parent.recv())
            with self.assertRaises(Problem):
                self.second.request(self.status)
            self.assertEqual(self.second.recent(), [(shown["id"], "writing", shown["goal"])])
            parent.send("interrupt")
            writer.join(10)
            self.assertEqual(writer.exitcode, 37)
        finally:
            parent.close()
            if writer.is_alive():
                writer.terminate()
                writer.join(10)
            writer.close()

        restarted = Service(self.path, self.target, "fresh")
        with self.assertRaises(Problem):
            restarted.request(self.status)
        recovered = restarted.request(dict(self.status, session="fresh"))
        self.assertEqual(recovered["state"], "partial")
        self.assertEqual([i["status"] for i in recovered["items"]], ["created", "failed"])
        self.assertEqual(recovered["items"][0]["card_ids"], [201])
        self.assertEqual(restarted.request(dict(self.req, session="fresh"))["search"], "nid:101")
        with self.assertRaises(Problem):
            restarted.commit(shown)
        self.assertEqual(len(self.target.notes), 1)

    def test_mixed_outcomes_reconcile_without_retrying_add(self):
        first = self.req["items"][0]
        self.req["items"].extend([
            dict(first, id="fail", front="第二题"),
            dict(first, id="skip", front="第三题", selected=False),
            dict(first, id="duplicate"),
            dict(first, id="lost", front="第五题"),
        ])
        attempts = []
        delayed = {}

        def write(item):
            attempts.append(item["id"])
            if item["id"] == "fail":
                raise Problem("确认尚未写入")
            if item["id"] == "lost":
                delayed[item["marker"]] = (105, [205])
                raise TimeoutError()
            self.target.notes[item["marker"]] = (101, [201])

        self.target.create = write
        receipt, _ = self.first.commit(self.first.request(self.req))
        self.assertEqual(receipt["state"], "uncertain")
        self.assertEqual(receipt["counts"], dict(created=1, failed=1, skipped=2,
                                                 uncertain=1, pending=0))
        self.assertEqual(receipt["search"], "nid:101")
        self.assertEqual(receipt["cards"], 1)
        self.target.notes.update(delayed)
        result = self.second.request(self.req)
        self.assertEqual(result["state"], "partial")
        self.assertEqual(result["counts"], dict(created=2, failed=1, skipped=2,
                                                uncertain=0, pending=0))
        self.assertEqual(result["search"], "nid:101,105")
        self.assertEqual(result["items"][-1]["card_ids"], [205])
        self.assertEqual(attempts, ["one", "fail", "lost"])

    def test_old_approval_invalid_even_after_edit_is_reverted(self):
        shown = self.first.request(self.req)
        for version, answer in enumerate(("重新获取", self.req["items"][0]["back"]), 1):
            self.second.request(dict(self.status, op="revise", version=version,
                                     changes=[dict(id="one", back=answer)]))
        with self.assertRaises(Problem):
            self.first.commit(shown)
        self.assertFalse(self.target.notes)
        self.assertEqual(self.first.request(self.status)["version"], 3)

    def test_changed_template_never_rendered_or_reconfirmed(self):
        draft = self.first.request(self.req)
        self.first.commit(draft)
        self.target.signature = "changed"
        self.target.preview = lambda item: self.fail("changed template was rendered")
        history = self.second.request(self.status)
        self.assertEqual(history["state"], "unavailable")
        self.assertEqual(history["counts"]["created"], 1)
        self.assertEqual(history["cards"], 1)
        self.assertEqual(history["search"], "nid:101")
        self.assertNotIn("answer_html", history["items"][0])
        with self.assertRaises(Problem):
            self.second.commit(history)
        self.second.clean(history)
        with self.assertRaises(Problem):
            self.first.request(self.status)

    def test_same_prompt_distinct_images_and_normalized_crlf_evidence(self):
        self.req["source"] = "说明\r\n第一幅红色。\r\n第二幅蓝色。"
        first = self.req["items"][0]
        first.update(front="图中是什么颜色？", back="红", png=_pixel(b"\xff\x00\x00"),
                     quote="第一幅红色。\r\n第二幅蓝色。")
        self.req["items"].extend([
            dict(first, id="blue", back="蓝", png=_pixel(b"\x00\x00\xff")),
            dict(first, id="red_again"),
        ])
        items = self.first.request(self.req)["items"]
        self.assertEqual([i["duplicate"] for i in items], [False, False, True])
        self.assertEqual(items[0]["quote"], "第一幅红色。\n第二幅蓝色。")
        self.assertIn("第 2 行", items[0]["locator"])
        self.assertNotEqual(items[0]["question_html"], items[1]["question_html"])
