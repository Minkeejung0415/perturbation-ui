"""Experiment parameter model: bundled schema, ros__parameters values file, lock rules.

Qt-free and ROS-free. Two layers are kept apart:

* The bundled schema (``parameter_schema.yaml``) holds UI metadata, defaults and
  the ROS mapping (``ros_node`` / ``ros_param``) of every built-in parameter.
* The researcher's VALUES live in a per-user, backend-owned file shaped like a
  ROS 2 parameter file (``<node>: ros__parameters: {...}``, dotted names nested)
  so it can later be given to the controller spawner as ``--param-file``.
  Parameters mapped to ``inverted_pendulum`` / ``ankle_wrench`` sit under those
  nodes; LabVIEW-only extras and researcher-added (custom) parameters sit under
  the UI-only top-level key ``expmaster_ui`` that no RISER node reads. The file
  is a partial override: a built-in absent from it takes its schema default.
* UI metadata of custom parameters goes to a sidecar next to the values file
  (``parameters.custom-schema.yaml``) so the values file stays pure ROS.

Location: ``$EXPMASTER_PARAMETERS_PATH`` if set, else ``%APPDATA%/ExpMaster/
parameters.yaml`` on Windows, else ``~/.config/expmaster/parameters.yaml``.

Lock rules (no "during" category: controllers read parameters at configure
time only): ``fixed`` is editable until the first successful ARM of a session
(the backend latches this via ``lock_fixed``/``unlock_fixed``); ``before`` is
editable in IDLE/READY/COMPLETE/ABORTED and locked in ARMED/RUNNING and ERROR
(until acknowledged); ``read_only`` safety limits are never editable.

Nothing is silently repaired: a broken file keeps schema defaults in memory,
is reported through ``load_issues`` and is never overwritten.
"""

from __future__ import annotations

import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

import yaml

CATEGORY_FIXED = "fixed"
CATEGORY_BEFORE = "before"
CATEGORIES = (CATEGORY_FIXED, CATEGORY_BEFORE)
CATEGORY_LABELS = {CATEGORY_FIXED: "Fixed", CATEGORY_BEFORE: "Before"}
TYPES = ("number", "bool")
RISER_NODES = ("inverted_pendulum", "ankle_wrench")
UI_NODE = "expmaster_ui"
ROS_PARAMS_KEY = "ros__parameters"
ENV_VAR = "EXPMASTER_PARAMETERS_PATH"
UNSUPPORTED_TEXT = "not yet supported by controller"

_EDITABLE_STATES = frozenset({"IDLE", "READY", "COMPLETE", "ABORTED"})
_CUSTOM_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
_BARE_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
PLACEHOLDER_TEXT = "not yet supported by backend"
KEY_ALIASES = {"inverted_pendulum.max_backboard_rate_rad_s": "inverted_pendulum.max_rate_rad_s"}

_SCHEMA_FIELDS = {
    "key", "label", "unit", "type", "default", "min", "max", "category", "group",
    "read_only", "placeholder", "supported", "ros_node", "ros_param", "note",
}
_CUSTOM_FIELDS = {"key", "label", "unit", "type", "default", "min", "max", "category", "group"}

LOCK_FIXED_MSG = "Fixed parameter — locked after the first ARM of this session; use Reset Session to change it"
LOCK_BEFORE_MSG = (
    "Before parameter — locked while a trial is ARMED or RUNNING, or after an ERROR until acknowledged"
)
READ_ONLY_MSG = "safety limit — read-only and cannot be edited from the UI"


@dataclass(frozen=True)
class ParameterDef:
    key: str
    label: str
    unit: str
    type: str
    value: float | bool
    default: float | bool
    minimum: float | None
    maximum: float | None
    category: str
    group: str
    read_only: bool = False
    placeholder: bool = False
    supported: bool = False
    ros_node: str | None = None
    ros_param: str | None = None
    custom: bool = False
    note: str = ""


@dataclass(frozen=True)
class ParameterIssue:
    key: str | None
    message: str

    def format_line(self) -> str:
        return f"{self.key}: {self.message}" if self.key else self.message


@dataclass(frozen=True)
class ParameterAddition:
    """A custom parameter as typed by the researcher (raw text)."""

    key: str
    label: str
    unit: str
    value: object
    minimum: object
    maximum: object
    category: str
    group: str
    type: str = "number"


@dataclass(frozen=True)
class ParameterUpdate:
    values: Mapping[str, object] = field(default_factory=dict)
    added: tuple[ParameterAddition, ...] = ()
    removed: tuple[str, ...] = ()


@dataclass(frozen=True)
class ParameterSnapshot:
    parameters: tuple[ParameterDef, ...]
    load_issues: tuple[ParameterIssue, ...]
    fixed_locked: bool
    editable_categories: frozenset[str]
    source_path: str | None


@dataclass(frozen=True)
class ParameterUpdateResult:
    ok: bool
    issues: tuple[ParameterIssue, ...]
    snapshot: ParameterSnapshot


# --------------------------------------------------------------------- paths


def default_parameters_path() -> Path:
    env = os.environ.get(ENV_VAR)
    if env:
        return Path(env)
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "ExpMaster" / "parameters.yaml"
    return Path.home() / ".config" / "expmaster" / "parameters.yaml"


def custom_schema_path(values_path: Path) -> Path:
    return values_path.with_name("parameters.custom-schema.yaml")


# --------------------------------------------------------------------- locks


def category_editable(category: str, state: object, fixed_locked: bool) -> bool:
    if category not in CATEGORIES:
        return False
    text = str(getattr(state, "value", state))
    if text not in _EDITABLE_STATES:
        return False
    if category == CATEGORY_FIXED and fixed_locked:
        return False
    return True


# ----------------------------------------------------------------- validation


def _finite_number(raw: object, *, allow_text: bool) -> tuple[float | None, str | None]:
    if isinstance(raw, bool):
        return None, "must be a number, not a boolean"
    if isinstance(raw, str):
        if not allow_text:
            return None, f"must be a number, got text {raw!r}"
        try:
            num = float(raw.strip())
        except ValueError:
            return None, f"{raw!r} is not a number"
    elif isinstance(raw, (int, float)):
        num = float(raw)
    else:
        return None, f"must be a number, got {type(raw).__name__}"
    if not math.isfinite(num):
        return None, f"{raw!r} is not a finite number"
    return num, None


def _coerce(d: ParameterDef, raw: object, *, allow_text: bool) -> tuple[object, str | None]:
    if d.type == "bool":
        if isinstance(raw, bool):
            return raw, None
        return None, "must be true or false"
    num, err = _finite_number(raw, allow_text=allow_text)
    if err:
        return None, err
    if d.minimum is not None and num < d.minimum:
        if d.key == "inverted_pendulum.mass":
            return None, "inverted_pendulum.mass must be > 0: turn on 'Use measured mass' or enter the subject mass"
        return None, f"{num:g} is below the minimum {d.minimum:g}"
    if d.maximum is not None and num > d.maximum:
        return None, f"{num:g} is above the maximum {d.maximum:g}"
    return num, None


def _validate_entry(
    raw: object, source: str, *, custom: bool, taken: set[str]
) -> tuple[ParameterDef | None, list[ParameterIssue]]:
    issues: list[ParameterIssue] = []
    if not isinstance(raw, dict):
        return None, [ParameterIssue(None, f"{source}: entry must be a mapping")]
    key = raw.get("key")
    name = str(key) if key is not None else "<missing key>"

    def bad(msg: str) -> None:
        issues.append(ParameterIssue(name, f"{source}: {msg}"))

    allowed = _CUSTOM_FIELDS if custom else _SCHEMA_FIELDS
    for extra in sorted(set(raw) - allowed):
        bad(f"unknown field {extra!r}")
    if not isinstance(key, str):
        bad("key must be text")
        return None, issues
    ptype = raw.get("type")
    if ptype not in TYPES:
        bad(f"type must be one of {TYPES}")
    category = raw.get("category")
    if category not in CATEGORIES:
        bad(f"category must be one of {CATEGORIES}")
    for text_field in ("label", "group"):
        if not isinstance(raw.get(text_field), str) or not raw.get(text_field).strip():
            bad(f"{text_field} must be non-empty text")
    unit = raw.get("unit", "")
    if not isinstance(unit, str):
        bad("unit must be text")
    ros_node = raw.get("ros_node")
    ros_param = raw.get("ros_param")
    supported = bool(raw.get("supported", False))
    read_only = bool(raw.get("read_only", False))
    placeholder = raw.get("placeholder", False)
    if not isinstance(placeholder, bool):
        bad("placeholder must be true or false")
    if placeholder and (supported or ros_node or ros_param):
        bad("placeholder entries cannot have a ROS mapping")
    if custom:
        if not _CUSTOM_KEY_RE.match(key):
            bad("key must match ^[a-z][a-z0-9_]{0,47}$")
        if supported or ros_node or ros_param:
            bad("custom parameters cannot have a ROS mapping")
    else:
        mapped = ros_node in RISER_NODES and bool(ros_param)
        if supported != mapped:
            bad("supported must be true exactly when ros_node and ros_param are set")
        if mapped and key != f"{ros_node}.{ros_param}":
            bad(f"key must be '{ros_node}.{ros_param}'")
        if not mapped and not _BARE_KEY_RE.match(key):
            bad("unmapped key must be snake_case")
    if key in taken:
        bad("duplicate key")
    minimum = maximum = None
    default: object = raw.get("default")
    if ptype == "number":
        default, err = _finite_number(default, allow_text=False)
        if err:
            bad(f"default {err}")
        for bound, label in (("min", "min"), ("max", "max")):
            val, err = _finite_number(raw.get(bound), allow_text=False)
            if err:
                bad(f"{label} {err}")
            elif bound == "min":
                minimum = val
            else:
                maximum = val
        if minimum is not None and maximum is not None:
            if minimum >= maximum:
                bad("min must be less than max")
            elif default is not None and not minimum <= default <= maximum:
                bad("default is outside min..max")
    elif ptype == "bool" and not isinstance(default, bool):
        bad("default must be true or false")
    if issues:
        return None, issues
    return (
        ParameterDef(
            key=key, label=raw["label"].strip(), unit=unit, type=ptype, value=default, default=default,
            minimum=minimum, maximum=maximum, category=category, group=raw["group"].strip(),
            read_only=read_only, placeholder=placeholder, supported=supported, ros_node=ros_node, ros_param=ros_param,
            custom=custom, note=str(raw.get("note", "")),
        ),
        [],
    )


# Bundled schema location; tests point this at a fuller fixture schema.
SCHEMA_PATH = Path(__file__).with_name("parameter_schema.yaml")


_DISABLED_ENTRY = re.compile(r"^\s*#\s*-\s*\{\s*key:\s*([A-Za-z0-9_.]+)\s*,", re.MULTILINE)


def disabled_schema_keys() -> frozenset[str]:
    """Keys of built-in entries commented out (``# - {key: ...``) in the bundled schema."""
    try:
        return frozenset(_DISABLED_ENTRY.findall(SCHEMA_PATH.read_text(encoding="utf-8")))
    except OSError:
        return frozenset()


def load_schema() -> tuple[ParameterDef, ...]:
    path = SCHEMA_PATH
    issues: list[ParameterIssue] = []
    defs: list[ParameterDef] = []
    try:
        doc = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.SafeLoader)
    except (OSError, yaml.YAMLError) as exc:
        raise RuntimeError(f"cannot read bundled schema {path}: {exc}") from exc
    entries = doc.get("parameters") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        raise RuntimeError(f"{path}: 'parameters' must be a list")
    taken: set[str] = set()
    for raw in entries:
        d, found = _validate_entry(raw, path.name, custom=False, taken=taken)
        issues.extend(found)
        if d is not None:
            defs.append(d)
            taken.add(d.key)
    if issues:
        raise RuntimeError("bundled schema invalid:\n" + "\n".join(i.format_line() for i in issues))
    return tuple(defs)


# --------------------------------------------------------------- file parsing


def _flatten(prefix: str, node: object, out: dict[str, object]) -> None:
    if isinstance(node, dict):
        for k, v in node.items():
            _flatten(f"{prefix}.{k}" if prefix else str(k), v, out)
    else:
        out[prefix] = node


def parse_values_document(
    text: str, source: str, defs: tuple[ParameterDef, ...],
    inactive: dict[str, object] | None = None,
    disabled_keys: frozenset[str] = frozenset(),
) -> tuple[dict[str, object], list[ParameterIssue]]:
    """Parse a values file. If ``inactive`` is given, ``expmaster_ui`` values for built-ins
    commented out of parameter_schema.yaml (``disabled_keys``) are kept there verbatim
    instead of being reported, so they survive until re-enabled. Any other unknown key
    is still an error."""
    issues: list[ParameterIssue] = []
    try:
        doc = yaml.load(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as exc:
        return {}, [ParameterIssue(None, f"{source}: not valid YAML ({exc})")]
    if doc is None:
        return {}, []
    if not isinstance(doc, dict):
        return {}, [ParameterIssue(None, f"{source}: top level must be a mapping of node -> {ROS_PARAMS_KEY}")]
    by_key = {d.key: d for d in defs}
    values: dict[str, object] = {}
    for node, body in doc.items():
        if node not in RISER_NODES and node != UI_NODE:
            issues.append(ParameterIssue(str(node), f"{source}: unknown node {node!r}"))
            continue
        if not isinstance(body, dict) or ROS_PARAMS_KEY not in body:
            issues.append(ParameterIssue(str(node), f"{source}: node {node!r} must contain {ROS_PARAMS_KEY}"))
            continue
        if set(body) != {ROS_PARAMS_KEY}:
            extra = sorted(str(k) for k in set(body) - {ROS_PARAMS_KEY})
            issues.append(ParameterIssue(
                str(node), f"{source}: node {node!r} may contain only {ROS_PARAMS_KEY}, found {extra}"))
            continue
        flat: dict[str, object] = {}
        if isinstance(body[ROS_PARAMS_KEY], dict):
            _flatten("", body[ROS_PARAMS_KEY], flat)
        elif body[ROS_PARAMS_KEY] is not None:
            issues.append(ParameterIssue(str(node), f"{source}: {ROS_PARAMS_KEY} of {node!r} must be a mapping"))
            continue
        for name, raw in flat.items():
            key = name if node == UI_NODE else f"{node}.{name}"
            alias = KEY_ALIASES.get(key)
            if alias in by_key:
                if alias.removeprefix(f"{node}.") in flat:
                    continue
                key = alias
            d = by_key.get(key)
            if d is None and node == UI_NODE and inactive is not None and key in disabled_keys:
                if isinstance(raw, (bool, int, float, str)):
                    inactive[key] = raw
                else:
                    issues.append(ParameterIssue(key, f"{source}: inactive value {name!r} must be a scalar"))
                continue
            if d is None or (node == UI_NODE and d.supported):
                issues.append(ParameterIssue(key, f"{source}: unknown parameter {name!r} under {node!r}"))
                continue
            if d.read_only or d.placeholder:
                message = PLACEHOLDER_TEXT if d.placeholder else READ_ONLY_MSG
                issues.append(ParameterIssue(key, f"{source}: {message}; remove it from the file"))
                continue
            val, err = _coerce(d, raw, allow_text=False)
            if err:
                issues.append(ParameterIssue(key, f"{source}: {err}"))
                continue
            values[key] = val
    return values, issues


def parse_custom_schema(
    text: str, source: str, builtin_keys: set[str]
) -> tuple[list[ParameterDef], list[ParameterIssue]]:
    try:
        doc = yaml.load(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as exc:
        return [], [ParameterIssue(None, f"{source}: not valid YAML ({exc})")]
    entries = doc.get("parameters") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        return [], [ParameterIssue(None, f"{source}: 'parameters' must be a list")]
    out: list[ParameterDef] = []
    issues: list[ParameterIssue] = []
    taken = set(builtin_keys)
    for raw in entries:
        d, found = _validate_entry(raw, source, custom=True, taken=taken)
        issues.extend(found)
        if d is not None:
            out.append(d)
            taken.add(d.key)
    return out, issues


# ---------------------------------------------------------------- serializing


def serialize_values(params, inactive: dict[str, object] | None = None) -> dict:
    nodes: dict[str, dict] = {n: {} for n in (*RISER_NODES, UI_NODE)}
    # Preserved values of disabled parameters first; active parameters win on clash.
    nodes[UI_NODE].update(inactive or {})
    for p in params:
        if p.read_only or p.placeholder:
            continue
        value = p.value if p.type == "bool" else float(p.value)
        if p.supported:
            target = nodes[p.ros_node]
            parts = p.ros_param.split(".")
            for part in parts[:-1]:
                target = target.setdefault(part, {})
            target[parts[-1]] = value
        else:
            nodes[UI_NODE][p.key] = value
    return {n: {ROS_PARAMS_KEY: body} for n, body in nodes.items() if body}


def serialize_custom_schema(params) -> dict:
    return {
        "version": 1,
        "parameters": [
            {
                "key": p.key, "label": p.label, "unit": p.unit, "type": p.type,
                "default": p.default if p.type == "bool" else float(p.default),
                **({} if p.type == "bool" else {"min": float(p.minimum), "max": float(p.maximum)}),
                "category": p.category, "group": p.group,
            }
            for p in params
            if p.custom
        ],
    }


def _dump(doc: object, header: str) -> str:
    return header + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8", newline="\n")
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


_VALUES_HEADER = (
    "# Generated by ExpMaster. This is a ROS 2 ros__parameters file; RISER nodes read\n"
    "# their own sections, expmaster_ui holds UI-only values. Edit through the\n"
    "# Parameters tab.\n"
)
_SIDECAR_HEADER = "# Generated by ExpMaster: UI metadata for researcher-added parameters.\n"


# ---------------------------------------------------------------------- store


class ParameterStore:
    """Applied parameters + persistence + validation. ``path=None`` is in-memory only (tests)."""

    def __init__(self, path: Path | None) -> None:
        self._path = Path(path) if path is not None else None
        self._fixed_locked = False
        self._schema = load_schema()
        self._params: tuple[ParameterDef, ...] = self._schema
        self._load_issues: tuple[ParameterIssue, ...] = ()
        self._inactive: dict[str, object] = {}
        if self._path is not None and self._path.exists():
            self._load_from_disk()

    def _load_from_disk(self) -> None:
        assert self._path is not None
        side = custom_schema_path(self._path)
        issues: list[ParameterIssue] = []
        customs: list[ParameterDef] = []
        try:
            if side.exists():
                customs, found = parse_custom_schema(
                    side.read_text(encoding="utf-8"), str(side), {d.key for d in self._schema})
                issues.extend(found)
            text = self._path.read_text(encoding="utf-8") if not issues else None
        except OSError as exc:
            self._load_issues = (ParameterIssue(None, f"could not read {exc.filename or self._path}: {exc}"),)
            return
        if issues:
            self._load_issues = tuple(issues)
            return
        defs = (*self._schema, *customs)
        inactive: dict[str, object] = {}
        values, found = parse_values_document(
            text, str(self._path), defs, inactive, disabled_schema_keys())
        issues.extend(found)
        for c in customs:
            if c.key not in values and not any(i.key == c.key for i in issues):
                issues.append(ParameterIssue(
                    c.key, f"{self._path}: custom parameter {c.key!r} has no value under {UI_NODE}"))
        if issues:
            self._load_issues = tuple(issues)
            return
        self._params = tuple(replace(d, value=values.get(d.key, d.default)) for d in defs)
        self._inactive = inactive

    @property
    def fixed_locked(self) -> bool:
        return self._fixed_locked

    def lock_fixed(self) -> None:
        self._fixed_locked = True

    def unlock_fixed(self) -> None:
        self._fixed_locked = False

    def snapshot(self, state: object) -> ParameterSnapshot:
        return ParameterSnapshot(
            parameters=self._params,
            load_issues=self._load_issues,
            fixed_locked=self._fixed_locked,
            editable_categories=frozenset(
                c for c in CATEGORIES if category_editable(c, state, self._fixed_locked)),
            source_path=str(self._path) if self._path is not None else None,
        )

    def _locked_issue(self, key: str, category: str, state: object) -> ParameterIssue | None:
        if category_editable(category, state, self._fixed_locked):
            return None
        return ParameterIssue(key, LOCK_FIXED_MSG if category == CATEGORY_FIXED else LOCK_BEFORE_MSG)

    def update(self, request: ParameterUpdate, state: object) -> ParameterUpdateResult:
        if self._load_issues:
            where = self._path if self._path is not None else "the parameters file"
            return ParameterUpdateResult(
                False,
                (*self._load_issues,
                 ParameterIssue(None, f"{where} could not be loaded (errors listed above); fix or delete the "
                                      "file and restart ExpMaster — Update will not overwrite it")),
                self.snapshot(state),
            )
        issues: list[ParameterIssue] = []
        current = {d.key: d for d in self._params}
        candidate = dict(current)

        for key in request.removed:
            d = current.get(key)
            if d is None:
                issues.append(ParameterIssue(key, "unknown parameter"))
            elif not d.custom:
                issues.append(ParameterIssue(key, "built-in parameters cannot be removed"))
            else:
                lock = self._locked_issue(key, d.category, state)
                if lock:
                    issues.append(lock)
                else:
                    candidate.pop(key, None)

        for key, raw in request.values.items():
            d = current.get(key)
            if d is None:
                issues.append(ParameterIssue(key, "unknown parameter"))
                continue
            if d.read_only or d.placeholder:
                issues.append(ParameterIssue(key, PLACEHOLDER_TEXT if d.placeholder else READ_ONLY_MSG))
                continue
            lock = self._locked_issue(key, d.category, state)
            if lock:
                issues.append(lock)
                continue
            val, err = _coerce(d, raw, allow_text=True)
            if err:
                issues.append(ParameterIssue(key, err))
            elif key in candidate:
                candidate[key] = replace(d, value=val)

        builtin_keys = {d.key for d in self._schema}
        for add in request.added:
            new = self._validate_addition(add, set(candidate) | builtin_keys | set(self._inactive), state, issues)
            if new is not None:
                candidate[new.key] = new

        if issues:
            return ParameterUpdateResult(False, tuple(issues), self.snapshot(state))
        new_params = tuple(candidate.values())
        err = self._persist(new_params)
        if err:
            return ParameterUpdateResult(False, (err,), self.snapshot(state))
        self._params = new_params
        return ParameterUpdateResult(True, (), self.snapshot(state))

    def _validate_addition(self, add, taken, state, issues) -> ParameterDef | None:
        raw: dict[str, object] = {"key": add.key, "label": add.label, "unit": add.unit,
                                  "type": add.type, "category": add.category, "group": add.group}
        problems: list[ParameterIssue] = []
        if add.type == "number":
            for name, val in (("value", add.value), ("min", add.minimum), ("max", add.maximum)):
                num, err = _finite_number(val, allow_text=True)
                if err:
                    problems.append(ParameterIssue(add.key, f"{name} {err}"))
                raw[{"value": "default"}.get(name, name)] = num
        else:
            raw["default"] = add.value
        if problems:
            issues.extend(problems)
            return None
        d, found = _validate_entry(raw, "custom parameter", custom=True, taken=taken)
        if found:
            issues.extend(ParameterIssue(add.key, i.message.split(": ", 1)[-1]) for i in found)
            return None
        lock = self._locked_issue(add.key, d.category, state)
        if lock:
            issues.append(lock)
            return None
        return d

    def _persist(self, params: tuple[ParameterDef, ...]) -> ParameterIssue | None:
        if self._path is None:
            return None
        path = self._path
        side = custom_schema_path(path)
        old_side = side.read_text(encoding="utf-8") if side.exists() else None
        target = path
        try:
            if any(p.custom for p in params) or old_side is not None:
                target = side
                write_atomic(side, _dump(serialize_custom_schema(params), _SIDECAR_HEADER))
            target = path
            write_atomic(path, _dump(serialize_values(params, self._inactive), _VALUES_HEADER))
        except OSError as exc:
            if target is path:
                try:
                    if old_side is not None:
                        write_atomic(side, old_side)
                    elif side.exists():
                        side.unlink()
                except OSError:
                    pass
            return ParameterIssue(None, f"could not write {target}: {exc}")
        return None
