"""Qt-free per-variable perturbation selection model.

Holds each variable's independent profile choice (PERT-01). A new model starts
with every variable at None (D-02). Allowed profiles are taken per variable
from library metadata only (D-03); selections are keyed by variable, so
(force_x, C) never implies (force_y, C). The model is replaced wholesale when
the library changes, so stale selections cannot survive (D-09). The model backs the
Perturbations browser/previewer only (PERT-07); its selections never feed
execution. Phase 4 compiles the Experiment Schedule instead (PERT-06).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from perturbation_ui.backend.library.models import LibraryMetadata


class SelectionModel:
    """Independent (variable -> profile | None) choices for one loaded library."""

    def __init__(self, metadata: LibraryMetadata) -> None:
        self._order = tuple(v.name for v in metadata.variables)
        self._profiles = {v.name: tuple(v.profiles) for v in metadata.variables}
        self._selected: dict[str, str | None] = dict.fromkeys(self._order)

    @property
    def variables(self) -> tuple[str, ...]:
        return self._order

    def profiles_for(self, variable: str) -> tuple[str, ...]:
        return self._profiles[variable]

    def select(self, variable: str, profile: str | None) -> None:
        allowed = self._profiles[variable]  # KeyError if unknown variable
        if profile is not None and profile not in allowed:
            raise ValueError(f"{variable} has no profile {profile}")
        self._selected[variable] = profile

    def get(self, variable: str) -> str | None:
        return self._selected[variable]

    def selections(self) -> tuple[tuple[str, str | None], ...]:
        return tuple((name, self._selected[name]) for name in self._order)

    def reset(self) -> None:
        self._selected = dict.fromkeys(self._order)
