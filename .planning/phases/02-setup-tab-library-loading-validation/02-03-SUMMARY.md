---
phase: 02-setup-tab-library-loading-validation
plan: 03
subsystem: backend-library
tags: [zipfile, security, zip-slip, zip-bomb, validation, tdd]

# Dependency graph
requires:
  - phase: 02-setup-tab-library-loading-validation
    provides: "02-01 frozen archive contracts (ArchiveListing, inspect_archive, read_members, entry_name_problem, limits)"
provides:
  - Complete Stage A safety gate in inspect_archive (count cap, per-entry name/encryption/symlink/duplicate checks, uncompressed-total cap, manifest-size cap)
  - Misnamed-manifest hint (wrong case or .yml) at the candidate manifest location
  - LIB-06 hostile-archive test matrix built in tmp_path with monkeypatched caps
affects: [02-04 manifest schema, 02-05 CSV validation, 02-06 Setup tab issue display]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Stage A uses central-directory metadata only; rejection before any member read"
    - "Entry-count cap short-circuits to bound issue count (T-02-10)"
    - "Test-local byte-patch helpers for encrypted / Deflate64 / CRC-corrupt archives"

key-files:
  created:
    - .planning/phases/02-setup-tab-library-loading-validation/02-03-SUMMARY.md
  modified:
    - src/perturbation_ui/backend/library/archive.py
    - tests/test_library_archive.py

key-decisions:
  - "Misnamed-manifest hint matches both manifest.yaml and manifest.yml case-insensitively, only among direct children of the candidate location"
  - "Symlink check applies S_ISLNK(external_attr >> 16) regardless of create_system"

patterns-established:
  - "Stage A issues all carry file=source_name; NUL rendered as \\x00 in entry names"

requirements-completed: [LIB-02, LIB-06, LIB-08]

# Metrics
duration: 6min
completed: 2026-09-28
---

# Phase 2 Plan 03: Archive Stage A Safety Gate Summary

**`inspect_archive` now rejects zip-slip names, symlinks, encrypted and duplicate entries, and archives over the entry-count / uncompressed-size / manifest-size caps — all from central-directory metadata before a single member byte is read — and hints at misnamed manifests instead of accepting them.**

## Performance

- **Duration:** ~6 min
- **Started:** 2026-09-28T11:48:00-07:00
- **Completed:** 2026-09-28T11:54:00-07:00
- **Tasks:** 2
- **Files modified:** 2

## Accomplishments

- Stage A order implemented verbatim: entry-count cap (single issue, stops) → per-entry name problem / encrypted flag / symlink → duplicates (once per name) → declared uncompressed total → return if any issue → manifest location with misnamed hint → manifest size cap.
- Caps read as `limits.MAX_ARCHIVE_ENTRIES`, `limits.MAX_TOTAL_UNCOMPRESSED_BYTES`, `limits.MAX_MANIFEST_BYTES` at call time.
- Every entry is checked — including directories, OS metadata, and entries the manifest never references (`../evil.txt`).
- `read_members` exception tuple already covered `KeyError, BadZipFile, NotImplementedError, RuntimeError, OSError, EOFError, zlib.error`; unchanged.
- No extract/extractall/zipfile.Path/tempfile; no name rewriting. Frozen 02-01 contracts untouched.

## Task Commits

1. **Task 1: RED — special-archive helpers and failing Stage A safety tests** - `281608e` (test)
2. **Task 2: GREEN — Stage A safety gate** - `abeaa29` (feat)

No refactor commit was needed.

## Files Created/Modified

- `src/perturbation_ui/backend/library/archive.py` - `_entry_issues`, `_candidate_dir`, `_misnamed_manifest`, `_shown`; caps and hint inside `inspect_archive`
- `tests/test_library_archive.py` - helpers `raw_zipinfo`, `symlink_zipinfo`, `write_duplicate_entry`, `patch_first_entry_flag`, `patch_first_entry_method`, `corrupt_stored_payload`; 23 new containment/structural/no_repair tests (54 total in file)

## Decisions Made

See `key-decisions` in frontmatter.

## Deviations from Plan

None - plan executed exactly as written. Two small test additions beyond the listed cases: duplicates written twice more are still reported once, and `MANIFEST.YAML` is covered by the case-insensitive hint.

## TDD Gate Compliance

RED `test(02-03)` `281608e`: 19 new tests failed on assertions (slip/symlink/duplicate/encrypted/caps/hint/no-read accepted or unhinted). Four new tests passed during RED — truncated ZIP, Deflate64, CRC mismatch, and misnamed-manifest-never-loaded — because 02-01's `read_members` exception mapping and exact-name manifest lookup already handled them; they are regression coverage for LIB-02, not new behaviour. GREEN `feat(02-03)` `abeaa29` follows.

## Known Stubs

None in this plan's files. (02-04/02-05 placeholders in manifest.py/waveforms.py are owned by those plans.)

## Issues Encountered

- NUL-containing entry names cannot reach `inspect_archive` via a real archive: CPython's `ZipInfo` truncates names at the first NUL when reading the central directory. NUL rendering (`\x00`) is therefore defensive and not archive-tested.

## Verification

- `python -m pytest tests/test_library_archive.py tests/test_library_loader.py tests/test_architecture.py -q` → green
- `python -m pytest` → 130 passed
- `rg "extractall\(|\.extract\(|zipfile\.Path|tempfile|from .*limits import MAX_" archive.py` → no matches
- `archive.py` contains `S_ISLNK`, `limits.MAX_*` reads, and `entry_name_problem(` applied to every `ZipInfo`

## Next Phase Readiness

02-04/02-05 can rely on Stage A guaranteeing safe, unique, unencrypted, size-bounded entries before manifest/CSV parsing.

## Self-Check: PASSED
