"""Serial jobs plus an independent abort thread over the thread-safe RosPort.

Normal jobs must check abort_requested between blocking operations; an abort
does not wait behind normal jobs. No callback runs on the Qt thread.
"""
import queue
import threading
import time
import logging
from .ports import RiserError


class RiserWorker:
    def __init__(self, on_error, on_cancel=None):
        self._on_error, self._on_cancel = on_error, on_cancel
        self._normal, self._aborts = queue.Queue(), queue.Queue()
        self._lock = threading.RLock()
        self._abort = threading.Event()
        self._closed = False
        self._abort_pending = False
        self._busy = None
        self._normal_thread = threading.Thread(target=self._loop, args=(False,), name="riser-jobs", daemon=True)
        self._abort_thread = threading.Thread(target=self._loop, args=(True,), name="riser-abort", daemon=True)
        self._normal_thread.start()
        self._abort_thread.start()

    def _callback(self, callback, *args):
        if callback is not None:
            try:
                callback(*args)
            except Exception:
                logging.getLogger(__name__).exception("RISER worker callback failed")

    def _loop(self, abort):
        jobs = self._aborts if abort else self._normal
        while True:
            job = jobs.get()
            if job is None:
                return
            name, fn = job
            with self._lock:
                cancelled = self._closed or (self._abort.is_set() and not abort)
                if not abort and not cancelled:
                    self._busy = name
            if cancelled:
                self._callback(self._on_cancel, name)
                continue
            try:
                fn()
            except Exception as exc:
                self._callback(self._on_error, name, exc)
            finally:
                with self._lock:
                    if abort:
                        self._abort_pending = False
                    else:
                        self._busy = None

    def submit(self, name, fn, *, after_abort=False):
        with self._lock:
            if self._closed:
                return False
            if self._abort.is_set():
                if not after_abort or self._abort_pending:
                    return False
                self._abort.clear()
            self._normal.put((name, fn))
            return True

    def submit_abort(self, name, fn):
        with self._lock:
            if self._closed or self._abort_pending:
                return False
            self._abort.set()
            self._abort_pending = True
            cancelled = []
            while True:
                try:
                    job = self._normal.get_nowait()
                except queue.Empty:
                    break
                if job is not None:
                    cancelled.append(job[0])
            self._aborts.put((name, fn))
        for job_name in cancelled:
            self._callback(self._on_cancel, job_name)
        return True

    def abort_requested(self):
        return self._abort.is_set()

    def clear_abort(self):
        with self._lock:
            if not self._abort_pending:
                self._abort.clear()

    def busy_name(self):
        with self._lock:
            return self._busy

    def shutdown(self, timeout_s=5.0):
        with self._lock:
            self._closed = True
            self._abort.set()
            self._normal.put(None)
            self._aborts.put(None)
        deadline = time.monotonic() + timeout_s
        for thread in (self._normal_thread, self._abort_thread):
            if thread is not threading.current_thread():
                thread.join(max(0, deadline - time.monotonic()))
        if self._normal_thread.is_alive() or self._abort_thread.is_alive():
            raise RiserError("RISER worker did not stop before shutdown deadline")
