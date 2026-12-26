"""Wake Anki for pending work, retaining one active RPC and bounded backlog."""
from concurrent.futures import Future, TimeoutError
from queue import Empty, Full, Queue

_BUSY = "请求超时或繁忙，请用相同任务编号查询状态。"


class MainQueue:
    def __init__(self, wake, start, *, timeout=12):
        self.wake = wake
        self.start = start
        self.timeout = timeout
        self.queue = Queue(maxsize=8)
        self.running = None

    def call(self, value):
        """Socket thread. Only enqueue and schedule the main-thread callback."""
        result = Future()
        try:
            self.queue.put_nowait((value, result))
            self.wake(self._poll)
            return result.result(timeout=self.timeout)
        except (Full, TimeoutError):
            # Do not run obsolete queued requests. A query that actually
            # started may have changed state, so callers must read it back.
            result.cancel()
            return {"error": _BUSY}

    def _poll(self):
        if self.running is not None:
            return
        while True:
            try:
                value, result = self.queue.get_nowait()
            except Empty:
                return
            if result.set_running_or_notify_cancel():
                break
        self.running = result

        def done(response):
            if self.running is result:
                self.running = None
                result.set_result(response)
                if not self.queue.empty():
                    self.wake(self._poll)

        try:
            self.start(value, done)
        except Exception:
            done({"error": "操作未完成，请查询原任务。"})

    def disconnect(self):
        """Main thread. Ignore late replies and release all waiting sockets."""
        error = {"error": "连接已关闭。"}
        if self.running is not None:
            self.running.set_result(error)
            self.running = None
        while True:
            try:
                _, result = self.queue.get_nowait()
            except Empty:
                return
            if result.set_running_or_notify_cancel():
                result.set_result(error)
