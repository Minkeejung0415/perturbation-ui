"""Named limits and fixed names for library validation.

Consumers import the module (`from perturbation_ui.backend.library import
limits`) and read `limits.X` at call time, so tests can monkeypatch small
caps instead of building real zip bombs (D-22).
"""

from __future__ import annotations

# Zip-bomb guard (D-22): maximum number of entries in one archive. Far above a
# realistic lab library (one manifest plus one CSV per variable).
MAX_ARCHIVE_ENTRIES = 1_000

# Zip-bomb guard (D-22): cap on the sum of declared uncompressed entry sizes.
# 12 variables x 1 kHz x 60 s x 6 profiles is roughly 52 MB of CSV text.
MAX_TOTAL_UNCOMPRESSED_BYTES = 256 * 1024 * 1024

# Zip-bomb guard (D-22, WR-04): cap on any single entry's declared uncompressed
# size. A realistic CSV is a few MB; 64 MiB is generous yet bounds the Python
# lists built from one file.
MAX_ENTRY_UNCOMPRESSED_BYTES = 64 * 1024 * 1024

# Zip-bomb / YAML-alias guard (D-22): cap on the declared manifest size.
MAX_MANIFEST_BYTES = 1 * 1024 * 1024

# CSV blank lines tolerated (beyond the sample count) before parsing stops, so
# a file of millions of empty lines cannot be materialized (WR-04).
MIN_BLANK_LINE_ALLOWANCE = 1_000

# Profile IDs are single uppercase ASCII letters (D-21), matched
# case-sensitively against CSV headers; this also excludes "None".
PROFILE_ID_PATTERN = r"^[A-Z]$"

# N = round(sample_rate_hz x duration_s) must be a whole number of samples
# (D-20); products further than this relative tolerance from N are rejected.
SAMPLE_COUNT_REL_TOL = 1e-9

# Compiled-plan memory guard (Phase 4): 8 bytes x (variables + 1 time axis) x
# total samples over all trials. Documented scale of 12 variables x 1 kHz x
# 60 s x 50 trials is about 300 MB; exceeding the cap is rejected, never
# truncated.
MAX_PLAN_BYTES = 1024 * 1024 * 1024

# Exact, case-sensitive manifest file name (D-18).
MANIFEST_FILENAME = "manifest.yaml"

# OS metadata that is ignored when locating the manifest and checking for
# unreferenced CSVs; such entries still go through every safety check.
IGNORED_METADATA_DIRS = frozenset({"__MACOSX"})
IGNORED_METADATA_FILES = frozenset({"Thumbs.db", "desktop.ini"})
