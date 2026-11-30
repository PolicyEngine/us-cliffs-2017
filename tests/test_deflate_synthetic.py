"""Exercise household splits with in-memory PolicyEngine datasets."""

import numpy as np
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st
from policyengine_us.data.dataset_schema import USSingleYearDataset

from cliffs2017.deflate import household_draws, partition, subsample

GROUPS = ("tax_unit", "spm_unit", "family", "marital_unit")
PARTS = st.integers(1, 8)
FRACTIONS = st.floats(min_value=0.001, max_value=1.0)
SEEDS = st.integers(0, 2**32 - 1)


def make_dataset(sizes, weights, source_ids=None):
    household_ids = 10 * np.arange(1, len(sizes) + 1)
    household = pd.DataFrame(
        {"household_id": household_ids, "household_weight": weights}
    )
    if source_ids is not None:
        household["household_source_id"] = source_ids

    person = pd.DataFrame(
        {
            "person_id": 100 + 2 * np.arange(sum(sizes)),
            "person_household_id": np.repeat(household_ids, sizes),
        }
    )
    member = person.groupby("person_household_id").cumcount()
    group_offsets = (member // 2, 0, member // 4, member)
    groups = {}
    for offset, (entity, within_household) in enumerate(zip(GROUPS, group_offsets), 1):
        ids = 1000 * offset + person.person_household_id + within_household
        person[f"person_{entity}_id"] = ids
        groups[entity] = pd.DataFrame({f"{entity}_id": ids.unique()})

    return USSingleYearDataset(
        person=person, household=household, time_period=2024, **groups
    )


@st.composite
def datasets(draw, *, shared_source=False):
    count = draw(st.integers(2 if shared_source else 1, 10))
    sizes = draw(st.lists(st.integers(1, 8), min_size=count, max_size=count))
    weights = draw(
        st.lists(st.floats(0.0, 10_000.0), min_size=count, max_size=count)
    )
    source_ids = draw(st.lists(st.integers(100, 106), min_size=count, max_size=count))
    if shared_source:
        source_ids[-1] = source_ids[0]
    return make_dataset(sizes, weights, source_ids)


def assert_kept_members(dataset, result):
    people = dataset.person[
        dataset.person.person_household_id.isin(result.household.household_id)
    ]
    pd.testing.assert_frame_equal(result.person, people)
    for entity in GROUPS:
        id_column = f"{entity}_id"
        referenced = set(people[f"person_{id_column}"])
        actual = getattr(result, entity)
        assert set(actual[id_column]) == referenced
        original = getattr(dataset, entity)
        pd.testing.assert_frame_equal(
            actual, original[original[id_column].isin(referenced)]
        )


@given(datasets(), PARTS, SEEDS)
def test_partition_covers_every_row_once_at_full_weight(dataset, parts, seed):
    splits = [partition(dataset, parts, index, seed) for index in range(parts)]
    for split in splits:
        assert_kept_members(dataset, split)
    for entity in dataset.table_names:
        id_column = f"{entity}_id"
        combined = pd.concat([getattr(split, entity) for split in splits])
        pd.testing.assert_frame_equal(
            combined.sort_values(id_column),
            getattr(dataset, entity).sort_values(id_column),
            check_exact=True,
        )


@given(datasets(), FRACTIONS, SEEDS)
def test_subsample_keeps_members_and_reweights_households(dataset, fraction, seed):
    sample = subsample(dataset, fraction, seed)
    expected = dataset.household[household_draws(dataset, seed) < fraction]
    pd.testing.assert_frame_equal(
        sample.household,
        expected.assign(household_weight=expected.household_weight / fraction),
        check_exact=True,
    )
    assert_kept_members(dataset, sample)


@given(datasets(shared_source=True), PARTS, FRACTIONS, SEEDS)
def test_source_clusters_share_draws_and_stay_together(dataset, parts, fraction, seed):
    source_ids = dataset.household.household_source_id
    draws = household_draws(dataset, seed)
    assert draws.shape == (len(source_ids),)
    assert np.all((0 <= draws) & (draws < 1))
    assert pd.Series(draws).groupby(source_ids).nunique().eq(1).all()

    source_sizes = source_ids.value_counts()
    splits = [partition(dataset, parts, index, seed) for index in range(parts)]
    for split in [*splits, subsample(dataset, fraction, seed)]:
        kept_sizes = split.household.household_source_id.value_counts()
        pd.testing.assert_series_equal(kept_sizes, source_sizes.loc[kept_sizes.index])


@given(datasets(), PARTS, SEEDS)
def test_first_part_matches_reciprocal_subsample(dataset, parts, seed):
    first = partition(dataset, parts, 0, seed)
    sample = subsample(dataset, 1 / parts, seed)
    pd.testing.assert_series_equal(
        first.household.household_id, sample.household.household_id
    )


@given(datasets(), PARTS, FRACTIONS, SEEDS)
def test_same_seed_repeats_draws_and_splits(dataset, parts, fraction, seed):
    np.testing.assert_array_equal(
        household_draws(dataset, seed), household_draws(dataset, seed)
    )
    for index in range(parts):
        pd.testing.assert_series_equal(
            partition(dataset, parts, index, seed).household.household_id,
            partition(dataset, parts, index, seed).household.household_id,
        )
    pd.testing.assert_series_equal(
        subsample(dataset, fraction, seed).household.household_id,
        subsample(dataset, fraction, seed).household.household_id,
    )


@given(datasets(), PARTS, st.integers(0, 20), SEEDS)
def test_partition_rejects_indices_outside_parts(dataset, parts, offset, seed):
    for index in (-1 - offset, parts + offset):
        with pytest.raises(ValueError):
            partition(dataset, parts, index, seed)


@pytest.mark.parametrize("fraction", [0.0, 1.25])
def test_subsample_rejects_invalid_fraction(fraction):
    dataset = make_dataset([1], [5.0], [100])
    with pytest.raises(ValueError, match="fraction"):
        subsample(dataset, fraction)


def test_partition_rejects_zero_parts():
    with pytest.raises(ValueError):
        partition(make_dataset([1], [5.0]), 0, 0)


def test_splits_accept_empty_group_frames():
    dataset = USSingleYearDataset(
        person=pd.DataFrame({"person_id": [1], "person_household_id": [10]}),
        household=pd.DataFrame({"household_id": [10], "household_weight": [5.0]}),
        tax_unit=pd.DataFrame(),
    )
    for result in (partition(dataset, 1, 0), subsample(dataset, 1.0)):
        pd.testing.assert_frame_equal(result.person, dataset.person)
        pd.testing.assert_frame_equal(result.household, dataset.household)
        for entity in GROUPS:
            pd.testing.assert_frame_equal(
                getattr(result, entity), getattr(dataset, entity)
            )


def test_empty_part_with_source_ids_can_be_split_again():
    dataset = make_dataset([1], [5.0], [100])
    empty = partition(dataset, 2, 0, seed=0)
    assert empty.household.empty
    np.testing.assert_array_equal(household_draws(empty), np.array([]))
    for result in (partition(empty, 2, 0), subsample(empty, 0.5)):
        for actual, expected in zip(result.tables, empty.tables):
            pd.testing.assert_frame_equal(actual, expected)


@pytest.mark.parametrize(
    "source_ids, draw_indices, kept_ids",
    [(None, [0, 1, 2], [20, 30]), (["z", "a", "z"], [1, 0, 1], [10, 30])],
    ids=["no-source-column", "string-source-ids"],
)
def test_draws_with_missing_or_string_source_ids(source_ids, draw_indices, kept_ids):
    dataset = make_dataset([1, 2, 1], [2.0, 4.0, 8.0], source_ids)
    expected = np.random.default_rng(0).random(3)[draw_indices]
    np.testing.assert_array_equal(household_draws(dataset, seed=0), expected)
    for result in (partition(dataset, 2, 0, seed=0), subsample(dataset, 0.5, seed=0)):
        assert result.household.household_id.tolist() == kept_ids


def test_draw_on_part_boundary_goes_to_next_part(monkeypatch):
    dataset = make_dataset([1, 1], [5.0, 5.0])
    draws = np.array([np.nextafter(0.5, 0.0), 0.5])
    monkeypatch.setattr(
        "cliffs2017.deflate.household_draws", lambda dataset, seed: draws
    )
    assert partition(dataset, 2, 0).household.household_id.tolist() == [10]
    assert partition(dataset, 2, 1).household.household_id.tolist() == [20]
    assert subsample(dataset, 0.5).household.household_id.tolist() == [10]
