import csv
import sys
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.illustrate_snap_model_boundary_2025 import read_curve, render
from scripts.pilot_earnings_raise_2025 import digest, verify_managed_cache
from scripts.plot_constructed_cliffs import verify_constructed_functions


def test_constructed_earnings_curves():
    result = verify_constructed_functions()
    assert result["a_b_downward_jump_usd"] == 5_000
    assert result["c_continuous_kinks_earnings_usd"] == [30_000, 40_000]
    assert result["c_segment_slopes"] == pytest.approx([0.8, 0.3, 0.8])


@pytest.mark.parametrize(
    ("second_row", "error"),
    [
        ((2025, 1_000, 1_100, 15, 0), None),
        ((2025, 0, 1_100, 15, 0), "Unexpected earnings grid"),
        ((2025, 1_000, "nan", 15, 0), "Nonfinite curve value"),
        ((2025, 1_000, 1_100, 15, 50), "TANF participation changed"),
    ],
)
def test_snap_curve_checks_input_grid_and_values(tmp_path, second_row, error):
    path = tmp_path / "curve.csv"
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            ["year", "employment_income", "household_net_income", "snap", "tanf"]
        )
        writer.writerow([2025, 0, 200, 100, 0])
        writer.writerow(second_row)
    grid = range(0, 2_000, 1_000)
    if error:
        with pytest.raises(ValueError, match=error):
            read_curve(path, grid)
    else:
        assert [row["snap"] for row in read_curve(path, grid)] == [100, 15]


def test_snap_render_refuses_existing_sidecar(tmp_path):
    stem = tmp_path / "figure"
    caption = stem.with_suffix(".caption.md")
    caption.write_text("existing caption")
    with pytest.raises(ValueError, match="Existing figure output"):
        render(Namespace(output_stem=stem))
    assert list(tmp_path.iterdir()) == [caption]
    assert caption.read_text() == "existing caption"


def test_pilot_seals_the_file_selected_by_the_wrapper(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cache = tmp_path / "data" / "synthetic.h5"
    cache.parent.mkdir()
    cache.write_bytes(b"test fixture")
    sha256 = digest(cache)
    artifact = SimpleNamespace(path=cache.name, sha256=sha256)
    verify_managed_cache(cache, artifact, sha256)

    other = tmp_path / cache.name
    other.write_bytes(cache.read_bytes())
    with pytest.raises(RuntimeError, match="bundle's data path"):
        verify_managed_cache(other, artifact, sha256)

    cache.write_bytes(b"changed")
    with pytest.raises(RuntimeError, match="Managed cache hash mismatch"):
        verify_managed_cache(cache, artifact, sha256)
