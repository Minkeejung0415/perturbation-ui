"""Developer/manual-check launcher for Phase 5 (D-18).

Opens the real ExpMaster MainWindow on a MockBackend with the shipped sample
library pre-loaded. With ``--fault-after SECONDS`` a timer forces ERROR once a
running trial is that many seconds in, so ERROR can be checked by hand.

This is not part of the researcher UI: it lives outside src/ and nothing in
perturbation_ui imports it. MockBackend only; the only file written is a
temporary ZIP of the sample library.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import zipfile
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from perturbation_ui.backend.experiment.state import ExperimentState
from perturbation_ui.backend.mock_backend import MockBackend
from perturbation_ui.main_window import MainWindow

SAMPLE_LIBRARY_DIR = Path(__file__).resolve().parent.parent / "examples" / "sample_library"
FAULT_REASON = "simulated fault (human check)"
FAULT_POLL_MS = 200

CHECKLIST_HINT = (
    "Phase 5 manual check: follow the how-to-verify steps in "
    ".planning/phases/05-experiment-state-machine-schedule-executor-software-safety-g/05-08-PLAN.md"
)


def zip_sample_library(dest_dir) -> Path:
    """Zip the files at the root of examples/sample_library into ``dest_dir``."""
    files = sorted(p for p in SAMPLE_LIBRARY_DIR.iterdir() if p.is_file())
    if not files:
        raise FileNotFoundError(f"no library files found in {SAMPLE_LIBRARY_DIR}")
    dest = Path(dest_dir) / "sample_library.zip"
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            zf.write(path, arcname=path.name)
    return dest


def build_window(clock=None, *, library_path: Path | None = None) -> tuple[MainWindow, MockBackend]:
    """MainWindow on a fresh MockBackend with the sample library loaded via the Setup tab."""
    backend = MockBackend(clock=clock)
    window = MainWindow(backend)
    if library_path is None:
        library_path = zip_sample_library(tempfile.mkdtemp(prefix="expmaster_phase5_"))
    window._setup_tab.load_path(str(library_path))
    return window, backend


def maybe_inject_fault(backend: MockBackend, after_s: float) -> bool:
    """Force ERROR once the running trial is ``after_s`` seconds in.

    Fires at most once per run: after it fires the state is ERROR, so later
    calls do nothing until a new trial is RUNNING again.
    """
    if backend.get_experiment_state() is not ExperimentState.RUNNING:
        return False
    if backend.get_run_progress().elapsed_s < after_s:
        return False
    return backend.inject_fault(FAULT_REASON)


def parse_args(argv) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Open ExpMaster on the mock backend with the sample library loaded (Phase 5 manual check)."
    )
    parser.add_argument(
        "--fault-after",
        type=float,
        default=None,
        metavar="SECONDS",
        help="force ERROR ('" + FAULT_REASON + "') once a running trial is SECONDS in",
    )
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    app = QApplication(sys.argv)

    library_path = zip_sample_library(tempfile.mkdtemp(prefix="expmaster_phase5_"))
    window, backend = build_window(library_path=library_path)
    print(CHECKLIST_HINT)
    print(f"Sample library ZIP: {library_path}")

    if args.fault_after is not None:
        print(f"Fault injection armed: ERROR {args.fault_after} s into each running trial.")
        timer = QTimer(window)
        timer.setInterval(FAULT_POLL_MS)
        timer.timeout.connect(lambda: maybe_inject_fault(backend, args.fault_after))
        timer.start()

    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
