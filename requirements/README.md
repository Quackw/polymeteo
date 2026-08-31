# Dependency profiles

`requirements.txt` stays in the repository root as the default runtime set.
Install one of these smaller profiles only when that workflow is needed:

- `dev.txt` — default runtime plus pytest for contributors.
- `herbie-runtime.txt` — minimal Herbie shadow runtime for constrained servers.
- `polymeteo2.txt` — optional Polymeteo 2.0 scientific/shadow stack.
- `live-trading.txt` — optional SDK for the dedicated live executor; installing it
  does not enable live trading.

From the repository root, for example:

```bash
python -m pip install -r requirements/dev.txt
```
