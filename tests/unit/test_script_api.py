"""col.run and col.suite outside a suite."""

from __future__ import annotations

import pytest

import colosseum as col
from tests.support.core_api import measure_value, verify_value


def test_run_facts_and_provisional_outcome(unit_runtime_context, tmp_path) -> None:
    assert (col.run.name(), col.run.kind(), col.run.phase()) == ("unit", "single", "test")
    assert col.run.output_dir() == tmp_path
    assert col.run.elapsed() >= 0
    assert col.run.outcome_so_far() == "PASS"
    measure_value(key="rail", value=5.0)
    verify_value(key="rail", expected_val=3.3, tolerance=0.1)
    assert col.run.outcome_so_far() == "FAIL"


def test_run_output_dir_is_none_without_artifacts(unit_runtime_context) -> None:
    unit_runtime_context.no_artifacts = True
    assert col.run.output_dir() is None


def test_suite_facts_are_empty_outside_a_suite(unit_runtime_context) -> None:
    assert col.suite.name() is None
    assert col.suite.slots() == []
    assert col.suite.slot_dirs() == []
    assert col.suite.counts() == {"total": 0, "pass": 0, "fail": 0}
    with pytest.raises(RuntimeError, match="running suite slot"):
        col.suite.current_slot()
