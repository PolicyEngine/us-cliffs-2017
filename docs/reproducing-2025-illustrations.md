# Reproducing the earnings and household illustrations

Run the commands below from the repository root. Use separate Python 3.14.7 environments for plotting and modeling.

## Figures

Both plotting lockfiles pin the same dependencies. The commands below write figures, captions and provenance. Use a fresh output location. The published figures use DejaVu Sans. The renderers select Inter when it is installed and DejaVu Sans otherwise.

```sh
uv venv --no-project --python 3.14.7 /tmp/cliffs-plot-env
uv pip install --python /tmp/cliffs-plot-env/bin/python --require-hashes --only-binary :all: \
  -r figures/constructed_cliffs.requirements.txt
/tmp/cliffs-plot-env/bin/python -I scripts/plot_constructed_cliffs.py --output-dir /tmp/cliffs-constructed
/tmp/cliffs-plot-env/bin/python -I scripts/illustrate_snap_model_boundary_2025.py render \
  --base-csv results/household_snap_nonparticipation_2025.csv \
  --zoom-csv results/snap_model_boundary_zoom_2025.csv \
  --output-stem /tmp/cliffs-snap/snap_model_boundary_2025
```

The SNAP figure uses the checked-in hypothetical curves. Its dollar values describe the pinned model, and its fiscal-year attribution is inferred from annual totals. Texas's published categorical limit and the model's applied limit differ.

## Household calculations

The wrapper fetches the public US release manifest during import. The hypothetical calculations use no population dataset.

```sh
uv venv --no-project --python 3.14.7 /tmp/cliffs-model-env
uv pip sync --python /tmp/cliffs-model-env/bin/python --require-hashes --only-binary :all: \
  requirements/household-curves-2025.lock
/tmp/cliffs-model-env/bin/python -I scripts/calculate_household_curves_2025.py \
  --config examples/household_curves_2025.json --scenario single_parent \
  --csv /tmp/cliffs-parent.csv --receipt /tmp/cliffs-parent.json
/tmp/cliffs-model-env/bin/python -I scripts/illustrate_snap_model_boundary_2025.py compute-zoom \
  --config examples/snap_model_boundary_zoom_2025.json \
  --csv /tmp/cliffs-zoom.csv --receipt /tmp/cliffs-zoom.json
```

Use `--scenario single_adult` with the first configuration for the adult curve. Use `--config examples/household_snap_nonparticipation_2025.json --scenario single_parent` for the coarse TANF nonparticipation curve. Give each run its own CSV and receipt paths. Keep full receipts outside the repository.

## Managed DC pilot

Use the modeling environment and a private working directory with the bundle's existing certified `data/populace_us_2024.h5` cache. Create a private JSON execution manifest with these fields.

| Field | Value |
| --- | --- |
| `working_directory` | Absolute path to the private working directory |
| `managed_cache` | Path to the certified HDF5 file under that working directory's `data/` |
| `inputs_sha256` | SHA-256 of `experiments/earnings_raise_2025.inputs.json` at the revision being run |
| `source_seals` | Nonempty array of objects with `path` and `sha256` for the sources being sealed, including the pilot script |
| `output_directory` | Absolute path to an existing private output directory |
| `run_id` | Run identifier used to name the simulation branch |

From the private working directory, run `/tmp/cliffs-model-env/bin/python -I <repo>/scripts/pilot_earnings_raise_2025.py --inputs <repo>/experiments/earnings_raise_2025.inputs.json --execution-manifest <manifest-path> --output <output-directory>/pilot.json` with absolute paths. The pilot reports engineering diagnostics for the closed cohort. Keep the execution manifest and results outside the repository.
