"""Signal type pages for the Generator tab (GEN-01, GEN-04, D-21).

Every page is built from a `PageSpec` in `PAGE_SPECS`, so adding a signal type is
a data change: the widgets know nothing about particular signal types. All
parameter fields are plain `QLineEdit` widgets (never spin boxes, so nothing is
snapped or rounded); the form only collects text, and every numeric decision is
made by the Qt-free `backend.generator.signals.build_spec`.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from perturbation_ui.backend.generator import signals
from perturbation_ui.backend.generator.frequency_presets import frequency_preset
from perturbation_ui.backend.generator.validation import GeneratorIssue, format_number

SIGNAL_TYPE_CAPTION = "Signal type"
AMPLITUDE_MODE_TOOLTIP = "Peak sets the largest absolute value; RMS sets the root-mean-square value."
UNSET_TEXT = "—"


@dataclass(frozen=True)
class FieldSpec:
    """One parameter edit: backend parameter name, caption, default text."""

    param: str
    caption: str
    default: str
    tooltip: str = ""
    placeholder: str = ""


@dataclass(frozen=True)
class PageSpec:
    """One signal type page."""

    kind: str
    label: str
    fields: tuple[FieldSpec, ...]
    has_amplitude_mode: bool
    hint: str


PAGE_SPECS: tuple[PageSpec, ...] = (
    PageSpec(
        kind="sine",
        label="Sine",
        fields=(
            FieldSpec("frequency", "Frequency (Hz)", "1.0"),
            FieldSpec("amplitude", "Amplitude ({unit})", "1.0"),
        ),
        has_amplitude_mode=True,
        hint="A single sine wave, sin(2π·f·t).",
    ),
    PageSpec(
        "svs", "SVS",
        (
            FieldSpec("f_low", "Low cutoff (Hz)", "0"),
            FieldSpec("f_high", "High cutoff (Hz)", "20.0"),
            FieldSpec("order", "Filter order", "4"),
            FieldSpec("amplitude", "Amplitude ({unit})", "1.0"),
            FieldSpec("seed", "Seed (optional)", "", "The same seed and parameters always give the same waveform. If left empty, a random seed is drawn and recorded with the profile.", "Random"),
            FieldSpec("candidates", "Candidates", "100", "How many random signals to try; the one with the highest RMS is kept."),
        ), True, "Filtered random noise (Butterworth, zero-phase). Low cutoff 0 gives a low-pass filter. As in the reference, the noise is clipped at ±0.1 before filtering.",
    ),
    PageSpec(
        "mvs", "MVS",
        (
            FieldSpec("frequencies", "Frequencies (Hz)", "0.5, 1.0, 2.0", placeholder="e.g. 0.5, 1, 2.5"),
            FieldSpec("amplitude", "Amplitude ({unit})", "1.0"),
            FieldSpec("seed", "Seed (optional)", "", "The same seed and parameters always give the same waveform. If left empty, a random seed is drawn and recorded with the profile.", "Random"),
            FieldSpec("candidates", "Candidates", "1000", "How many random-phase signals to try; the one with the lowest crest factor is kept."),
        ), True, "Separate frequencies with commas. Each must be a multiple of {bin_hz} Hz (1 / duration) and below {nyquist_hz} Hz.",
    ),
    PageSpec(
        "square", "Square",
        (
            FieldSpec("amplitude", "Amplitude (±{unit})", "1.0"),
            FieldSpec("frequency", "Frequency (Hz)", "1.0"),
            FieldSpec("duty", "Duty cycle (%)", "50"),
            FieldSpec("offset", "Offset ({unit})", "0.0"),
        ), False, "Each period starts high. The offset is added after the amplitude, and limits are checked on the result.",
    ),
    PageSpec(
        "syncms", "syncMS",
        (
            FieldSpec("sync_dur", "Sync pulse (s)", "2.0"),
            FieldSpec("amplitude", "Amplitude ({unit})", "1.0"),
            FieldSpec("seed", "Seed (optional)", "", "The same seed and parameters always give the same waveform. If left empty, a random seed is drawn and recorded with the profile.", "Random"),
        ), True, "A sync pulse at the start and the end with a random multisine (0.01–0.5 Hz) between them. The preview or trial duration must be longer than 2 × the sync pulse.",
    ),
)


def format_caption(caption: str, unit: str) -> str:
    """Fill ``{unit}`` / ``(±{unit})``; drop the parenthesised unit when it is empty."""
    if unit:
        return caption.replace("{unit}", unit)
    return caption.replace(" ({unit})", "").replace(" (±{unit})", "")


def _repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class _Page:
    """Widgets of one signal type page."""

    def __init__(self, spec: PageSpec) -> None:
        self.spec = spec
        self.widget = QWidget()
        self.widget.setObjectName(f"{spec.kind}Form")
        self.edits: dict[str, QLineEdit] = {}
        self.captions: dict[str, QLabel] = {}
        self.mode_combo: QComboBox | None = None
        self.preset_combo: QComboBox | None = None

        grid = QGridLayout(self.widget)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        for index, field in enumerate(spec.fields):
            row, pair = divmod(index, 2)
            base = pair * 3
            edit = QLineEdit(field.default)
            edit.setObjectName("paramEdit")
            edit.setProperty("signalType", spec.kind)
            edit.setProperty("param", field.param)
            edit.setProperty("invalid", False)
            if field.param == "frequencies":
                edit.setMinimumWidth(240)
            else:
                edit.setFixedWidth(120)
            if field.tooltip:
                edit.setToolTip(field.tooltip)
            if field.placeholder:
                edit.setPlaceholderText(field.placeholder)
            caption = QLabel(format_caption(field.caption, ""))
            caption.setProperty("fieldCaption", True)
            caption.setTextFormat(Qt.TextFormat.PlainText)
            caption.setBuddy(edit)
            self.edits[field.param] = edit
            self.captions[field.param] = caption
            grid.addWidget(caption, row, base)
            if field.param == "amplitude" and spec.has_amplitude_mode:
                cell = QHBoxLayout()
                cell.setSpacing(8)
                cell.addWidget(edit)
                combo = QComboBox()
                combo.setObjectName("amplitudeModeCombo")
                combo.setProperty("signalType", spec.kind)
                combo.addItem("Peak", "peak")
                combo.addItem("RMS", "rms")
                combo.setFixedWidth(96)
                combo.setToolTip(AMPLITUDE_MODE_TOOLTIP)
                cell.addWidget(combo)
                cell.addStretch(1)
                grid.addLayout(cell, row, base + 1)
                self.mode_combo = combo
            else:
                grid.addWidget(edit, row, base + 1, Qt.AlignmentFlag.AlignLeft)
            grid.setColumnMinimumWidth(base + 2, 8)
        grid.setColumnStretch(5, 1)
        if spec.kind == "mvs":
            row = (len(spec.fields) + 1) // 2
            presets = QHBoxLayout()
            self.preset_combo = QComboBox()
            self.preset_combo.setObjectName("mvsSpacingCombo")
            self.preset_combo.addItem("Linear", "linear")
            self.preset_combo.addItem("Logarithmic", "log")
            preset_label = QLabel("Frequency preset")
            preset_label.setBuddy(self.preset_combo)
            presets.addWidget(preset_label)
            presets.addWidget(self.preset_combo)
            self.preset_edits = {}
            for key, caption, default in (("start", "Start (Hz)", "0.5"),
                                          ("stop", "End (Hz)", "20"),
                                          ("count", "Count", "6")):
                edit = QLineEdit(default)
                edit.setObjectName(f"mvsPreset{key.title()}")
                edit.setMaximumWidth(90)
                label = QLabel(caption)
                label.setBuddy(edit)
                presets.addWidget(label)
                presets.addWidget(edit)
                self.preset_edits[key] = edit
            self.preset_apply = QPushButton("Use frequencies")
            self.preset_apply.setObjectName("mvsApplyPreset")
            presets.addWidget(self.preset_apply)
            presets.addStretch(1)
            grid.addLayout(presets, row, 0, 1, 6)
            self.preset_status = QLabel("Presets use the nearest multiples of 1 / duration; log spacing is approximate. Apply, then review or edit the frequency list above.")
            self.preset_status.setObjectName("mvsPresetStatus")
            self.preset_status.setWordWrap(True)
            self.preset_status.setTextFormat(Qt.TextFormat.PlainText)
            grid.addWidget(self.preset_status, row + 1, 0, 1, 6)

    def set_unit(self, unit: str) -> None:
        for field in self.spec.fields:
            self.captions[field.param].setText(format_caption(field.caption, unit))


class SignalForm(QWidget):
    """Signal type combo, one parameter page per type, and the hint line."""

    kind_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None, *, synchronization: bool = False) -> None:
        super().__init__(parent)
        self.setObjectName("generatorSignalForm")
        self._pages: dict[str, _Page] = {}
        self._unit = ""
        self._rate: float | None = None
        self._duration: float | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        type_row = QHBoxLayout()
        type_row.setSpacing(8)
        caption = QLabel(SIGNAL_TYPE_CAPTION)
        caption.setProperty("fieldCaption", True)
        caption.setTextFormat(Qt.TextFormat.PlainText)
        self._combo = QComboBox()
        self._combo.setObjectName("signalTypeCombo")
        self._combo.setMinimumWidth(160)
        caption.setBuddy(self._combo)
        type_row.addWidget(caption)
        type_row.addWidget(self._combo)
        type_row.addStretch(1)
        root.addLayout(type_row)

        container = QWidget()
        self._stack = QStackedLayout(container)
        self._stack.setObjectName("signalFormStack")
        self._stack.setContentsMargins(0, 0, 0, 0)
        root.addWidget(container)

        self._hint = QLabel("")
        self._hint.setObjectName("signalHint")
        self._hint.setTextFormat(Qt.TextFormat.PlainText)
        self._hint.setWordWrap(True)
        root.addWidget(self._hint)

        for spec in PAGE_SPECS:
            if (spec.kind == "syncms") != synchronization:
                continue
            page = _Page(spec)
            self._pages[spec.kind] = page
            self._combo.addItem(spec.label, spec.kind)
            self._stack.addWidget(page.widget)
            if spec.kind == "mvs":
                page.preset_apply.clicked.connect(self._apply_mvs_preset)
        self._combo.currentIndexChanged.connect(self._on_combo_changed)
        if synchronization:
            self._combo.hide()
            caption.setText("SyncMs")
        self._update_page()

    # -- queries -----------------------------------------------------------

    def current_kind(self) -> str:
        return str(self._combo.currentData())

    def _page(self) -> _Page:
        return self._pages[self.current_kind()]

    def field_texts(self) -> dict[str, str]:
        return {param: edit.text() for param, edit in self._page().edits.items()}

    def amplitude_mode(self) -> str | None:
        combo = self._page().mode_combo
        return None if combo is None else str(combo.currentData())

    def edit(self, param: str, kind: str | None = None) -> QLineEdit:
        return self._pages[kind or self.current_kind()].edits[param]

    def build_spec(self) -> tuple[object | None, list[GeneratorIssue]]:
        return signals.build_spec(self.current_kind(), self.field_texts(), self.amplitude_mode())

    # -- mutation ----------------------------------------------------------

    def set_current_kind(self, kind: str) -> None:
        index = self._combo.findData(kind)
        if index < 0:
            raise ValueError(f"unregistered signal kind: {kind!r}")
        self._combo.setCurrentIndex(index)

    def mark_invalid(self, fields: Iterable[str]) -> None:
        names = set(fields)
        for param, edit in self._page().edits.items():
            self._set_invalid(edit, param in names)

    def clear_invalid(self) -> None:
        for page in self._pages.values():
            for edit in page.edits.values():
                self._set_invalid(edit, False)

    @staticmethod
    def _set_invalid(edit: QLineEdit, invalid: bool) -> None:
        if bool(edit.property("invalid")) != invalid:
            edit.setProperty("invalid", invalid)
            _repolish(edit)

    def set_context(
        self, unit: str, sample_rate_hz: float | None, duration_s: float | None
    ) -> None:
        self._unit = unit
        self._rate = sample_rate_hz
        self._duration = duration_s
        for page in self._pages.values():
            page.set_unit(unit)
        self._update_hint()

    # -- internals ---------------------------------------------------------

    def _apply_mvs_preset(self) -> None:
        page = self._pages["mvs"]
        try:
            values = frequency_preset(
                str(page.preset_combo.currentData()),
                *(page.preset_edits[key].text() for key in ("start", "stop", "count")),
                self._rate, self._duration,
            )
        except ValueError as error:
            page.preset_status.setText(str(error))
            return
        page.edits["frequencies"].setText(", ".join(repr(value) for value in values))
        self._set_invalid(page.edits["frequencies"], False)
        page.preset_status.setText(
            "Applied nearest duration bins; spacing may be approximate. Review or edit the frequencies above. "
            "After changing duration or preset settings, click Use frequencies again."
        )

    def _on_combo_changed(self, _index: int) -> None:
        self._update_page()
        self.kind_changed.emit(self.current_kind())

    def _update_page(self) -> None:
        self._stack.setCurrentWidget(self._page().widget)
        self._update_hint()

    def _update_hint(self) -> None:
        hint = self._page().spec.hint
        bin_hz = UNSET_TEXT
        nyquist = UNSET_TEXT
        if self._rate and self._duration:
            bin_hz = format_number(1.0 / self._duration)
            nyquist = format_number(self._rate / 2.0)
        if not (self._rate and self._duration) and self.current_kind() == "mvs":
            hint = "Separate frequencies with commas. Each must be a multiple of 1 / duration and below the Nyquist frequency."
        else:
            hint = hint.replace("{bin_hz}", bin_hz).replace("{nyquist_hz}", nyquist)
        self._hint.setText(hint)
