import threading
from perturbation_ui.backend.riser.worker import RiserWorker


def test_fifo_error_and_busy():
    started, release, done = threading.Event(), threading.Event(), threading.Event()
    calls, errors = [], []
    worker = RiserWorker(lambda name, exc: errors.append((name, str(exc))))
    def first():
        started.set()
        release.wait(2)
        calls.append("a")
    def fail():
        raise ValueError("failure")
    try:
        assert worker.submit("a", first) and started.wait(1)
        assert worker.busy_name() == "a"
        worker.submit("bad", fail)
        worker.submit("b", lambda: (calls.append("b"), done.set()))
        release.set()
        assert done.wait(1)
        assert calls == ["a", "b"] and errors == [("bad", "failure")]
    finally:
        release.set()
        worker.shutdown()
    assert not worker.submit("late", lambda: None)


def test_abort_preempts_cancels_and_requires_explicit_reset():
    started, release, aborted, normal_done = (threading.Event() for _ in range(4))
    cancelled = []
    worker = RiserWorker(lambda *args: None, on_cancel=cancelled.append)
    def blocking():
        started.set()
        release.wait(2)
        normal_done.set()
    try:
        worker.submit("blocked", blocking)
        assert started.wait(1)
        worker.submit("queued", lambda: None)
        assert worker.submit_abort("abort", aborted.set)
        assert aborted.wait(1) and not normal_done.is_set()
        assert worker.abort_requested() and cancelled == ["queued"]
        assert not worker.submit("rejected", lambda: None)
        release.set()
        assert normal_done.wait(1)
        # Wait for an abort job completion acknowledgement, not a timing sleep.
        worker.clear_abort()
        completed = threading.Event()
        assert worker.submit("new", completed.set, after_abort=True)
        assert completed.wait(1) and not worker.abort_requested()
    finally:
        release.set()
        worker.shutdown()


def test_abort_error_reported_and_worker_closes():
    event = threading.Event()
    errors = []
    def error(name, exc):
        errors.append(name)
        event.set()
    worker = RiserWorker(error)
    def bad():
        raise ValueError("abort failed")
    worker.submit_abort("abort", bad)
    assert event.wait(1)
    worker.shutdown()
    assert errors == ["abort"]
    assert not worker._normal_thread.is_alive() and not worker._abort_thread.is_alive()
