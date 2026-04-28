# 02 Code Health

- Python files tracked: `385`
- Critical files checked: `polymeteo_unified.py, project_config.py, project_paths.py, project_runtime.py, night_runner.py`
- TODO/FIXME/HACK/XXX hits: `0`
- Missing local import candidates: `0`
- Environment variables used in code: `25`
- Environment variables missing from `.env.example`: `18`

## Critical File Importability

- `polymeteo_unified.py`: FAIL — Traceback (most recent call last):
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/runpy.py", line 197, in _run_module_as_main
    return _run_code(code, main_globals, None,
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/runpy.py", line 87, in _run_code
    exec(code, run_globals)
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/py_compile.py", line 215, in <module>
    sys.exit(main())
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/py_compile.py", line 207, in main
    compile(filename, doraise=True)
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/py_compile.py", line 172, in compile
    importlib._bootstrap_external._write_atomic(cfile, bytecode, mode)
  File "<frozen importlib._bootstrap_external>", line 186, in _write_atomic
PermissionError: [Errno 1] Operation not permitted: '/Users/mac/Library/Caches/com.apple.python/Users/mac/iCloud Drive (архив)/Documents/Погода/polymeteo_unified.cpython-39.pyc.4389773360'
- `project_config.py`: FAIL — Traceback (most recent call last):
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/runpy.py", line 197, in _run_module_as_main
    return _run_code(code, main_globals, None,
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/runpy.py", line 87, in _run_code
    exec(code, run_globals)
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/py_compile.py", line 215, in <module>
    sys.exit(main())
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/py_compile.py", line 207, in main
    compile(filename, doraise=True)
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/py_compile.py", line 172, in compile
    importlib._bootstrap_external._write_atomic(cfile, bytecode, mode)
  File "<frozen importlib._bootstrap_external>", line 186, in _write_atomic
PermissionError: [Errno 1] Operation not permitted: '/Users/mac/Library/Caches/com.apple.python/Users/mac/iCloud Drive (архив)/Documents/Погода/project_config.cpython-39.pyc.4302577712'
- `project_paths.py`: FAIL — Traceback (most recent call last):
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/runpy.py", line 197, in _run_module_as_main
    return _run_code(code, main_globals, None,
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/runpy.py", line 87, in _run_code
    exec(code, run_globals)
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/py_compile.py", line 215, in <module>
    sys.exit(main())
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/py_compile.py", line 207, in main
    compile(filename, doraise=True)
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/py_compile.py", line 172, in compile
    importlib._bootstrap_external._write_atomic(cfile, bytecode, mode)
  File "<frozen importlib._bootstrap_external>", line 186, in _write_atomic
PermissionError: [Errno 1] Operation not permitted: '/Users/mac/Library/Caches/com.apple.python/Users/mac/iCloud Drive (архив)/Documents/Погода/project_paths.cpython-39.pyc.4379942960'
- `project_runtime.py`: FAIL — Traceback (most recent call last):
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/runpy.py", line 197, in _run_module_as_main
    return _run_code(code, main_globals, None,
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/runpy.py", line 87, in _run_code
    exec(code, run_globals)
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/py_compile.py", line 215, in <module>
    sys.exit(main())
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/py_compile.py", line 207, in main
    compile(filename, doraise=True)
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/py_compile.py", line 172, in compile
    importlib._bootstrap_external._write_atomic(cfile, bytecode, mode)
  File "<frozen importlib._bootstrap_external>", line 186, in _write_atomic
PermissionError: [Errno 1] Operation not permitted: '/Users/mac/Library/Caches/com.apple.python/Users/mac/iCloud Drive (архив)/Documents/Погода/project_runtime.cpython-39.pyc.4331036720'
- `night_runner.py`: FAIL — Traceback (most recent call last):
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/runpy.py", line 197, in _run_module_as_main
    return _run_code(code, main_globals, None,
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/runpy.py", line 87, in _run_code
    exec(code, run_globals)
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/py_compile.py", line 215, in <module>
    sys.exit(main())
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/py_compile.py", line 207, in main
    compile(filename, doraise=True)
  File "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/Versions/3.9/lib/python3.9/py_compile.py", line 172, in compile
    importlib._bootstrap_external._write_atomic(cfile, bytecode, mode)
  File "<frozen importlib._bootstrap_external>", line 186, in _write_atomic
PermissionError: [Errno 1] Operation not permitted: '/Users/mac/Library/Caches/com.apple.python/Users/mac/iCloud Drive (архив)/Documents/Погода/night_runner.cpython-39.pyc.4347650096'

## TODO / FIXME / HACK / XXX

- PASS: no markers found.

## Missing Local Imports

- PASS: no obvious missing local imports.

## `.env.example` Coverage

Missing from `.env.example`:
- `ECMWF_AIFS_ENS_MEMBERS`
- `ECMWF_AIFS_RUN_DATES`
- `LTAC_DNS_CONFIG_PATH`
- `LTAC_DNS_DISABLE_CACHE`
- `LTAC_MADIS_FILE`
- `LTAC_MADIS_URL`
- `LTAC_MODEL_CHECKPOINTS_DIR`
- `LTAC_PROVIDER_SOURCE_PATH`
- `LTFM_FETCH_SLEEP`
- `POLYMETEO_DATA_DIR`
- `POLYMETEO_ENABLE_TELEGRAM_LISTENER`
- `POLYMETEO_ENV_FILE`
- `POLYMETEO_LEGACY_SHADOW_DIR`
- `POLYMETEO_LOG_DIR`
- `POLYMETEO_RUNTIME_DIR`
- `SOURCE_PREFLIGHT_LIVE_PROBE`
- `TRADING_TELEGRAM_BOT_TOKEN`
- `TRADING_TELEGRAM_CHAT_ID`

Documented but not statically detected in code:
- `AG2_API_KEY`
- `AG2_BASE_URL`
- `XWEATHER_CLIENT_ID`
- `XWEATHER_CLIENT_SECRET`

## Config / Metadata Validation

- `config/ltac_dns_resolver.json`: PASS — valid
- `config/ltac_dns_resolver_test_unreachable.json`: PASS — valid
- `models/metadata/ltac_data_contracts.json`: PASS — valid
- `models/metadata/intraday_rolling_schema.json`: PASS — valid
- `models/metadata/model_14_meta.json`: PASS — valid
- `models/metadata/ltac_canonical_input_map.json`: PASS — valid
- `models/metadata/feature_schema.json`: PASS — valid
- `config/ltac_data_contracts.yaml`: WATCH — PyYAML not installed; YAML syntax not validated by parser

## Monitoring Freshness

- `monitoring/summary.md`: `fresh` — age=2s size=459
- `monitoring/live_status.csv`: `fresh` — age=2s size=1011
- `monitoring/live_status.json`: `fresh` — age=2s size=3250
- `monitoring/nightly_status.csv`: `old` — age=3788s size=268
- `monitoring/nightly_status.json`: `old` — age=3788s size=360

### monitoring/summary.md excerpt

```text
# Monitoring summary

## Live contour
- Status: **OK**.
- METAR pipeline: `fresh` / `healthy` / `noaa_primary`.
- Non-critical source issues: `0`.
- Preview gate: allow `0`, review `0`, blocked `13`.
- Recent log pressure: errors 15m `6`, tracebacks 60m `0`, nameerrors 60m `0`.
- Reasons: error_lines_15m=6.

## Nightly contour
- Status: **OK**.
- Modules: `26` ok / `0` failed.
- Artifact completeness: `224` / `224` present.
- Reasons: covered cities: 13.

```

## Import Hotspots

- `pathlib` imported in `244` files
- `__future__` imported in `213` files
- `typing` imported in `197` files
- `datetime` imported in `164` files
- `json` imported in `132` files
- `unittest` imported in `118` files
- `csv` imported in `117` files
- `sys` imported in `113` files
- `collections` imported in `69` files
- `scripts` imported in `69` files
- `math` imported in `48` files
- `tempfile` imported in `47` files
- `dataclasses` imported in `38` files
- `statistics` imported in `30` files
- `re` imported in `28` files
- `urllib` imported in `27` files
- `zoneinfo` imported in `27` files
- `project_paths` imported in `25` files
- `os` imported in `21` files
- `argparse` imported in `21` files
- `project_runtime` imported in `20` files
- `time` imported in `18` files
- `project_config` imported in `18` files
- `pandas` imported in `18` files
- `numpy` imported in `14` files
- `subprocess` imported in `10` files
- `project_market_repricing` imported in `10` files
- `hashlib` imported in `9` files
- `project_range_hint` imported in `9` files
- `project_model_signal` imported in `9` files
