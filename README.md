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