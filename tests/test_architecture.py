"""Architecture guard: UI code may only reach the backend through `BackendInterface`.

Mechanical enforcement of UISH-03 and the CLAUDE.md architecture boundary.
Every `.py` file under `src/perturbation_ui/` is parsed with `ast.parse` and
walked with `ast.walk` over `ast.Import`/`ast.ImportFrom` nodes — never a
substring search over raw file text, so a comment or docstring that merely
*mentions* a banned name (e.g. explaining this very rule) can neither trip
nor satisfy the gate. This guard stays in the suite for every later phase.
"""

from __future__ import annotations

import ast
import pathlib

# Resolved relative to this test file, not the pytest invocation cwd (works
# regardless of where pytest is run from).
SRC_ROOT = pathlib.Path(__file__).parent.parent / "src"
PACKAGE_ROOT = SRC_ROOT / "perturbation_ui"

# Top-level ROS 2 / rclpy-ecosystem module names that must never be imported
# by UI-facing code (widgets/, main_window.py).
_BANNED_ROS2_TOP_LEVEL = {
    "rclpy",
    "rosidl_runtime_py",
    "rosidl_parser",
    "std_msgs",
    "sensor_msgs",
    "geometry_msgs",
    "builtin_interfaces",
    "ros2cli",
    "ament_index_python",
}


def _iter_python_files(root: pathlib.Path) -> list[pathlib.Path]:
    return sorted(root.rglob("*.py"))


def _module_dotted_path(file_path: pathlib.Path) -> list[str]:
    """Return the dotted-path parts of `file_path`, e.g. ["perturbation_ui", "widgets", "status_banner"]."""
    rel = file_path.relative_to(SRC_ROOT)
    parts = list(rel.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return parts


def _resolved_import_names(file_path: pathlib.Path) -> set[str]:
    """Return every dotted name this file imports, absolute and relative-resolved.

    Absolute imports resolve to their literal dotted path (e.g.
    "perturbation_ui.backend.mock_backend" or "rclpy"). Relative imports
    (`from . import x`, `from ..backend import mock_backend`, etc.) are
    resolved against the importing module's own package location so they
    are indistinguishable from an equivalent absolute import for guard
    purposes.
    """
    source = file_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(file_path))

    module_parts = _module_dotted_path(file_path)
    package_parts = module_parts[:-1]  # the package containing this module

    names: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                base_parts = package_parts
                extra_up = node.level - 1
                if extra_up:
                    base_parts = base_parts[: len(base_parts) - extra_up] if len(base_parts) >= extra_up else []
                base = ".".join(base_parts)
                if node.module:
                    resolved_base = f"{base}.{node.module}" if base else node.module
                else:
                    resolved_base = base
                if resolved_base:
                    names.add(resolved_base)
                for alias in node.names:
                    combined = f"{resolved_base}.{alias.name}" if resolved_base else alias.name
                    names.add(combined)
            else:
                if node.module:
                    names.add(node.module)
                    for alias in node.names:
                        names.add(f"{node.module}.{alias.name}")
    return names


def _top_level(name: str) -> str:
    return name.split(".", 1)[0]


def test_no_ros2_imports_anywhere_in_ui():
    ui_files = [
        f
        for f in _iter_python_files(PACKAGE_ROOT / "widgets")
    ]
    ui_files.append(PACKAGE_ROOT / "main_window.py")

    offenders: list[str] = []
    for file_path in ui_files:
        imported = _resolved_import_names(file_path)
        banned_hits = {_top_level(name) for name in imported} & _BANNED_ROS2_TOP_LEVEL
        for hit in banned_hits:
            offenders.append(f"{file_path.relative_to(SRC_ROOT.parent)} imports banned ROS 2 module '{hit}'")

    assert not offenders, "ROS 2 imports found in UI code:\n" + "\n".join(offenders)


def test_widgets_never_import_a_concrete_backend():
    offenders: list[str] = []
    for file_path in _iter_python_files(PACKAGE_ROOT / "widgets"):
        imported = _resolved_import_names(file_path)
        if any(name == "perturbation_ui.backend.mock_backend" or name.endswith(".mock_backend") for name in imported):
            offenders.append(f"{file_path.relative_to(SRC_ROOT.parent)} imports mock_backend directly")

    assert not offenders, "widgets/ modules must never import a concrete backend:\n" + "\n".join(offenders)


def test_mock_backend_imported_only_by_composition_root():
    importers: set[str] = set()
    for file_path in _iter_python_files(PACKAGE_ROOT):
        imported = _resolved_import_names(file_path)
        if any(name == "perturbation_ui.backend.mock_backend" or name.endswith(".mock_backend") for name in imported):
            rel = file_path.relative_to(SRC_ROOT.parent).as_posix()
            importers.add(rel)

    assert importers == {"src/perturbation_ui/main.py"}, (
        f"mock_backend must be imported only by the composition root, found: {sorted(importers)}"
    )


def test_selection_model_imported_only_by_perturbations_tab():
    target = "perturbation_ui.backend.selection"
    importers: set[str] = set()
    for file_path in _iter_python_files(PACKAGE_ROOT):
        rel = file_path.relative_to(SRC_ROOT.parent).as_posix()
        if rel == "src/perturbation_ui/backend/selection.py":
            continue
        if any(n == target or n.startswith(target + ".") for n in _resolved_import_names(file_path)):
            importers.add(rel)

    expected = {"src/perturbation_ui/widgets/tabs/perturbations_tab.py"}
    assert importers == expected, (
        "backend.selection (browser selection) must never feed execution; unexpected importers: "
        f"{sorted(importers - expected)}"
    )


def test_backend_package_is_qt_free():
    offenders: list[str] = []
    for file_path in _iter_python_files(PACKAGE_ROOT / "backend"):
        imported = _resolved_import_names(file_path)
        if any(_top_level(name) == "PySide6" for name in imported):
            offenders.append(f"{file_path.relative_to(SRC_ROOT.parent)} imports PySide6")

    assert not offenders, "backend/ package must stay Qt-free:\n" + "\n".join(offenders)


_LIBRARY_BANNED_NAMES = {
    "extract",
    "extractall",
    "TemporaryDirectory",
    "mkdtemp",
    "NamedTemporaryFile",
    "safe_load",
    "full_load",
    "unsafe_load",
    "safe_load_all",
    "load_all",
}


def _banned_name_offenders(files: list[pathlib.Path]) -> list[str]:
    """Banned-name and unsafe ``yaml.load`` uses across ``files`` (AST walk, never text search)."""
    offenders: list[str] = []
    for file_path in files:
        tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
        rel = file_path.relative_to(SRC_ROOT.parent).as_posix()
        for node in ast.walk(tree):
            name = node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else None
            if name in _LIBRARY_BANNED_NAMES:
                offenders.append(f"{rel}:{node.lineno} uses '{name}'")
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "load"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "yaml"
                and not any(kw.arg == "Loader" for kw in node.keywords)
            ):
                offenders.append(f"{rel}:{node.lineno} calls yaml.load without Loader=")
    return offenders


def test_library_service_never_extracts_or_loads_unsafe_yaml():
    library_files = _iter_python_files(PACKAGE_ROOT / "backend" / "library")
    assert len(library_files) >= 6, (
        f"library guard only discovered {len(library_files)} modules — the glob may be silently matching nothing"
    )

    offenders = _banned_name_offenders(library_files)

    assert not offenders, (
        "library service must never extract archives, create temp files, or use a non-strict YAML loader:\n"
        + "\n".join(offenders)
    )


_GENERATOR_ROOT = PACKAGE_ROOT / "backend" / "generator"
_GENERATOR_FORBIDDEN = (
    "perturbation_ui.widgets",
    "perturbation_ui.backend.mock_backend",
    "perturbation_ui.backend.selection",
)


def test_generator_package_is_qt_and_widget_free():
    offenders: list[str] = []
    for file_path in _iter_python_files(_GENERATOR_ROOT):
        rel = file_path.relative_to(SRC_ROOT.parent).as_posix()
        for name in _resolved_import_names(file_path):
            if _top_level(name) == "PySide6":
                offenders.append(f"{rel} imports PySide6")
            elif any(name == bad or name.startswith(bad + ".") for bad in _GENERATOR_FORBIDDEN) or name.endswith(
                ".mock_backend"
            ):
                offenders.append(f"{rel} imports {name}")
    assert not offenders, "backend/generator must stay Qt-free and widget-free:\n" + "\n".join(sorted(offenders))


def test_scipy_only_in_generator_backend():
    importers = {
        f.relative_to(SRC_ROOT.parent).as_posix()
        for f in _iter_python_files(PACKAGE_ROOT)
        if any(_top_level(name) == "scipy" for name in _resolved_import_names(f))
    }
    assert importers, "no src file imports scipy — the guard may be silently matching nothing"
    allowed_prefix = "src/perturbation_ui/backend/generator/"
    stray = sorted(f for f in importers if not f.startswith(allowed_prefix))
    assert not stray, f"scipy may only be imported under backend/generator, found: {stray}"
    ui_files = _iter_python_files(PACKAGE_ROOT / "widgets") + [PACKAGE_ROOT / "main_window.py"]
    ui_hits = [
        f.relative_to(SRC_ROOT.parent).as_posix()
        for f in ui_files
        if any(_top_level(name) == "scipy" for name in _resolved_import_names(f))
    ]
    assert not ui_hits, f"UI code must not import scipy: {ui_hits}"


def test_library_never_imports_generator():
    target = "perturbation_ui.backend.generator"
    offenders = [
        f.relative_to(SRC_ROOT.parent).as_posix()
        for f in _iter_python_files(PACKAGE_ROOT / "backend" / "library")
        if any(n == target or n.startswith(target + ".") for n in _resolved_import_names(f))
    ]
    assert not offenders, f"backend/library must never import backend.generator: {offenders}"


def test_generator_guard_discovers_modules():
    names = {f.name for f in _iter_python_files(_GENERATOR_ROOT)}
    required = {"validation.py", "signals.py", "draft.py", "writer.py", "__init__.py"}
    assert required <= names, f"generator guard is missing modules: {sorted(required - names)}"


def test_generator_never_extracts_or_loads_unsafe_yaml():
    files = _iter_python_files(_GENERATOR_ROOT)
    assert files, "generator guard discovered no modules"
    offenders = _banned_name_offenders(files)
    assert not offenders, (
        "generator must never extract archives, create temp files, or use a non-strict YAML loader:\n"
        + "\n".join(offenders)
    )


def test_guard_covers_every_ui_module():
    discovered = _iter_python_files(PACKAGE_ROOT)
    assert len(discovered) >= 6, (
        f"architecture guard only discovered {len(discovered)} modules under "
        f"{PACKAGE_ROOT} — the glob may be silently matching nothing"
    )


_COMPILER_BANNED_TOP_LEVEL = {"PySide6", "os", "io", "pathlib", "zipfile", "csv", "yaml", "shutil", "tempfile"}
_COMPILER_BANNED_PREFIXES = (
    "perturbation_ui.widgets",
    "perturbation_ui.main_window",
    "perturbation_ui.backend.mock_backend",
    "perturbation_ui.backend.selection",
    "perturbation_ui.backend.generator",
    "perturbation_ui.backend.library.loader",
    "perturbation_ui.backend.library.archive",
    "perturbation_ui.backend.library.manifest",
    "perturbation_ui.backend.library.waveforms",
)


def test_compiler_is_io_free():
    compiler = PACKAGE_ROOT / "backend" / "compiler.py"
    assert compiler.exists(), "backend/compiler.py is missing"
    offenders: list[str] = []
    for name in _resolved_import_names(compiler):
        top = _top_level(name)
        if (
            top in _COMPILER_BANNED_TOP_LEVEL
            or top in _BANNED_ROS2_TOP_LEVEL
            or any(name == bad or name.startswith(bad + ".") for bad in _COMPILER_BANNED_PREFIXES)
        ):
            offenders.append(f"imports {name}")
    for node in ast.walk(ast.parse(compiler.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open":
            offenders.append(f"calls open() at line {node.lineno}")
    assert not offenders, "backend/compiler.py must stay Qt-free and I/O-free:\n" + "\n".join(sorted(offenders))


_EXPERIMENT_ROOT = PACKAGE_ROOT / "backend" / "experiment"
_EXPERIMENT_BANNED_TOP_LEVEL = (
    _COMPILER_BANNED_TOP_LEVEL | {"time", "threading", "asyncio"} | _BANNED_ROS2_TOP_LEVEL
)


def test_experiment_engine_is_clock_injected_and_io_free():
    files = _iter_python_files(_EXPERIMENT_ROOT)
    assert len(files) >= 5, (
        f"experiment guard only discovered {len(files)} modules — the glob may be silently matching nothing"
    )
    offenders: list[str] = []
    for file_path in files:
        rel = file_path.relative_to(SRC_ROOT.parent).as_posix()
        for name in _resolved_import_names(file_path):
            if _top_level(name) in _EXPERIMENT_BANNED_TOP_LEVEL or any(
                name == bad or name.startswith(bad + ".") for bad in _COMPILER_BANNED_PREFIXES
            ):
                offenders.append(f"{rel} imports {name}")
        for node in ast.walk(ast.parse(file_path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open":
                offenders.append(f"{rel}:{node.lineno} calls open()")
    assert not offenders, (
        "backend/experiment must use the injected clock and stay Qt-, I/O- and ROS 2-free:\n"
        + "\n".join(sorted(offenders))
    )


_MOCK_TEST_HOOKS = {"inject_fault", "commanded_output"}


def test_fault_hook_never_referenced_by_ui():
    ui_files = _iter_python_files(PACKAGE_ROOT / "widgets") + [
        PACKAGE_ROOT / "main_window.py",
        PACKAGE_ROOT / "main.py",
    ]
    assert len(ui_files) >= 6, "UI hook guard discovered too few modules"
    offenders: list[str] = []
    for file_path in ui_files:
        rel = file_path.relative_to(SRC_ROOT.parent).as_posix()
        for node in ast.walk(ast.parse(file_path.read_text(encoding="utf-8"))):
            name = node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else None
            if name in _MOCK_TEST_HOOKS:
                offenders.append(f"{rel}:{node.lineno} uses '{name}'")
    assert not offenders, (
        "MockBackend test hooks (inject_fault, commanded_output) must never be used by UI code:\n"
        + "\n".join(offenders)
    )


def test_experiment_controller_imported_only_by_mock_backend():
    target = "perturbation_ui.backend.experiment.controller"
    importers: set[str] = set()
    for file_path in _iter_python_files(PACKAGE_ROOT):
        if file_path == _EXPERIMENT_ROOT / "controller.py":
            continue
        if any(n == target or n.startswith(target + ".") for n in _resolved_import_names(file_path)):
            importers.add(file_path.relative_to(SRC_ROOT.parent).as_posix())
    assert importers == {"src/perturbation_ui/backend/mock_backend.py"}, (
        f"backend.experiment.controller must be imported only by the mock backend, found: {sorted(importers)}"
    )


_ROS_IMPORT_ALLOWED = {
    "src/perturbation_ui/backend/riser/ros_port.py",
}


def test_ros_imported_only_by_ros_ports():
    banned = _BANNED_ROS2_TOP_LEVEL | {"rcl_interfaces", "controller_manager_msgs", "std_srvs", "rosgraph_msgs", "control_msgs"}
    importers = set()
    for path in _iter_python_files(PACKAGE_ROOT):
        if any(_top_level(name) in banned for name in _resolved_import_names(path)):
            importers.add(path.relative_to(SRC_ROOT.parent).as_posix())
    assert importers and importers <= _ROS_IMPORT_ALLOWED


def test_widgets_never_import_backend_riser():
    files = _iter_python_files(PACKAGE_ROOT / "widgets") + [PACKAGE_ROOT / "main_window.py"]
    assert files
    for path in files:
        assert not any(name == "perturbation_ui.backend.riser" or name.startswith("perturbation_ui.backend.riser.")
            for name in _resolved_import_names(path)), path


def test_riser_package_never_imports_mock_backend_or_controller():
    files = _iter_python_files(PACKAGE_ROOT / "backend/riser")
    assert files
    for path in files:
        for name in _resolved_import_names(path):
            assert not any(name == prefix or name.startswith(prefix + ".") for prefix in
                ("perturbation_ui.backend.mock_backend", "perturbation_ui.backend.experiment.controller")), path


def test_riser_never_uses_shell_true():
    files = _iter_python_files(PACKAGE_ROOT / "backend/riser")
    assert files
    for path in files:
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(call, ast.Call):
                assert not any(keyword.arg == "shell" and isinstance(keyword.value, ast.Constant)
                    and keyword.value.value is True for keyword in call.keywords), path

def test_riser_never_auto_trusts_ssh_hosts():
    from pathlib import Path

    directory = Path(__file__).resolve().parents[1] / "src" / "perturbation_ui" / "backend" / "riser"
    for path in directory.glob("*.py"):
        assert not {"AutoAddPolicy", "WarningPolicy"} & set(
            token.id for token in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(token, ast.Name)
        )
        assert not {"AutoAddPolicy", "WarningPolicy"} & set(
            token.attr for token in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(token, ast.Attribute)
        )


_COMMISSIONING_OWNER = "backend/riser/remote_bringup.py"


def _files_with_commissioning_literal():
    from pathlib import Path

    directory = Path(__file__).resolve().parents[1] / "src" / "perturbation_ui"
    found = set()
    for path in directory.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if any("commissioning_disabled:=" in node.value for node in ast.walk(tree)
               if isinstance(node, ast.Constant) and isinstance(node.value, str)):
            found.add(path.relative_to(directory).as_posix())
    return found


def test_ui_never_builds_commissioning_override():
    assert _files_with_commissioning_literal() <= {_COMMISSIONING_OWNER}


def test_only_remote_bringup_builds_commissioning_argument():
    assert _files_with_commissioning_literal() == {_COMMISSIONING_OWNER}
