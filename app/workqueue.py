"""Pending work, run off the request thread.

A hook cannot spawn a thread — no imports in the sandbox — and an object that needs
thirty seconds of research must not hold a caller open. So the object marks itself
`pending`, and this worker picks it up: any object whose `status` is `pending` and
which has a `work` hook is run, once, with the status set to `working` first so a
crash is visible rather than a silent loop.
"""
import datetime
import logging
import threading
import time

logger = logging.getLogger(__name__)


class WorkQueue:
    def __init__(self, storage, hook_engine, interval=2.0):
        self.storage = storage
        self.hook_engine = hook_engine
        self.interval = interval
        self.running = False

    def start(self):
        thread = threading.Thread(target=self._loop, name="workqueue", daemon=True)
        thread.start()

    def _loop(self):
        self.running = True
        while True:
            try:
                self._tick()
            except Exception as exc:                       # the loop must not die
                logger.error("work queue tick failed: %s", exc)
            time.sleep(self.interval)

    def _tick(self):
        for obj in self.storage.list():
            if obj.get("status") != "pending":
                continue
            hooks = (obj.get("_private") or {}).get("hooks") or {}
            if "work" not in hooks:
                continue

            obj["status"] = "working"
            obj["startedAt"] = datetime.datetime.now().isoformat(timespec="seconds")
            self.storage.save(obj)
            try:
                self.hook_engine.execute_hook(obj, "work", {},
                                              self.storage.save, self.storage.load, self.storage.delete)
            except Exception as exc:
                logger.error("work hook failed for %s: %s", obj.get("@id"), exc)
                fresh = self.storage.load(obj["@id"]) or obj
                fresh["status"] = "failed"
                fresh["error"] = str(exc)[:400]
                fresh["finishedAt"] = datetime.datetime.now().isoformat(timespec="seconds")
                self.storage.save(fresh)
