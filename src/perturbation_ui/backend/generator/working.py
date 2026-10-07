"""Validated session snapshots. Empty variables are allowed and expose only None."""
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType

import numpy as np

from perturbation_ui.backend.generator.draft import DraftLibrary, to_metadata
from perturbation_ui.backend.generator.validation import validate_library_settings, sample_count
from perturbation_ui.backend.library.models import LoadedLibrary


def prepare_working_library(draft: DraftLibrary) -> LoadedLibrary:
    issues = validate_library_settings(draft.sample_rate_hz, draft.duration_s)
    if issues:
        raise ValueError("; ".join(issue.message for issue in issues))
    count = sample_count(draft.sample_rate_hz, draft.duration_s)
    waveforms = {}
    names = set()
    for variable in draft.variables:
        if variable.name.lower() in names:
            raise ValueError("Duplicate variable")
        names.add(variable.name.lower())
        for profile in variable.profiles:
            values = profile.values
            if values.shape != (count,) or not np.isfinite(values).all():
                raise ValueError("Invalid waveform samples")
            if variable.min_value is not None and np.any(values < variable.min_value):
                raise ValueError("Waveform below minimum")
            if variable.max_value is not None and np.any(values > variable.max_value):
                raise ValueError("Waveform above maximum")
            waveforms[variable.name, profile.letter] = values
    metadata = to_metadata(draft, count)
    metadata = replace(metadata, source_name=Path(draft.source_path).name if draft.source_path else "Unsaved library")
    return LoadedLibrary(metadata, MappingProxyType(waveforms))
