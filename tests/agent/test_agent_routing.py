from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from unittest import TestCase

from ankiforge_ai.agent.dispatch import MainQueue


class Dispatch(TestCase):
    def test_burst_has_one_active_query_disconnect_releases_waiters_and_late_reply_is_ignored(self):
        ui = Queue()
        started = []
        jobs = MainQueue(ui.put, lambda op, done: started.append((op, done)), timeout=2)
        with ThreadPoolExecutor(max_workers=10) as pool:
            first = pool.submit(jobs.call, "first")
            ui.get(timeout=1)()
            self.assertEqual([v for v, _ in started], ["first"])
            second = pool.submit(jobs.call, "second")
            ui.get(timeout=1)()
            self.assertEqual(len(started), 1)
            started[0][1](dict(v=1))
            self.assertEqual(first.result(timeout=1), dict(v=1))
            ui.get(timeout=1)()
            self.assertEqual(started[1][0], "second")
            pending = [pool.submit(jobs.call, str(n)) for n in range(8)]
            for _ in pending:
                ui.get(timeout=1)()
            self.assertIn("error", jobs.call("overflow"))
            jobs.disconnect()
            for job in [second, *pending]:
                self.assertIn("error", job.result(timeout=1))
            current = pool.submit(jobs.call, "reconnected")
            ui.get(timeout=1)()
            started[1][1](dict(secret="old"))
            self.assertFalse(current.done())
            started[-1][1](dict(v=2))
            self.assertEqual(current.result(timeout=1), dict(v=2))
            self.assertEqual(len(started), 3)

    def test_queued_call_that_times_out_is_not_started_later(self):
        ui = Queue()
        started = []
        jobs = MainQueue(ui.put, lambda op, done: started.append(op), timeout=.05)
        self.assertIn("error", jobs.call("expired"))
        ui.get(timeout=1)()
        self.assertFalse(started)
