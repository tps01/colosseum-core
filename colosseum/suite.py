"""Read-only facts about the running suite and its finished slots (``col.suite``).

Meant for suite teardown scripts but callable from any slot. Lists contain only
finished slots. Outside a suite they are empty and scalar facts are ``None``.
These never decide the verdict; the suite runner does.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .context import get_context
from .results.aggregation import common_failed_verifications, rollup_suite_requirements, test_slot_counts

if TYPE_CHECKING:
    from datetime import datetime
    from pathlib import Path

    from .runner.runtime import SuiteSlotResult


@dataclass(frozen=True)
class SlotInfo:
    """One suite slot.

    :param phase: ``setup``, ``test``, ``between_tests`` or ``teardown``.
    :param script_path: Script the slot ran.
    :param output_dir: Slot folder (after its ``-pass`` / ``-fail`` rename once
        finished); ``None`` in no-artifacts mode.
    :param test_index: Position of the test in the suite file (test slots only).
    :param repeat_index: Repeat number for ``repeat_count``.
    :param cycle_index: Cycle number for ``cycle_count``.
    :param affects_suite_result: Whether the slot counts toward the suite verdict.
    :param overall: ``PASS``, ``FAIL`` or ``INCOMPLETE``; ``None`` for supporting
        slots and for the running slot.
    :param exit_code: Slot exit code; ``None`` for the running slot.
    :param duration_seconds: Slot runtime on a monotonic clock; ``None`` for the
        running slot.
    """

    phase: str
    script_path: Path
    output_dir: Path | None
    test_index: int | None
    repeat_index: int | None
    cycle_index: int | None
    affects_suite_result: bool
    overall: str | None = None
    exit_code: int | None = None
    duration_seconds: float | None = None


def _info(slot: SuiteSlotResult) -> SlotInfo:
    return SlotInfo(
        phase=slot.phase,
        script_path=slot.script_path,
        output_dir=None if get_context().no_artifacts else slot.output_dir,
        test_index=slot.test_index,
        repeat_index=slot.repeat_index,
        cycle_index=slot.cycle_index,
        affects_suite_result=slot.affects_suite_result,
        overall=slot.overall,
        exit_code=slot.exit_code,
        duration_seconds=slot.summary.get("duration_seconds"),
    )


def name() -> str | None:
    """Return the suite name, or ``None`` outside a suite.

    :rtype: str | None
    """
    return get_context().suite_name


def output_dir() -> Path | None:
    """Return the suite container folder.

    :returns: The folder, or ``None`` outside a suite or in no-artifacts mode.
    :rtype: Path | None
    """
    return get_context().suite_output_dir


def slots(phase: str | None = None) -> list[SlotInfo]:
    """Return finished slots in run order.

    :param phase: Keep only this phase (``setup``, ``test``, ``between_tests`` or
        ``teardown``); ``None`` keeps all.
    :rtype: list[SlotInfo]
    """
    return [_info(slot) for slot in get_context().suite_slot_results if phase in (None, slot.phase)]


def test_slots() -> list[SlotInfo]:
    """Return finished slots that count toward the suite verdict.

    :rtype: list[SlotInfo]
    """
    return [_info(slot) for slot in get_context().suite_test_results]


def slot_dirs(phase: str | None = "test", result: str | None = None) -> list[Path]:
    """Return the output folders of finished slots.

    :param phase: Phase filter; ``None`` for all phases.
    :param result: Keep only slots whose ``overall`` equals this, for example ``FAIL``.
    :returns: Folders in run order; empty in no-artifacts mode.
    :rtype: list[Path]
    """
    return [
        slot.output_dir
        for slot in slots(phase)
        if slot.output_dir is not None and result in (None, slot.overall)
    ]


def current_slot() -> SlotInfo:
    """Return the slot that is running now.

    ``overall``, ``exit_code`` and ``duration_seconds`` are ``None``.

    :raises RuntimeError: Outside a suite.
    :rtype: SlotInfo
    """
    ctx = get_context()
    if ctx.session.kind != "suite" or ctx.slot_script_path is None:
        raise RuntimeError("col.suite.current_slot() needs a running suite slot")
    return SlotInfo(
        phase=ctx.phase,
        script_path=ctx.slot_script_path,
        output_dir=ctx.output_dir,
        test_index=ctx.slot_test_index,
        repeat_index=ctx.slot_repeat_index,
        cycle_index=ctx.slot_cycle_index,
        affects_suite_result=ctx.slot_affects_suite_result,
    )


def failed_slots() -> list[SlotInfo]:
    """Return finished test slots whose result is ``FAIL`` or ``INCOMPLETE``.

    :rtype: list[SlotInfo]
    """
    return [slot for slot in test_slots() if slot.overall in {"FAIL", "INCOMPLETE"}]


def counts() -> dict[str, int | float]:
    """Return counts and percentages for finished test slots.

    Keys are ``total``, ``pass`` and ``fail``, plus ``pass_percent`` and
    ``fail_percent`` once a slot has finished, and ``incomplete`` /
    ``incomplete_percent`` when any slot was interrupted. These match the suite
    ``summary.txt``.

    :rtype: dict[str, int | float]
    """
    return test_slot_counts(get_context().suite_test_results)


def common_failures(limit: int = 10) -> list[dict[str, Any]]:
    """Return the most repeated required verification failures, highest count first.

    Only tests that ran more than once (``repeat_count`` or ``cycle_count``) are
    ranked. Each entry has ``count``, ``test_index``, ``script``, ``domain``,
    ``command`` and ``key``.

    :param limit: Maximum entries returned.
    :rtype: list[dict[str, Any]]
    """
    return common_failed_verifications(get_context().suite_test_results, limit)


def requirements() -> list[dict[str, Any]]:
    """Return the requirement roll-up across finished test slots.

    A requirement passes only when every test slot that reported it passed. Each
    entry has ``id``, ``status`` and ``failures``.

    :rtype: list[dict[str, Any]]
    """
    return rollup_suite_requirements(get_context().suite_test_results)


def started_at() -> datetime | None:
    """Return the suite start time (UTC), or ``None`` outside a suite.

    :rtype: datetime | None
    """
    return get_context().suite_started_at


def elapsed() -> float | None:
    """Return seconds since the suite started on a monotonic clock, or ``None``.

    :rtype: float | None
    """
    started = get_context().suite_started_monotonic
    return None if started is None else time.monotonic() - started
