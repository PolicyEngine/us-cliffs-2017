"""Combine hand-built aggregate parts without importing the model."""

import pytest
from hypothesis import given, strategies as st

from cliffs2017.combine import ADDITIVE, HEADLINE, MEDICAID_TOLERANCE, SAME, combine

ONCE = "premium_tax_credit_counted_once"
amounts = st.one_of(st.just(0.0), st.floats(1.0, 100_000.0))


def part(index=0, count=1, **overrides):
    result = dict.fromkeys(ADDITIVE, 0)
    result.update(
        year=2017,
        health_benefits_in_net_income=False,
        aca_before_2018=True,
        leave_out_csfp=False,
        stored_input_renames={},
        decompose=True,
        bootstrap_clusters="household_source_id",
        parts=count,
        part=index,
        seed=0,
        code={"cliffs2017_sha256": "hash", "commit": "original"},
        versions={"policyengine-us": "test"},
        dataset="test.json",
        python="3.13",
        deflation=[],
        medicaid_totals={"file": "totals.json", "spending_total": 10},
        workers=1,
        standard_errors=dict.fromkeys(HEADLINE, 0.0),
        people_on_cliff_by_driver={},
        program_totals={"snap": 1.0},
        people_in_recipient_units={"snap": 2.0},
        timing_seconds={"total": 1.0},
        _file=f"part_{index}.json",
    )
    result[ONCE] = dict(
        dict.fromkeys([*HEADLINE, "sample_people_on_cliff"], 0),
        standard_errors=dict.fromkeys(HEADLINE, 0.0),
        people_on_cliff_by_driver={},
    )
    result.update(overrides)
    return result


@st.composite
def part_sets(draw, min_size=1):
    count = draw(st.integers(min_size, 4))
    parts = []
    for index in range(count):
        totals = {key: draw(amounts) for key in ADDITIVE}
        totals["workers"] += 1
        result = part(index, count, **totals)
        for scenario in (result, result[ONCE]):
            scenario["standard_errors"] = {key: draw(amounts) for key in HEADLINE}
        parts.append(result)
    return parts


@given(part_sets())
def test_additive_keys_and_ratios_use_summed_totals(parts):
    combined = combine(parts)
    totals = {key: sum(p[key] for p in parts) for key in ADDITIVE}
    assert {key: combined[key] for key in ADDITIVE} == totals
    assert combined["share_of_workers_on_cliff"] == (
        totals["workers_on_cliff"] / totals["workers"]
    )
    assert combined["mean_cliff_gap_on_cliff"] == (
        totals["cliff_gap_total"] / totals["people_on_cliff"]
        if totals["people_on_cliff"]
        else 0.0
    )


@given(part_sets(min_size=2), st.data())
def test_entire_result_is_independent_of_part_order(parts, data):
    parts[1]["code"]["commit"] = "another commit"
    parts[1]["medicaid_totals"]["file"] = "./totals.json"
    for piece in parts:
        piece["program_totals"]["wic"] = f"unavailable in part {piece['part']}"
    shuffled = data.draw(st.permutations(parts))
    assert combine(shuffled) == combine(parts)


@given(part_sets())
def test_standard_errors_add_in_quadrature(parts):
    combined = combine(parts)
    for scenarios, outcome in (
        (parts, combined),
        ([p[ONCE] for p in parts], combined[ONCE]),
    ):
        expected = {
            key: sum(p["standard_errors"][key] ** 2 for p in scenarios) ** 0.5
            for key in HEADLINE
        }
        assert outcome["standard_errors"] == pytest.approx(expected)


@pytest.mark.parametrize(
    "problem",
    ["missing", "repeated", "negative", "too large", "no index", "boolean", "float"],
)
@given(count=st.integers(2, 4))
def test_invalid_part_indices_raise_value_error(problem, count):
    parts = [part(i, count) for i in range(count)]
    if problem == "missing":
        parts.pop()
    elif problem == "no index":
        del parts[-1]["part"]
    elif problem == "boolean":
        parts[1]["part"] = True
    elif problem == "float":
        parts[0]["part"] = 0.0
    else:
        parts[-1]["part"] = {"repeated": 0, "negative": -1, "too large": count}[problem]
    with pytest.raises(ValueError, match="expected parts"):
        combine(parts)


@pytest.mark.parametrize("key", SAME)
@given(count=st.integers(2, 4))
def test_parts_must_agree_on_each_setting(key, count):
    parts = [part(i, count) for i in range(count)]
    parts[-1][key] = None
    with pytest.raises(ValueError, match=f"parts disagree on {key}"):
        combine(parts)


def health_parts(costs, spending):
    return [
        part(
            i,
            len(costs),
            health_benefits_in_net_income=True,
            medicaid_totals={"spending_total": spending},
            program_totals={"medicaid_cost": cost},
        )
        for i, cost in enumerate(costs)
    ]


@given(
    unit=st.integers(1, 1_000_000),
    deviation=st.integers(-3, 3),
    first_percent=st.integers(0, 100),
)
def test_health_parts_must_match_medicaid_spending(unit, deviation, first_percent):
    spending = 1000 * unit
    cost = spending + deviation * unit
    first_cost = cost * first_percent // 100
    parts = health_parts([first_cost, cost - first_cost], spending)
    gap = abs(cost - spending) / spending
    if gap <= MEDICAID_TOLERANCE:
        assert combine(parts)["medicaid_value_check"] == {
            "medicaid_cost_total": cost,
            "spending_total": spending,
            "relative_gap": gap,
        }
    else:
        with pytest.raises(ValueError, match="misses the spending"):
            combine(parts)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf")])
@pytest.mark.parametrize("field", ["medicaid_cost", "spending_total"])
def test_nonfinite_medicaid_values_are_refused(field, bad):
    costs, spending = ([bad], 10) if field == "medicaid_cost" else ([10], bad)
    with pytest.raises(ValueError):
        combine(health_parts(costs, spending))


def test_overflowed_medicaid_sum_is_refused():
    with pytest.raises(ValueError):
        combine(health_parts([1e308, 1e308], 1e308))


def test_zero_medicaid_spending_requires_zero_cost():
    assert combine(health_parts([0], 0))["medicaid_value_check"]["relative_gap"] == 0.0
    with pytest.raises(ValueError, match="misses the spending"):
        combine(health_parts([1], 0))


def test_negative_medicaid_spending_is_refused():
    with pytest.raises(ValueError, match="spending_total"):
        combine(health_parts([1], -10))


def test_zero_workers_have_zero_cliff_share():
    assert combine([part(workers=0)])["share_of_workers_on_cliff"] == 0.0


@pytest.mark.parametrize("nested", [False, True])
def test_standard_error_keys_must_match_in_both_orders(nested):
    first, second = part(0, 2), part(1, 2)
    (second[ONCE] if nested else second)["standard_errors"]["extra"] = 1.0
    for parts in ([first, second], [second, first]):
        with pytest.raises(ValueError, match="standard error keys"):
            combine(parts)


@pytest.mark.parametrize("scale", [1e-200, 1e200])
def test_quadrature_handles_extreme_finite_errors(scale):
    parts = [part(0, 2), part(1, 2)]
    for piece, factor in zip(parts, [3, 4]):
        piece["standard_errors"]["people_on_cliff"] = factor * scale
    assert combine(parts)["standard_errors"]["people_on_cliff"] == pytest.approx(
        5 * scale, rel=1e-12, abs=0
    )


@pytest.mark.parametrize("bad", [True, float("nan"), float("inf")])
def test_invalid_program_total_is_reported_and_left_out(bad):
    first, second = part(0, 2), part(1, 2, program_totals={"snap": bad})
    combined = combine([first, second])
    assert "snap" not in combined["program_totals"]
    assert combined["program_totals_left_out"]["snap"] == f"part 1: {bad!r}"


@pytest.mark.parametrize("bad", [True, float("nan"), float("inf")])
def test_invalid_cliff_driver_total_is_refused(bad):
    with pytest.raises(ValueError, match="cliff driver total"):
        combine([part(people_on_cliff_by_driver={"snap": bad})])


def test_a_part_without_timing_is_refused():
    result = part()
    del result["timing_seconds"]
    with pytest.raises(KeyError, match="timing_seconds"):
        combine([result])
