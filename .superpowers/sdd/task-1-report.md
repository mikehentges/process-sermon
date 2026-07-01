# Task 1 Report: Project Restructure + Config Module

## What Was Implemented

**Step 1 — pyproject.toml rewrite**
- Version bumped to 0.2.0 with updated description.
- Added `flask>=3.0` to runtime dependencies.
- Added `[dependency-groups] dev = ["pytest>=8.0"]`.
- Added `[tool.uv] package = false` (non-package project).
- Added `[tool.pytest.ini_options]` with `pythonpath = ["."]` and `testpaths = ["tests"]`.

**Step 2 — Package skeleton**
- Created `sermon_processor/` package with `__init__.py` (empty).
- Created `sermon_processor/web/js/` directory tree for future Flask UI.
- Created `tests/` with `__init__.py`.
- Deleted `main.py` via `git rm`.

**Step 3 — `sermon_processor/config.py`**
- `CONFIG` dict with all in-file defaults (paths, fonts, positions, quality settings).
- `SAVEABLE_KEYS` list that explicitly excludes audio offset (per-recording value, never persisted).
- `load_saved_config()` merges `~/.sermon_processor.json` over `CONFIG`; silently tolerates missing/corrupt file.
- `save_config()` writes only whitelisted keys.

**Step 4 — `tests/conftest.py`**
- `make_clip()` helper: generates tiny test video via ffmpeg lavfi (testsrc + sine).
- `_probe()`, `format_duration()`, `audio_duration()`, `has_audio()`, `resolution()` ffprobe helpers.
- `clip` fixture: a 6-second synthetic MP4.
- `title_graphic` fixture: 320x240 PNG via Pillow.
- `temp_config` fixture (autouse): redirects all CONFIG paths into `tmp_path` so tests never touch home dir or network share.

**Step 5 — `tests/test_config.py`**
- `test_save_roundtrip_and_offset_never_persisted`: saves config, reads it back, asserts `output_crf` round-trips and `default_audio_offset_ms` is absent.
- `test_load_merges_over_defaults`: writes a JSON override, calls `load_saved_config()`, asserts `CONFIG["output_crf"]` updated to 30.

## Test Results

```
============================= test session starts ==============================
platform darwin -- Python 3.11.12, pytest-9.1.1, pluggy-1.6.0
collected 2 items

tests/test_config.py::test_save_roundtrip_and_offset_never_persisted PASSED
tests/test_config.py::test_load_merges_over_defaults PASSED

============================== 2 passed in 0.34s
```

## Files Changed

| File | Action |
|------|--------|
| `pyproject.toml` | Modified |
| `main.py` | Deleted (git rm) |
| `sermon_processor/__init__.py` | Created (empty) |
| `sermon_processor/config.py` | Created |
| `tests/__init__.py` | Created (empty) |
| `tests/conftest.py` | Created |
| `tests/test_config.py` | Created |
| `uv.lock` | Updated (Flask + pytest added) |

## Commit

`eed5431` — Restructure to uv package + extract config module

## Self-Review

**Completeness:** All brief steps executed in order. pyproject.toml matches spec exactly. CONFIG keys match spec. SAVEABLE_KEYS excludes audio offset. Both tests from brief are present verbatim.

**YAGNI:** No extra keys added to CONFIG or SAVEABLE_KEYS. `sermon_processor/web/js/` directory created as spec requires (Step 2 `mkdir -p`) but no placeholder files added — directory tree is sufficient.

**Test hygiene:** `temp_config` is `autouse=True`, so every test (including future tasks) automatically gets isolated paths. Tests are independent — `test_load_merges_over_defaults` writes its own JSON rather than relying on a prior `save_config()` call.

**Pristine output:** No stray files, no leftover intermediates.

**Concerns:** None. Implementation is straightforward and matches brief exactly.

## Fix: temp_config CONFIG snapshot/restore

**Problem:** The `temp_config` fixture only used `monkeypatch.setitem` for five path keys. A test calling `load_saved_config()` would mutate other keys (e.g. `output_crf`) via `CONFIG.update(...)`, and monkeypatch would not reverse those changes, leaking state across tests.

**Fix applied (`tests/conftest.py`):** Added a full dict snapshot before the monkeypatch redirects and a `yield`-based teardown that restores it:

```python
snapshot = dict(CONFIG)
# ... existing monkeypatch.setitem calls ...
yield
CONFIG.clear()
CONFIG.update(snapshot)
```

**Command run:**
```
uv run pytest tests/test_config.py -v
```

**Output:**
```
============================= test session starts ==============================
platform darwin -- Python 3.11.12, pytest-9.1.1, pluggy-1.6.0
collected 2 items

tests/test_config.py::test_save_roundtrip_and_offset_never_persisted PASSED
tests/test_config.py::test_load_merges_over_defaults PASSED

============================== 2 passed in 0.13s
```
