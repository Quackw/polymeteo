# Conda environments

- `environment.yml` is the full Herbie research environment.
- `environment-herbie-runtime.yml` is the smaller server/shadow environment.

Create an environment from the repository root:

```bash
conda env create -f deploy/conda/environment.yml
```

These files define environments only; they do not start Polymeteo or enable
live trading.
