# perturbation-ui

## Running

Install the package with its dev dependencies:

```
pip install -e ".[dev]"
```

Launch the ExpMaster desktop application:

```
python -m perturbation_ui
```

Run the test suite:

```
python -m pytest
```

On a headless machine (no display server), set `QT_QPA_PLATFORM=offscreen`
before either command — the test suite already defaults to this in
`tests/conftest.py`, so it works out of the box in CI.

## Research workflow

- In **Generator**, select an existing variable to populate its unit and limits.
  Edit those fields and click **Update Variable**. Existing profile samples are
  preserved; limits that exclude a profile are rejected. Typing a new name
  starts a new variable, as before.
- **Synchronization** configures SyncMs separately from perturbation profiles.
  Load a valid library, set pulse/amplitude parameters, then **Apply & Preview
  SyncMs**. The preview uses the entered duration and library sample rate.
  When enabled, SyncMs is prepared for each trial's full duration and emitted
  on a separate mock channel. It is zero during countdown/rest and after stop.
  Every trial must be longer than twice the sync pulse; invalid timing refuses
  arming. **Disable SyncMs** removes it. Settings are session-only.
- In **Schedule**, **Arm All Trials** asks for confirmation. Cancel leaves the
  experiment unchanged. Confirming starts a three-second countdown, then runs
  every trial from Trial 1 in order, preserving each trial's rest period.
  The library, synchronization settings and schedule remain locked throughout.
  **Disarm** cancels the initial countdown; **ABORT** stops the entire sequence.
  Each trial retains its own record. A later arm repeats the full schedule.

Older generated libraries explicitly declaring SyncMs as a perturbation are
rejected with a message directing the user to Synchronization. Generic CSV
waveforms without generator provenance cannot be classified by signal type.
All execution remains simulated; no physical hardware is connected.
